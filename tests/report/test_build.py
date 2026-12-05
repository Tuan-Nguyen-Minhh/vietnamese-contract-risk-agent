"""Test `build_report` + `render_markdown` (spec agent §13, README §3; plan Task 17).

Sắp xếp Sai luật theo thứ tự clause; Bất lợi nhóm theo bên (bên `is_user` trước,
rồi thứ tự `parties`; trong nhóm `medium` trước `low`, rồi thứ tự clause; finding
có nhiều bên ở nhóm "cả hai bên" cuối). Dòng miễn trừ luôn có; finding `critical`
kèm dòng "Nên hỏi ý kiến luật sư trước khi ký hoặc sửa điều khoản này."
"""

from __future__ import annotations

from datetime import date

from src.domain.types import Assumption, LegalRef, Metadata, Party
from src.report.build import build_report
from src.report.render_md import render_markdown
from src.report.schema import DISCLAIMER, Finding

SIGNED_DATE = date(2026, 3, 15)

PARTIES = [
    Party(id="p1", name="Công ty Bên bán", role_code="ben_ban", is_user=False),
    Party(id="p2", name="Công ty Bên mua", role_code="ben_mua", is_user=True),
    Party(id="p3", name="Công ty Bên thứ ba", role_code="ben_ban", is_user=False),
]


def _metadata() -> Metadata:
    return Metadata(
        contract_type="mua_ban_hang_hoa",
        contract_type_label="Mua bán hàng hóa",
        title="Hợp đồng mua bán hàng hóa",
        signed_date=SIGNED_DATE,
        value=None,
        parties=list(PARTIES),
        user_party="ben_mua",
    )


def _illegal(id: str, clause_id: str, title: str) -> Finding:
    return Finding(
        id=id,
        category="illegal",
        group="L2",
        severity="critical",
        title=title,
        clause_id=clause_id,
        location=f"Điều {clause_id[1:]}",
        quote="nội dung trích dẫn",
        legal_basis=[LegalRef(law="01/2026/TEST", article="2", label="Điều 2 Luật thử nghiệm")],
        disadvantaged_parties=[],
        explanation="Sai luật.",
        suggestion="Sửa lại.",
        confidence="high",
        source="llm",
    )


def _unfavorable(
    id: str,
    *,
    clause_id: str | None,
    parties: list[str],
    severity: str = "medium",
    title: str = "Điểm bất lợi",
    group: str = "B1",
) -> Finding:
    return Finding(
        id=id,
        category="unfavorable",
        group=group,  # type: ignore[arg-type]
        severity=severity,  # type: ignore[arg-type]
        title=title,
        clause_id=clause_id,
        location="Điều 1",
        quote="nội dung trích dẫn",
        legal_basis=[],
        disadvantaged_parties=parties,
        explanation="Bất lợi.",
        suggestion="Cân nhắc lại.",
        confidence="medium",
        source="llm",
    )


def _build(findings: list[Finding]) -> object:
    return build_report(
        version=1,
        metadata=_metadata(),
        assumptions=[],
        findings=findings,
        incomplete_reasons=[],
    )


# ---------------------------------------------------------------------------
# Sắp xếp
# ---------------------------------------------------------------------------


def test_illegal_sorted_by_clause_order() -> None:
    findings = [
        _illegal("f1", "c10", "Điều khoản 10"),
        _illegal("f2", "c2", "Điều khoản 2"),
        _illegal("f3", "c1", "Điều khoản 1"),
    ]
    report = build_report(
        version=1, metadata=_metadata(), assumptions=[], findings=findings, incomplete_reasons=[]
    )
    ordered = [f.id for f in report.findings if f.category == "illegal"]
    assert ordered == ["f3", "f2", "f1"]


def test_illegal_come_before_unfavorable() -> None:
    findings = [
        _unfavorable("u1", clause_id="c1", parties=["p2"]),
        _illegal("i1", "c1", "Sai luật"),
    ]
    report = build_report(
        version=1, metadata=_metadata(), assumptions=[], findings=findings, incomplete_reasons=[]
    )
    categories = [f.category for f in report.findings]
    assert categories == ["illegal", "unfavorable"]


def test_user_party_group_comes_first_in_unfavorable() -> None:
    findings = [
        _unfavorable("u_p1", clause_id="c1", parties=["p1"], title="bên bán"),
        _unfavorable("u_p2", clause_id="c2", parties=["p2"], title="bên mua"),
        _unfavorable("u_p3", clause_id="c3", parties=["p3"], title="bên thứ ba"),
    ]
    report = build_report(
        version=1, metadata=_metadata(), assumptions=[], findings=findings, incomplete_reasons=[]
    )
    ordered = [f.id for f in report.findings]
    # bên is_user (p2) trước, rồi theo thứ tự parties (p1, p3)
    assert ordered == ["u_p2", "u_p1", "u_p3"]


def test_multi_party_finding_goes_to_last_group() -> None:
    findings = [
        _unfavorable("u_multi", clause_id="c1", parties=["p1", "p2"], title="cả hai bên"),
        _unfavorable("u_p2", clause_id="c9", parties=["p2"], title="bên mua"),
    ]
    report = build_report(
        version=1, metadata=_metadata(), assumptions=[], findings=findings, incomplete_reasons=[]
    )
    ordered = [f.id for f in report.findings]
    assert ordered == ["u_p2", "u_multi"]


def test_within_group_medium_before_low_then_clause_order() -> None:
    findings = [
        _unfavorable("u_low_c1", clause_id="c1", parties=["p2"], severity="low"),
        _unfavorable("u_med_c9", clause_id="c9", parties=["p2"], severity="medium"),
        _unfavorable("u_med_c2", clause_id="c2", parties=["p2"], severity="medium"),
    ]
    report = build_report(
        version=1, metadata=_metadata(), assumptions=[], findings=findings, incomplete_reasons=[]
    )
    ordered = [f.id for f in report.findings]
    assert ordered == ["u_med_c2", "u_med_c9", "u_low_c1"]


# ---------------------------------------------------------------------------
# Report fields
# ---------------------------------------------------------------------------


def test_report_fields_and_disclaimer() -> None:
    assumptions = [
        Assumption(id="a1", field="signed_date", value="2026-03-15", text="tạm lấy ngày tải lên.")
    ]
    report = build_report(
        version=3,
        metadata=_metadata(),
        assumptions=assumptions,
        findings=[],
        incomplete_reasons=["batch_failed"],
    )
    assert report.version == 3
    assert report.assumptions == assumptions
    assert report.disclaimer == DISCLAIMER
    assert report.verified_on == SIGNED_DATE
    assert report.incomplete is True
    assert report.incomplete_reasons == ["batch_failed"]
    assert report.metadata.signed_date == SIGNED_DATE


def test_incomplete_false_when_no_reasons() -> None:
    report = build_report(
        version=1, metadata=_metadata(), assumptions=[], findings=[], incomplete_reasons=[]
    )
    assert report.incomplete is False
    assert report.incomplete_reasons == []


# ---------------------------------------------------------------------------
# render_markdown (README §3)
# ---------------------------------------------------------------------------


def test_markdown_contains_disclaimer() -> None:
    report = build_report(
        version=1, metadata=_metadata(), assumptions=[], findings=[], incomplete_reasons=[]
    )
    md = render_markdown(report)
    assert DISCLAIMER in md


def test_critical_finding_gets_lawyer_line_exactly_once_per_critical() -> None:
    findings = [
        _illegal("i1", "c1", "Sai luật 1"),
        _illegal("i2", "c2", "Sai luật 2"),
        _unfavorable("u1", clause_id="c3", parties=["p2"]),
    ]
    report = build_report(
        version=1, metadata=_metadata(), assumptions=[], findings=findings, incomplete_reasons=[]
    )
    md = render_markdown(report)
    n_critical = sum(1 for f in report.findings if f.severity == "critical")
    assert n_critical == 2
    assert md.count("Nên hỏi ý kiến luật sư trước khi ký hoặc sửa điều khoản này.") == n_critical
    # dòng miễn trừ không chứa câu "Nên hỏi ý kiến luật sư"
    assert DISCLAIMER in md


def test_markdown_layout_sections() -> None:
    findings = [
        _illegal("i1", "c1", "Sai luật"),
        _unfavorable("u1", clause_id="c2", parties=["p2"], title="Bất lợi cho bên mua"),
    ]
    report = build_report(
        version=1, metadata=_metadata(), assumptions=[], findings=findings, incomplete_reasons=[]
    )
    md = render_markdown(report)
    assert "# Báo cáo rà soát" in md
    assert "## Phần 1. Sai luật" in md
    assert "## Phần 2. Bất lợi" in md
    assert "Bất lợi cho" in md
    assert "Mua bán hàng hóa" in md
    assert SIGNED_DATE.strftime("%d/%m/%Y") in md
    # trích dẫn luật hiển thị
    assert "Điều 2 Luật thử nghiệm" in md


def test_user_party_group_labeled_as_yours() -> None:
    findings = [_unfavorable("u1", clause_id="c1", parties=["p2"])]
    report = build_report(
        version=1, metadata=_metadata(), assumptions=[], findings=findings, incomplete_reasons=[]
    )
    md = render_markdown(report)
    assert "vai trò của bạn" in md


def test_both_parties_group_label() -> None:
    findings = [_unfavorable("u1", clause_id="c1", parties=["p1", "p2"])]
    report = build_report(
        version=1, metadata=_metadata(), assumptions=[], findings=findings, incomplete_reasons=[]
    )
    md = render_markdown(report)
    assert "cả hai bên" in md


def test_markdown_user_party_group_before_other_party() -> None:
    findings = [
        _unfavorable("u_p1", clause_id="c1", parties=["p1"], title="bên bán trước"),
        _unfavorable("u_p2", clause_id="c2", parties=["p2"], title="bên mua sau"),
    ]
    report = build_report(
        version=1, metadata=_metadata(), assumptions=[], findings=findings, incomplete_reasons=[]
    )
    md = render_markdown(report)
    assert md.index("Công ty Bên mua") < md.index("Công ty Bên bán")
