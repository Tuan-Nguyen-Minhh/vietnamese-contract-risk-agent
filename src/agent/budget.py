"""Run budget guardrail: LLM call cap, tool charge and wall-clock timeout."""

from __future__ import annotations

from collections.abc import Callable

from pydantic import BaseModel


class BudgetExhausted(Exception):
    """Raised when the run exceeded its budget or its wall-clock limit."""


class BudgetConfig(BaseModel):
    """Ngân sách mặc định của một lượt chạy (spec agent mục 14)."""

    max_llm_calls_per_run: int = 40
    batch_size: int = 3
    loop_max_iterations: int = 6
    loop_max_tool_calls: int = 10
    plan_max_items: int = 15
    llm_call_timeout_s: float = 60.0
    run_timeout_s: float = 360.0


class Budget:
    """Theo dõi ngân sách của một lượt chạy: lời gọi LLM, lệnh tool, thời gian."""

    def __init__(self, cfg: BudgetConfig, clock: Callable[[], float]) -> None:
        self.cfg: BudgetConfig = cfg
        self.clock: Callable[[], float] = clock
        self.started_at: float = self.clock()
        self.llm_calls: int = 0
        self.tool_calls: int = 0

    def charge_llm(self) -> None:
        """Charge một lời gọi LLM; ném ``BudgetExhausted`` khi vượt ``max_llm_calls_per_run``."""
        if self.llm_calls + 1 > self.cfg.max_llm_calls_per_run:
            raise BudgetExhausted(
                f"Đã vượt ngân sách lời gọi LLM: {self.cfg.max_llm_calls_per_run} mỗi lượt chạy."
            )
        self.llm_calls += 1

    def can_spend_llm(self, n: int = 1) -> bool:
        """Return whether the run can still spend ``n`` LLM calls."""
        return self.llm_calls + n <= self.cfg.max_llm_calls_per_run

    def charge_tool(self) -> None:
        """Charge một lệnh tool vào bộ đếm tool call của lượt chạy."""
        self.tool_calls += 1

    def check_time(self) -> None:
        """Raise ``BudgetExhausted`` when the run exceeded ``run_timeout_s``."""
        if (self.clock() - self.started_at) > self.cfg.run_timeout_s:
            raise BudgetExhausted(
                f"Lượt chạy vượt thời gian tối đa cho phép: {self.cfg.run_timeout_s} giây."
            )
