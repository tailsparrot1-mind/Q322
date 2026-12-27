"""Public-web search connectors for Vkus audience discovery.

These connectors query an external search index with a strict site filter. They
return only public, indexed pages; they do not impersonate a logged-in user or
claim access to private platform areas.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote_plus, urlparse
from urllib.request import Request, urlopen
from xml.etree import ElementTree
import re
import time


SOURCE_DOMAINS = {
    "Telegram": ("t.me",),
    "Avito": ("avito.ru",),
    "YouDo": ("youdo.com",),
    "Профи.ру": ("profi.ru",),
    "Одноклассники": ("ok.ru",),
    "Юла": ("youla.ru",),
}

SOURCE_TERMS = {
    "Telegram": " (ищу OR нужен OR посоветуйте OR подскажите OR кто может)",
    "Avito": " (услуги OR заказ OR ищу OR требуется OR предложение)",
    "YouDo": " (заказ OR задание OR исполнитель OR услуга)",
    "Профи.ру": " (заказ OR специалист OR услуга OR клиент)",
    "Одноклассники": " (ищу OR нужен OR посоветуйте OR подскажите)",
    "Юла": " (услуги OR заказ OR ищу OR требуется)",
    "Форумы": " форум (ищу OR нужен OR посоветуйте OR подскажите OR проблема)",
}

PERIOD_DAYS = {
    "За сутки": 1,
    "За 7 дней": 7,
    "За 30 дней": 30,
    "За 3 месяца": 92,
}

SIGNAL_TERMS = {
    "Потенциальные покупатели": ('купить', 'заказать', 'где купить', 'где заказать'),
    "Люди с актуальной потребностью": ('нужен', 'ищу', 'срочно', 'помогите'),
    "Интерес к товарам и услугам": ('интересует', 'посоветуйте', 'отзывы'),
    "Обсуждения и рекомендации": ('кто пользовался', 'порекомендуйте', 'подскажите'),
    "Целевая аудитория вашей ниши": ('опыт', 'обсуждение', 'рекомендации'),
    "Потребность в товаре или услуге": ('нужен', 'ищу', 'где заказать', 'помогите'),
    "Интерес к продукту": ('интересует', 'отзывы', 'сравнить'),
    "Любые сигналы спроса": ('купить', 'заказать', 'нужен', 'ищу', 'посоветуйте'),
}


def _clean(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "")).strip()


def _parse_date(value: str):
    if not value:
        return None
    try:
        dt = parsedate_to_datetime(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


class PublicSearchConnector:
    """Search public indexed pages for one source without changing VK's session."""

    def __init__(self, timeout: int = 18, pause: float = 0.35):
        self.timeout = max(5, min(int(timeout), 35))
        self.pause = max(0.0, min(float(pause), 2.0))

    def search(self, source: str, query: str, city: str = "",
               period: str = "За всё время", limit: int = 15, signals=None, category: str = ""):
        source = _clean(source)
        query = _clean(query)
        city = _clean(city)
        if not query:
            return {"source": source, "status": "error", "detail": "Пустой поисковый запрос", "items": []}

        domains = SOURCE_DOMAINS.get(source, ())
        # Search for the niche together with explicit buying/need language,
        # rather than returning only businesses that advertise the same niche.
        intent_query = (
            '("' + query + '" OR "ищу ' + query + '" OR "нужен ' + query +
            '" OR "посоветуйте ' + query + '" OR "кто может ' + query +
            '" OR "где заказать ' + query + '")'
        )
        terms = intent_query + ((" " + city) if city and city not in ("Все города", "Вся страна") else "")
        selected_signals = []
        for signal in (signals or []):
            selected_signals.extend(SIGNAL_TERMS.get(signal, ()))
        if category and category != "Все категории":
            selected_signals.extend(SIGNAL_TERMS.get(category, ()))
        if selected_signals:
            unique_signals = list(dict.fromkeys(selected_signals))
            terms += " (" + " OR ".join('"' + value + '"' for value in unique_signals) + ")"
        terms += SOURCE_TERMS.get(source, "")
        if domains:
            site_clause = " OR ".join("site:" + d for d in domains)
            terms = "(" + site_clause + ") " + terms
        elif source == "Форумы":
            terms = "(forum OR форум OR обсуждение) " + terms
        else:
            return {"source": source, "status": "unsupported",
                    "detail": "Для источника не настроен поисковый профиль", "items": []}

        url = "https://www.bing.com/search?format=rss&q=" + quote_plus(terms)
        request = Request(url, headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0",
            "Accept": "application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
            "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.7",
        })
        try:
            with urlopen(request, timeout=self.timeout) as response:
                raw = response.read(2_500_000)
                status_code = getattr(response, "status", 200)
            if status_code != 200:
                return {"source": source, "status": "error",
                        "detail": "Поисковый индекс вернул HTTP " + str(status_code), "items": []}
            root = ElementTree.fromstring(raw)
            channel = root.find("channel")
            if channel is None:
                return {"source": source, "status": "empty",
                        "detail": "Поисковый индекс не вернул RSS-канал", "items": []}
            cutoff_days = PERIOD_DAYS.get(period)
            cutoff = datetime.now(timezone.utc) - timedelta(days=cutoff_days) if cutoff_days else None
            items, seen = [], set()
            for node in channel.findall("item"):
                title = _clean(node.findtext("title", ""))
                link = _clean(node.findtext("link", ""))
                description = _clean(node.findtext("description", ""))
                pub_date = _clean(node.findtext("pubDate", ""))
                if not title or not link or not link.startswith(("http://", "https://")):
                    continue
                if link in seen:
                    continue
                seen.add(link)
                dt = _parse_date(pub_date)
                if cutoff and (dt is None or dt < cutoff):
                    continue
                # Strictly enforce the source domain even if the search engine
                # returns an unrelated result for a broad query.
                parsed_url = urlparse(link)
                host = (parsed_url.hostname or "").lower()
                if domains and not any(host == d or host.endswith("." + d) for d in domains):
                    continue
                if source == "Форумы":
                    forum_path = host + parsed_url.path.lower()
                    if not re.search(r"(forum|viewtopic|showthread|thread|discussion|/topic)", forum_path):
                        continue
                items.append({
                    "source": source, "title": title, "url": link,
                    "snippet": description, "date_text": pub_date,
                    "published_at": dt.isoformat() if dt else "",
                    "kind": "public_index_result",
                })
                if len(items) >= max(1, min(int(limit), 50)):
                    break
            time.sleep(self.pause)
            return {
                "source": source, "status": "ok" if items else "empty",
                "detail": "Найдено публичных индексированных страниц: " + str(len(items)),
                "items": items,
            }
        except Exception as exc:
            return {
                "source": source, "status": "error",
                "detail": type(exc).__name__ + ": " + str(exc)[:240],
                "items": [],
            }


def search_sources(query: str, city: str = "", period: str = "За всё время",
                   sources=None, limit_per_source: int = 12, signals=None, category: str = ""):
    """Run selected public-search connectors sequentially and return evidence."""
    selected = list(sources or SOURCE_DOMAINS.keys())
    if "Форумы" in selected and "Форумы" not in SOURCE_TERMS:
        selected.append("Форумы")
    connector = PublicSearchConnector()
    results = []
    for source in selected:
        results.append(connector.search(source, query, city, period, limit_per_source, signals, category))
    return {
        "query": _clean(query), "city": _clean(city), "period": period,
        "results": results,
        "total": sum(len(x.get("items", [])) for x in results),
    }
