from datetime import UTC, date, datetime

import pytest

from src.api.errors import ApiError
from src.api.identity import Client
from src.api.settings import Settings
from src.quota.daily import DailyQuota
from src.storage.memory import InMemoryStore


def _quota(now: datetime, **kw: int) -> DailyQuota:
    settings = Settings(_env_file=None, **kw)  # type: ignore[call-arg]
    return DailyQuota(InMemoryStore(), settings, clock=lambda: now)


def test_day_boundary_utc7() -> None:
    # 16:59 UTC = 23:59 +07 ngày 04/12; 17:01 UTC = 00:01 +07 ngày 05/12
    a = _quota(datetime(2026, 12, 4, 16, 59, tzinfo=UTC))
    b = _quota(datetime(2026, 12, 4, 17, 1, tzinfo=UTC))
    assert a.today() == date(2026, 12, 4)
    assert b.today() == date(2026, 12, 5)
    assert a.resets_at().isoformat() == "2026-12-05T00:00:00+07:00"
    assert b.resets_at().isoformat() == "2026-12-06T00:00:00+07:00"


async def test_take_run_per_client_cap_and_left() -> None:
    q = _quota(datetime(2026, 12, 4, 5, 0, tzinfo=UTC), runs_per_client_per_day=2)
    c = Client("h", "ip")
    await q.take_run(c)
    assert (await q.left(c))["runs_left_today"] == 1
    await q.take_run(c)
    with pytest.raises(ApiError) as e:
        await q.take_run(c)
    assert e.value.status == 429 and e.value.code == "quota_exhausted"
    assert e.value.resets_at is not None
    assert (await q.left(c))["runs_left_today"] == 0


async def test_take_run_ip_and_global_caps() -> None:
    q = _quota(
        datetime(2026, 12, 4, 5, 0, tzinfo=UTC),
        runs_per_ip_per_day=1,
        runs_global_per_day=100,
    )
    await q.take_run(Client("a", "ip"))
    with pytest.raises(ApiError):
        await q.take_run(Client("b", "ip"))
    await q.take_run(Client("b", None))  # không IP: bỏ qua trần IP
    g = _quota(datetime(2026, 12, 4, 5, 0, tzinfo=UTC), runs_global_per_day=1)
    await g.take_run(Client("a", None))
    with pytest.raises(ApiError):
        await g.take_run(Client("b", None))


async def test_take_upload_cap() -> None:
    q = _quota(datetime(2026, 12, 4, 5, 0, tzinfo=UTC), uploads_per_client_per_day=1)
    c = Client("h", None)
    await q.take_upload(c)
    with pytest.raises(ApiError) as e:
        await q.take_upload(c)
    assert e.value.code == "quota_exhausted"


async def test_take_upload_ip_and_global_caps() -> None:
    q = _quota(
        datetime(2026, 12, 4, 5, 0, tzinfo=UTC),
        uploads_per_client_per_day=10,
        uploads_per_ip_per_day=1,
        uploads_global_per_day=100,
    )
    await q.take_upload(Client("a", "ip1"))
    with pytest.raises(ApiError) as e:
        await q.take_upload(Client("b", "ip1"))
    assert (e.value.status, e.value.code) == (429, "quota_exhausted")
    await q.take_upload(Client("c", "ip2"))  # khác IP không bị chặn
    await q.take_upload(Client("d", None))  # không IP: bỏ qua trần IP

    g = _quota(
        datetime(2026, 12, 4, 5, 0, tzinfo=UTC),
        uploads_per_client_per_day=10,
        uploads_per_ip_per_day=10,
        uploads_global_per_day=1,
    )
    await g.take_upload(Client("a", "ip1"))
    with pytest.raises(ApiError) as e2:
        await g.take_upload(Client("b", "ip2"))
    assert (e2.value.status, e2.value.code) == (429, "quota_exhausted")
