"""Sinh nháp kế hoạch phủ lỗi `coverage.yaml` (spec eval mục 4.5; plan eval Task 10).

Chạy: `uv run python -m scripts.eval.draft_coverage [--out evals/datasets/coverage.yaml]
[--rules rules] [--checklists checklists]`.

Một `CoverageItem` cho mỗi mức phủ tối thiểu ở spec §4.5, phân cho 18 hợp đồng
`seeded`. Quy tắc đã có file trong `rules/` và thuộc đợt 1 (hoặc có `review`)
là `planned`; quy tắc đợt 2 chưa có file (spec quy tắc mục 10, plan quy tắc
Task 11) là `pending`. File `--out` đã có thì không ghi đè, chỉ in phần chênh lệch.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml

from src.domain.codes import load_codes
from src.evals.dataset import Category, Coverage, CoverageItem
from src.evals.validate import CHECKLIST_CONTRACT_TYPES, NUMBER_FORMS
from src.rules_engine.loader import load_rules

#: 18 hợp đồng seeded: tiền tố -> contract_type (spec eval mục 4.4).
CONTRACT_TYPE_BY_PREFIX: dict[str, str] = {
    "mb": "mua_ban_hang_hoa",
    "dv": "dich_vu",
    "tm": "thuong_mai",
    "ld": "lao_dong",
    "tt": "thue_tai_san",
    "vay": "vay",
}

SEEDED_CONTRACTS: list[tuple[str, str]] = [
    (f"{prefix}-0{number}", contract_type)
    for prefix, contract_type in CONTRACT_TYPE_BY_PREFIX.items()
    for number in (1, 2, 3)
]

#: Quy tắc đợt 1 đã có file trong `rules/` (spec quy tắc mục 10).
BATCH1_RULE_IDS = frozenset(
    {"TM-301-PENALTY-CAP", "GEN-AMOUNT-WORDS-MISMATCH", "GEN-VAGUE-TERMS"}
)

NUMBER_FORM_ORDER = ("dots_money", "comma_percent", "space_percent", "words_percent")


@dataclass(frozen=True)
class _Batch2Rule:
    rule_id: str
    category: Category
    group: str
    law: str
    article: str
    contract_types: tuple[str, ...]


#: Quy tắc đợt 2 chưa có file, chờ phiếu duyệt pháp lý (plan quy tắc Task 11).
BATCH2_RULES: tuple[_Batch2Rule, ...] = (
    _Batch2Rule(
        "BLDS-468-INTEREST-CAP", "illegal", "L1", "91/2015/QH13", "468", ("vay",)
    ),
    _Batch2Rule(
        "BLLD-26-PROBATION-WAGE-PCT", "illegal", "L1", "45/2019/QH14", "26", ("lao_dong",)
    ),
    _Batch2Rule(
        "BLLD-26-PROBATION-WAGE-AMOUNT",
        "illegal",
        "L1",
        "45/2019/QH14",
        "26",
        ("lao_dong",),
    ),
    _Batch2Rule(
        "BLLD-25-PROBATION-DURATION", "illegal", "L1", "45/2019/QH14", "25", ("lao_dong",)
    ),
    _Batch2Rule(
        "BLLD-17-DOCS-DEPOSIT", "illegal", "L2", "45/2019/QH14", "17", ("lao_dong",)
    ),
    _Batch2Rule(
        "TM-318-SHORT-CLAIM-PERIOD",
        "unfavorable",
        "B5",
        "36/2005/QH11",
        "318",
        ("mua_ban_hang_hoa", "dich_vu", "thuong_mai"),
    ),
)


def _use_utf8_stdout() -> None:
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(encoding="utf-8")


def _eligible_ids(contract_types: list[str] | tuple[str, ...]) -> list[str]:
    if "all" in contract_types:
        return [contract_id for contract_id, _ in SEEDED_CONTRACTS]
    wanted = set(contract_types)
    return [cid for cid, ctype in SEEDED_CONTRACTS if ctype in wanted]


def _all_ids() -> list[str]:
    return [contract_id for contract_id, _ in SEEDED_CONTRACTS]


class _ItemBuilder:
    """Dựng item và phân hợp đồng đều nhất có thể trong nhóm đủ điều kiện."""

    def __init__(self) -> None:
        self._items: list[CoverageItem] = []
        self._counts: Counter[str] = Counter()
        self._seq: Counter[str] = Counter()

    @property
    def items(self) -> list[CoverageItem]:
        return self._items

    def pick(self, eligible: list[str]) -> str:
        order = {cid: index for index, (cid, _) in enumerate(SEEDED_CONTRACTS)}
        chosen = min(eligible, key=lambda cid: (self._counts[cid], order[cid]))
        self._counts[chosen] += 1
        return chosen

    def add(
        self,
        contract_id: str,
        *,
        category: Category,
        group: str,
        rule_id: str | None = None,
        law: str | None = None,
        article: str | None = None,
        near_miss: bool = False,
        cross_doc: bool = False,
        status: Literal["planned", "pending"] = "planned",
    ) -> CoverageItem:
        self._seq[contract_id] += 1
        item = CoverageItem(
            id=f"cov-{contract_id}-{self._seq[contract_id]:02d}",
            contract_id=contract_id,
            category=category,
            group=group,
            rule_id=rule_id,
            law=law,
            article=article,
            near_miss=near_miss,
            cross_doc=cross_doc,
            status=status,
        )
        self._items.append(item)
        return item

    def add_rule_items(
        self,
        *,
        category: Category,
        group: str,
        rule_id: str,
        law: str | None,
        article: str | None,
        contract_types: list[str] | tuple[str, ...],
        status: Literal["planned", "pending"],
    ) -> None:
        """2 lỗi dương tính + 1 sát ngưỡng âm tính trên hợp đồng của lỗi thứ nhất."""
        eligible = _eligible_ids(contract_types)
        if not eligible:
            return
        first = self.pick(eligible)
        second = self.pick(eligible)
        for contract_id in (first, second):
            self.add(
                contract_id,
                category=category,
                group=group,
                rule_id=rule_id,
                law=law,
                article=article,
                status=status,
            )
        self.add(
            first,
            category=category,
            group=group,
            rule_id=rule_id,
            law=law,
            article=article,
            near_miss=True,
            status=status,
        )


def draft_items(
    rules_dir: Path = Path("rules"),
    checklists_dir: Path = Path("checklists"),
) -> list[CoverageItem]:
    """Sinh danh sách CoverageItem nháp theo mức phủ tối thiểu spec mục 4.5."""
    codes = load_codes()
    builder = _ItemBuilder()

    for rule in load_rules(rules_dir, codes):
        status = "planned" if rule.review is not None or rule.id in BATCH1_RULE_IDS else "pending"
        basis = rule.legal_basis[0] if rule.legal_basis else None
        builder.add_rule_items(
            category=rule.category,
            group=rule.group,
            rule_id=rule.id,
            law=basis.law if basis else None,
            article=basis.article if basis else None,
            contract_types=rule.contract_types,
            status=status,
        )

    for batch2 in BATCH2_RULES:
        builder.add_rule_items(
            category=batch2.category,
            group=batch2.group,
            rule_id=batch2.rule_id,
            law=batch2.law,
            article=batch2.article,
            contract_types=batch2.contract_types,
            status="pending",
        )

    # Nhóm L2–L5 không gắn quy tắc: tối thiểu 2 lỗi mỗi nhóm.
    generic_illegal: dict[str, CoverageItem] = {}
    for group in ("L2", "L3", "L4", "L5"):
        for _ in range(2):
            contract_id = builder.pick(_all_ids())
            item = builder.add(contract_id, category="illegal", group=group)
            generic_illegal.setdefault(group, item)

    # Nhóm B1: tối thiểu 3 lỗi.
    for _ in range(3):
        contract_id = builder.pick(_all_ids())
        builder.add(contract_id, category="unfavorable", group="B1")

    # B2 checklist: một hợp đồng thiếu chủ đề cho mỗi loại đợt 1; nội dung
    # checklist chưa duyệt (chưa có file) thì để pending.
    for contract_type in CHECKLIST_CONTRACT_TYPES:
        contract_id = builder.pick(_eligible_ids([contract_type]))
        status = "planned" if (checklists_dir / f"{contract_type}.yaml").exists() else "pending"
        builder.add(
            contract_id, category="unfavorable", group="B2", status=status
        )

    # B3/B4/B5 đã có 2 mục từ quy tắc (hoặc đợt 2 với B5); thêm một mục chung
    # cho đủ tối thiểu 3 lỗi mỗi nhóm.
    for group in ("B3", "B4", "B5"):
        contract_id = builder.pick(_all_ids())
        builder.add(contract_id, category="unfavorable", group=group)

    items = builder.items

    # Mỗi dạng số xuất hiện ít nhất một lần trong lỗi L1: chia vòng tròn cho
    # các lỗi L1 dương tính theo thứ tự dựng.
    forms = [form for form in NUMBER_FORM_ORDER if form in NUMBER_FORMS]
    l1_positives = [
        item
        for item in items
        if item.category == "illegal" and item.group == "L1" and not item.near_miss
    ]
    for index, item in enumerate(l1_positives):
        item.number_form = forms[index % len(forms)]

    # Ít nhất 3 lỗi ở văn bản khác văn bản "hiển nhiên": đánh dấu mục đầu
    # của L2, L3, L4; luật cụ thể chốt khi soạn hợp đồng ở Task 12.
    for group in ("L2", "L3", "L4"):
        generic_illegal[group].cross_doc = True

    return items


def main(argv: list[str] | None = None) -> int:
    _use_utf8_stdout()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--out", type=Path, default=Path("evals/datasets/coverage.yaml"), help="File coverage đích."
    )
    ap.add_argument("--rules", type=Path, default=Path("rules"), help="Thư mục rules/.")
    ap.add_argument(
        "--checklists", type=Path, default=Path("checklists"), help="Thư mục checklists/."
    )
    args = ap.parse_args(argv)

    try:
        items = draft_items(args.rules, args.checklists)
    except Exception as exc:
        print(f"Không sinh được nháp coverage ({type(exc).__name__}).", file=sys.stderr)
        return 1

    if args.out.exists():
        try:
            with args.out.open(encoding="utf-8") as f:
                existing = Coverage.model_validate(yaml.safe_load(f) or {"items": []})
        except Exception as exc:
            print(
                f"File đã có {args.out} không đọc được ({type(exc).__name__}); không ghi đè.",
                file=sys.stderr,
            )
            return 1
        existing_ids = {item.id for item in existing.items}
        generated_ids = {item.id for item in items}
        new_ids = sorted(generated_ids - existing_ids)
        removed_ids = sorted(existing_ids - generated_ids)
        if not new_ids and not removed_ids:
            print(f"Không có chênh lệch: {args.out} đã khớp bản nháp, giữ nguyên file.")
            return 0
        print(
            f"Chênh lệch so với {args.out}: {len(new_ids)} mục mới, "
            f"{len(removed_ids)} mục cũ không còn trong bản nháp. Không ghi đè file."
        )
        for item_id in new_ids:
            print(f"+ {item_id}")
        for item_id in removed_ids:
            print(f"- {item_id}")
        return 0

    args.out.parent.mkdir(parents=True, exist_ok=True)
    data = Coverage(items=items).model_dump(mode="json")
    with args.out.open("w", encoding="utf-8", newline="\n") as f:
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)
    print(f"Đã ghi {len(items)} mục vào {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
