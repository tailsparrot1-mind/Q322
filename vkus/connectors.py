"""Platform connector contracts for Vkus audience search.

A connector is only marked ready when its own authentication/transport check
succeeds. Catalog presence or a selected tile is never treated as connectivity.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import quote_plus, urlparse

from selenium.webdriver.common.by import By


@dataclass(frozen=True)
class SearchRequest:
    query: str
    city: str = ""
    region: str = ""
    period: str = "За всё время"
    community_url: str = ""
    categories: tuple[str, ...] = ()


@dataclass(frozen=True)
class SearchHit:
    platform: str
    text: str
    author: str = ""
    profile_url: str = ""
    source_url: str = ""
    published_at: str = ""
    city: str = ""
    kind: str = "post"
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ConnectorStatus:
    platform: str
    state: str
    detail: str
    ready: bool = False


class PlatformConnector(Protocol):
    platform: str

    def status(self) -> ConnectorStatus: ...
    def search(self, request: SearchRequest) -> list[SearchHit]: ...


class VKCommunityConnector:
    """Adapter over Vkus' existing authenticated Firefox/Selenium VK engine."""

    platform = "VK"

    def __init__(self, browser):
        self.browser = browser

    def status(self) -> ConnectorStatus:
        try:
            ready = bool(self.browser.verify_authenticated(timeout=8))
        except Exception as exc:
            return ConnectorStatus(self.platform, "error", str(exc)[:240], False)
        if ready:
            return ConnectorStatus(self.platform, "ready", "Сессия VK подтверждена", True)
        return ConnectorStatus(self.platform, "needs_login",
                                "Войдите в VK в окне Firefox", False)

    def search(self, request: SearchRequest, *, mode: str = "comments",
               year: str = "Все годы", month: str = "Все месяцы",
               limit: int = 0) -> list[SearchHit]:
        if not request.community_url:
            raise ValueError("Для поиска VK сначала выберите тематическое сообщество.")
        if mode == "comments":
            raw = self.browser.search_community_comments(
                request.community_url, request.query, request.city,
                request.region, year, month, limit
            )
        elif mode == "posts":
            raw = self.browser.search_community_posts(
                request.community_url, request.query, request.city,
                request.region, year, month, limit
            )
        else:
            raise ValueError("Режим VK должен быть posts или comments.")
        return [self._normalize(item, mode) for item in (raw or [])]

    @classmethod
    def _normalize(cls, item: Any, mode: str) -> SearchHit:
        if isinstance(item, SearchHit):
            return item
        if isinstance(item, dict):
            get = item.get
            return SearchHit(
                platform=cls.platform,
                text=str(get("text", get("comment_text", get("body", ""))) or ""),
                author=str(get("author", get("author_name", get("name", ""))) or ""),
                profile_url=str(get("profile_url", get("author_url", "")) or ""),
                source_url=str(get("source_url", get("post_url", get("url", ""))) or ""),
                published_at=str(get("published_at", get("date_text", get("date", get("stamp", "")))) or ""),
                city=str(get("city", "") or ""),
                kind=str(get("kind", mode) or mode),
                metadata={k: v for k, v in item.items()
                          if k not in {"text", "comment_text", "body", "author", "author_name", "name", "profile_url",
                                       "author_url", "source_url", "post_url", "url",
                                       "published_at", "date_text", "date", "date_ts", "stamp", "city", "region", "kind"}},
            )
        values = list(item) if isinstance(item, (tuple, list)) else [str(item)]
        values += [""] * (6 - len(values))
        return SearchHit(
            platform=cls.platform,
            text=str(values[0] or ""),
            author=str(values[1] or ""),
            published_at=str(values[2] or ""),
            source_url=str(values[3] or ""),
            profile_url=str(values[4] or ""),
            city=str(values[5] or ""),
            kind=mode,
        )


class UnconfiguredConnector:
    """Honest placeholder for a platform not yet integrated/authenticated."""

    def __init__(self, platform: str, reason: str = "Коннектор ещё не реализован"):
        self.platform = platform
        self.reason = reason

    def status(self) -> ConnectorStatus:
        return ConnectorStatus(self.platform, "not_configured", self.reason, False)

    def search(self, request: SearchRequest) -> list[SearchHit]:
        raise RuntimeError(f"{self.platform}: {self.reason}")


class PublicSiteSearchConnector:
    """Experimental public-page adapter using Vkus' persistent Firefox session.

    It extracts visible public result links only. It does not bypass login,
    CAPTCHA, robots controls, or platform access restrictions.
    """

    platform = "Публичный поиск"
    host = ""
    search_url = ""

    def __init__(self, browser):
        self.browser = browser

    def status(self) -> ConnectorStatus:
        try:
            driver = self.browser.start()
            current = (driver.current_url or "").lower()
            if "captcha" in current or "challenge" in current:
                return ConnectorStatus(self.platform, "blocked",
                                       "Площадка запросила дополнительную проверку", False)
            return ConnectorStatus(self.platform, "browser_ready",
                                   "Firefox доступен; публичная выдача ещё не проверена", False)
        except Exception as exc:
            return ConnectorStatus(self.platform, "error", str(exc)[:240], False)

    def build_search_url(self, request: SearchRequest) -> str:
        terms = " ".join(part for part in (request.query, request.city, request.region) if part)
        return self.search_url.format(query=quote_plus(terms))

    def search(self, request: SearchRequest, *, limit: int = 30) -> list[SearchHit]:
        if not request.query.strip():
            raise ValueError("Введите поисковый запрос.")
        url = self.build_search_url(request)
        self.browser.navigate(url, timeout=30)
        with self.browser.lock:
            driver = self.browser.driver
            WebDriverWait(driver, 15, poll_frequency=0.3).until(
                lambda d: d.find_elements(By.TAG_NAME, "a")
            )
            anchors = driver.find_elements(By.CSS_SELECTOR, "a[href]")
            hits = []
            seen = set()
            for anchor in anchors:
                try:
                    href = anchor.get_attribute("href") or ""
                    text = " ".join((anchor.text or "").split())
                    parsed = urlparse(href)
                    if parsed.netloc.lower().split(":")[0].removeprefix("www.") != self.host:
                        continue
                    if not text or len(text) < 24 or href in seen:
                        continue
                    query_terms = [term.lower() for term in request.query.split()
                                   if len(term) >= 3]
                    if query_terms and not any(term in text.lower() for term in query_terms):
                        continue
                    if any(token in href.lower() for token in
                           ("/login", "/signup", "/help", "/static", "/oauth")):
                        continue
                    seen.add(href)
                    hits.append(SearchHit(
                        platform=self.platform, text=text[:1600],
                        source_url=href, city=request.city,
                        kind="public_listing",
                    ))
                    if len(hits) >= max(1, min(int(limit or 30), 100)):
                        break
                except Exception:
                    continue
        return hits


class AvitoPublicSearchConnector(PublicSiteSearchConnector):
    """Public Avito search; distinct from Avito Business API (own account only)."""

    platform = "Avito"
    host = "avito.ru"
    search_url = "https://www.avito.ru/all?q={query}"


class OdnoklassnikiPublicSearchConnector(PublicSiteSearchConnector):
    """Public OK search results, subject to visibility and login restrictions."""

    platform = "Одноклассники"
    host = "ok.ru"
    search_url = "https://ok.ru/search?st.query={query}"


class ProfiRuConnector(UnconfiguredConnector):
    """Profi.ru adapter remains gated until a supported public search route is verified."""

    def __init__(self):
        super().__init__(
            "Профи.ру",
            "Нет подтверждённого публичного API поиска заказов; требуется отдельный "
            "браузерный сценарий по открытой выдаче и проверка правил площадки."
        )


class ConnectorRegistry:
    """Stable platform catalog and connector lookup for UI, search and tests."""

    PLATFORM_ORDER = ("VK", "Telegram", "Avito", "YouDo", "Профи.ру", "Одноклассники", "Форумы")

    def __init__(self, connectors: dict[str, PlatformConnector] | None = None):
        self._connectors: dict[str, PlatformConnector] = {}
        for name in self.PLATFORM_ORDER:
            self._connectors[name] = UnconfiguredConnector(name)
        for name, connector in (connectors or {}).items():
            if name not in self.PLATFORM_ORDER:
                raise ValueError(f"Неизвестная площадка: {name}")
            self._connectors[name] = connector

    def get(self, platform: str) -> PlatformConnector:
        try:
            return self._connectors[platform]
        except KeyError:
            raise ValueError(f"Неизвестная площадка: {platform}") from None

    def statuses(self) -> list[ConnectorStatus]:
        return [self._connectors[name].status() for name in self.PLATFORM_ORDER]

    def ready_platforms(self) -> list[str]:
        return [item.platform for item in self.statuses() if item.ready]
