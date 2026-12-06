from collections import deque
from collections.abc import Callable

WINDOW_SECONDS = 60.0


class MinuteLimiter:
    """Giới hạn cửa sổ trượt 60 giây, giữ trong bộ nhớ (một tiến trình)."""

    def __init__(self, limit: int, clock: Callable[[], float]) -> None:
        self._limit = limit
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._last_sweep = clock()

    def __len__(self) -> int:
        return len(self._hits)

    def hit(self, key: str) -> bool:
        now = self._clock()
        if now - self._last_sweep >= WINDOW_SECONDS:
            self._sweep(now)
        q = self._hits.setdefault(key, deque())
        while q and now - q[0] >= WINDOW_SECONDS:
            q.popleft()
        if len(q) >= self._limit:
            return False
        q.append(now)
        return True

    def _sweep(self, now: float) -> None:
        self._last_sweep = now
        stale = [k for k, q in self._hits.items() if not q or now - q[-1] >= WINDOW_SECONDS]
        for k in stale:
            del self._hits[k]
