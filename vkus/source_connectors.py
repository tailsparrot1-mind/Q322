"""Public-web discovery connectors for Vkus Exchange.

These adapters search indexed public pages, not private account data. Each source
has an isolated persistent Firefox profile so cookies/login state never bleed
between platforms. Search results are always labelled as indexed-web discoveries.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable
from urllib.parse import quote_plus, urlparse

from selenium import webdriver
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.support.ui import WebDriverWait

ROOT = Path(__file__).resolve().parent.parent
PROFILE_ROOT = Path.home() / ".vkus" / "source_profiles"
_DRIVER_LOCK = threading.RLock()

# Domains are intentionally narrow: a result must resolve to the requested
# platform, rather than an unrelated page that happens to mention the query.
SOURCE_DOMAINS = {
    "Telegram": ("t.me", "telegram.me"),
    "Avito": ("avito.ru",),
    "Одноклассники": ("ok.ru",),
    "Юла": ("youla.ru",),
    "YouDo": ("youdo.com", "youdo.ru"),
    "Профи.ру": ("profi.ru",),
    "Форумы": (),
}
SOURCE_ALIASES = {
    "OK": "Одноклассники",
    "Одноклассники": "Одноклассники",
    "Юла": "Юла",
    "Yula": "Юла",
    "Telegram": "Telegram",
    "Avito": "Avito",
    "YouDo": "YouDo",
    "Профи.ру": "Профи.ру",
    "Форумы": "Форумы",
}


@dataclass
class SourceResult:
    source: str
    title: str
    url: str
    snippet: str = ""
    query: str = ""
    method: str = "Bing index · public pages"

    def to_dict(self):
        return asdict(self)


def _host_matches(url: str, domains: Iterable[str]) -> bool:
    try:
        host = (urlparse(url).hostname or "").lower().split(":")[0]
    except Exception:
        return False
    if not host or host.endswith(("bing.com", "microsoft.com")):
        return False
    domain_list = tuple(domains)
    return not domain_list or any(host == d or host.endswith("." + d) for d in domain_list)


def _clean_text(value: str, limit: int = 500) -> str:
    return re.sub(r"\\s+", " ", (value or "")).strip()[:limit]


def build_search_url(source: str, query: str, city: str = "") -> str:
    source = SOURCE_ALIASES.get(source, source)
    if source not in SOURCE_DOMAINS:
        raise ValueError(f"Источник не поддерживается: {source}")
    terms = [query.strip()]
    if city.strip() and city.strip().lower() not in ("все города", "все"):
        terms.append(city.strip())
    if source == "Форумы":
        terms.append("форум обсуждение")
    domains = SOURCE_DOMAINS[source]
    site_filter = " OR ".join("site:" + d for d in domains)
    search_terms = " ".join(terms)
    if site_filter:
        search_terms += " (" + site_filter + ")"
    return "https://www.bing.com/search?q=" + quote_plus(search_terms)


def extract_results(source: str, query: str, cards: list[dict], limit: int = 30) -> list[SourceResult]:
    source = SOURCE_ALIASES.get(source, source)
    domains = SOURCE_DOMAINS[source]
    found, seen = [], set()
    for card in cards:
        url = (card.get("url") or "").strip()
        if not url.startswith(("http://", "https://")) or not _host_matches(url, domains):
            continue
        if url in seen:
            continue
        seen.add(url)
        title = _clean_text(card.get("title") or url, 240)
        snippet = _clean_text(card.get("snippet") or "", 700)
        if not title:
            continue
        found.append(SourceResult(source, title, url, snippet, query))
        if len(found) >= max(1, int(limit)):
            break
    return found


class PublicWebSourceConnector:
    """Search one source through its own saved Firefox profile."""

    def __init__(self, source: str, logger=None, headless: bool = False):
        self.source = SOURCE_ALIASES.get(source, source)
        if self.source not in SOURCE_DOMAINS:
            raise ValueError(f"Источник не поддерживается: {source}")
        self.logger = logger or logging.getLogger("vkus.sources")
        self.headless = headless
        self.profile_dir = PROFILE_ROOT / re.sub(r"[^a-z0-9]+", "_", self.source.lower()).strip("_")

    def search(self, query: str, city: str = "", limit: int = 30) -> list[SourceResult]:
        if not query or not query.strip():
            raise ValueError("Пустой поисковый запрос")
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        options = Options()
        if self.headless:
            options.add_argument("-headless")
        options.add_argument("--no-remote")
        options.add_argument("-profile")
        options.add_argument(str(self.profile_dir))
        driver = None
        with _DRIVER_LOCK:
            try:
                driver = webdriver.Firefox(options=options)
                driver.set_page_load_timeout(35)
                driver.get(build_search_url(self.source, query, city))
                WebDriverWait(driver, 18, poll_frequency=0.3).until(
                    lambda d: d.execute_script("return document.readyState") in ("interactive", "complete")
                )
                time.sleep(1.0)
                cards = driver.execute_script("""
                    return Array.from(document.querySelectorAll('li.b_algo')).map(node => {
                      const a = node.querySelector('h2 a');
                      const p = node.querySelector('p');
                      return {url: a ? a.href : '', title: a ? a.innerText : '',
                              snippet: p ? p.innerText : node.innerText};
                    });
                """) or []
                results = extract_results(self.source, query, cards, limit)
                self.logger.info("Vkus source %s: %s indexed results", self.source, len(results))
                return results
            finally:
                if driver is not None:
                    try:
                        driver.quit()
                    except Exception:
                        pass


def search_sources(request: dict, logger=None, headless: bool = False) -> dict:
    """Run selected sources serially to keep Firefox/VM resource use bounded."""
    results, errors = [], {}
    query, city = request.get("query", ""), request.get("city", "")
    for source in request.get("sources", []):
        canonical = SOURCE_ALIASES.get(source, source)
        if canonical == "VK":
            # VK uses the existing authenticated BrowserManager pipeline.
            errors[source] = "VK remains on the existing VK search flow."
            continue
        try:
            connector = PublicWebSourceConnector(canonical, logger=logger, headless=headless)
            results.extend(connector.search(query, city, limit=30))
        except Exception as exc:
            errors[source] = f"{type(exc).__name__}: {exc}"
            if logger:
                logger.exception("Vkus source connector failed: %s", source)
    return {"results": [item.to_dict() for item in results], "errors": errors,
            "method": "Bing index · public pages only"}
