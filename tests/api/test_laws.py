import httpx

URL = "/api/laws/article"


async def test_article_ok_without_client_id(client: httpx.AsyncClient) -> None:
    params = {"law": "01/2026/test", "article": "Điều 2", "date": "2026-03-15"}
    r = await client.get(URL, params=params)
    assert r.status_code == 200
    body = r.json()
    assert body["article"] == "2"
    assert body["effective_text"] == "Hiệu lực từ 01/01/2026"
    assert body["law_label"] and body["text"]


async def test_article_expired_is_404(client: httpx.AsyncClient) -> None:
    r = await client.get(URL, params={"law": "01/2026/TEST", "article": "3", "date": "2026-03-15"})
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "article_not_found"


async def test_article_effective_range_text(client: httpx.AsyncClient) -> None:
    r = await client.get(URL, params={"law": "01/2026/TEST", "article": "3", "date": "2025-06-01"})
    assert r.status_code == 200
    assert r.json()["effective_text"] == "Hiệu lực từ 01/01/2025 đến 31/12/2025"


async def test_article_bad_date(client: httpx.AsyncClient) -> None:
    r = await client.get(URL, params={"law": "01/2026/TEST", "article": "2", "date": "15/03/2026"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "invalid_date"


async def test_article_default_date_is_today(client: httpx.AsyncClient) -> None:
    r = await client.get(URL, params={"law": "01/2026/TEST", "article": "2"})
    assert r.status_code == 200
