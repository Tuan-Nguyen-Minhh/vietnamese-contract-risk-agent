import asyncio

from src.runs.broadcast import Broadcaster
from src.storage.models import EventRow


def _ev(seq: int) -> EventRow:
    return EventRow(run_id="r1", seq=seq, event="tool_call", data={})


async def test_subscribers_receive_in_order() -> None:
    b = Broadcaster()
    q1, q2 = b.subscribe(), b.subscribe()
    for i in range(1, 4):
        b.publish(_ev(i))
    for q in (q1, q2):
        got = [q.get_nowait() for _ in range(3)]
        assert [e.seq for e in got if e] == [1, 2, 3]


async def test_slow_subscriber_dropped_others_unaffected() -> None:
    b = Broadcaster()
    slow, fast = b.subscribe(), b.subscribe()
    received: list[int] = []
    for i in range(1, 1002):
        b.publish(_ev(i))
        item = fast.get_nowait()
        assert item is not None
        received.append(item.seq)
    assert received == list(range(1, 1002))
    # slow ends with None sentinel and is no longer fed
    items = []
    while not slow.empty():
        items.append(slow.get_nowait())
    assert items[-1] is None
    b.publish(_ev(1002))
    assert slow.empty()
    assert fast.get_nowait() is not None


async def test_close_sends_none_and_late_subscribe_gets_none() -> None:
    b = Broadcaster()
    q = b.subscribe()
    b.close()
    assert q.get_nowait() is None
    late = b.subscribe()
    assert await asyncio.wait_for(late.get(), 1) is None
    b.close()  # idempotent
