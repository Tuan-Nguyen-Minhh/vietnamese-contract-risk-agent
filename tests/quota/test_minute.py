from src.quota.minute import MinuteLimiter


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_third_hit_within_window_rejected_then_allowed_after_61s() -> None:
    clock = FakeClock()
    limiter = MinuteLimiter(2, clock)
    assert limiter.hit("a") is True
    assert limiter.hit("a") is True
    assert limiter.hit("a") is False
    clock.now += 61
    assert limiter.hit("a") is True


def test_keys_are_independent() -> None:
    limiter = MinuteLimiter(1, FakeClock())
    assert limiter.hit("a") is True
    assert limiter.hit("b") is True
    assert limiter.hit("a") is False


def test_rejected_hit_does_not_extend_window() -> None:
    clock = FakeClock()
    limiter = MinuteLimiter(1, clock)
    assert limiter.hit("a") is True
    clock.now += 30
    assert limiter.hit("a") is False
    clock.now += 31
    assert limiter.hit("a") is True


def test_stale_keys_are_pruned() -> None:
    clock = FakeClock()
    limiter = MinuteLimiter(2, clock)
    for i in range(1000):
        limiter.hit(f"k{i}")
    clock.now += 61
    limiter.hit("fresh")
    assert len(limiter) <= 1
