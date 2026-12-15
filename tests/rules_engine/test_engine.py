"""Test `YamlRulesEngine` và `run_case` (plan quy tắc Task 6)."""

from __future__ import annotations

import asyncio
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import yaml

from src.domain.codes import load_codes
from src.domain.types import Clause
from src.rules_engine.engine import YamlRulesEngine, run_case
from src.rules_engine.loader import RuleLoadError
from src.rules_engine.models import Fact, FactSet, Rule, RuleHit

SAMPLE = Path(__file__).parent.parent / "fixtures" / "rules_engine" / "sample_rules"
DAY = date(2026, 12, 1)
CODES = load_codes()


def clause(cid: str, text: str, label: str | None = None) -> Clause:
    return Clause(id=cid, label=label or cid, heading=None, text=text, start=0, end=len(text))


def sample_engine() -> YamlRulesEngine:
    return YamlRulesEngine.load(SAMPLE, CODES)


def rule_by_id(engine: YamlRulesEngine, rule_id: str) -> Rule:
    return next(r for r in engine.rules if r.id == rule_id)


def go(
    engine: YamlRulesEngine,
    clauses: list[Clause],
    *,
    topics: dict[str, list[str]] | None = None,
    contract_type: str = "mua_ban_hang_hoa",
    on_date: date = DAY,
    category: str = "illegal",
    facts: FactSet | None = None,
) -> list[RuleHit]:
    tp = topics if topics is not None else {c.id: ["phat_vi_pham"] for c in clauses}
    if facts is None:
        prep = engine.prepare_facts(clauses, tp, contract_type, on_date)
        facts = engine.accept_llm_facts(prep, clauses, [])
    return asyncio.run(
        engine.run(clauses, tp, contract_type, on_date, category, facts)  # type: ignore[arg-type]
    )


def make_rule(**over: Any) -> Rule:
    data: dict[str, Any] = {
        "id": "R-1",
        "category": "unfavorable",
        "group": "B1",
        "title": "Tiêu đề",
        "contract_types": ["all"],
        "topics": ["any"],
        "severity": "medium",
        "confidence": "high",
        "basis_kind": "none",
        "effective_from": date(2000, 1, 1),
        "params": {},
        "facts": {"p": {"kind": "percent", "near": ["phạt"]}},
        "condition": "p.value > 8",
        "explanation": "e {p.value}",
        "suggestion": "s",
        "tests": [
            {"text": "phạt 9%", "topics": ["thanh_toan"], "expect": {"hit": True}},
            {"text": "phạt 1%", "topics": ["thanh_toan"], "expect": {"hit": False}},
        ],
    }
    data.update(over)
    return Rule.model_validate(data)


# ---------------------------------------------------------------------------
# Ví dụ spec §8.1
# ---------------------------------------------------------------------------


def test_penalty_cap_hit() -> None:
    c = clause("c1", "Bên vi phạm nghĩa vụ giao hàng phải chịu phạt 15% giá trị hợp đồng.")
    hits = go(sample_engine(), [c])
    assert len(hits) == 1
    h = hits[0]
    assert h.rule_id == "TM-301-PENALTY-CAP"
    assert h.clause_id == "c1"
    assert h.category == "illegal"
    assert h.group == "L1"
    assert h.severity == "critical"
    assert h.confidence == "high"
    assert h.extracted_by == "code"
    assert h.basis_kind == "mandatory"
    assert h.measured == {"penalty_rate": "15%"}
    assert c.text[h.quote_start : h.quote_end] == "15%"
    assert "15%" in h.explanation and "8%" in h.explanation
    assert "8%" in h.suggestion
    assert h.title == "Mức phạt vượt trần luật định"
    assert h.description == h.title
    assert h.legal_basis == [("36/2005/QH11", "301")]
    assert h.disadvantaged_role is None


def test_two_levels_gives_one_hit_on_second() -> None:
    c = clause("c1", "Phạt 5% nếu giao chậm, 12% nếu giao sai hàng.")
    hits = go(sample_engine(), [c])
    assert len(hits) == 1
    assert hits[0].measured["penalty_rate"] == "12%"
    assert c.text[hits[0].quote_start : hits[0].quote_end] == "12%"


def test_two_violations_in_clause_still_one_hit_first_wins() -> None:
    c = clause("c1", "Phạt 15% nếu giao chậm, 20% nếu giao sai hàng.")
    hits = go(sample_engine(), [c])
    assert [h.measured["penalty_rate"] for h in hits] == ["15%"]


def test_one_hit_per_clause_across_clauses() -> None:
    cs = [
        clause("c1", "Phạt 15% giá trị."),
        clause("c2", "Phạt 3% giá trị."),
        clause("c3", "Phạt 9% giá trị."),
    ]
    hits = go(sample_engine(), cs)
    assert [h.clause_id for h in hits] == ["c1", "c3"]


def test_category_filter() -> None:
    c = clause("c1", "Phạt 15% giá trị hợp đồng.")
    assert go(sample_engine(), [c], category="unfavorable") == []


def test_date_window_inclusive() -> None:
    c = clause("c1", "Phạt 15% giá trị hợp đồng.")
    eng = sample_engine()
    assert go(eng, [c], on_date=date(2028, 1, 1)) == []
    assert len(go(eng, [c], on_date=date(2027, 12, 31))) == 1
    assert len(go(eng, [c], on_date=date(2006, 1, 1))) == 1
    assert go(eng, [c], on_date=date(2005, 12, 31)) == []


def test_contract_type_filter() -> None:
    c = clause("c1", "Phạt 15% giá trị hợp đồng.")
    assert go(sample_engine(), [c], contract_type="lao_dong") == []


def test_contract_type_all_matches() -> None:
    eng = YamlRulesEngine.from_rules([make_rule(contract_types=["all"])])
    c = clause("c1", "phạt 9%")
    assert len(go(eng, [c], contract_type="vay", category="unfavorable")) == 1


def test_llm_fact_gives_medium_confidence_and_llm() -> None:
    c = clause("c1", "Phạt 15% giá trị hợp đồng.")
    eng = sample_engine()
    fact = Fact(
        rule_id="TM-301-PENALTY-CAP",
        name="penalty_rate",
        kind="percent",
        clause_id="c1",
        start=5,
        end=8,
        extracted_by="llm",
        value=Decimal(15),
        per="total",
    )
    facts = FactSet(items={"TM-301-PENALTY-CAP:penalty_rate": [fact]})
    hits = go(eng, [c], facts=facts)
    assert len(hits) == 1
    assert hits[0].confidence == "medium"
    assert hits[0].extracted_by == "llm"


def test_rule_confidence_medium_propagates() -> None:
    eng = YamlRulesEngine.from_rules([make_rule(confidence="medium")])
    hits = go(eng, [clause("c1", "phạt 9%")], category="unfavorable")
    assert hits[0].confidence == "medium"
    assert hits[0].extracted_by == "code"


def test_facts_filtered_to_clause_for_clause_scope() -> None:
    """Dữ kiện của c1 không được dùng để sinh hit ở c2."""
    eng = YamlRulesEngine.from_rules([make_rule()])
    cs = [clause("c1", "phạt 9%"), clause("c2", "không có số")]
    hits = go(eng, cs, category="unfavorable")
    assert [h.clause_id for h in hits] == ["c1"]


def test_topic_scope_respected() -> None:
    eng = sample_engine()
    c = clause("c1", "Phạt 15% giá trị hợp đồng.")
    assert go(eng, [c], topics={"c1": ["thanh_toan"]}) == []


# ---------------------------------------------------------------------------
# measured: định dạng hiển thị
# ---------------------------------------------------------------------------


def measured_of(fact_yaml: dict[str, Any], text: str, condition: str) -> dict[str, str]:
    rule = make_rule(facts={"x": fact_yaml}, condition=condition, explanation="e")
    eng = YamlRulesEngine.from_rules([rule])
    hits = go(eng, [clause("c1", text)], category="unfavorable")
    assert len(hits) == 1
    return hits[0].measured


@pytest.mark.parametrize(
    ("fact", "text", "condition", "expected"),
    [
        ({"kind": "percent"}, "mức 7,5% giá trị", "x.value > 0", "7,5%"),
        ({"kind": "percent"}, "lãi 0,05% mỗi ngày", "x.value > 0", "0,05%/ngày"),
        ({"kind": "percent"}, "lãi 1% mỗi tháng", "x.value > 0", "1%/tháng"),
        ({"kind": "percent"}, "lãi 12% mỗi năm", "x.value > 0", "12%/năm"),
        ({"kind": "money"}, "trả 5.310.000 đ", "x.amount > 0", "5.310.000 đ"),
        ({"kind": "duration"}, "trong 60 ngày", "x.value > 0", "60 ngày"),
        ({"kind": "duration"}, "trong 2 tuần", "x.value > 0", "2 tuần"),
        ({"kind": "duration"}, "trong 6 tháng", "x.value > 0", "6 tháng"),
        ({"kind": "duration"}, "trong 3 năm", "x.value > 0", "3 năm"),
        ({"kind": "duration"}, "trong 5 ngày làm việc", "x.value > 0", "5 ngày làm việc"),
        (
            {"kind": "amount_pair"},
            "500.000.000 đ (Bằng chữ: Năm mươi triệu đồng)",
            "x.digits != x.words",
            "500.000.000 đ / 50.000.000 đ",
        ),
        (
            {"kind": "phrase", "phrases": ["trong thời gian hợp lý"]},
            "thanh toán trong thời gian hợp lý",
            "x.matched != None",
            "trong thời gian hợp lý",
        ),
    ],
)
def test_measured_display(fact: dict[str, Any], text: str, condition: str, expected: str) -> None:
    assert measured_of(fact, text, condition) == {"x": expected}


# ---------------------------------------------------------------------------
# scope: contract
# ---------------------------------------------------------------------------


def wage_clauses(prob: str = "4.000.000 đ", off: str = "5.000.000 đ") -> list[Clause]:
    return [
        clause("c1", f"Lương thử việc là {prob} mỗi tháng.", label="Điều 3.1"),
        clause("c2", f"Lương chính thức là {off} mỗi tháng.", label="Điều 4.2"),
    ]


def test_mixed_scope_hit_on_anchor_clause_with_label_for_other() -> None:
    eng = sample_engine()
    cs = wage_clauses()
    hits = go(
        eng,
        cs,
        topics={"c1": ["tien_luong"], "c2": ["tien_luong"]},
        contract_type="lao_dong",
        category="unfavorable",
    )
    assert len(hits) == 1
    h = hits[0]
    assert h.clause_id == "c1"
    assert h.measured == {"probation_wage": "4.000.000 đ", "official_wage": "Điều 4.2"}
    assert cs[0].text[h.quote_start : h.quote_end] == "4.000.000 đ"
    assert h.disadvantaged_role == "nguoi_lao_dong"
    assert h.basis_kind == "none"
    assert h.legal_basis == []


def test_mixed_scope_no_hit_when_condition_false() -> None:
    hits = go(
        sample_engine(),
        wage_clauses(prob="4.500.000 đ"),
        topics={"c1": ["tien_luong"], "c2": ["tien_luong"]},
        contract_type="lao_dong",
        category="unfavorable",
    )
    assert hits == []


def test_mixed_scope_explanation_uses_both_facts() -> None:
    hits = go(
        sample_engine(),
        wage_clauses(),
        topics={"c1": ["tien_luong"], "c2": ["tien_luong"]},
        contract_type="lao_dong",
        category="unfavorable",
    )
    assert "4.000.000" in hits[0].explanation and "5.000.000" in hits[0].explanation


CONTRACT_RULE: dict[str, Any] = {
    "facts": {
        "a": {"kind": "money", "scope": "contract", "near": ["thử việc"]},
        "b": {"kind": "money", "scope": "contract", "near": ["chính thức"]},
    },
    "condition": "a.amount < b.amount",
    "anchor": "b",
}


def test_pure_contract_scope_anchor_clause_gets_hit() -> None:
    eng = YamlRulesEngine.from_rules([make_rule(**CONTRACT_RULE)])
    cs = wage_clauses()
    hits = go(eng, cs, category="unfavorable")
    assert len(hits) == 1
    assert hits[0].clause_id == "c2"
    assert hits[0].measured == {"a": "Điều 3.1", "b": "5.000.000 đ"}


def test_contract_scope_skips_same_span_combo() -> None:
    """Hai dữ kiện cùng nhìn một con số: tổ hợp (x, x) bị bỏ."""
    rule = make_rule(
        facts={
            "a": {"kind": "money", "scope": "contract"},
            "b": {"kind": "money", "scope": "contract"},
        },
        condition="a.amount == b.amount",
    )
    eng = YamlRulesEngine.from_rules([rule])
    assert go(eng, [clause("c1", "trả 1.000.000 đ")], category="unfavorable") == []
    two = [clause("c1", "trả 1.000.000 đ"), clause("c2", "cọc 1.000.000 đ")]
    hits = go(eng, two, category="unfavorable")
    # một hit cho mỗi điều khoản neo: (c1, c2) và (c2, c1)
    assert [h.clause_id for h in hits] == ["c1", "c2"]


def test_contract_scope_combo_cap_recorded_in_stats() -> None:
    rule = make_rule(
        facts={
            "a": {"kind": "money", "scope": "contract"},
            "b": {"kind": "money", "scope": "contract"},
        },
        condition="a.amount == b.amount + 5000",
    )
    eng = YamlRulesEngine.from_rules([rule])
    # 6 số: 30 tổ hợp (a, b) khác span, mỗi nhóm a có 5. Tổ hợp duy nhất đúng là (a6, b1), thứ 26.
    text = " ".join(f"{n}.000 đ" for n in range(1, 7))
    cs = [clause("c1", text)]
    tp = {"c1": ["thanh_toan"]}
    prep = eng.prepare_facts(cs, tp, "vay", DAY)
    facts = eng.accept_llm_facts(prep, cs, [])
    hits = asyncio.run(eng.run(cs, tp, "vay", DAY, "unfavorable", facts))
    assert hits == []
    assert facts.stats.truncated_rules == ["R-1"]


def test_contract_scope_no_truncation_flag_when_under_cap() -> None:
    eng = YamlRulesEngine.from_rules([make_rule(**CONTRACT_RULE)])
    cs = wage_clauses()
    tp = {c.id: ["thanh_toan"] for c in cs}
    prep = eng.prepare_facts(cs, tp, "vay", DAY)
    facts = eng.accept_llm_facts(prep, cs, [])
    asyncio.run(eng.run(cs, tp, "vay", DAY, "unfavorable", facts))
    assert facts.stats.truncated_rules == []


# ---------------------------------------------------------------------------
# load
# ---------------------------------------------------------------------------


def test_load_collects_condition_errors(tmp_path: Path) -> None:
    src = (SAMPLE / "illegal" / "TM-301-PENALTY-CAP.yaml").read_text(encoding="utf-8")
    raw = yaml.safe_load(src)
    raw["condition"] = "penalty_rate.value > params.khong_co"
    (tmp_path / "illegal").mkdir()
    (tmp_path / "illegal" / "TM-301-PENALTY-CAP.yaml").write_text(
        yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8"
    )
    with pytest.raises(RuleLoadError) as ei:
        YamlRulesEngine.load(tmp_path, CODES)
    assert any("TM-301-PENALTY-CAP.yaml" in e and "condition" in e for e in ei.value.errors)


def test_load_sample_rules() -> None:
    eng = sample_engine()
    assert {r.id for r in eng.rules} == {"TM-301-PENALTY-CAP", "TEST-PROBATION-WAGE-RATIO"}


# ---------------------------------------------------------------------------
# run_case
# ---------------------------------------------------------------------------


def test_run_case_single_text_defaults() -> None:
    eng = sample_engine()
    rule = rule_by_id(eng, "TM-301-PENALTY-CAP")
    case = rule.tests[0]
    hits = run_case(eng, rule, case)
    assert len(hits) == 1
    assert hits[0].measured == {"penalty_rate": "15%"}


def test_run_case_multi_clause_and_all_cases_of_sample_rules() -> None:
    eng = sample_engine()
    for rule in eng.rules:
        for case in rule.tests:
            hits = run_case(eng, rule, case)
            assert bool(hits) == case.expect.hit, (rule.id, case)
            if case.expect.measured and hits:
                for k, v in case.expect.measured.items():
                    assert hits[0].measured[k] == v


def test_run_case_all_contract_type_defaults_to_khac() -> None:
    rule = make_rule()
    eng = YamlRulesEngine.from_rules([rule])
    case = rule.tests[0]
    assert len(run_case(eng, rule, case)) == 1


def test_run_case_uses_case_contract_type_and_date() -> None:
    eng = sample_engine()
    rule = rule_by_id(eng, "TM-301-PENALTY-CAP")
    case = rule.tests[0].model_copy(update={"on_date": date(2028, 1, 1)})
    assert run_case(eng, rule, case) == []
    case2 = rule.tests[0].model_copy(update={"contract_type": "lao_dong"})
    assert run_case(eng, rule, case2) == []


def test_run_does_no_file_io(monkeypatch: pytest.MonkeyPatch) -> None:
    eng = sample_engine()
    c = clause("c1", "Phạt 15% giá trị hợp đồng.")

    def boom(*a: object, **k: object) -> None:
        raise AssertionError("file io in run")

    monkeypatch.setattr(Path, "open", boom)
    monkeypatch.setattr(Path, "read_text", boom)
    assert len(go(eng, [c])) == 1


def test_run_case_returns_only_hits_of_given_rule() -> None:
    rule_a = make_rule(id="R-A")
    rule_b = make_rule(id="R-B", condition="p.value > 5")
    eng = YamlRulesEngine.from_rules([rule_a, rule_b])
    hits = run_case(eng, rule_a, rule_a.tests[0])
    assert [h.rule_id for h in hits] == ["R-A"]
