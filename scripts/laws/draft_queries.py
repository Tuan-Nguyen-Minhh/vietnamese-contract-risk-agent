"""Soạn nháp câu hỏi đo retrieval từ nguyên văn điều luật (spec kho luật §11.1).

Chạy: `uv run python -m scripts.laws.draft_queries --per-law 4 [--law <số hiệu>]...
[--per-law-override <số hiệu>=M]... [--laws-dir laws] [--queries evals/retrieval/queries.yaml]
[--config config/llm.yaml] [--seed N]`. Chỉ gửi nguyên văn một điều luật cho LLM (không gửi hợp
đồng); nối vào `queries.yaml` với `status: draft`. Người dùng duyệt từng câu sau đó.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import random
import re
import sys
import time
from collections import defaultdict
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError

from scripts.laws._io import use_utf8_stdout
from src.agent.budget import Budget, BudgetConfig
from src.agent.trace import MemoryTraceSink
from src.guardrails.text import nfc
from src.llm.adapters.base import ChatAdapter
from src.llm.adapters.openai_compat import OpenAICompatAdapter
from src.llm.client import LLMClient, LLMLike
from src.llm.config import load_llm_config
from src.llm.types import Message
from src.prompts.loader import PromptSet, RenderedPrompt
from src.retrieval.corpus import load_corpus
from src.retrieval.eval import DEFAULT_ON_DATE, EvalQuery, LawRef, load_queries, save_queries
from src.retrieval.models import ArticleVersion
from src.retrieval.store import normalize_law

logger = logging.getLogger(__name__)

PURPOSE = "eval.draft_queries"
PROMPT_ID = "eval/draft_queries"
MAX_COPIED_WORDS = 6
GROUPS = {f"{p}{i}" for p in "LB" for i in range(1, 6)}


class _Draft(BaseModel):
    query: str
    style: Literal["clause", "legal"]
    group: str | None = None


def pick_on_date(version: ArticleVersion, default: date = DEFAULT_ON_DATE) -> date:
    """`default` nếu phiên bản có hiệu lực ngày đó, không thì `effective_from` của phiên bản."""
    if version.effective_from <= default and (
        version.effective_to is None or default <= version.effective_to
    ):
        return default
    return version.effective_from


def load_versions(laws_dir: Path) -> dict[str, list[ArticleVersion]]:
    """Phiên bản điều luật của văn bản đã qua cổng, nhóm theo số hiệu."""
    _, versions = load_corpus(laws_dir, gated_only=True)
    by_law: dict[str, list[ArticleVersion]] = defaultdict(list)
    for v in versions:
        by_law[v.law].append(v)
    return dict(by_law)


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", nfc(text).lower())


def copied_run(query: str, source: str) -> int:
    """Độ dài (từ) của đoạn liên tiếp dài nhất của `query` xuất hiện nguyên trong `source`."""
    q, s = _words(query), _words(source)
    grams: dict[int, set[tuple[str, ...]]] = {}
    best = 0
    for n in range(1, len(q) + 1):
        grams[n] = {tuple(s[i : i + n]) for i in range(len(s) - n + 1)}
        if not any(tuple(q[i : i + n]) in grams[n] for i in range(len(q) - n + 1)):
            break
        best = n
    return best


def _parse(resp_parsed: object, content: str | None) -> _Draft:
    if isinstance(resp_parsed, _Draft):
        return resp_parsed
    return _Draft.model_validate_json(content or "")


async def _draft_one(
    llm: LLMLike, prompt: RenderedPrompt, version: ArticleVersion
) -> _Draft | None:
    system = prompt.text
    user = f"<dieu_luat>\nĐiều {version.article}. {version.title}\n{version.text}\n</dieu_luat>"
    resp = await llm.call(
        PURPOSE,
        [Message(role="system", content=system), Message(role="user", content=user)],
        response_model=_Draft,
        content_origin="sample",
        prompt_versions=prompt.versions,
    )
    try:
        draft = _parse(resp.parsed, resp.content)
    except ValidationError:
        return None
    query = nfc(draft.query).strip()
    if not query or copied_run(query, f"{version.title} {version.text}") > MAX_COPIED_WORDS:
        return None
    return _Draft(
        query=query, style=draft.style, group=draft.group if draft.group in GROUPS else None
    )


def _next_id(existing: list[EvalQuery]) -> int:
    nums = [int(m.group(1)) for q in existing if (m := re.fullmatch(r"q(\d+)", q.id))]
    return max(nums, default=0) + 1


async def draft_all(
    llm: LLMLike,
    versions_by_law: dict[str, list[ArticleVersion]],
    plan: dict[str, int],
    existing: list[EvalQuery],
    rng: random.Random,
    on_law_done: Callable[[list[EvalQuery]], None] | None = None,
) -> tuple[list[EvalQuery], int]:
    """`on_law_done(new)` được gọi sau mỗi văn bản để caller lưu dở dang; lỗi provider của một
    điều chỉ tính là bỏ qua (log loại lỗi, không log nội dung)."""
    prompt = PromptSet.load().render([PROMPT_ID])
    out: list[EvalQuery] = []
    skipped = 0
    next_id = _next_id(existing)
    for law, n in plan.items():
        pool = sorted(versions_by_law.get(law, []), key=lambda v: (v.article, v.effective_from))
        for version in rng.sample(pool, min(n, len(pool))):
            try:
                draft = await _draft_one(llm, prompt, version)
            except Exception as exc:
                logger.error("draft query failed: law=%s error=%s", law, type(exc).__name__)
                draft = None
            if draft is None:
                skipped += 1
                continue
            out.append(
                EvalQuery(
                    id=f"q{next_id:03d}",
                    query=draft.query,
                    style=draft.style,
                    on_date=pick_on_date(version),
                    group=draft.group,
                    expected=[LawRef(law=version.law, article=version.article)],
                    status="draft",
                    reviewed_by=None,
                )
            )
            next_id += 1
        if on_law_done is not None:
            on_law_done(out)
    return out, skipped


def _build_llm(config: Path) -> LLMLike:
    cfg = load_llm_config(config)
    adapters: dict[str, ChatAdapter] = {p.name: OpenAICompatAdapter() for p in cfg.providers}
    budget = Budget(BudgetConfig(max_llm_calls_per_run=10_000), time.monotonic)
    return LLMClient(cfg=cfg, adapters=adapters, budget=budget, trace=MemoryTraceSink())


def main(argv: list[str] | None = None, *, llm: LLMLike | None = None) -> int:
    use_utf8_stdout()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--per-law", type=int, required=True)
    ap.add_argument("--law", action="append", default=[])
    ap.add_argument("--per-law-override", action="append", default=[], metavar="LAW=M")
    ap.add_argument("--laws-dir", type=Path, default=Path("laws"))
    ap.add_argument("--queries", type=Path, default=Path("evals/retrieval/queries.yaml"))
    ap.add_argument("--config", type=Path, default=Path("config/llm.yaml"))
    ap.add_argument("--seed", type=int, default=None)
    args = ap.parse_args(argv)

    versions = load_versions(args.laws_dir)
    by_norm = {normalize_law(law): law for law in versions}
    wanted = [normalize_law(x) for x in args.law] or sorted(by_norm)
    unknown = [x for x in wanted if x not in by_norm]
    if unknown:
        print(
            f"Văn bản chưa qua cổng hoặc không có trong kho: {', '.join(unknown)}", file=sys.stderr
        )
        return 1
    plan = {by_norm[x]: args.per_law for x in wanted}
    for item in args.per_law_override:
        law, _, m = item.rpartition("=")
        if normalize_law(law) not in by_norm or not m.isdigit():
            print(f"--per-law-override không hợp lệ: {item}", file=sys.stderr)
            return 1
        plan[by_norm[normalize_law(law)]] = int(m)

    if llm is None:
        load_dotenv()
        if not args.config.exists():
            print(
                f"Không tìm thấy {args.config} (chép từ config/llm.example.yaml)", file=sys.stderr
            )
            return 1
        llm = _build_llm(args.config)

    existing = load_queries(args.queries)

    def save(new_so_far: list[EvalQuery]) -> None:
        if new_so_far:
            args.queries.parent.mkdir(parents=True, exist_ok=True)
            save_queries(args.queries, existing + new_so_far)

    new, skipped = asyncio.run(
        draft_all(llm, versions, plan, existing, random.Random(args.seed), save)
    )
    print(f"Đã thêm {len(new)} câu nháp (bỏ {skipped}) vào {args.queries}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
