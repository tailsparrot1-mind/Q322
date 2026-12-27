"""Independent, persistent Firefox profiles for Vkus source platforms.

Each platform gets its own persistent Firefox profile. The existing
VK Firefox profile/session is deliberately untouched.
"""
from __future__ import annotations

import logging
import re
import threading
from pathlib import Path
from urllib.parse import quote_plus

from selenium import webdriver
from selenium.webdriver.firefox.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.common.exceptions import TimeoutException, WebDriverException


PROFILE_ROOT = Path.home() / ".vkus" / "platform_profiles"

PLATFORMS = {
    "Avito": {"slug": "avito", "url": "https://www.avito.ru/"},
    "Профи.ру": {"slug": "profi", "url": "https://profi.ru/"},
    "Одноклассники": {"slug": "odnoklassniki", "url": "https://ok.ru/"},
}

_CITY_SLUGS = {
    "оренбург": "orenburg", "орск": "orsk", "москва": "moskva",
    "санкт-петербург": "sankt-peterburg", "екатеринбург": "ekaterinburg",
    "казань": "kazan", "уфа": "ufa", "самара": "samara",
    "челябинск": "chelyabinsk", "пермь": "perm", "омск": "omsk",
    "новосибирск": "novosibirsk", "краснодар": "krasnodar",
}


_DEMAND_TERMS = re.compile(
    r"\b(ищу|ищем|нужен|нужна|нужно|требуется|заказать|куплю|посоветуйте|"
    r"подскажите|кто может|кто сможет|ищется)\b", re.IGNORECASE
)
_OFFER_TERMS = re.compile(
    r"\b(предлагаю|оказываю|выполняем|выполню|продаю|услуги|мастерская|"
    r"профессионально|опытный мастер)\b", re.IGNORECASE
)


def classify_demand_signal(text: str) -> str:
    """Conservative lexical hint; it is not an AI or verified-intent decision."""
    value = str(text or "")
    if _DEMAND_TERMS.search(value):
        return "possible_demand"
    if _OFFER_TERMS.search(value):
        return "likely_offer"
    return "manual_review"


def diagnose_avito_access(page_title: str, page_text: str) -> str | None:
    """Identify common Avito access pages without confusing IP blocks with login."""
    value = (str(page_title or "") + " " + str(page_text or "")).casefold()
    if "проблема с ip" in value:
        return "ip_restriction"
    if any(term in value for term in ("captcha", "проверка безопасности",
                                      "подозрительная активность", "доступ ограничен")):
        return "security_check"
    return None



def classify_avito_account(logged_in: bool, login_required: bool,
                           blocked_reason: str | None = None) -> str:
    """Describe the browser session without confusing login with public search access."""
    if blocked_reason:
        return "blocked"
    if logged_in:
        return "connected"
    if login_required:
        return "login_required"
    return "unknown"


def avito_public_search_allowed(blocked_reason: str | None) -> bool:
    """Public listing search does not require an Avito account; only access blocks stop it."""
    return not bool(blocked_reason)



def avito_search_url(query: str, city: str = "") -> str:
    """Build an Avito-native city search URL; never send the query to a global engine."""
    city_key = (city or "").strip().casefold()
    location = _CITY_SLUGS.get(city_key, "rossiya")
    return f"https://www.avito.ru/{location}?q={quote_plus(query.strip())}"


class PlatformProfile:
    def __init__(self, name: str, logger=None):
        if name not in PLATFORMS:
            raise ValueError(f"Неизвестная площадка: {name}")
        self.name = name
        self.config = PLATFORMS[name]
        self.logger = logger or logging.getLogger("vkus.platform_profiles")
        self.profile_dir = (PROFILE_ROOT / self.config["slug"]).resolve()
        self.driver = None
        self.service = None
        self.lock = threading.RLock()

    def start(self):
        """Start Selenium-managed Firefox with a persistent, platform-only profile."""
        with self.lock:
            if self.driver is not None:
                try:
                    _ = self.driver.current_url
                    return self.driver
                except WebDriverException:
                    self.driver = None
                    self.service = None

            self.profile_dir.mkdir(parents=True, exist_ok=True)
            options = webdriver.FirefoxOptions()
            options.add_argument("-profile")
            options.add_argument(str(self.profile_dir))
            options.add_argument("-no-remote")
            self.logger.info(
                "Starting %s with persistent Firefox profile %s",
                self.name, self.profile_dir,
            )
            self.service = Service()
            try:
                self.driver = webdriver.Firefox(
                    service=self.service,
                    options=options,
                )
            except Exception:
                self.service = None
                raise
            self.driver.set_page_load_timeout(35)
            self.driver.set_script_timeout(25)
            try:
                self.driver.set_window_size(1280, 900)
            except WebDriverException:
                pass
            return self.driver

    def navigate(self, url: str, timeout: int = 30) -> str:
        with self.lock:
            driver = self.start()
            driver.set_page_load_timeout(max(5, min(int(timeout), 45)))
            try:
                driver.get(url)
            except TimeoutException:
                try:
                    driver.execute_script("window.stop();")
                except WebDriverException:
                    pass
            try:
                WebDriverWait(driver, min(timeout, 20), poll_frequency=0.25).until(
                    lambda current: current.find_elements(By.TAG_NAME, "body")
                )
            except Exception:
                pass
            return driver.current_url

    def open_home(self) -> dict:
        url = self.navigate(self.config["url"])
        return {
            "platform": self.name,
            "browser_open": True,
            "profile_dir": str(self.profile_dir),
            "url": url,
            "message": "Отдельный профиль Firefox открыт. Войдите в аккаунт площадки вручную.",
        }

    def check_avito_account(self) -> dict:
        """Verify the persisted local Avito session before any listing collection."""
        with self.lock:
            if self.name != "Avito":
                raise ValueError("Проверка аккаунта Avito доступна только в профиле Avito.")
            current = self.navigate(self.config["url"], timeout=35)
            driver = self.start()
            try:
                title = driver.title or ""
            except WebDriverException:
                title = ""
            try:
                body = driver.find_element(By.TAG_NAME, "body").text[:5000]
            except WebDriverException:
                body = ""
            blocked_reason = diagnose_avito_access(title, body)
            logged_markers = (
                '[data-marker="header/profile"]',
                '[data-marker="header/user"]',
                '[data-marker="header/profile-button"]',
                'a[href*="/profile/"]',
            )
            login_markers = (
                '[data-marker="header/anonymous"]',
                '[data-marker="header/login"]',
                'a[href*="/login"]',
            )
            logged_in = any(driver.find_elements(By.CSS_SELECTOR, selector)
                            for selector in logged_markers)
            login_required = any(driver.find_elements(By.CSS_SELECTOR, selector)
                                 for selector in login_markers)
            state = classify_avito_account(logged_in, login_required, blocked_reason)
            messages = {
                "connected": "Аккаунт Avito доступен. Поиск объявлений разрешён.",
                "login_required": "Аккаунт не авторизован. Публичный поиск объявлений доступен; вход нужен только для функций, закрытых Avito.",
                "blocked": (
                    "Avito отклонил запрос из-за IP-адреса текущей сети. Это не ошибка авторизации "
                    "и не исправляется входом в аккаунт. Повторите поиск из сети, где Avito доступен."
                    if blocked_reason == "ip_restriction" else
                    "Avito показал проверку безопасности. Откройте отдельный профиль Firefox и "
                    "завершите обычную проверку вручную; Vkus не обходит защиту сайта."
                    if blocked_reason == "security_check" else
                    "Avito ограничил доступ. Сбор остановлен; причина указана в диагностике."
                ),
                "unknown": "Статус аккаунта не определён. Публичный поиск объявлений можно попробовать без авторизации.",
            }
            return {
                "platform": "Avito",
                "account_state": state,
                "connected": state == "connected",
                "public_search_available": avito_public_search_allowed(blocked_reason),
                "blocked_reason": blocked_reason,
                "url": current,
                "message": messages[state],
            }

    def search_avito(self, query: str, city: str = "", limit: int = 50) -> dict:
        with self.lock:
            if self.name != "Avito":
                raise ValueError("Встроенный поиск на этом этапе реализуется отдельно для каждой площадки.")
            query = str(query or "").strip()
            if not query:
                raise ValueError("Введите поисковый запрос.")
            account = self.check_avito_account()
            if not account["public_search_available"]:
                return {
                    "platform": "Avito",
                    "query": query,
                    "city": city,
                    "search_url": account.get("url", ""),
                    "results": [],
                    "count": 0,
                    "blocked": True,
                    "blocked_reason": account.get("blocked_reason"),
                    "account_state": account["account_state"],
                    "message": account["message"],
                }
            url = avito_search_url(query, city)
            current = self.navigate(url, timeout=40)
            driver = self.start()
            try:
                WebDriverWait(driver, 18, poll_frequency=0.4).until(
                    lambda current_driver: current_driver.find_elements(By.CSS_SELECTOR, '[data-marker="item"]')
                    or current_driver.find_elements(By.CSS_SELECTOR, '[data-marker="catalog-serp"]')
                )
            except TimeoutException:
                pass
            # Avito has changed card markup more than once. Try the stable
            # item marker first, then the title marker's nearest listing card.
            cards = driver.find_elements(By.CSS_SELECTOR, '[data-marker="item"]')
            if not cards:
                title_nodes = driver.find_elements(By.CSS_SELECTOR, 'a[data-marker="item-title"]')
                cards = []
                for node in title_nodes:
                    try:
                        card = node.find_element(By.XPATH, './ancestor::*[@data-marker="item"][1]')
                    except WebDriverException:
                        card = None
                    if card is not None and card not in cards:
                        cards.append(card)

            results = []
            seen = set()
            cap = max(1, min(int(limit), 100))
            for card in cards[:cap]:
                try:
                    anchors = card.find_elements(
                        By.CSS_SELECTOR,
                        'a[data-marker="item-title"], a[href*="/"][data-marker]'
                    )
                    if not anchors:
                        anchors = card.find_elements(By.CSS_SELECTOR, 'a[href]')
                    anchor = next((
                        item for item in anchors
                        if (item.text or "").strip()
                        and "avito.ru" in (item.get_attribute("href") or "")
                        and "/items/" in (item.get_attribute("href") or "")
                    ), None)
                    if anchor is None:
                        continue
                    href = (anchor.get_attribute("href") or "").split("?")[0]
                    title = (anchor.text or "").strip()
                    if not href or not title or href in seen:
                        continue
                    seen.add(href)
                    try:
                        preview = (card.text or "").strip()
                    except WebDriverException:
                        preview = title
                    results.append({
                        "source": "Avito",
                        "title": title,
                        "url": href,
                        "preview": preview[:1200],
                        "city": city,
                        "intent_signal": classify_demand_signal(title + "\n" + preview),
                    })
                except WebDriverException:
                    continue
            page_title = ""
            try:
                page_title = driver.title or ""
            except WebDriverException:
                pass
            page_text = ""
            try:
                page_text = driver.find_element(By.TAG_NAME, "body").text[:1800].casefold()
            except WebDriverException:
                pass
            blocked_reason = diagnose_avito_access(page_title, page_text)
            blocked = blocked_reason is not None
            if results:
                message = "Карточки прочитаны из текущей выдачи Avito."
            elif blocked_reason == "ip_restriction":
                message = ("Avito ограничил доступ по IP-адресу. Это не ошибка авторизации "
                           "и не исправляется повторным входом; проверьте поиск из обычной сети.")
            elif blocked_reason == "security_check":
                message = ("Avito показал защитную проверку. Откройте отдельный профиль Firefox "
                           "в обычном браузере и завершите проверку вручную.")
            else:
                message = ("Карточки объявлений не обнаружены. Возможны пустая выдача "
                           "или изменение разметки сайта.")
            return {
                "platform": "Avito",
                "query": query,
                "city": city,
                "search_url": current,
                "results": results,
                "count": len(results),
                "blocked": blocked,
                "blocked_reason": blocked_reason,
                "account_state": account["account_state"],
                "page_title": page_title,
                "message": message,
            }

    def stop(self):
        if self.driver is not None:
            try:
                self.driver.quit()
            except Exception:
                pass
            self.driver = None
        if self.service is not None:
            try:
                self.service.stop()
            except Exception:
                pass
            self.service = None


class PlatformProfileManager:
    """Owns one isolated persistent browser profile per supported platform."""
    def __init__(self, logger=None):
        self.logger = logger or logging.getLogger("vkus.platform_profiles")
        self.profiles = {}

    def get(self, name: str) -> PlatformProfile:
        if name not in self.profiles:
            self.profiles[name] = PlatformProfile(name, self.logger)
        return self.profiles[name]

    def open_profile(self, name: str) -> dict:
        return self.get(name).open_home()

    def check_avito_account(self) -> dict:
        return self.get("Avito").check_avito_account()

    def search_avito(self, query: str, city: str = "", limit: int = 50) -> dict:
        return self.get("Avito").search_avito(query, city, limit)

    def stop_all(self):
        for profile in self.profiles.values():
            profile.stop()
