"""Soạn nháp một hợp đồng seeded từ khung (spec eval mục 4.6; plan eval Task 10).

Chạy: `uv run python -m scripts.eval.draft_contract <contract_id> --frame <path>
[--signed-date YYYY-MM-DD] [--run-role <mã>] [--root evals/datasets] [--laws laws]
[--rules rules] [--config config/llm.yaml]`.

Đọc khung, các `CoverageItem` của hợp đồng và nguyên văn điều luật liên quan
từ `load_corpus`; gọi LLM một lần với purpose `eval.draft` (một `LLMClient`
thật dựng từ `--config`, hoặc inject `llm=` như các script trong `scripts/laws/`
khi test bằng `FakeLLM`). Ghi `contracts/<id>/contract.txt` (thêm dòng ghi chú
giả ở đầu) và `manifest.yaml` với mọi nhãn `status: draft`, rồi in các issue
của `validate_dataset` cho riêng hợp đồng đó.

`split` suy từ số thứ tự: `-03` là `holdout`, còn lại là `dev` (mỗi loại hợp
đồng một holdout trong 3 bản seeded, đúng tỉ lệ mục 4.4). `DraftOut` giữ hai
trường bắt buộc của plan (`contract_text`, `labels`) và thêm `negatives`,
`parties` tùy chọn; không có `parties` thì dùng cặp bên mặc định theo loại
hợp đồng, người duyệt sửa lại trong phiếu nếu khung khác.
"""

from __future__ import annotations

import argparse
import asyncio
import re
import sys
import time
from datetime import date
from pathlib import Path
from typing import Literal, Self, get_args

from dotenv import load_dotenv
from pydantic import BaseModel, Field, ValidationError, model_validator

from scripts.eval.draft_coverage import CONTRACT_TYPE_BY_PREFIX
from src.agent.budget import Budget, BudgetConfig
from src.agent.trace import MemoryTraceSink
from src.domain.codes import load_codes
from src.domain.types import RoleCode
from src.evals.dataset import (
    DATASET_ROOT,
    ContractCase,
    CoverageItem,
    Frame,
    Label,
    LegalRefLabel,
    Manifest,
    Negative,
    PartySpec,
    load_coverage,
    save_manifest,
)
from src.evals.validate import FIRST_LINE, validate_dataset
from src.guardrails.text import nfc
from src.llm.adapters.base import ChatAdapter
from src.llm.adapters.openai_compat import OpenAICompatAdapter
from src.llm.client import LLMClient, LLMLike
from src.llm.config import load_llm_config
from src.llm.types import Message
from src.prompts.loader import PromptSet
from src.retrieval.corpus import load_corpus
from src.retrieval.models import ArticleVersion
from src.retrieval.store import normalize_article, normalize_law

PURPOSE = "eval.draft"
PROMPT_ID = "eval_draft_contract"

_ILLEGAL_GROUPS = frozenset({"L1", "L2", "L3", "L4", "L5"})
_UNFAVORABLE_GROUPS = frozenset({"B1", "B2", "B3", "B4", "B5"})
_ID_RE = re.compile(r"^(mb|dv|tm|ld|tt|vay)-(\d{2})$")

#: Cặp bên mặc định theo loại hợp đồng khi LLM không trả `parties`.
DEFAULT_PARTIES: dict[str, tuple[RoleCode, RoleCode]] = {
    "mua_ban_hang_hoa": ("ben_ban", "ben_mua"),
    "dich_vu": ("ben_cung_cap_dich_vu", "ben_su_dung_dich_vu"),
    "thuong_mai": ("ben_ban", "ben_mua"),
    "lao_dong": ("nguoi_su_dung_lao_dong", "nguoi_lao_dong"),
    "thue_tai_san": ("ben_cho_thue", "ben_thue"),
    "vay": ("ben_ban", "ben_mua"),
}


def _use_utf8_stdout() -> None:
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(encoding="utf-8")


class DraftLabel(BaseModel):
    """Một nhãn nháp: `Label` bỏ các trường duyệt (status/reviewed_by/reviewed_on)."""

    id: str
    category: Literal["illegal", "unfavorable"]
    group: str
    also_accept_groups: list[str] = Field(default_factory=list)
    anchor: str | None = None
    checklist_topic: str | None = None
    legal_basis: list[LegalRefLabel] = Field(default_factory=list)
    rule_id: str | None = None
    disadvantaged: list[str] = Field(default_factory=list)
    severity: Literal["critical", "medium", "low"]
    rationale: str
    origin: Literal["seeded", "frame"] = "seeded"

    @model_validator(mode="after")
    def check_cross_field_constraints(self) -> Self:
        has_anchor = self.anchor is not None
        has_checklist_topic = self.checklist_topic is not None
        if has_anchor == has_checklist_topic:
            raise ValueError("Label phải có đúng một trong `anchor`, `checklist_topic`.")
        valid_groups = _ILLEGAL_GROUPS if self.category == "illegal" else _UNFAVORABLE_GROUPS
        if self.group not in valid_groups:
            raise ValueError("`group` không khớp `category`.")
        return self


class DraftOut(BaseModel):
    """Đầu ra JSON của một lời gọi `eval.draft`."""

    contract_text: str
    labels: list[DraftLabel]
    negatives: list[Negative] = Field(default_factory=list)
    parties: list[PartySpec] = Field(default_factory=list)


def select_article_texts(
    versions: list[ArticleVersion],
    refs: list[tuple[str, str]],
    on_date: date,
) -> list[str]:
    """Nguyên văn từng căn cứ tại `on_date`; không có bản hiệu lực thì ghi rõ."""
    texts: list[str] = []
    seen: set[tuple[str, str]] = set()
    for law, article in refs:
        key = (normalize_law(law), normalize_article(article))
        if key in seen:
            continue
        seen.add(key)
        candidates = [
            version
            for version in versions
            if version.law == key[0]
            and version.article == key[1]
            and version.effective_from <= on_date
            and (version.effective_to is None or on_date <= version.effective_to)
        ]
        if candidates:
            chosen = max(candidates, key=lambda v: v.effective_from)
            texts.append(f"{law} Điều {article}:\n{chosen.text}")
        else:
            texts.append(
                f"{law} Điều {article}: (không có bản còn hiệu lực tại {on_date.isoformat()})"
            )
    return texts


def _items_prompt_text(items: list[CoverageItem]) -> str:
    lines: list[str] = []
    for item in items:
        lines.append(
            f"- {item.id}: category={item.category} group={item.group} "
            f"rule_id={item.rule_id} law={item.law} article={item.article} "
            f"number_form={item.number_form} near_miss={item.near_miss} "
            f"cross_doc={item.cross_doc} status={item.status}"
        )
    return "\n".join(lines)


async def draft_once(
    llm: LLMLike,
    *,
    contract_id: str,
    contract_type: str,
    frame_text: str,
    items: list[CoverageItem],
    law_texts: list[str],
    signed_date: date | None,
    run_role: RoleCode,
) -> DraftOut:
    """Một lời gọi `eval.draft` duy nhất; nội dung khung/luật bọc thẻ dữ liệu."""
    prompt = PromptSet.load().render([PROMPT_ID])
    law_block = "\n\n".join(law_texts) if law_texts else "(Không có nguyên văn điều luật nào.)"
    user_text = (
        f"# Hợp đồng cần soạn: {contract_id} ({contract_type})\n"
        f"signed_date: {signed_date.isoformat() if signed_date else '(không đặt)'}\n"
        f"run_role: {run_role}\n\n"
        "## Danh sách lỗi cần cài (CoverageItem)\n"
        f"{_items_prompt_text(items)}\n\n"
        "## Nguyên văn điều luật được cấp\n"
        f"<nguyen_van_luat>\n{law_block}\n</nguyen_van_luat>\n\n"
        "## Khung hợp đồng\n"
        f"<contract_data>\n{frame_text}\n</contract_data>"
    )
    response = await llm.call(
        PURPOSE,
        [Message(role="system", content=prompt.text), Message(role="user", content=user_text)],
        response_model=DraftOut,
        content_origin="sample",
        prompt_versions=prompt.versions,
    )
    if isinstance(response.parsed, DraftOut):
        return response.parsed
    try:
        return DraftOut.model_validate_json(response.content or "")
    except ValidationError as exc:
        raise ValueError("LLM trả JSON không đúng schema DraftOut") from exc


def _build_llm(config: Path) -> LLMLike:
    cfg = load_llm_config(config)
    adapters: dict[str, ChatAdapter] = {p.name: OpenAICompatAdapter() for p in cfg.providers}
    budget = Budget(BudgetConfig(max_llm_calls_per_run=10_000), time.monotonic)
    return LLMClient(cfg=cfg, adapters=adapters, budget=budget, trace=MemoryTraceSink())


def _default_parties(contract_type: str) -> list[PartySpec]:
    role_a, role_b = DEFAULT_PARTIES[contract_type]
    return [PartySpec(key="A", role_code=role_a), PartySpec(key="B", role_code=role_b)]


def _with_fake_first_line(text: str) -> str:
    body = nfc(text).strip()
    if body.startswith(FIRST_LINE):
        body = body[len(FIRST_LINE) :].strip()
    return f"{FIRST_LINE}\n\n{body}\n"


def main(argv: list[str] | None = None, *, llm: LLMLike | None = None) -> int:
    _use_utf8_stdout()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("contract_id", help="Mã hợp đồng seeded, ví dụ mb-01.")
    ap.add_argument("--frame", type=Path, required=True, help="File khung hợp đồng (.txt).")
    ap.add_argument("--root", type=Path, default=DATASET_ROOT, help="Gốc dataset eval.")
    ap.add_argument("--laws", type=Path, default=Path("laws"), help="Thư mục kho luật.")
    ap.add_argument("--rules", type=Path, default=Path("rules"), help="Thư mục/file rules.")
    ap.add_argument(
        "--config", type=Path, default=Path("config/llm.yaml"), help="Cấu hình LLM."
    )
    ap.add_argument(
        "--signed-date", type=date.fromisoformat, default=None, dest="signed_date",
        help="Ngày ký YYYY-MM-DD (bỏ trống thì manifest để null).",
    )
    ap.add_argument(
        "--run-role", choices=list(get_args(RoleCode)), default=None, dest="run_role",
        help="Vai trò chạy truyền vào agent.",
    )
    ap.add_argument(
        "--frame-kind", choices=["official_form", "llm_frame"], default="llm_frame",
        dest="frame_kind", help="Loại khung ghi vào manifest.",
    )
    ap.add_argument("--frame-ref", default=None, dest="frame_ref", help="Chữ ghi nguồn khung.")
    args = ap.parse_args(argv)
    contract_id = str(args.contract_id)

    match = _ID_RE.match(contract_id)
    if match is None:
        print(
            f"Mã hợp đồng {contract_id} không đúng mẫu seeded "
            f"({', '.join(CONTRACT_TYPE_BY_PREFIX)}-01..-03).",
            file=sys.stderr,
        )
        return 1
    contract_type = CONTRACT_TYPE_BY_PREFIX[match.group(1)]
    split = "holdout" if match.group(2) == "03" else "dev"
    run_role: RoleCode = args.run_role or "auto"

    try:
        frame_text = nfc(args.frame.read_text(encoding="utf-8"))
    except OSError as exc:
        print(f"Không đọc được khung {args.frame} ({type(exc).__name__}).", file=sys.stderr)
        return 1

    try:
        coverage = load_coverage(args.root)
        _sources, versions = load_corpus(args.laws)
    except Exception as exc:
        print(f"Không nạp được coverage/kho luật ({type(exc).__name__}).", file=sys.stderr)
        return 1

    items = [item for item in coverage.items if item.contract_id == contract_id]
    if not items:
        print(
            f"Không có CoverageItem nào cho {contract_id} trong {args.root}/coverage.yaml; "
            "chạy draft_coverage trước.",
            file=sys.stderr,
        )
        return 1

    if llm is None:
        load_dotenv()
        if not args.config.exists():
            print(
                f"Không tìm thấy {args.config} (chép từ config/llm.example.yaml).",
                file=sys.stderr,
            )
            return 1
        llm = _build_llm(args.config)

    on_date = args.signed_date or date.today()
    refs = [
        (item.law, item.article)
        for item in items
        if item.law is not None and item.article is not None
    ]
    law_texts = select_article_texts(versions, refs, on_date)

    try:
        draft = asyncio.run(
            draft_once(
                llm,
                contract_id=contract_id,
                contract_type=contract_type,
                frame_text=frame_text,
                items=items,
                law_texts=law_texts,
                signed_date=args.signed_date,
                run_role=run_role,
            )
        )
    except Exception as exc:
        print(f"Lỗi khi gọi LLM ({type(exc).__name__}).", file=sys.stderr)
        return 1

    case_dir = args.root / "contracts" / contract_id
    case_dir.mkdir(parents=True, exist_ok=True)
    final_text = _with_fake_first_line(draft.contract_text)
    (case_dir / "contract.txt").write_text(final_text, encoding="utf-8", newline="\n")

    labels = [
        Label.model_validate({**label.model_dump(), "status": "draft"}) for label in draft.labels
    ]
    manifest = Manifest(
        id=contract_id,
        split=split,  # type: ignore[arg-type]
        kind="seeded",
        contract_type=contract_type,
        run_role=run_role,
        signed_date=args.signed_date,
        upload_date=date.today(),
        frame=Frame(kind=args.frame_kind, ref=args.frame_ref or args.frame.name),
        parties=draft.parties or _default_parties(contract_type),
        labels=labels,
        negatives=draft.negatives,
    )
    case = ContractCase(
        manifest=manifest, dir=case_dir, text=final_text, input_path=case_dir / "contract.txt"
    )
    save_manifest(case)

    issues = validate_dataset(
        root=args.root, laws_dir=args.laws, rules_dir=args.rules, codes=load_codes()
    )
    for issue in issues:
        if issue.contract_id == contract_id:
            print(f"{issue.level.upper()} {contract_id} {issue.code}: {issue.message}")
    print(f"Đã ghi {case_dir / 'contract.txt'} và manifest của {contract_id} (nhãn draft).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
