"""Kiểm chứng dataset eval: schema, anchor, căn cứ, coverage và dữ liệu giả."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any, Literal, get_args

import yaml
from pydantic import BaseModel, ValidationError

from src.domain.codes import Codes
from src.domain.types import RoleCode
from src.evals.dataset import ContractCase, Coverage, CoverageItem, Label, Manifest
from src.guardrails.text import nfc, normalize_for_match
from src.retrieval.corpus import CorpusError, load_corpus
from src.retrieval.models import ArticleVersion

IssueLevel = Literal["error", "warning"]

FIRST_LINE = "Hợp đồng mẫu tự soạn cho mục đích thử nghiệm. Các bên, số liệu là giả."
NUMBER_FORMS = frozenset({"dots_money", "comma_percent", "space_percent", "words_percent"})
UNFAVORABLE_GROUPS = frozenset({"B1", "B2", "B3", "B4", "B5"})
CHECKLIST_CONTRACT_TYPES = ("mua_ban_hang_hoa", "dich_vu", "lao_dong")
MIN_SEEDED_SCORABLE_FOR_ERROR = 18

_DIGIT_RUN_RE = re.compile(r"(?<!\d)\d+(?!\d)")
_ROLE_CODES = frozenset(get_args(RoleCode))


class Issue(BaseModel):
    level: IssueLevel
    contract_id: str | None
    code: str
    message: str


def _issue(level: IssueLevel, contract_id: str | None, code: str, message: str) -> Issue:
    return Issue(level=level, contract_id=contract_id, code=code, message=message)


def _error(contract_id: str | None, code: str, message: str) -> Issue:
    return _issue("error", contract_id, code, message)


def _warning(contract_id: str | None, code: str, message: str) -> Issue:
    return _issue("warning", contract_id, code, message)


def _schema_issue(contract_id: str, exc: Exception) -> Issue:
    return _error(
        contract_id,
        "schema",
        f"Manifest hoặc contract không nạp được schema hợp lệ ({type(exc).__name__}).",
    )


def _read_raw_manifest(manifest_path: Path) -> Any:
    with manifest_path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def _contract_id_from_raw(manifest_path: Path, raw: Any) -> str:
    if isinstance(raw, dict):
        raw_id = raw.get("id")
        if isinstance(raw_id, str) and raw_id.strip():
            return raw_id
    return manifest_path.parent.name


def _load_contracts(root: Path) -> tuple[list[ContractCase], list[Issue]]:
    cases: list[ContractCase] = []
    issues: list[Issue] = []
    contracts_root = root / "contracts"
    if not contracts_root.exists():
        return cases, issues

    manifest_paths = sorted(
        contracts_root.glob("*/manifest.yaml"), key=lambda path: path.parent.name
    )
    for manifest_path in manifest_paths:
        case_dir = manifest_path.parent
        contract_id = case_dir.name
        try:
            raw = _read_raw_manifest(manifest_path)
            contract_id = _contract_id_from_raw(manifest_path, raw)
            manifest = Manifest.model_validate(raw)

            contract_txt = case_dir / "contract.txt"
            contract_docx = case_dir / "contract.docx"
            input_path = contract_docx if contract_docx.exists() else contract_txt
            text = nfc(contract_txt.read_text(encoding="utf-8")) if contract_txt.exists() else ""
            cases.append(
                ContractCase(
                    manifest=manifest,
                    dir=case_dir,
                    text=text,
                    input_path=input_path,
                )
            )
        except (ValidationError, yaml.YAMLError, OSError, UnicodeError, ValueError) as exc:
            issues.append(_schema_issue(contract_id, exc))

    cases.sort(key=lambda case: case.manifest.id)
    return cases, issues


def _load_coverage(root: Path) -> tuple[Coverage, list[Issue]]:
    coverage_path = root / "coverage.yaml"
    if not coverage_path.exists():
        return Coverage(items=[]), [
            _error(None, "schema", "Không tìm thấy `coverage.yaml`.")
        ]
    try:
        data = _read_raw_manifest(coverage_path)
        if data is None:
            data = {"items": []}
        return Coverage.model_validate(data), []
    except (ValidationError, yaml.YAMLError, OSError, UnicodeError, ValueError) as exc:
        return Coverage(items=[]), [
            _error(None, "schema", f"Coverage không nạp được schema hợp lệ ({type(exc).__name__}).")
        ]


def _add_rule_id(value: Any, rule_ids: set[str]) -> None:
    if isinstance(value, dict) and isinstance(value.get("id"), str):
        rule_ids.add(value["id"])


def _add_nested_rule_ids(value: Any, rule_ids: set[str]) -> None:
    if isinstance(value, list):
        for item in value:
            _add_rule_id(item, rule_ids)
    elif isinstance(value, dict):
        for key, item in value.items():
            if isinstance(item, dict):
                nested = dict(item)
                nested.setdefault("id", key if isinstance(key, str) else None)
                _add_rule_id(nested, rule_ids)
            else:
                _add_rule_id(item, rule_ids)


def _iter_yaml_files(rules_dir: Path) -> Iterator[Path]:
    if rules_dir.is_file():
        yield rules_dir
        return
    if not rules_dir.exists():
        return
    yield from sorted(rules_dir.rglob("*.yaml"))
    yield from sorted(rules_dir.rglob("*.yml"))


def _load_rule_ids(rules_dir: Path) -> set[str]:
    """Nạp `id` rule: list, dict `id`, hoặc dict có `rules`; không gọi rules engine.

    Hỗ trợ repo `rules/` đã chia `illegal/`, `unfavorable/`, repo giả một file,
    rule YAML ở đầu file, và fixture list `fake_rules.yaml`. File không đọc được
    hoặc không chứa id bị bỏ qua; rule thiếu sẽ bị báo ở nơi rule được tham chiếu.
    """
    rule_ids: set[str] = set()
    for path in _iter_yaml_files(rules_dir):
        try:
            data = _read_raw_manifest(path)
        except (yaml.YAMLError, OSError, UnicodeError, ValueError):
            continue
        if isinstance(data, list):
            for item in data:
                _add_rule_id(item, rule_ids)
        elif isinstance(data, dict):
            _add_rule_id(data, rule_ids)
            if "rules" in data:
                _add_nested_rule_ids(data["rules"], rule_ids)
    return rule_ids


def _anchor_count(text: str, anchor: str | None) -> int:
    if anchor is None:
        return 0
    haystack = normalize_for_match(text)
    needle = normalize_for_match(anchor)
    if not needle:
        return 0
    # `str.count`: không đếm khoản trùng chồng; chỉ đếm phần chung đã chuẩn hóa.
    return haystack.count(needle)


def _check_anchor(case: ContractCase, anchor: str | None, owner: str, issues: list[Issue]) -> None:
    contract_id = case.manifest.id
    count = _anchor_count(case.text, anchor)
    if count != 1:
        issues.append(
            _error(
                contract_id,
                "anchor_count",
                f"{owner}: anchor phải xuất hiện đúng một lần trong contract; thực tế {count}.",
            )
        )


def _check_party_keys(case: ContractCase, issues: list[Issue]) -> None:
    contract_id = case.manifest.id
    party_keys = {party.key for party in case.manifest.parties}
    for label in case.manifest.labels:
        for key in label.disadvantaged:
            if key not in party_keys:
                issues.append(
                    _error(
                        contract_id,
                        "party_key",
                        f"Label `{label.id}`: disadvantaged `{key}` không có trong parties.",
                    )
                )


def _check_party_ambiguous(case: ContractCase, issues: list[Issue]) -> None:
    by_role: dict[str, list[bool]] = {}
    for party in case.manifest.parties:
        by_role.setdefault(party.role_code, []).append(bool(party.name))
    for role_code, has_names in sorted(by_role.items()):
        if len(has_names) >= 2 and not all(has_names):
            issues.append(
                _error(
                    case.manifest.id,
                    "party_ambiguous",
                    f"Có từ hai bên cùng role_code `{role_code}` và ít nhất một bên thiếu name.",
                )
            )


def _check_codes(case: ContractCase, codes: Codes, issues: list[Issue]) -> None:
    contract_id = case.manifest.id
    if case.manifest.contract_type not in codes.contract_types:
        issues.append(
            _error(
                contract_id,
                "codes",
                f"contract_type `{case.manifest.contract_type}` không thuộc Codes.",
            )
        )
    if case.manifest.run_role not in _ROLE_CODES:
        issues.append(
            _error(
                contract_id,
                "codes",
                f"run_role `{case.manifest.run_role}` không thuộc RoleCode.",
            )
        )
    for party in case.manifest.parties:
        if party.role_code not in _ROLE_CODES:
            issues.append(
                _error(contract_id, "codes", f"role_code `{party.role_code}` không thuộc RoleCode.")
            )


def _check_label_shapes(case: ContractCase, codes: Codes, issues: list[Issue]) -> None:
    contract_id = case.manifest.id
    for label in case.manifest.labels:
        if label.category == "illegal":
            if not label.legal_basis:
                issues.append(
                    _error(
                        contract_id,
                        "illegal_shape",
                        f"Label `{label.id}`: illegal thiếu legal_basis.",
                    )
                )
            if label.disadvantaged:
                issues.append(
                    _error(
                        contract_id,
                        "illegal_shape",
                        f"Label `{label.id}`: illegal phải có disadvantaged rỗng.",
                    )
                )
        else:
            checklist_topic = label.checklist_topic
            if checklist_topic is not None and checklist_topic not in codes.clause_topics:
                issues.append(
                    _error(
                        contract_id,
                        "unfavorable_shape",
                        f"Label `{label.id}`: checklist_topic `{checklist_topic}` "
                        "không thuộc Codes.clause_topics.",
                    )
                )


def _check_rule_ids(case: ContractCase, rule_ids: set[str], issues: list[Issue]) -> None:
    contract_id = case.manifest.id
    references: list[tuple[str, str]] = []
    for label in case.manifest.labels:
        if label.rule_id is not None:
            references.append((label.id, label.rule_id))
    for index, negative in enumerate(case.manifest.negatives):
        references.append((f"negatives[{index}]", negative.rule_id))

    for owner, rule_id in references:
        if rule_id not in rule_ids:
            issues.append(
                _error(
                    contract_id,
                    "rule_missing",
                    f"{owner}: rule_id `{rule_id}` không có trong rules_dir.",
                )
            )


def _version_active(version: ArticleVersion, on_date: date) -> bool:
    return version.effective_from <= on_date and (
        version.effective_to is None or on_date <= version.effective_to
    )


def _matching_versions(
    versions: list[ArticleVersion], law: str, article: str
) -> list[ArticleVersion]:
    law_key = law.strip().upper()
    article_key = article.strip().lower()
    return [
        version
        for version in versions
        if version.law.strip().upper() == law_key and version.article.strip().lower() == article_key
    ]


def _check_basis(case: ContractCase, versions: list[ArticleVersion], issues: list[Issue]) -> None:
    contract_id = case.manifest.id
    on_date = case.manifest.signed_date or case.manifest.upload_date
    expect_out_of_window = case.manifest.expect_basis_out_of_window

    for label in case.manifest.labels:
        if label.category != "illegal":
            continue
        for basis_index, basis in enumerate(label.legal_basis):
            candidates = _matching_versions(versions, basis.law, basis.article)
            if not candidates:
                issues.append(
                    _error(
                        contract_id,
                        "basis_missing",
                        f"Label `{label.id}` legal_basis[{basis_index}]: "
                        "không có ArticleVersion cùng law/article.",
                    )
                )
                continue
            active = any(_version_active(version, on_date) for version in candidates)
            if expect_out_of_window:
                if active:
                    issues.append(
                        _error(
                            contract_id,
                            "basis_window",
                            f"Label `{label.id}` legal_basis[{basis_index}]: "
                            "có hiệu lực tại mốc nhưng expect_basis_out_of_window=true.",
                        )
                    )
            elif not active:
                issues.append(
                    _error(
                        contract_id,
                        "basis_window",
                        f"Label `{label.id}` legal_basis[{basis_index}]: không phủ mốc ngày.",
                    )
                )


def _item_covered(case: ContractCase, item: CoverageItem) -> bool:
    if case.manifest.id != item.contract_id:
        return False
    for label in case.manifest.scored_labels:
        if label.category != item.category or label.group != item.group:
            continue
        if item.rule_id is not None and label.rule_id != item.rule_id:
            continue
        if item.law is not None or item.article is not None:
            has_matching_basis = any(
                (item.law is None or basis.law == item.law)
                and (item.article is None or basis.article == item.article)
                for basis in label.legal_basis
            )
            if not has_matching_basis:
                continue
        return True
    return False


def _coverage_issues(
    cases: list[ContractCase],
    items: list[CoverageItem],
    rule_ids: set[str],
    seeded_scorable_count: int,
) -> list[Issue]:
    issues: list[Issue] = []
    coverage_level: IssueLevel = (
        "error" if seeded_scorable_count >= MIN_SEEDED_SCORABLE_FOR_ERROR else "warning"
    )
    downgrade = seeded_scorable_count < MIN_SEEDED_SCORABLE_FOR_ERROR

    covered_items = [item for item in items if any(_item_covered(case, item) for case in cases)]
    covered_item_ids = {id(item) for item in covered_items}

    for item in items:
        if id(item) in covered_item_ids:
            continue
        if item.status == "pending":
            level: IssueLevel = "warning"
        else:
            level = coverage_level
        issues.append(
            _issue(
                level,
                item.contract_id,
                "coverage",
                f"Coverage `{item.id}` chưa phủ reviewed label khớp group "
                f"và các field đã khai; status={item.status}.",
            )
        )

    reviewed_with_case: list[tuple[ContractCase, Label]] = [
        (case, label) for case in cases for label in case.manifest.scored_labels
    ]
    reviewed_labels = [label for _case, label in reviewed_with_case]
    negatives = [negative for case in cases for negative in case.manifest.negatives]

    rule_label_counts = Counter(
        label.rule_id for label in reviewed_labels if label.rule_id is not None
    )
    negative_rule_counts = Counter(negative.rule_id for negative in negatives)

    def coverage_issue(message: str, contract_id: str | None = None) -> None:
        issues.append(_issue("warning" if downgrade else "error", contract_id, "coverage", message))

    for rule_id in sorted(rule_ids):
        if rule_label_counts[rule_id] < 2:
            coverage_issue(
                f"Rule `{rule_id}` cần ≥2 reviewed labels; hiện có {rule_label_counts[rule_id]}."
            )
        if negative_rule_counts[rule_id] < 1:
            coverage_issue(
                f"Rule `{rule_id}` cần ≥1 negative; hiện có {negative_rule_counts[rule_id]}."
            )

    for number_form in sorted(NUMBER_FORMS):
        if not any(item.number_form == number_form for item in covered_items):
            coverage_issue(f"number_form `{number_form}` cần ≥1 coverage item đã phủ; hiện có 0.")

    for group in sorted({"L2", "L3", "L4", "L5"}):
        count = sum(label.group == group for label in reviewed_labels)
        if count < 2:
            coverage_issue(f"Nhóm `{group}` cần ≥2 reviewed labels; hiện có {count}.")

    for group in sorted(UNFAVORABLE_GROUPS):
        count = sum(label.group == group for label in reviewed_labels)
        if count < 3:
            coverage_issue(f"Nhóm `{group}` cần ≥3 reviewed labels; hiện có {count}.")

    for contract_type in CHECKLIST_CONTRACT_TYPES:
        count = sum(
            case.manifest.contract_type == contract_type and label.checklist_topic is not None
            for case, label in reviewed_with_case
        )
        if count < 1:
            coverage_issue(
                f"Checklist `{contract_type}` cần ≥1 reviewed checklist_topic; hiện có {count}."
            )

    cross_doc_count = sum(item.cross_doc for item in covered_items)
    if cross_doc_count < 3:
        coverage_issue(f"Cần ≥3 cross_doc items đã phủ; hiện có {cross_doc_count}.")

    return issues


def _split_issues(cases: list[ContractCase]) -> list[Issue]:
    issues: list[Issue] = []
    contract_types = sorted({case.manifest.contract_type for case in cases})
    holdout_types = {
        case.manifest.contract_type for case in cases if case.manifest.split == "holdout"
    }
    for contract_type in contract_types:
        if contract_type not in holdout_types:
            issues.append(
                _error(None, "split", f"contract_type `{contract_type}` cần ≥1 holdout contract.")
            )

    if not any(
        case.manifest.split == "holdout" and case.manifest.kind == "clean" for case in cases
    ):
        issues.append(_error(None, "split", "Cần ≥1 hợp đồng clean ở holdout."))
    return issues


def _has_invalid_fake_data_digits(text: str) -> bool:
    normalized = nfc(text)
    for match in _DIGIT_RUN_RE.finditer(normalized):
        run = match.group(0)
        length = len(run)
        if length == 10 and not run.startswith("0000"):
            return True
        if length == 13 and not run.startswith("0000"):
            return True
        if length == 12 and not run.startswith("000000"):
            return True
    return False


def _check_fake_data(case: ContractCase, issues: list[Issue]) -> None:
    text = case.text
    first_line_ok = bool(text.strip()) and text.strip().splitlines()[0].strip() == FIRST_LINE
    digits_ok = not _has_invalid_fake_data_digits(text)
    if not first_line_ok or not digits_ok:
        reasons: list[str] = []
        if not first_line_ok:
            reasons.append("dòng đầu không đúng câu ghi chú bắt buộc")
        if not digits_ok:
            reasons.append("có mã số thuế/CCCD/số điện thoại không dùng tiền tố dữ liệu giả")
        issues.append(_error(case.manifest.id, "fake_data", "; ".join(reasons)))


def validate_dataset(*, root: Path, laws_dir: Path, rules_dir: Path, codes: Codes) -> list[Issue]:
    """Kiểm chứng một dataset; một manifest hỏng không làm sập các contract khác."""
    cases, issues = _load_contracts(root)
    coverage, coverage_load_issues = _load_coverage(root)
    issues.extend(coverage_load_issues)

    for case in cases:
        _check_anchor_issues(case, issues)
        _check_party_keys(case, issues)
        _check_party_ambiguous(case, issues)
        _check_codes(case, codes, issues)
        _check_label_shapes(case, codes, issues)
        _check_fake_data(case, issues)

    rule_ids = _load_rule_ids(rules_dir)
    for case in cases:
        _check_rule_ids(case, rule_ids, issues)

    parsed_dir = laws_dir / "parsed"
    laws_available = parsed_dir.exists() and any(parsed_dir.glob("*.yaml"))
    if not laws_available:
        issues.append(
            _warning(
                None,
                "laws_unavailable",
                "laws_dir/parsed chưa có file .yaml; bỏ qua basis_missing/basis_window.",
            )
        )
    else:
        try:
            _sources, versions = load_corpus(laws_dir)
        except (
            CorpusError,
            ValidationError,
            yaml.YAMLError,
            OSError,
            UnicodeError,
            ValueError,
        ) as exc:
            issues.append(
                _error(
                    None,
                    "schema",
                    f"Kho luật không nạp được ({type(exc).__name__}); bỏ qua kiểm tra basis.",
                )
            )
        else:
            for case in cases:
                _check_basis(case, versions, issues)

    seeded_scorable_count = sum(
        case.manifest.kind == "seeded" and case.manifest.scorable for case in cases
    )
    issues.extend(
        _coverage_issues(
            cases=cases,
            items=coverage.items,
            rule_ids=rule_ids,
            seeded_scorable_count=seeded_scorable_count,
        )
    )
    issues.extend(_split_issues(cases))
    return issues


def _check_anchor_issues(case: ContractCase, issues: list[Issue]) -> None:
    for label in case.manifest.labels:
        if label.anchor is not None:
            _check_anchor(case, label.anchor, f"Label `{label.id}`", issues)
    for index, acceptable in enumerate(case.manifest.acceptable):
        _check_anchor(case, acceptable.anchor, f"acceptable[{index}]", issues)
    for index, negative in enumerate(case.manifest.negatives):
        _check_anchor(case, negative.anchor, f"negatives[{index}]", issues)


__all__ = ["Issue", "validate_dataset"]
