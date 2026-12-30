"""Exercise the real Exchange search worker, canvas card, and result window.

All source rows are synthetic and injected through fake browser adapters. This
checks the UI/data contract without making network requests or claiming real leads.
"""
import time
import tkinter as tk

from vkus.app import VkusApp


class FakeBrowser:
    def search_vk(self, query, city, region, mode="posts", limit=0):
        assert query == "ремонт компьютеров"
        assert city == "Оренбург"
        assert mode == "all"
        return [
            {
                "text": "Нужен ремонт компьютера",
                "author_name": "Покупатель А",
                "profile": "https://vk.ru/id100",
                "url": "https://vk.ru/wall-1_1",
                "date_ts": int(time.time() * 1000),
                "date_text": "сегодня",
                "kind": "comments",
            },
            {
                "text": "Посоветуйте мастера",
                "author_name": "Покупатель Б",
                "profile": "https://vk.ru/id200",
                "url": "https://vk.ru/wall-1_1",
                "date_ts": int(time.time() * 1000),
                "date_text": "сегодня",
                "kind": "comments",
            },
        ]


class FakePlatformProfileManager:
    def search_avito(self, query, city, limit=50):
        assert query == "ремонт компьютеров"
        assert city == "Оренбург"
        assert limit == 50
        return {
            "message": "Тестовая выдача Avito",
            "results": [{
                "title": "Пример публичного объявления Avito",
                "url": "https://www.avito.ru/orenburg/uslugi/example",
                "preview": "Пример данных только для проверки интерфейса",
                "intent_signal": "likely_offer",
            }],
        }


def main():
    root = tk.Tk()
    root.title("Vkus — Exchange audience card smoke")
    root.geometry("1672x941")
    root.update_idletasks()

    app = VkusApp.__new__(VkusApp)
    app.root = root
    app.exchange_window = root
    app.exchange_canvas = tk.Canvas(root, bg="#030817", highlightthickness=0, bd=0)
    app.exchange_canvas.pack(fill="both", expand=True)
    app.exchange_sources_selected = {"VK", "Avito", "Telegram"}
    app.exchange_categories_selected = {"Потенциальные покупатели"}
    app.exchange_city = "Оренбург"
    app.exchange_radius = "50 км"
    app.exchange_period = "За 7 дней"
    app.exchange_category = "Все категории"
    app.exchange_search_status = "running"
    app.exchange_search_request = {
        "query": "ремонт компьютеров", "city": "Оренбург",
        "radius": "50 км", "period": "За 7 дней",
        "sources": ["VK", "Avito", "Telegram"], "scope": "selected",
    }
    app.exchange_source_results = []
    app.exchange_found_items = []
    app._exchange_search_generation = 1
    app.browser = FakeBrowser()
    app._ensure_platform_profile_manager = lambda: FakePlatformProfileManager()

    root.update()
    app._exchange_search_worker(app.exchange_search_request, 1)
    root.update()

    texts = [
        app.exchange_canvas.itemcget(item_id, "text")
        for item_id in app.exchange_canvas.find_all()
        if app.exchange_canvas.type(item_id) == "text"
    ]
    joined = "\n".join(texts)
    assert app.exchange_search_status == "finished"
    assert "НАЙДЕННЫЕ ЛЮДИ ОНЛАЙН" in joined
    assert "Найдено записей: 3" in joined
    assert "Источники: 3 обработано · ошибок 0 · нет адаптера 1" in joined
    assert "Покупатель А" in joined
    assert len(app.exchange_found_items) == 3

    app._exchange_open_results()
    root.update()
    assert getattr(app, "exchange_results_window", None) is not None
    assert app.exchange_results_window.winfo_exists()
    root.update()
    app.exchange_results_window.destroy()
    root.destroy()


if __name__ == "__main__":
    main()
