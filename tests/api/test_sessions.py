import httpx

OTHER = {"X-Client-Id": "223e4567-e89b-42d3-a456-426614174000"}


async def _create(
    client: httpx.AsyncClient, headers: dict[str, str], **data: str
) -> httpx.Response:
    data.setdefault("sample_id", "mb-01")
    return await client.post("/api/sessions", data=data, headers=headers)


async def test_samples_public(client: httpx.AsyncClient) -> None:
    r = await client.get("/api/samples")
    assert r.json() == [
        {"id": "mb-01", "label": "Hợp đồng mua bán"},
        {"id": "ld-01", "label": "Hợp đồng lao động"},
        {"id": "tt-01", "label": "Hợp đồng thuê tài sản"},
    ]


async def test_create_list_isolation(client: httpx.AsyncClient, headers: dict[str, str]) -> None:
    r = await _create(client, headers)
    assert r.status_code == 201
    sid = r.json()["session_id"]
    lst = (await client.get("/api/sessions", headers=headers)).json()
    assert len(lst) == 1
    s = lst[0]
    assert s["id"] == sid and s["title"] == "Hợp đồng mua bán"
    assert s["counts"] == {"illegal": 0, "unfavorable": 0}
    assert s["status"] == "done"
    assert "created_at" in s and "updated_at" in s
    assert (await client.get("/api/sessions", headers=OTHER)).json() == []
    r404 = await client.get(f"/api/sessions/{sid}", headers=OTHER)
    assert r404.status_code == 404
    assert r404.json()["error"]["code"] == "session_not_found"
    assert (await client.get(f"/api/sessions/{sid}", headers=headers)).status_code == 200


async def test_source_errors(client: httpx.AsyncClient, headers: dict[str, str]) -> None:
    r = await client.post(
        "/api/sessions",
        data={"sample_id": "mb-01"},
        files={"file": ("a.pdf", b"%PDF-1.4", "application/pdf")},
        headers=headers,
    )
    assert (r.status_code, r.json()["error"]["code"]) == (400, "invalid_source")
    r = await client.post("/api/sessions", data={"text": "Điều 1"}, headers=headers)
    assert (r.status_code, r.json()["error"]["code"]) == (400, "invalid_source")
    r = await client.post("/api/sessions", data={"role": "auto"}, headers=headers)
    assert (r.status_code, r.json()["error"]["code"]) == (400, "invalid_source")
    r = await _create(client, headers, sample_id="x")
    assert (r.status_code, r.json()["error"]["code"]) == (404, "sample_not_found")
    r = await _create(client, headers, role="admin")
    assert (r.status_code, r.json()["error"]["code"]) == (400, "invalid_role")


async def test_role_stored(client: httpx.AsyncClient, headers: dict[str, str]) -> None:
    sid = (await _create(client, headers, role="ben_ban")).json()["session_id"]
    assert (await client.get(f"/api/sessions/{sid}", headers=headers)).json()["role"] == "ben_ban"


async def test_patch_title(client: httpx.AsyncClient, headers: dict[str, str]) -> None:
    sid = (await _create(client, headers)).json()["session_id"]
    for bad in ("", "   ", "x" * 121):
        r = await client.patch(f"/api/sessions/{sid}", json={"title": bad}, headers=headers)
        assert (r.status_code, r.json()["error"]["code"]) == (400, "invalid_title")
    r = await client.patch(f"/api/sessions/{sid}", json={"title": "x" * 120}, headers=headers)
    assert r.status_code == 204
    r = await client.patch(f"/api/sessions/{sid}", json={"title": "Tên mới"}, headers=headers)
    assert r.status_code == 204
    assert (await client.get(f"/api/sessions/{sid}", headers=headers)).json()["title"] == "Tên mới"
    r = await client.patch(f"/api/sessions/{sid}", json={"title": "a"}, headers=OTHER)
    assert r.status_code == 404


async def test_delete(client: httpx.AsyncClient, headers: dict[str, str]) -> None:
    sid = (await _create(client, headers)).json()["session_id"]
    assert (await client.delete(f"/api/sessions/{sid}", headers=OTHER)).status_code == 404
    assert (await client.delete(f"/api/sessions/{sid}", headers=headers)).status_code == 204
    assert (await client.get(f"/api/sessions/{sid}", headers=headers)).status_code == 404
    assert (await client.delete(f"/api/sessions/{sid}", headers=headers)).status_code == 404


async def test_config_default(client: httpx.AsyncClient, headers: dict[str, str]) -> None:
    c = (await client.get("/api/config", headers=headers)).json()
    assert c["upload_enabled"] is False
    assert c["upload_trains_on_data"] is False
    assert c["upload_max_bytes"] == 2_097_152 and c["upload_max_pages"] == 30
    assert c["quota"]["runs_left_today"] == 10
    assert c["quota"]["uploads_left_today"] == 3
    assert c["quota"]["resets_at"].endswith("+07:00")


async def test_config_requires_client_id(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/config")).status_code == 400
    assert (await client.get("/api/sessions")).status_code == 400


async def test_config_upload_enabled_needs_provider(make_client, headers) -> None:  # type: ignore[no-untyped-def]
    async with make_client(upload_enabled=True, upload_allow_training_providers=True) as c:
        j = (await c.get("/api/config", headers=headers)).json()
        assert j["upload_enabled"] is True and j["upload_trains_on_data"] is True
    # Không cho provider huấn luyện: route chỉ có provider_a (trains) nên hết nơi nhận upload.
    async with make_client(upload_enabled=True, upload_allow_training_providers=False) as c:
        j = (await c.get("/api/config", headers=headers)).json()
        assert j["upload_trains_on_data"] is False
        assert j["upload_enabled"] is False
