"""Task 10 (plan kho luật): CLI agent `--law-store postgres|fixture`.

Mặc định giữ kho giả (`--laws`); `postgres` dùng `DATABASE_URL` và không có biến
này thì dừng trước khi chạy agent, không in gì ra stdout.
"""

from __future__ import annotations

import pytest

from src.agent.cli import _run, build_arg_parser


def test_law_store_defaults_to_fixture() -> None:
    args = build_arg_parser().parse_args(["run", "hop_dong.txt"])
    assert args.law_store == "fixture"


def test_law_store_postgres_parses() -> None:
    args = build_arg_parser().parse_args(["run", "hop_dong.txt", "--law-store", "postgres"])
    assert args.law_store == "postgres"


async def test_postgres_without_database_url_fails_before_run(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    args = build_arg_parser().parse_args(["run", "khong_ton_tai.txt", "--law-store", "postgres"])
    code = await _run(args)
    assert code == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "DATABASE_URL" in captured.err
