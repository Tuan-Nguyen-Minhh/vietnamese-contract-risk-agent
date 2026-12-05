"""Kiểm thử kiểu miền, schema `Finding` và `Report` (spec §13)."""

import json
from datetime import date
from typing import Any

import pytest
from pydantic import ValidationError

from src.domain.types import (
    AgentStep,
    Assumption,
    Clause,
    ContentOrigin,
    IllegalGroup,
    LegalRef,
    Metadata,
    Party,
    RoleCode,
    RunKind,
    UnfavorableGroup,
)
from src.report.schema import Confidence, Finding, Report, Severity, Source

# Luật giả trong test, không phải luật thật (xem Global Constraints).
FAKE_LEGAL_BASIS = [LegalRef(law="01/2026/TEST", article="1", label="Điều 1")]

FINDING_KEYS = {
    "id",
    "category",
    "group",
    "severity",
    "title",
    "clause_id",
    "location",
    "quote",
    "legal_basis",
    "disadvantaged_parties",
    "explanation",
    "suggestion",
    "confidence",
    "source",
    "rule_id",
}

# Các mã domain cố định theo CLAUDE.md mục 6 và kế hoạch.
ROLE_CODES: list[str] = [
    "auto",
    "ben_ban",
    "ben_mua",
    "ben_cung_cap_dich_vu",
    "ben_su_dung_dich_vu",
    "nguoi_lao_dong",
    "nguoi_su_dung_lao_dong",
    "ben_cho_thue",
    "ben_thue",
]


def make_unfavorable(**overrides: Any) -> Finding:
    data: dict[str, Any] = {
        "id": "f1",
        "category": "unfavorable",
        "group": "B2",
        "severity": "medium",
        "title": "Mức phạt vi phạm quá cao",
        "clause_id": "c3",
        "location": "Điều 8, khoản 2",
        "quote": "mức phạt 30%",
        "legal_basis": [],
        "disadvantaged_parties": ["p1"],
        "explanation": "Mức phạt cao hơn mức thị trường.",
        "suggestion": "Hạ mức phạt xuống 10%.",
        "confidence": "medium",
        "source": "llm",
        "rule_id": None,
    }
    data.update(overrides)
    return Finding(**data)


def make_illegal(**overrides: Any) -> Finding:
    data: dict[str, Any] = {
        "id": "f1",
        "category": "illegal",
        "group": "L1",
        "severity": "critical",
        "title": "Điều khoản trái luật",
        "clause_id": "c2",
        "location": "Điều 5",
        "quote": "điều khoản trái luật",
        "legal_basis": [basis.model_dump() for basis in FAKE_LEGAL_BASIS],
        "disadvantaged_parties": [],
        "explanation": "Trái quy định bắt buộc.",
        "suggestion": "Sửa lại điều khoản.",
        "confidence": "high",
        "source": "llm",
        "rule_id": None,
    }
    data.update(overrides)
    return Finding(**data)


def make_metadata() -> Metadata:
    return Metadata(
        contract_type="mua_ban_hang_hoa",
        contract_type_label="Mua bán hàng hóa",
        title="Hợp đồng mua bán hàng hóa",
        signed_date=date(2026, 1, 15),
        value="100.000.000 đ",
        parties=[
            Party(id="p1", name="Bên mua", role_code="ben_mua", is_user=True),
            Party(id="p2", name="Bên bán", role_code="ben_ban", is_user=False),
        ],
        user_party="ben_mua",
    )


# ---------- Kiểu miền (src/domain/types.py) ----------


def test_role_codes_accept_all_domain_codes() -> None:
    for code in ROLE_CODES:
        party = Party(id="p1", name="Bên", role_code=code, is_user=False)  # type: ignore[arg-type]
        assert party.role_code == code


def test_role_code_rejects_unknown() -> None:
    with pytest.raises(ValidationError):
        Party(id="p1", name="Bên", role_code="ben_khong_ton_tai", is_user=False)  # type: ignore[arg-type]


def test_clause_fields() -> None:
    clause = Clause(id="c1", label="Điều 1", heading=None, text="Nội dung", start=0, end=8)
    assert clause.text == "Nội dung"
    assert clause.heading is None


def test_metadata_defaults_and_date() -> None:
    metadata = make_metadata()
    assert metadata.user_party_guessed is False
    assert metadata.signed_date == date(2026, 1, 15)
    assert metadata.value == "100.000.000 đ"
    assert metadata.parties[0].role_code == "ben_mua"
    assert metadata.parties[0].is_user is True


def test_assumption_defaults() -> None:
    assumption = Assumption(
        id="a1", field="signed_date", value="2026-01-15", text="Thiếu ngày ký, lấy ngày upload."
    )
    assert assumption.editable is True
    assert assumption.field == "signed_date"


def test_assumption_rejects_unknown_field() -> None:
    with pytest.raises(ValidationError):
        Assumption(id="a1", field="khac", value="x", text="y")  # type: ignore[arg-type]


def test_legal_ref_fields() -> None:
    ref = LegalRef(law="01/2026/TEST", article="301", label="Điều 301")
    assert ref.law == "01/2026/TEST"
    assert ref.article == "301"


def test_domain_literal_aliases_exist() -> None:
    agent_steps: list[AgentStep] = ["B1", "B2", "B3", "B4", "B5", "QA"]
    illegal_groups: list[IllegalGroup] = ["L1", "L2", "L3", "L4", "L5"]
    unfavorable_groups: list[UnfavorableGroup] = ["B1", "B2", "B3", "B4", "B5"]
    run_kinds: list[RunKind] = ["initial", "followup", "rerun"]
    content_origins: list[ContentOrigin] = ["sample", "upload"]
    role_codes: list[RoleCode] = list(ROLE_CODES)  # type: ignore[arg-type]
    assert len(agent_steps) == 6
    assert len(illegal_groups) == 5
    assert len(unfavorable_groups) == 5
    assert run_kinds == ["initial", "followup", "rerun"]
    assert content_origins == ["sample", "upload"]
    assert len(role_codes) == 9


# ---------- Finding: trường hợp hợp lệ ----------


def test_valid_unfavorable_finding_has_exactly_15_keys_json() -> None:
    finding = make_unfavorable()
    dumped = finding.model_dump(mode="json")
    assert set(dumped) == FINDING_KEYS
    assert len(dumped) == 15
    json.dumps(dumped)  # phải serialize được sang JSON


def test_valid_illegal_finding() -> None:
    finding = make_illegal()
    assert finding.category == "illegal"
    assert finding.severity == "critical"
    assert finding.legal_basis == FAKE_LEGAL_BASIS
    assert finding.disadvantaged_parties == []


def test_unfavorable_checklist_without_quote_and_clause_is_valid() -> None:
    finding = make_unfavorable(
        source="checklist",
        quote=None,
        clause_id=None,
        location="Toàn hợp đồng",
        rule_id=None,
    )
    assert finding.source == "checklist"
    assert finding.quote is None
    assert finding.clause_id is None
    assert finding.location == "Toàn hợp đồng"
    dumped = finding.model_dump(mode="json")
    assert set(dumped) == FINDING_KEYS


def test_unfavorable_low_severity_is_valid() -> None:
    assert make_unfavorable(severity="low").severity == "low"


def test_rule_source_with_rule_id_is_valid() -> None:
    finding = make_unfavorable(source="rule", rule_id="L4.penalty_cap", confidence="high")
    assert finding.source == "rule"
    assert finding.rule_id == "L4.penalty_cap"


# ---------- Finding: ràng buộc chéo trường phải ném ValidationError ----------


@pytest.mark.parametrize(
    "overrides",
    [
        # category ↔ group phụ thuộc nhau
        {"category": "illegal", "group": "B1"},
        {"category": "unfavorable", "group": "L2"},
        # illegal luôn critical; unfavorable chỉ medium/low
        {"category": "illegal", "severity": "medium"},
        {"category": "unfavorable", "severity": "critical"},
        # illegal bắt buộc legal_basis không rỗng
        {"category": "illegal", "legal_basis": []},
        # illegal rỗng disadvantaged_parties; unfavorable không được rỗng
        {"category": "illegal", "disadvantaged_parties": ["p1"]},
        {"category": "unfavorable", "disadvantaged_parties": []},
        # quote null chỉ khi source=checklist
        {"quote": None, "source": "llm"},
        # source=rule bắt buộc rule_id
        {"source": "rule", "rule_id": None},
    ],
)
def test_cross_field_constraints_raise_validation_error(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        make_unfavorable(**overrides)


def test_illegal_without_legal_basis_raises() -> None:
    with pytest.raises(ValidationError):
        make_illegal(legal_basis=[])


def test_illegal_with_disadvantaged_parties_raises() -> None:
    with pytest.raises(ValidationError):
        make_illegal(disadvantaged_parties=["p1"])


def test_illegal_with_unfavorable_group_raises() -> None:
    with pytest.raises(ValidationError):
        make_illegal(group="B1")


def test_illegal_with_medium_severity_raises() -> None:
    with pytest.raises(ValidationError):
        make_illegal(severity="medium")


def test_unfavorable_with_critical_severity_raises() -> None:
    with pytest.raises(ValidationError):
        make_unfavorable(severity="critical")


def test_unfavorable_with_illegal_group_raises() -> None:
    with pytest.raises(ValidationError):
        make_unfavorable(group="L2")


def test_quote_none_with_non_checklist_source_raises() -> None:
    with pytest.raises(ValidationError):
        make_unfavorable(quote=None, source="llm")


def test_rule_source_without_rule_id_raises() -> None:
    with pytest.raises(ValidationError):
        make_unfavorable(source="rule", rule_id=None)


def test_invalid_severity_value_raises() -> None:
    with pytest.raises(ValidationError):
        make_unfavorable(severity="high")  # type: ignore[arg-type]


def test_invalid_category_value_raises() -> None:
    with pytest.raises(ValidationError):
        make_unfavorable(category="khac")  # type: ignore[arg-type]


def test_invalid_source_value_raises() -> None:
    with pytest.raises(ValidationError):
        make_unfavorable(source="khac")  # type: ignore[arg-type]


def test_invalid_confidence_value_raises() -> None:
    with pytest.raises(ValidationError):
        make_unfavorable(confidence="certain")  # type: ignore[arg-type]


def test_literal_aliases_severity_confidence_source() -> None:
    severities: list[Severity] = ["critical", "medium", "low"]
    confidences: list[Confidence] = ["high", "medium", "low"]
    sources: list[Source] = ["rule", "checklist", "llm"]
    assert len(severities) == 3
    assert len(confidences) == 3
    assert len(sources) == 3


# ---------- Report ----------


def test_report_construction() -> None:
    finding = make_unfavorable()
    report = Report(
        version=1,
        metadata=make_metadata(),
        assumptions=[
            Assumption(id="a1", field="signed_date", value="2026-01-15", text="Thiếu ngày ký.")
        ],
        findings=[finding],
        incomplete=False,
        incomplete_reasons=[],
        disclaimer="Báo cáo mang tính tham khảo, không thay thế tư vấn của luật sư.",
        verified_on=date(2026, 1, 15),
    )
    assert report.version == 1
    assert report.findings == [finding]
    assert report.incomplete is False
    assert report.incomplete_reasons == []
    assert report.verified_on == report.metadata.signed_date
    dumped = report.model_dump(mode="json")
    json.dumps(dumped)
    assert dumped["metadata"]["signed_date"] == "2026-01-15"
