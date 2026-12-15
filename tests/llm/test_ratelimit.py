"""Tests for LLM rate limiting."""

import asyncio

import pytest

from src.llm.ratelimit import (
    InMemoryUsageStore,
    RateLimited,
    RateLimiter,
)


class FakeClock:
    """Stateful fake clock; ``sleep`` advances the simulated time."""

    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.now += seconds


class TestInMemoryUsageStore:
    """Tests for InMemoryUsageStore."""

    @pytest.mark.asyncio
    async def test_incr_and_get(self):
        """incr should increment and return new value; get should return current value."""
        store = InMemoryUsageStore()
        # First increment in minute window
        count = await store.incr("provider_a", "minute", 1000)
        assert count == 1
        # Get should return same value
        count = await store.get("provider_a", "minute", 1000)
        assert count == 1
        # Second increment
        count = await store.incr("provider_a", "minute", 1000)
        assert count == 2

    @pytest.mark.asyncio
    async def test_separate_windows(self):
        """Different windows should have separate counters."""
        store = InMemoryUsageStore()
        await store.incr("provider_a", "minute", 1000)
        await store.incr("provider_a", "minute", 1000)
        await store.incr("provider_a", "day", 0)  # day window start (epoch 0)
        minute_count = await store.get("provider_a", "minute", 1000)
        day_count = await store.get("provider_a", "day", 0)
        assert minute_count == 2
        assert day_count == 1

    @pytest.mark.asyncio
    async def test_separate_providers(self):
        """Different providers should have separate counters."""
        store = InMemoryUsageStore()
        await store.incr("provider_a", "minute", 1000)
        await store.incr("provider_b", "minute", 1000)
        a_count = await store.get("provider_a", "minute", 1000)
        b_count = await store.get("provider_b", "minute", 1000)
        assert a_count == 1
        assert b_count == 1


class TestRateLimiter:
    """Tests for RateLimiter."""

    @pytest.mark.asyncio
    async def test_rpm_limit_triggers_sleep(self):
        """Third acquire with rpm=2 should call sleep."""
        store = InMemoryUsageStore()
        sleep_called: list[float] = []
        clock = FakeClock(now=0.0)

        async def mock_sleep(duration: float) -> None:
            sleep_called.append(duration)
            clock.now += duration

        limiter = RateLimiter(
            provider="provider_a",
            rpm=2,
            rpd=1000,
            store=store,
            clock=clock,
            sleep=mock_sleep,
        )

        await limiter.acquire()  # 1st call
        await limiter.acquire()  # 2nd call
        await limiter.acquire()  # 3rd call should sleep

        assert len(sleep_called) == 1
        assert sleep_called[0] > 0

    @pytest.mark.asyncio
    async def test_rpd_limit_raises_rate_limited(self):
        """Second acquire with rpd=1 should raise RateLimited."""
        store = InMemoryUsageStore()
        clock = FakeClock(now=0.0)  # Same day window (epoch 0)
        limiter = RateLimiter(
            provider="provider_a",
            rpm=100,
            rpd=1,
            store=store,
            clock=clock,
            sleep=asyncio.sleep,
        )

        await limiter.acquire()  # 1st call OK
        with pytest.raises(RateLimited):
            await limiter.acquire()  # 2nd call should raise

    @pytest.mark.asyncio
    async def test_shared_store_simulates_restart(self):
        """Two limiters sharing store should enforce RPD across restarts."""
        store = InMemoryUsageStore()
        clock = FakeClock(now=0.0)  # Same day window

        limiter1 = RateLimiter(
            provider="provider_a",
            rpm=100,
            rpd=1,
            store=store,
            clock=clock,
            sleep=asyncio.sleep,
        )
        limiter2 = RateLimiter(
            provider="provider_a",
            rpm=100,
            rpd=1,
            store=store,
            clock=clock,
            sleep=asyncio.sleep,
        )

        await limiter1.acquire()  # First limiter uses the daily quota
        with pytest.raises(RateLimited):
            await limiter2.acquire()  # Second limiter should see quota exhausted

    @pytest.mark.asyncio
    async def test_remaining_today(self):
        """remaining_today should return remaining daily quota."""
        store = InMemoryUsageStore()
        clock = FakeClock(now=0.0)  # Day window start
        limiter = RateLimiter(
            provider="provider_a",
            rpm=100,
            rpd=5,
            store=store,
            clock=clock,
            sleep=asyncio.sleep,
        )

        assert await limiter.remaining_today() == 5
        await limiter.acquire()
        assert await limiter.remaining_today() == 4
        await limiter.acquire()
        await limiter.acquire()
        assert await limiter.remaining_today() == 2

    @pytest.mark.asyncio
    async def test_concurrent_acquire_respects_rpd_atomic(self):
        """Concurrent acquires should respect RPD atomically via incr.
        
        3 concurrent acquires with rpd=2: exactly 2 succeed, 1 raises RateLimited.
        """
        store = InMemoryUsageStore()
        clock = FakeClock(now=0.0)  # Same day window
        sleep_called: list[float] = []

        async def mock_sleep(duration: float) -> None:
            sleep_called.append(duration)

        limiter = RateLimiter(
            provider="provider_a",
            rpm=100,
            rpd=2,
            store=store,
            clock=clock,
            sleep=mock_sleep,
        )

        results = await asyncio.gather(
            limiter.acquire(),
            limiter.acquire(),
            limiter.acquire(),
            return_exceptions=True,
        )

        # Exactly 2 should succeed (None), 1 should raise RateLimited
        successes = sum(1 for r in results if r is None)
        rate_limited = sum(1 for r in results if isinstance(r, RateLimited))
        assert successes == 2
        assert rate_limited == 1

    @pytest.mark.asyncio
    async def test_rpm_atomic_incr_prevents_race(self):
        """Concurrent acquires should respect RPM atomically via incr.
        
        3 concurrent acquires with rpm=2: exactly 2 succeed immediately, 
        3rd should sleep until next minute.
        """
        store = InMemoryUsageStore()
        sleep_times: list[float] = []
        clock = FakeClock(now=1000.0)

        async def mock_sleep(duration: float) -> None:
            sleep_times.append(duration)
            clock.now += duration

        limiter = RateLimiter(
            provider="provider_a",
            rpm=2,
            rpd=1000,
            store=store,
            clock=clock,
            sleep=mock_sleep,
        )

        await asyncio.gather(
            limiter.acquire(),
            limiter.acquire(),
            limiter.acquire(),
        )

        # Should have slept once (for the 3rd acquire to wait for next minute)
        assert len(sleep_times) == 1
        assert sleep_times[0] > 0

    @pytest.mark.asyncio
    async def test_rpm_while_loop_rechecks_after_sleep(self):
        """RPM limit should use while loop: after sleeping, re-check and retry."""
        store = InMemoryUsageStore()
        sleep_count = 0
        clock = FakeClock(now=1000.0)

        async def mock_sleep(duration: float) -> None:
            nonlocal sleep_count
            sleep_count += 1
            clock.now += duration

        limiter = RateLimiter(
            provider="provider_a",
            rpm=2,
            rpd=1000,
            store=store,
            clock=clock,
            sleep=mock_sleep,
        )

        await asyncio.gather(
            limiter.acquire(),
            limiter.acquire(),
            limiter.acquire(),
        )

        # Should have slept once - wait for next minute, then re-check via the loop
        assert sleep_count == 1

    @pytest.mark.asyncio
    async def test_rpd_incremented_only_once_per_acquire(self):
        """Each acquire should increment day counter exactly once, even when waiting for RPM.
        
        rpm=1, rpd=10: two sequential acquires with 60s sleep between them.
        Day counter should be 2, not 3+.
        """
        store = InMemoryUsageStore()
        
        # Clock: 1st acquire at t=0, 2nd at t=60 (next minute)
        clock = FakeClock(now=0.0)
        sleep_times: list[float] = []

        async def mock_sleep(duration: float) -> None:
            sleep_times.append(duration)
            clock.now += duration

        limiter = RateLimiter(
            provider="provider_a",
            rpm=1,
            rpd=10,
            store=store,
            clock=clock,
            sleep=mock_sleep,
        )

        await limiter.acquire()
        await limiter.acquire()

        # Check day counter - should be exactly 2 (one per acquire)
        day_count = await store.get("provider_a", "day", 0)
        assert day_count == 2, f"Day count should be 2, got {day_count}"


async def test_incr_amount() -> None:
    """incr cộng theo amount; chữ ký cũ vẫn cộng 1."""
    store = InMemoryUsageStore()
    assert await store.incr("p", "day", 0, amount=5) == 5
    assert await store.incr("p", "day", 0) == 6
