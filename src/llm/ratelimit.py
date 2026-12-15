"""Rate limiting for LLM providers."""

from collections import defaultdict
from collections.abc import Awaitable, Callable
from typing import Literal, Protocol


class RateLimited(Exception):
    """Raised when daily rate limit (RPD) is exhausted."""

    pass


class UsageStore(Protocol):
    """Protocol for storing and retrieving usage counts."""

    async def incr(
        self, provider: str, window: Literal["minute", "day"], start: int, amount: int = 1
    ) -> int:
        """Increment counter by `amount` and return new value."""
        ...

    async def get(self, provider: str, window: Literal["minute", "day"], start: int) -> int:
        """Get current counter value."""
        ...


class InMemoryUsageStore:
    """In-memory implementation of UsageStore."""

    def __init__(self) -> None:
        self._counts: dict[tuple[str, Literal["minute", "day"], int], int] = defaultdict(int)

    async def incr(
        self, provider: str, window: Literal["minute", "day"], start: int, amount: int = 1
    ) -> int:
        key = (provider, window, start)
        self._counts[key] += amount
        return self._counts[key]

    async def get(self, provider: str, window: Literal["minute", "day"], start: int) -> int:
        key = (provider, window, start)
        return self._counts.get(key, 0)


def _window_start(ts: float, window: Literal["minute", "day"]) -> int:
    """Calculate window start timestamp (epoch seconds)."""
    if window == "minute":
        return int(ts // 60) * 60
    # Day window: 00:00 UTC
    return int(ts // 86400) * 86400


class RateLimiter:
    """Rate limiter for a single provider with RPM and RPD limits."""

    def __init__(
        self,
        provider: str,
        rpm: int,
        rpd: int,
        store: UsageStore,
        clock: Callable[[], float],
        sleep: Callable[[float], Awaitable[None]],
    ) -> None:
        self.provider = provider
        self.rpm = rpm
        self.rpd = rpd
        self.store = store
        self.clock = clock
        self.sleep = sleep

    async def acquire(self) -> None:
        """Acquire a slot, waiting if RPM limit reached, raising if RPD exhausted."""
        # Check RPD upfront using get (not incr) to avoid counting retries
        now = self.clock()
        day_start = _window_start(now, "day")
        day_count = await self.store.get(self.provider, "day", day_start)
        if day_count >= self.rpd:
            raise RateLimited(f"Daily rate limit exceeded for {self.provider}")

        # RPM loop: use atomic incr to reserve a minute slot
        while True:
            now = self.clock()
            minute_start = _window_start(now, "minute")
            m = await self.store.incr(self.provider, "minute", minute_start)
            if m <= self.rpm:
                break  # Success - reserved a minute slot

            # Wait for next minute window
            next_minute = minute_start + 60
            wait_time = next_minute - now
            if wait_time > 0:
                await self.sleep(wait_time)
            # Loop continues with new minute_start

        # Increment day counter exactly once after successful minute reservation
        now = self.clock()
        day_start = _window_start(now, "day")
        day_count = await self.store.incr(self.provider, "day", day_start)
        if day_count > self.rpd:
            # Should not happen since we checked upfront, but handle race
            raise RateLimited(f"Daily rate limit exceeded for {self.provider}")

    async def remaining_today(self) -> int:
        """Return remaining requests for today."""
        now = self.clock()
        day_start = _window_start(now, "day")
        day_count = await self.store.get(self.provider, "day", day_start)
        return max(0, self.rpd - day_count)
