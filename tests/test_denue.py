import asyncio

import pandas as pd
import pytest

from sitio.denue_api import categorize, estrato_midpoint, fetch_pages, page_url


def test_page_url_ranges():
    url = page_url("09", "002", 3, 1000, "TOKEN")
    assert url.endswith("/09/002/0/0/0/0/0/0/0/0/2001/3000/0/TOKEN")


def test_categorize_first_match_wins():
    scian = pd.Series(
        ["462111", "461110", "722511", "311812", "431110", "493111", "541110", "811111", None]
    )
    assert categorize(scian).tolist() == [
        "retail_large",
        "retail",
        "food_service",
        "manufacturing",
        "wholesale",
        "logistics",
        "offices",
        "other",
        "other",
    ]


def test_estrato_midpoint():
    s = pd.Series(["0 a 5 personas", "11 a 30 personas", "251 y más personas", "", None])
    assert estrato_midpoint(s).tolist() == [2.5, 20.5, 251.0, 0.0, 0.0]


def _fake_api(total: int, page_size: int):
    """API falsa con `total` registros; cuenta las peticiones en vuelo."""
    state = {"in_flight": 0, "peak": 0, "calls": 0}

    async def fetch_page(page: int) -> list:
        state["calls"] += 1
        state["in_flight"] += 1
        state["peak"] = max(state["peak"], state["in_flight"])
        await asyncio.sleep(0.005)
        state["in_flight"] -= 1
        first = (page - 1) * page_size
        return list(range(first, min(first + page_size, total)))

    return fetch_page, state


def test_fetch_pages_collects_everything_and_stops():
    fetch_page, state = _fake_api(total=2350, page_size=100)
    pages, events = asyncio.run(fetch_pages(fetch_page, page_size=100, limit=4))
    records = [r for p in sorted(pages) for r in pages[p]]
    assert records == list(range(2350))
    assert state["peak"] <= 4
    assert state["calls"] == 24  # 3 oleadas de 8; se detiene en la que tiene la página 24
    assert len(events) == state["calls"]


def test_fetch_pages_exact_multiple_needs_one_empty_page():
    fetch_page, _ = _fake_api(total=800, page_size=100)
    pages, _ = asyncio.run(fetch_pages(fetch_page, page_size=100, limit=4))
    assert sum(len(p) for p in pages.values()) == 800


def test_fetch_pages_detects_server_cap():
    async def capped(page: int) -> list:  # pide 100, el servidor solo da 50
        return list(range(50)) if page <= 5 else []

    with pytest.raises(ValueError, match="DENUE_PAGE_SIZE"):
        asyncio.run(fetch_pages(capped, page_size=100, limit=4))


def test_fetch_pages_propagates_errors():
    async def broken(page: int) -> list:
        raise RuntimeError("caído")

    with pytest.raises(RuntimeError, match="caído"):
        asyncio.run(fetch_pages(broken, page_size=100, limit=2))
