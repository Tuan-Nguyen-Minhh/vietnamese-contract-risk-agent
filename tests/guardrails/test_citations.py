"""Test guardrail B5 `check_findings` (spec agent §7.5, §16; plan agent Task 17).

Hàm thuần, không gọi LLM, không I/O. Đúng 6 kiểm tra theo thứ tự:
`schema`, `quote`, `legal_basis`, `parties`, `duplicate`, `overlap_illegal`.
"""

from __future__ import annotations

import unicodedata
from datetime import date

from src.agent.context import Fallback
from src.domain.types import Clause, LegalRef
from src.guardrails.citations import Decision, check_findings
from src.report.schema import Finding
from src.retrieval.store import Article

SIGNED_DATE = date(2026, 3, 15)
LAW = "01/2026/TEST"

CLAUSE_TEXT = "Khi giao hàng chậm, Bên bán phạt 15% giá trị hợp đồng."
QUOTE = "Bên bán phạt 15% giá trị hợp đồng"

CLAUSE = Clause(
    id="c1",
    label="Điều 1",
    heading=None,
    text=CLAUSE_TEXT,
    start=0,
    end=len(CLAUSE_TEXT),
)
CLAUSES = {"c1": CLAUSE}

PARTY_IDS = {"p1", "p2"}


def _article(
    *,
    law: str = LAW,
    article: str = "2",
    effective_from: date = date(2026, 1, 1),
    effective_to: date | None = None,
) -> Article:
    return Article(
        law=law,
        article=article,
        label=f"Điều {article} Luật thử nghiệm {law}",
        title="Điều thử nghiệm",
        text="Nội dung điều luật thử nghiệm.",
        effective_from=effective_from,
        effective_to=effective_to,
    )


PROVENANCE: dict[tuple[str, str], Article] = {(LAW, "2"): _article()}


def _illegal(
    *,
    id: str = "f1",
    quote: str | None = QUOTE,
    clause_id: str | None = "c1",
    group: str = "L2",
    source: str = "llm",
    legal_basis: list[LegalRef] | None = None,
    confidence: str = "medium",
) -> Finding:
    return Finding(
        id=id,
        category="illegal",
        group=group,  # type: ignore[arg-type]
        severity="critical",
        title="Mức phạt vượt trần",
        clause_id=clause_id,
        location="Điều 1",
        quote=quote,
        legal_basis=(
            [LegalRef(law=LAW, article="2", label="Điều 2 Luật thử nghiệm")]
            if legal_basis is None
            else legal_basis
        ),
        disadvantaged_parties=[],
        explanation="Mức phạt vượt trần luật định.",
        suggestion="Hạ mức phạt.",
        confidence=confidence,  # type: ignore[arg-type]
        source=source,  # type: ignore[arg-type]
        rule_id="R1" if source == "rule" else None,
    )


def _unfavorable(
    *,
    id: str = "f2",
    quote: str | None = QUOTE,
    clause_id: str | None = "c1",
    group: str = "B1",
    source: str = "llm",
    disadvantaged_parties: list[str] | None = None,
) -> Finding:
    return Finding(
        id=id,
        category="unfavorable",
        group=group,  # type: ignore[arg-type]
        severity="medium",
        title="Điều khoản bất lợi",
        clause_id=clause_id,
        location="Điều 1",
        quote=quote,
        legal_basis=[],
        disadvantaged_parties=["p1"] if disadvantaged_parties is None else disadvantaged_parties,
        explanation="Bên mua chịu thiệt.",
        suggestion="Cân nhắc lại.",
        confidence="medium",
        source=source,  # type: ignore[arg-type]
        rule_id="R1" if source == "rule" else None,
    )


def _check(findings: list[Finding], fallbacks: dict[str, Fallback] | None = None) -> list[Decision]:
    return check_findings(
        findings,
        clauses=CLAUSES,
        signed_date=SIGNED_DATE,
        provenance=PROVENANCE,
        party_ids=PARTY_IDS,
        fallbacks=fallbacks or {},
    )


# ---------------------------------------------------------------------------
# Kiểm tra 2: quote khớp nguyên văn (sau NFC, gộp khoảng trắng, thống nhất dấu nháy)
# ---------------------------------------------------------------------------


def test_quote_off_by_one_character_is_retracted() -> None:
    finding = _illegal(quote=QUOTE + "!")  # lệch một ký tự
    (decision,) = _check([finding])
    assert decision.action == "retract"
    assert decision.check == "quote"
    assert decision.finding_id == "f1"
    assert decision.reason == "Trích dẫn không khớp nguyên văn hợp đồng"


def test_quote_nfd_against_nfc_clause_is_kept() -> None:
    nfd_quote = unicodedata.normalize("NFD", QUOTE)
    assert nfd_quote != QUOTE  # cùng chữ nhưng dạng tổ hợp
    finding = _illegal(quote=nfd_quote)
    (decision,) = _check([finding])
    assert decision.action == "keep"


def test_quote_with_collapsed_whitespace_and_curly_quotes_is_kept() -> None:
    messy = "Bên bán   phạt\n15% giá trị hợp đồng"
    finding = _illegal(quote=messy)
    (decision,) = _check([finding])
    assert decision.action == "keep"


def test_quote_on_unknown_clause_is_retracted() -> None:
    finding = _illegal(clause_id="c999")
    (decision,) = _check([finding])
    assert decision.action == "retract"
    assert decision.check == "quote"


# ---------------------------------------------------------------------------
# Kiểm tra 3: căn cứ pháp lý (chỉ finding Sai luật)
# ---------------------------------------------------------------------------


def test_legal_basis_not_in_provenance_downgrades_when_fallback_exists() -> None:
    finding = _illegal(legal_basis=[LegalRef(law=LAW, article="99", label="Điều 99")])
    fallbacks = {"f1": Fallback(group="B1", disadvantaged_parties=["p1"], severity="medium")}
    (decision,) = _check([finding], fallbacks)
    assert decision.action == "downgrade"
    assert decision.check == "legal_basis"
    assert decision.reason == "Không tìm được căn cứ còn hiệu lực"


def test_legal_basis_not_in_provenance_retracts_without_fallback() -> None:
    finding = _illegal(legal_basis=[LegalRef(law=LAW, article="99", label="Điều 99")])
    (decision,) = _check([finding])
    assert decision.action == "retract"
    assert decision.check == "legal_basis"
    assert decision.reason == "Không tìm được căn cứ còn hiệu lực"


def test_legal_basis_provenance_keys_are_normalized() -> None:
    finding = _illegal(
        legal_basis=[LegalRef(law=f"  {LAW.lower()} ", article="Điều 2", label="Điều 2")]
    )
    (decision,) = _check([finding])
    assert decision.action == "keep"


def test_legal_basis_expired_at_signed_date_downgrades_or_retracts() -> None:
    expired_provenance = {
        (LAW, "2"): _article(effective_to=date(2026, 3, 14))  # effective_to < signed_date
    }
    finding = _illegal()
    decisions = check_findings(
        [finding],
        clauses=CLAUSES,
        signed_date=SIGNED_DATE,
        provenance=expired_provenance,
        party_ids=PARTY_IDS,
        fallbacks={"f1": Fallback(group="B1", disadvantaged_parties=["p1"], severity="low")},
    )
    assert decisions[0].action == "downgrade"
    assert decisions[0].check == "legal_basis"

    decisions = check_findings(
        [finding],
        clauses=CLAUSES,
        signed_date=SIGNED_DATE,
        provenance=expired_provenance,
        party_ids=PARTY_IDS,
        fallbacks={},
    )
    assert decisions[0].action == "retract"
    assert decisions[0].check == "legal_basis"


def test_legal_basis_effective_from_after_signed_date_is_invalid() -> None:
    provenance = {(LAW, "2"): _article(effective_from=date(2026, 4, 1))}
    finding = _illegal()
    (decision,) = check_findings(
        [finding],
        clauses=CLAUSES,
        signed_date=SIGNED_DATE,
        provenance=provenance,
        party_ids=PARTY_IDS,
        fallbacks={},
    )
    assert decision.action == "retract"
    assert decision.check == "legal_basis"


def test_legal_basis_effective_to_on_signed_date_is_valid() -> None:
    provenance = {(LAW, "2"): _article(effective_to=SIGNED_DATE)}
    finding = _illegal()
    (decision,) = check_findings(
        [finding],
        clauses=CLAUSES,
        signed_date=SIGNED_DATE,
        provenance=provenance,
        party_ids=PARTY_IDS,
        fallbacks={},
    )
    assert decision.action == "keep"


# ---------------------------------------------------------------------------
# Kiểm tra 4: disadvantaged_parties là id bên có thật
# ---------------------------------------------------------------------------


def test_disadvantaged_party_unknown_id_is_retracted() -> None:
    finding = _unfavorable(disadvantaged_parties=["p9"])
    (decision,) = _check([finding])
    assert decision.action == "retract"
    assert decision.check == "parties"
    assert decision.reason == "Bên chịu thiệt không có trong hợp đồng"


def test_disadvantaged_parties_mixed_known_and_unknown_is_retracted() -> None:
    finding = _unfavorable(disadvantaged_parties=["p1", "p9"])
    (decision,) = _check([finding])
    assert decision.action == "retract"
    assert decision.check == "parties"


# ---------------------------------------------------------------------------
# Kiểm tra 5: trùng lặp (cùng clause_id, category, group; rule > checklist > llm)
# ---------------------------------------------------------------------------


def test_duplicate_same_clause_category_group_keeps_rule_over_llm() -> None:
    rule = _illegal(id="f_rule", source="rule")
    llm = _illegal(id="f_llm", source="llm")
    decisions = _check([llm, rule])  # llm đứng trước vẫn phải bị rút
    by_id = {d.finding_id: d for d in decisions}
    assert by_id["f_rule"].action == "keep"
    assert by_id["f_llm"].action == "retract"
    assert by_id["f_llm"].check == "duplicate"
    assert by_id["f_llm"].reason == "Trùng với một mục khác"


def test_duplicate_checklist_outranks_llm() -> None:
    checklist = _unfavorable(id="f_checklist", source="checklist", quote=None)
    llm = _unfavorable(id="f_llm", source="llm")
    decisions = _check([llm, checklist])
    by_id = {d.finding_id: d for d in decisions}
    assert by_id["f_checklist"].action == "keep"
    assert by_id["f_llm"].action == "retract"
    assert by_id["f_llm"].check == "duplicate"


def test_different_group_is_not_duplicate() -> None:
    a = _unfavorable(id="f1", group="B1")
    b = _unfavorable(id="f2", group="B3")
    decisions = _check([a, b])
    assert all(d.action == "keep" for d in decisions)


def test_different_clause_is_not_duplicate() -> None:
    other_text = "Bên mua thanh toán trong 30 ngày."
    other = Clause(
        id="c2", label="Điều 2", heading=None, text=other_text, start=0, end=len(other_text)
    )
    a = _unfavorable(id="f1", clause_id="c1", quote=QUOTE)
    b = _unfavorable(id="f2", clause_id="c2", quote=other_text)
    decisions = check_findings(
        [a, b],
        clauses={**CLAUSES, "c2": other},
        signed_date=SIGNED_DATE,
        provenance=PROVENANCE,
        party_ids=PARTY_IDS,
        fallbacks={},
    )
    assert all(d.action == "keep" for d in decisions)


# ---------------------------------------------------------------------------
# Kiểm tra 6: Bất lợi trùng quote finding Sai luật trên cùng điều khoản
# ---------------------------------------------------------------------------


def test_unfavorable_quote_overlapping_illegal_on_same_clause_is_retracted() -> None:
    illegal = _illegal(id="f_illegal")
    unfavorable = _unfavorable(id="f_unfavorable", quote=QUOTE, group="B1")
    decisions = _check([illegal, unfavorable])
    by_id = {d.finding_id: d for d in decisions}
    assert by_id["f_illegal"].action == "keep"
    assert by_id["f_unfavorable"].action == "retract"
    assert by_id["f_unfavorable"].check == "overlap_illegal"
    assert by_id["f_unfavorable"].reason == "Đã nêu trong phần Sai luật"


def test_unfavorable_same_quote_different_clause_is_not_overlap() -> None:
    illegal = _illegal(id="f_illegal", clause_id="c1")
    other_text = QUOTE
    other = Clause(
        id="c2", label="Điều 2", heading=None, text=other_text, start=0, end=len(other_text)
    )
    unfavorable = _unfavorable(id="f_unfavorable", clause_id="c2", quote=QUOTE)
    decisions = check_findings(
        [illegal, unfavorable],
        clauses={**CLAUSES, "c2": other},
        signed_date=SIGNED_DATE,
        provenance=PROVENANCE,
        party_ids=PARTY_IDS,
        fallbacks={},
    )
    by_id = {d.finding_id: d for d in decisions}
    assert by_id["f_unfavorable"].action == "keep"


# ---------------------------------------------------------------------------
# Thứ tự kiểm tra + mặc định keep
# ---------------------------------------------------------------------------


def test_checks_run_in_order_quote_before_legal_basis() -> None:
    finding = _illegal(quote="không khớp", legal_basis=[LegalRef(law=LAW, article="99", label="x")])
    (decision,) = _check([finding])
    assert decision.check == "quote"


def test_clean_finding_is_kept() -> None:
    (decision,) = _check([_illegal()])
    assert decision == Decision(finding_id="f1", action="keep", check="ok", reason="")
