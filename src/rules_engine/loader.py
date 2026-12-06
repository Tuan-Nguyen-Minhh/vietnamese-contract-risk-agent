"""Nạp quy tắc YAML từ `rules/illegal/` và `rules/unfavorable/` (spec quy tắc §8, plan Task 1)."""

from __future__ import annotations

import unicodedata
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from src.domain.codes import Codes
from src.rules_engine.models import Rule

_CATEGORIES = ("illegal", "unfavorable")


class RuleLoadError(Exception):
    """Lỗi nạp quy tắc; `errors` gom lỗi của mọi file, mỗi chuỗi bắt đầu bằng đường dẫn file."""

    def __init__(self, path: Path, errors: list[str]) -> None:
        self.path = path
        self.errors = errors
        super().__init__(f"{len(errors)} lỗi khi nạp quy tắc ở {path}:\n" + "\n".join(errors))


def _nfc_deep(value: Any) -> Any:
    """Chuẩn hóa NFC mọi chuỗi (khóa và giá trị) trong cấu trúc YAML."""
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value)
    if isinstance(value, dict):
        return {_nfc_deep(k): _nfc_deep(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_nfc_deep(v) for v in value]
    return value


def _format_validation_error(exc: ValidationError) -> list[str]:
    out: list[str] = []
    for err in exc.errors():
        loc = ".".join(str(p) for p in err["loc"])
        msg = err["msg"].removeprefix("Value error, ")
        out.append(f"{loc}: {msg}" if loc else msg)
    return out


def _check_codes(rule: Rule, codes: Codes) -> list[str]:
    errors: list[str] = []
    for ct in rule.contract_types:
        if ct != "all" and ct not in codes.contract_types:
            errors.append(f"contract_types: mã {ct!r} không có trong codes.yaml")
    topic_lists = [("topics", rule.topics)]
    topic_lists += [(f"facts.{n}.topics", s.topics) for n, s in rule.facts.items() if s.topics]
    for field, topics in topic_lists:
        for t in topics:
            if t != "any" and t not in codes.clause_topics:
                errors.append(f"{field}: mã {t!r} không có trong codes.yaml")
    for i, case in enumerate(rule.tests):
        if case.contract_type is not None and case.contract_type not in codes.contract_types:
            errors.append(f"tests.{i}.contract_type: mã {case.contract_type!r} không có")
        case_topics = list(case.topics)
        for c in case.clauses or []:
            case_topics += c.topics
        for t in case_topics:
            if t not in codes.clause_topics:
                errors.append(f"tests.{i}.topics: mã {t!r} không có trong codes.yaml")
    return errors


def collect_rules(rules_dir: Path, codes: Codes) -> tuple[list[Rule], list[str]]:
    """Đọc mọi file; trả quy tắc hợp lệ và lỗi (mỗi lỗi bắt đầu bằng đường dẫn file)."""
    rules: list[Rule] = []
    errors: list[str] = []
    seen: dict[str, Path] = {}
    for category in _CATEGORIES:
        folder = rules_dir / category
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.yaml")):
            file_errors: list[str] = []
            try:
                with path.open(encoding="utf-8") as f:
                    raw = yaml.safe_load(f)
            except yaml.YAMLError as exc:
                errors.append(f"{path}: YAML không đọc được: {exc}")
                continue
            if not isinstance(raw, dict):
                errors.append(f"{path}: file phải là một mapping")
                continue
            try:
                rule = Rule.model_validate(_nfc_deep(raw))
            except ValidationError as exc:
                errors.extend(f"{path}: {m}" for m in _format_validation_error(exc))
                continue
            if rule.id != path.stem:
                file_errors.append(f"id: {rule.id!r} khác tên file {path.stem!r}")
            if rule.category != category:
                file_errors.append(f"category: {rule.category!r} khác thư mục {category!r}")
            if rule.id in seen:
                file_errors.append(f"id: {rule.id!r} trùng với {seen[rule.id]}")
            file_errors += _check_codes(rule, codes)
            if file_errors:
                errors.extend(f"{path}: {m}" for m in file_errors)
                continue
            seen[rule.id] = path
            rules.append(rule)
    return rules, errors


def load_rules(rules_dir: Path, codes: Codes) -> list[Rule]:
    """Đọc `illegal/*.yaml`, `unfavorable/*.yaml`. Gom lỗi mọi file rồi ném một `RuleLoadError`."""
    rules, errors = collect_rules(rules_dir, codes)
    if errors:
        raise RuleLoadError(rules_dir, errors)
    return rules
