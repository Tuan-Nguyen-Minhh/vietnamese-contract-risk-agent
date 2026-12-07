"""Test prepare_facts / accept_llm_facts (plan quy tắc Task 4)."""

from datetime import date
from decimal import Decimal
from typing import Any

from src.domain.types import Clause
from src.rules_engine.facts import (
    accept_llm_facts,
    applicable_rules,
    in_scope,
    prepare_facts,
)
from src.rules_engine.models import FactAnswer, FactSpec, Rule

D = Decimal
DAY = date(2026, 12, 1)


def make_clause(cid: str, text: str) -> Clause:
    return Clause(id=cid, label=cid, heading=None, text=text, start=0, end=len(text))


def make_rule(**over: Any) -> Rule:
    data: dict[str, Any] = {
        "id": "R-1",
        "category": "illegal",
        "group": "L1",
        "title": "t",
        "contract_types": ["mua_ban_hang_hoa"],
        "topics": ["phat_vi_pham"],
        "severity": "critical",
        "confidence": "high",
        "legal_basis": [{"law": "36/2005/QH11", "article": "301"}],
        "basis_kind": "mandatory",
        "effective_from": date(2006, 1, 1),
        "params": {"cap": 8},
        "facts": {"rate": {"kind": "percent", "llm_fallback": True, "near": ["phạt"]}},
        "condition": "rate.value > params.cap",
        "explanation": "e",
        "suggestion": "s",
        "tests": [
            {"text": "phạt 9%", "topics": ["phat_vi_pham"], "expect": {"hit": True}},
            {"text": "phạt 1%", "topics": ["phat_vi_pham"], "expect": {"hit": False}},
        ],
    }
    data.update(over)
    return Rule.model_validate(data)


# ---------------------------------------------------------------- applicable_rules


def test_applicable_rules_effective_to_inclusive() -> None:
    r = make_rule(effective_to=date(2027, 12, 31))
    assert applicable_rules([r], "mua_ban_hang_hoa", date(2027, 12, 31)) == [r]
    assert applicable_rules([r], "mua_ban_hang_hoa", date(2028, 1, 1)) == []


def test_applicable_rules_effective_from_and_open_end() -> None:
    r = make_rule(effective_from=date(2027, 1, 1))
    assert applicable_rules([r], "mua_ban_hang_hoa", date(2026, 12, 31)) == []
    assert applicable_rules([r], "mua_ban_hang_hoa", date(2027, 1, 1)) == [r]
    assert applicable_rules([r], "mua_ban_hang_hoa", date(2099, 1, 1)) == [r]


def test_applicable_rules_contract_type_and_all() -> None:
    r = make_rule()
    a = make_rule(id="R-ALL", contract_types=["all"])
    assert applicable_rules([r, a], "lao_dong", DAY) == [a]
    assert applicable_rules([r, a], "mua_ban_hang_hoa", DAY) == [r, a]


# ---------------------------------------------------------------- in_scope


def test_in_scope_rule_topics_and_intersection() -> None:
    r = make_rule(topics=["phat_vi_pham", "boi_thuong"])
    spec = r.facts["rate"]
    assert in_scope(spec, r, ["boi_thuong"])
    assert not in_scope(spec, r, ["thanh_toan"])
    assert not in_scope(spec, r, [])


def test_in_scope_any_and_fact_override() -> None:
    r = make_rule(topics=["any"])
    assert in_scope(r.facts["rate"], r, [])
    r2 = make_rule()
    override = FactSpec(kind="percent", topics=["thanh_toan"])
    assert in_scope(override, r2, ["thanh_toan"])
    assert not in_scope(override, r2, ["phat_vi_pham"])


# ---------------------------------------------------------------- prepare_facts


def test_prepare_code_fact_counts_and_no_request() -> None:
    c = make_clause("c1", "Bên vi phạm chịu phạt 15% giá trị")
    prep = prepare_facts([make_rule()], [c], {"c1": ["phat_vi_pham"]}, "mua_ban_hang_hoa", DAY)
    assert prep.requests == []
    assert prep.facts.stats.code == 1
    (fact,) = prep.facts.items["R-1:rate"]
    assert fact.extracted_by == "code"
    assert c.text[fact.start : fact.end] == "15%"


def test_prepare_request_only_for_in_scope_clause() -> None:
    c1 = make_clause("c1", "Bên vi phạm chịu khoản phạt bằng một phần tư giá trị")
    c2 = make_clause("c2", "Thanh toán trong vòng bảy ngày")
    topics = {"c1": ["phat_vi_pham"], "c2": ["thanh_toan"]}
    prep = prepare_facts([make_rule()], [c1, c2], topics, "mua_ban_hang_hoa", DAY)
    assert [(r.request_id, r.clause_id, r.kind) for r in prep.requests] == [("r1", "c1", "percent")]
    assert prep.pending == {"r1": ("R-1", "rate")}
    assert prep.facts.stats.code == 0


def test_prepare_no_request_without_llm_fallback() -> None:
    r = make_rule(facts={"rate": {"kind": "percent", "near": ["phạt"]}})
    c = make_clause("c1", "chịu khoản phạt bằng một phần tư giá trị")
    prep = prepare_facts([r], [c], {"c1": ["phat_vi_pham"]}, "mua_ban_hang_hoa", DAY)
    assert prep.requests == []


def test_prepare_skips_inapplicable_rule() -> None:
    c = make_clause("c1", "chịu khoản phạt bằng một phần tư giá trị")
    r = make_rule(effective_to=date(2020, 1, 1))
    prep = prepare_facts([r], [c], {"c1": ["phat_vi_pham"]}, "mua_ban_hang_hoa", DAY)
    assert prep.requests == []
    assert prep.facts.items == {}


def test_prepare_request_ids_deterministic_in_rule_fact_clause_order() -> None:
    r1 = make_rule(
        id="R-1",
        facts={
            "a": {"kind": "percent", "llm_fallback": True},
            "b": {"kind": "money", "llm_fallback": True},
        },
        condition="a.value > 1",
    )
    r2 = make_rule(id="R-2")
    clauses = [make_clause("c1", "không có số"), make_clause("c2", "cũng không có số")]
    topics = {"c1": ["phat_vi_pham"], "c2": ["phat_vi_pham"]}
    prep = prepare_facts([r1, r2], clauses, topics, "mua_ban_hang_hoa", DAY)
    got = [(r.request_id, prep.pending[r.request_id], r.clause_id) for r in prep.requests]
    assert got == [
        ("r1", ("R-1", "a"), "c1"),
        ("r2", ("R-1", "a"), "c2"),
        ("r3", ("R-1", "b"), "c1"),
        ("r4", ("R-1", "b"), "c2"),
        ("r5", ("R-2", "rate"), "c1"),
        ("r6", ("R-2", "rate"), "c2"),
    ]


def test_prepare_contract_scope_requests_only_when_no_candidate_anywhere() -> None:
    r = make_rule(facts={"rate": {"kind": "percent", "scope": "contract", "llm_fallback": True}})
    c1 = make_clause("c1", "phạt 15%")
    c2 = make_clause("c2", "không có số")
    topics = {"c1": ["phat_vi_pham"], "c2": ["phat_vi_pham"]}
    prep = prepare_facts([r], [c1, c2], topics, "mua_ban_hang_hoa", DAY)
    assert prep.requests == []
    prep2 = prepare_facts([r], [c2], {"c2": ["phat_vi_pham"]}, "mua_ban_hang_hoa", DAY)
    assert [x.clause_id for x in prep2.requests] == ["c2"]


# ---------------------------------------------------------------- accept_llm_facts


def _prep(text: str, **rule_over: Any) -> tuple[Any, Clause]:
    c = make_clause("c1", text)
    prep = prepare_facts(
        [make_rule(**rule_over)], [c], {"c1": ["phat_vi_pham"]}, "mua_ban_hang_hoa", DAY
    )
    return prep, c


def _ans(**kw: Any) -> FactAnswer:
    base: dict[str, Any] = {"request_id": "r1", "found": True}
    base.update(kw)
    return FactAnswer(**base)


# `near: ["XX"]` không bao giờ khớp: code không có ứng viên, ép ra request.
def test_accept_valid_llm_fact() -> None:
    text = "Bên vi phạm chịu khoản chế tài; mức phạt 15% giá trị"
    prep, c = _prep(text, facts={"rate": {"kind": "percent", "llm_fallback": True, "near": ["XX"]}})
    assert [r.request_id for r in prep.requests] == ["r1"]
    fs = accept_llm_facts(prep, [c], [_ans(quote="phạt 15%", value=D(15))])
    (f,) = fs.items["R-1:rate"]
    assert f.extracted_by == "llm"
    assert f.kind == "percent" and f.value == D(15) and f.per == "total"
    assert c.text[f.start : f.end] == "phạt 15%"
    assert f.clause_id == "c1"
    assert fs.stats.llm_accepted == 1 and fs.stats.llm_rejected == 0
    assert fs.rejections == []


def _llm_prep(text: str = "mức chế tài phạt 15% giá trị") -> tuple[Any, Clause]:
    return _prep(text, facts={"rate": {"kind": "percent", "llm_fallback": True, "near": ["XX"]}})


def test_value_mismatch_review_focus() -> None:
    prep, c = _llm_prep()
    fs = accept_llm_facts(prep, [c], [_ans(quote="phạt 15%", value=D(5))])
    assert fs.rejections == [("r1", "value_mismatch")]
    assert fs.items == {}
    assert fs.stats.llm_rejected == 1 and fs.stats.llm_accepted == 0


def test_value_none_is_mismatch() -> None:
    prep, c = _llm_prep()
    fs = accept_llm_facts(prep, [c], [_ans(quote="phạt 15%")])
    assert fs.rejections == [("r1", "value_mismatch")]


def test_quote_not_found_and_missing_quote() -> None:
    prep, c = _llm_prep()
    fs = accept_llm_facts(prep, [c], [_ans(quote="phạt 20%", value=D(20))])
    assert fs.rejections == [("r1", "quote_not_found")]
    fs2 = accept_llm_facts(prep, [c], [_ans(quote=None, value=D(15))])
    assert fs2.rejections == [("r1", "quote_not_found")]


def test_unit_missing_when_per_not_in_quote() -> None:
    prep, c = _llm_prep()
    fs = accept_llm_facts(prep, [c], [_ans(quote="phạt 15%", value=D(15), per="day")])
    assert fs.rejections == [("r1", "unit_missing")]
    assert fs.items == {}


def test_per_present_in_quote_accepted() -> None:
    prep, c = _llm_prep("mức chế tài phạt 0,5% mỗi ngày chậm")
    fs = accept_llm_facts(prep, [c], [_ans(quote="phạt 0,5% mỗi ngày", value=D("0.5"), per="day")])
    (f,) = fs.items["R-1:rate"]
    assert f.per == "day" and f.value == D("0.5")


def test_per_total_answer_keeps_span_per() -> None:
    prep, c = _llm_prep("mức chế tài phạt 0,5% mỗi ngày chậm")
    fs = accept_llm_facts(
        prep, [c], [_ans(quote="phạt 0,5% mỗi ngày", value=D("0.5"), per="total")]
    )
    (f,) = fs.items["R-1:rate"]
    assert f.per == "day"


def test_unknown_request() -> None:
    prep, c = _llm_prep()
    fs = accept_llm_facts(prep, [c], [_ans(request_id="r99", quote="phạt 15%", value=D(15))])
    assert fs.rejections == [("r99", "unknown_request")]
    assert fs.stats.llm_rejected == 1


def test_not_found() -> None:
    prep, c = _llm_prep()
    fs = accept_llm_facts(prep, [c], [_ans(found=False)])
    assert fs.rejections == [("r1", "not_found")]


def test_several_numbers_value_must_equal_one() -> None:
    prep, c = _llm_prep("mức chế tài phạt 5% nếu chậm, 12% nếu sai hàng")
    quote = "phạt 5% nếu chậm, 12%"
    ok = accept_llm_facts(prep, [c], [_ans(quote=quote, value=D(12))])
    (f,) = ok.items["R-1:rate"]
    assert f.value == D(12)
    assert c.text[f.start : f.end] == quote
    bad = accept_llm_facts(prep, [c], [_ans(quote=quote, value=D(7))])
    assert bad.rejections == [("r1", "value_mismatch")]


def test_wrong_kind_number_is_mismatch() -> None:
    prep, c = _llm_prep("mức chế tài phạt 5.000.000 đồng")
    fs = accept_llm_facts(prep, [c], [_ans(quote="phạt 5.000.000 đồng", value=D(5))])
    assert fs.rejections == [("r1", "value_mismatch")]


def test_quote_matches_across_whitespace_and_original_offsets() -> None:
    text = "mức chế tài  phạt\n15% giá trị"
    prep, c = _llm_prep(text)
    fs = accept_llm_facts(prep, [c], [_ans(quote="phạt 15%", value=D(15))])
    (f,) = fs.items["R-1:rate"]
    assert c.text[f.start : f.end] == "phạt\n15%"


def test_money_and_duration_requests() -> None:
    facts = {
        "m": {"kind": "money", "llm_fallback": True, "near": ["XX"]},
        "d": {"kind": "duration", "llm_fallback": True, "near": ["XX"]},
    }
    c = make_clause("c1", "tiền cọc 5.000.000 đồng, thời hạn 30 ngày làm việc")
    prep = prepare_facts(
        [make_rule(facts=facts, condition="m.amount > 1")],
        [c],
        {"c1": ["phat_vi_pham"]},
        "mua_ban_hang_hoa",
        DAY,
    )
    assert [r.kind for r in prep.requests] == ["money", "duration"]
    fs = accept_llm_facts(
        prep,
        [c],
        [
            _ans(request_id="r1", quote="5.000.000 đồng", value=D(5_000_000)),
            _ans(request_id="r2", quote="30 ngày làm việc", value=D(30)),
        ],
    )
    (m,) = fs.items["R-1:m"]
    assert m.amount == 5_000_000
    (d,) = fs.items["R-1:d"]
    assert d.value == D(30) and d.unit == "day" and d.working_days is True
    assert fs.stats.llm_accepted == 2


def test_each_request_accepted_at_most_once() -> None:
    prep, c = _llm_prep()
    good = _ans(quote="phạt 15%", value=D(15))
    fs = accept_llm_facts(prep, [c], [good, good])
    assert len(fs.items["R-1:rate"]) == 1
    assert fs.rejections == [("r1", "unknown_request")]
    assert fs.stats.llm_accepted == 1 and fs.stats.llm_rejected == 1


def test_rejected_then_valid_answer_still_accepted() -> None:
    prep, c = _llm_prep()
    bad = _ans(quote="phạt 15%", value=D(5))
    good = _ans(quote="phạt 15%", value=D(15))
    fs = accept_llm_facts(prep, [c], [bad, good])
    assert fs.rejections == [("r1", "value_mismatch")]
    assert len(fs.items["R-1:rate"]) == 1


def test_accept_merges_code_facts_and_does_not_mutate_prep() -> None:
    r = make_rule(
        facts={
            "rate": {"kind": "percent", "llm_fallback": True, "near": ["XX"]},
            "money": {"kind": "money"},
        },
        condition="rate.value > 1",
    )
    c = make_clause("c1", "mức chế tài phạt 15% giá trị 5.000.000 đồng")
    prep = prepare_facts([r], [c], {"c1": ["phat_vi_pham"]}, "mua_ban_hang_hoa", DAY)
    fs = accept_llm_facts(prep, [c], [_ans(quote="phạt 15%", value=D(15))])
    assert fs.stats.code == 1 and fs.stats.llm_accepted == 1
    assert "R-1:money" in fs.items and "R-1:rate" in fs.items
    assert "R-1:rate" not in prep.facts.items
    assert prep.facts.stats.llm_accepted == 0


def test_quote_cutting_into_number_is_rejected() -> None:
    prep, c = _llm_prep("Bên vi phạm chịu phạt 15% giá trị")
    fs = accept_llm_facts(prep, [c], [_ans(quote="5% giá trị", value=D(5))])
    assert fs.rejections == [("r1", "value_mismatch")]
    assert fs.items == {}


def test_money_quote_cutting_into_number_is_rejected() -> None:
    facts = {"m": {"kind": "money", "llm_fallback": True, "near": ["XX"]}}
    c = make_clause("c1", "tiền cọc 5.000.000 đ")
    prep = prepare_facts(
        [make_rule(facts=facts, condition="m.amount > 1")],
        [c],
        {"c1": ["phat_vi_pham"]},
        "mua_ban_hang_hoa",
        DAY,
    )
    fs = accept_llm_facts(prep, [c], [_ans(quote="000 đ", value=D(0))])
    assert fs.rejections == [("r1", "value_mismatch")]
    ok = accept_llm_facts(prep, [c], [_ans(quote="5.000.000 đ", value=D(5_000_000))])
    assert ok.items["R-1:m"][0].amount == 5_000_000


def test_quote_covering_whole_number_still_accepted() -> None:
    prep, c = _llm_prep("Bên vi phạm chịu phạt 15% giá trị")
    fs = accept_llm_facts(prep, [c], [_ans(quote="15%", value=D(15))])
    assert len(fs.items["R-1:rate"]) == 1


def test_per_word_outside_quote_is_unit_missing() -> None:
    prep, c = _llm_prep("mức chế tài phạt 0,05% mỗi ngày chậm")
    fs = accept_llm_facts(prep, [c], [_ans(quote="phạt 0,05%", value=D("0.05"), per="day")])
    assert fs.rejections == [("r1", "unit_missing")]
