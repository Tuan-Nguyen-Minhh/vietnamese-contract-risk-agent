"""Cancel token cho vòng lặp agent."""

from __future__ import annotations


class Cancelled(Exception):
    """Raised when the run was cancelled before it could finish."""


class CancelToken:
    """Token phát tín hiệu hủy cho lượt chạy; kiểm tra giữa các bước."""

    def __init__(self) -> None:
        self._cancelled: bool = False

    def cancel(self) -> None:
        """Mark the run as cancelled."""
        self._cancelled = True

    @property
    def is_cancelled(self) -> bool:
        """Return whether the run was cancelled."""
        return self._cancelled

    def raise_if_cancelled(self) -> None:
        """Raise ``Cancelled`` when the run was cancelled."""
        if self._cancelled:
            raise Cancelled()
