"""Kiểm tra `rules/` và `checklists/` (spec quy tắc §9, §11.1; plan quy tắc Task 7).

`validate_all` gom lỗi của mọi file, không dừng ở file hỏng đầu tiên. Mỗi `Issue` có
`path` (file YAML), `code` (mã loại lỗi) và `message`. Không bao giờ đưa nội dung hợp đồng
vào `message`: chỉ tên trường, tên quy tắc, mã.
"""

from __future__ import annotations

import ast
import importlib
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Literal, Protocol

from src.domain.codes import Codes
from src.rules_engine.checklists import collect_checklists
from src.rules_engine.condition import ConditionError, compile_condition
from src.rules_engine.loader import collect_rules
from src.rules_engine.models import Fact, LegalRefSpec, Rule

__all__ = ["Issue", "LawsUnavailableError", "validate_all"]

_CORPUS_MODULE = "src.retrieval.corpus"
_FACT_FIELDS = frozenset(Fact.model_fields)
_PLACEHOLDER_RE = re.compile(r"\{(\w+)\.(\w+)\}")
_BRACES_RE = re.compile(r"\{[^{}]*\}")
# Số hiệu điều/khoản/điểm luật (vd. "Điều 301") được phép, không tính là con số viết cứng.
_LEGAL_REF_RE = re.compile(r"(?:Điều|Khoản|Điểm|điều|khoản|điểm)\s+\d+\w*")
_HARDCODED_RE = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)*\s*(?:%|ngày|tháng|năm|đồng|đ)(?!\w)")


@dataclass(frozen=True)
class Issue:
    """Một phát hiện của `validate_all`."""

    level: Literal["error", "warning"]
    path: str
    code: str
    message: str

    def format(self) -> str:
        return f"{self.level.upper()} {self.path} {self.code}: {self.message}"


class LawsUnavailableError(Exception):
    """Kho luật chưa dùng được. `fatal`: kho có nhưng hỏng (luôn là lỗi, kể cả không `strict`)."""

    def __init__(self, message: str, *, fatal: bool = False) -> None:
        super().__init__(message)
        self.fatal = fatal


class _VersionLike(Protocol):
    law: str
    article: str
    effective_from: date
    effective_to: date | None


@dataclass(frozen=True)
class _Corpus:
    """Kho luật đã nạp cho validate: versions + luật của sources và luật có parsed.

    `known_laws` gồm mọi nguồn trong `sources.yaml` (kể cả chưa parse); `loaded_laws`
    tính theo file `laws/parsed/<slug>.yaml` tồn tại, không suy từ versions.
    """

    versions: list[_VersionLike]
    known_laws: frozenset[str]
    loaded_laws: frozenset[str]


def _load_versions(laws_dir: Path) -> _Corpus:
    """Nạp `ArticleVersion` qua `src.retrieval.corpus`, chỉ cho văn bản đã có `laws/parsed`.

    Kho bán phần là hợp lệ trong lúc nạp luật từng nhóm: nguồn chưa có file parsed thì bỏ
    qua. File parsed đã tồn tại mà hỏng thì vẫn là lỗi fatal.
    """
    try:
        module: Any = importlib.import_module(_CORPUS_MODULE)
    except ModuleNotFoundError as exc:
        if exc.name not in (_CORPUS_MODULE, "src.retrieval"):
            raise LawsUnavailableError(f"không nạp được {_CORPUS_MODULE}", fatal=True) from exc
        raise LawsUnavailableError(f"chưa có module {_CORPUS_MODULE}") from exc
    parsed = laws_dir / "parsed"
    parsed_slugs = {path.stem for path in parsed.glob("*.yaml")} if parsed.is_dir() else set()
    if not parsed_slugs:
        raise LawsUnavailableError("chưa có laws/parsed (kho luật chưa nạp)")
    try:
        sources = module.load_sources(laws_dir)
        known_laws = frozenset(source.law for source in sources)
        loaded_laws = frozenset(
            source.law for source in sources if source.slug in parsed_slugs
        )
        versions: list[Any] = []
        for source in sources:
            if source.slug not in parsed_slugs:
                continue  # văn bản chưa parse: bỏ qua, không làm hỏng cả kho
            parsed_law = module.load_parsed(laws_dir, source.slug)
            effective = module.load_effective(laws_dir, source.slug)
            versions.extend(module.build_versions(source, parsed_law, effective))
    except Exception as exc:  # kho hỏng: báo lỗi, không làm sập validate
        raise LawsUnavailableError(
            f"không đọc được kho luật ({type(exc).__name__})", fatal=True
        ) from exc
    return _Corpus(
        versions=list(versions), known_laws=known_laws, loaded_laws=loaded_laws
    )


# ---------------------------------------------------------------------------
# Phân loại lỗi của loader
# ---------------------------------------------------------------------------


def _classify(part: str) -> str:
    if "codes.yaml" in part or ".roles" in part or part.startswith(("roles", "disadvantaged_role")):
        return "codes"
    if part.startswith("tests: thiếu"):
        return "tests"
    if part.startswith(("basis_kind", "legal_basis")):
        return "basis_kind"
    return "schema"


def _issues_from_errors(errors: list[str]) -> list[Issue]:
    """Mỗi lỗi của loader có dạng `<đường dẫn>.yaml: <thông báo>`; tách rồi phân loại."""
    issues: list[Issue] = []
    for err in errors:
        path, sep, message = err.partition(".yaml: ")
        if not sep:
            issues.append(Issue("error", err, "schema", "lỗi không rõ"))
            continue
        for part in message.split("; "):
            issues.append(Issue("error", f"{path}.yaml", _classify(part), part))
    return issues


# ---------------------------------------------------------------------------
# Kiểm tra từng quy tắc
# ---------------------------------------------------------------------------


def _hardcoded_numbers_in_condition(src: str) -> list[str]:
    try:
        tree = ast.parse(src.strip(), mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return []  # lỗi cú pháp đã được báo ở kiểm tra `names`
    found: list[str] = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, int | float)
            and not isinstance(node.value, bool)
            and node.value != 0
        ):
            found.append(repr(node.value))
    return found


def _hardcoded_numbers_in_template(text: str) -> list[str]:
    stripped = _LEGAL_REF_RE.sub(" ", _BRACES_RE.sub(" ", text))
    return [m.group(0).strip() for m in _HARDCODED_RE.finditer(stripped)]


def _check_rule(rule: Rule, path: str) -> list[Issue]:
    issues: list[Issue] = []
    facts = set(rule.facts)
    params = set(rule.params)
    try:
        compile_condition(rule.condition, facts, params)
    except ConditionError as exc:
        issues.append(Issue("error", path, "names", f"condition: {exc}"))
    for field in ("explanation", "suggestion"):
        for name, attr in _PLACEHOLDER_RE.findall(getattr(rule, field)):
            if name == "params":
                if attr not in params:
                    msg = f"{field}: params.{attr} không khai báo"
                    issues.append(Issue("error", path, "names", msg))
            elif name not in facts:
                msg = f"{field}: dữ kiện {name} không khai báo"
                issues.append(Issue("error", path, "names", msg))
            elif attr not in _FACT_FIELDS:
                msg = f"{field}: {name}.{attr} không phải trường của dữ kiện"
                issues.append(Issue("error", path, "names", msg))
    for const in _hardcoded_numbers_in_condition(rule.condition):
        issues.append(
            Issue("error", path, "hardcoded_number", f"condition chứa hằng số {const}; dùng params")
        )
    for field in ("explanation", "suggestion"):
        for frag in _hardcoded_numbers_in_template(getattr(rule, field)):
            msg = f"{field} chứa con số {frag!r}; dùng params"
            issues.append(Issue("error", path, "hardcoded_number", msg))
    return issues


# ---------------------------------------------------------------------------
# Căn cứ pháp lý so với kho luật
# ---------------------------------------------------------------------------


def _check_basis(
    refs: list[LegalRefSpec],
    start: date,
    end: date | None,
    versions: list[_VersionLike],
    path: str,
) -> list[Issue]:
    issues: list[Issue] = []
    for ref in refs:
        matching = [v for v in versions if v.law == ref.law and v.article == ref.article]
        if not matching:
            msg = f"Điều {ref.article} của {ref.law} không có trong laws/parsed"
            issues.append(Issue("error", path, "law_missing", msg))
            continue
        # Bỏ qua khoảng trống giữa các phiên bản: lấy đầu sớm nhất, cuối muộn nhất.
        lo = min(v.effective_from for v in matching)
        hi: date | None = None
        if all(v.effective_to is not None for v in matching):
            hi = max(v.effective_to for v in matching if v.effective_to is not None)
        starts_ok = lo <= start
        ends_ok = hi is None or (end is not None and end <= hi)
        if not (starts_ok and ends_ok):
            issues.append(
                Issue(
                    "error",
                    path,
                    "law_window",
                    f"hiệu lực {start}..{end or 'vô hạn'} không nằm trong hiệu lực của "
                    f"Điều {ref.article} {ref.law} ({lo}..{hi or 'vô hạn'})",
                )
            )
    return issues


def validate_all(
    *,
    rules_dir: Path,
    checklists_dir: Path,
    codes: Codes,
    laws_dir: Path,
    strict: bool,
) -> list[Issue]:
    """Tám kiểm tra của spec §9 cho quy tắc, và mã/hiệu lực/căn cứ cho checklist."""
    issues: list[Issue] = []

    rules, rule_errors = collect_rules(rules_dir, codes)
    issues += _issues_from_errors(rule_errors)
    files, checklist_errors = collect_checklists(checklists_dir, codes)
    issues += _issues_from_errors(checklist_errors)

    rule_paths = {r.id: str(rules_dir / r.category / f"{r.id}.yaml") for r in rules}
    for rule in rules:
        issues += _check_rule(rule, rule_paths[rule.id])
        if strict and rule.params and (rule.review is None or not rule.review.sources):
            msg = "có params nhưng thiếu review.sources"
            issues.append(Issue("error", rule_paths[rule.id], "review_sources", msg))

    refs: list[tuple[str, list[LegalRefSpec], date, date | None]] = [
        (rule_paths[r.id], r.legal_basis, r.effective_from, r.effective_to) for r in rules
    ]
    for ct, file in files.items():
        cl_path = str(checklists_dir / f"{ct}.yaml")
        refs += [(cl_path, e.legal_basis, e.effective_from, e.effective_to) for e in file.items]
    refs = [r for r in refs if r[1]]
    if not refs:
        return issues

    try:
        corpus = _load_versions(laws_dir)
    except LawsUnavailableError as exc:
        level: Literal["error", "warning"] = "error" if strict or exc.fatal else "warning"
        issues.append(Issue(level, str(laws_dir), "laws_unavailable", f"{exc}; bỏ qua kiểm căn cứ"))
        return issues
    for path, basis, start, end in refs:
        # Kho bán phần: luật có trong sources nhưng chưa nạp thì bỏ qua im lặng như đường
        # chưa có kho, không phát thêm laws_unavailable. Luật đã nạp kiểm như cũ; số hiệu
        # không có trong sources vẫn để _check_basis phát law_missing.
        checked = [
            ref
            for ref in basis
            if ref.law in corpus.loaded_laws or ref.law not in corpus.known_laws
        ]
        if checked:
            issues += _check_basis(checked, start, end, corpus.versions, path)
    return issues
