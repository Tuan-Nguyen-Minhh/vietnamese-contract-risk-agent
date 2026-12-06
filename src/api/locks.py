"""Khóa asyncio theo session (một tiến trình, spec backend mục 8.1)."""

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from typing import cast

from fastapi import Request


class SessionLocks:
    """Khóa theo session (một tiến trình): bước kiểm tra, trừ quota và tạo run không đan xen."""

    def __init__(self) -> None:
        self._locks: dict[str, tuple[asyncio.Lock, int]] = {}

    @contextmanager
    def hold(self, key: str) -> Iterator[asyncio.Lock]:
        lock, n = self._locks.get(key, (asyncio.Lock(), 0))
        self._locks[key] = (lock, n + 1)
        try:
            yield lock
        finally:
            lock, n = self._locks[key]
            if n <= 1:
                del self._locks[key]
            else:
                self._locks[key] = (lock, n - 1)


def session_locks(request: Request) -> SessionLocks:
    state = request.app.state
    if not hasattr(state, "session_locks"):
        state.session_locks = SessionLocks()
    return cast(SessionLocks, state.session_locks)
