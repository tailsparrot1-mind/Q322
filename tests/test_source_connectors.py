from vkus.source_connectors import build_search_url, extract_results


def test_build_search_url_scopes_avito_and_city():
    url = build_search_url("Avito", "ремонт компьютеров", "Оренбург")
    assert url.startswith("https://www.bing.com/search?q=")
    assert "avito.ru" in url
    assert "Оренбург" in url or "%D0%9E" in url


def test_extract_results_rejects_non_source_domains():
    rows = [
        {"url": "https://example.com/ad/1", "title": "wrong"},
        {"url": "https://www.avito.ru/orenburg/item/1", "title": "Компьютерный мастер",
         "snippet": "Ремонт компьютеров в Оренбурге"},
        {"url": "https://www.avito.ru/orenburg/item/1", "title": "duplicate"},
    ]
    results = extract_results("Avito", "ремонт компьютеров", rows)
    assert len(results) == 1
    assert results[0].title == "Компьютерный мастер"
    assert results[0].source == "Avito"


def test_yula_alias_and_ok_domains():
    assert "youla.ru" in build_search_url("Yula", "доставка цветов")
    ok = extract_results("Одноклассники", "цветы", [
        {"url": "https://ok.ru/group/123", "title": "Группа"},
        {"url": "https://vk.com/group", "title": "wrong"},
    ])
    assert len(ok) == 1
