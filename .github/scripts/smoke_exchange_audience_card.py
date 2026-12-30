"""Exercise the real Exchange canvas with deterministic, clearly synthetic results.

This smoke test verifies the live card renderer and the click-through result window.
It does not perform a network search or claim that fixture rows are real leads.
"""
from pathlib import Path
import tkinter as tk

from vkus.app import VkusApp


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
    app.exchange_sources_selected = {"VK", "Avito"}
    app.exchange_categories_selected = {"Потенциальные покупатели"}
    app.exchange_city = "Оренбург"
    app.exchange_radius = "50 км"
    app.exchange_period = "За 7 дней"
    app.exchange_category = "Все категории"
    app.exchange_search_status = "finished"
    app.exchange_search_request = {
        "query": "ремонт компьютеров", "city": "Оренбург",
        "radius": "50 км", "period": "За 7 дней",
        "sources": ["VK", "Avito"], "scope": "selected",
    }
    app.exchange_source_results = [
        {"source": "VK", "status": "ok", "detail": "Тестовая запись UI",
         "items": [
             {"source": "VK", "title": "Покупатель А — нужен ремонт ПК",
              "author": "Покупатель А", "author_url": "https://vk.ru/id100",
              "url": "https://vk.ru/wall-1_1", "snippet": "Нужен ремонт компьютера", "intent_signal": "possible_demand"},
             {"source": "VK", "title": "Покупатель Б — посоветуйте мастера",
              "author": "Покупатель Б", "author_url": "https://vk.ru/id200",
              "url": "https://vk.ru/wall-1_1", "snippet": "Посоветуйте мастера", "intent_signal": "manual_review"},
         ]},
        {"source": "Avito", "status": "ok", "detail": "Тестовая публичная страница",
         "items": [{"source": "Avito", "title": "Пример публичной страницы Avito",
                    "url": "https://www.avito.ru/orenburg/uslugi/example",
                    "snippet": "Пример данных только для проверки интерфейса", "intent_signal": "likely_offer"}]},
    ]
    app.exchange_found_items = []
    app._exchange_search_generation = 1

    root.update()
    app._exchange_search_finished(app.exchange_search_request, app.exchange_source_results, 1)
    root.update()
    texts = [
        app.exchange_canvas.itemcget(item_id, "text")
        for item_id in app.exchange_canvas.find_all()
        if app.exchange_canvas.type(item_id) == "text"
    ]
    joined = "\n".join(texts)
    assert "НАЙДЕННЫЕ ЛЮДИ ОНЛАЙН" in joined
    assert "Найдено записей: 3" in joined
    assert "Источники: 2 обработано · ошибок 0 · нет адаптера 0" in joined
    assert "Покупатель А" in joined

    app._exchange_open_results()
    root.update()
    assert getattr(app, "exchange_results_window", None) is not None
    assert app.exchange_results_window.winfo_exists()
    root.update()
    app.exchange_results_window.destroy()
    root.destroy()


if __name__ == "__main__":
    main()
