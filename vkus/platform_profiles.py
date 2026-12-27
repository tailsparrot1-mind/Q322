"""Independent, persistent Firefox profiles for Vkus source platforms.

Each platform gets its own Firefox profile and Marionette port. The existing
VK Firefox profile/session is deliberately untouched.
"""
from __future__ import annotations

import logging
import re
import subprocess
import time
import socket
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
    "Avito": {"slug": "avito", "url": "https://www.avito.ru/", "port": 2830},
    "Профи.ру": {"slug": "profi", "url": "https://profi.ru/", "port": 2831},
    "Одноклассники": {"slug": "odnoklassniki", "url": "https://ok.ru/", "port": 2832},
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
        self.port = int(self.config["port"])
        self.driver = None
        self.service = None
        self.process = None
        self.lock = threading.RLock()

    @staticmethod
    def _port_open(port: int) -> bool:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.15)
            return sock.connect_ex(("127.0.0.1", port)) == 0

    def _start_firefox(self):
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        command = [
            "firefox", "--new-instance", "--no-remote", "--marionette",
            "--marionette-port", str(self.port), "-profile", str(self.profile_dir),
        ]
        self.logger.info("Starting %s with isolated Firefox profile %s", self.name, self.profile_dir)
        self.process = subprocess.Popen(
            command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        deadline = time.monotonic() + 35
        while time.monotonic() < deadline:
            if self._port_open(self.port):
                return
            if self.process.poll() is not None:
                raise RuntimeError(f"Firefox завершился при запуске профиля {self.name}.")
            time.sleep(0.25)
        raise RuntimeError(f"Firefox не открыл Marionette-порт {self.port} для {self.name}.")

    def start(self):
        with self.lock:
            if self.driver is not None:
                try:
                    _ = self.driver.current_url
                    return self.driver
                except WebDriverException:
                    self.driver = None
            if not self._port_open(self.port):
                self._start_firefox()
            service = Service()
            service.service_args = ["--connect-existing", "--marionette-port", str(self.port)]
            self.service = service
            self.driver = webdriver.Firefox(service=service)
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

    def search_avito(self, query: str, city: str = "", limit: int = 50) -> dict:
        with self.lock:
            if self.name != "Avito":
                raise ValueError("Встроенный поиск на этом этапе реализуется отдельно для каждой площадки.")
            query = str(query or "").strip()
            if not query:
                raise ValueError("Введите поисковый запрос.")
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
            blocked = any(term in (page_title + " " + page_text).casefold()
                          for term in ("доступ ограничен", "подозрительная активность",
                                       "captcha", "проверка безопасности"))
            message = ("Карточки прочитаны из текущей выдачи Avito." if results else
                       "Avito показал проверку доступа/ограничение; нужен обычный вход в профиле."
                       if blocked else
                       "Карточки объявлений не обнаружены. Возможны пустая выдача или изменение разметки сайта.")
            return {
                "platform": "Avito",
                "query": query,
                "city": city,
                "search_url": current,
                "results": results,
                "count": len(results),
                "blocked": blocked,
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

    def search_avito(self, query: str, city: str = "", limit: int = 50) -> dict:
        return self.get("Avito").search_avito(query, city, limit)

    def stop_all(self):
        for profile in self.profiles.values():
            profile.stop()
