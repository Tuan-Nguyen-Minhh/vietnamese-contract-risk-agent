"""Test bộ trích ứng viên theo `kind` (plan quy tắc Task 3)."""

import unicodedata
from decimal import Decimal

import pytest

from src.domain.types import Clause
from src.rules_engine.extractors import extract
from src.rules_engine.models import Fact, FactSpec

D = Decimal


def make_clause(text: str) -> Clause:
    return Clause(id="c1", label="Điều 1", heading=None, text=text, start=0, end=len(text))


def run(spec: FactSpec, text: str) -> list[Fact]:
    return extract(spec, make_clause(text), rule_id="R-1", name="f")


def span_text(text: str, f: Fact) -> str:
    return text[f.start : f.end]


def test_percent_near_picks_only_penalty_number() -> None:
    text = "Giá đã gồm thuế 10%. Bên vi phạm chịu phạt 15% giá trị."
    facts = run(FactSpec(kind="percent", near=["phạt"]), text)
    assert len(facts) == 1
    f = facts[0]
    assert f.value == D(15)
    assert f.per == "total"
    assert f.extracted_by == "code"
    assert (f.rule_id, f.name, f.kind, f.clause_id) == ("R-1", "f", "percent", "c1")
    assert "15" in span_text(text, f)


def test_near_blocked_by_sentence_boundary() -> None:
    spec = FactSpec(kind="percent", near=["phạt"])
    facts = run(spec, "Phạt 5% nếu giao chậm; thuế 10%.")
    assert [f.value for f in facts] == [D(5)]
    assert run(spec, "Phạt\n15%") == []
    assert run(spec, "Phạt rồi! 15%") == []
    assert run(spec, "Phạt rồi? 15%") == []
    assert run(spec, "Phạt rồi. 15%") == []


def test_near_not_blocked_by_dots_in_numbers() -> None:
    spec = FactSpec(kind="percent", near=["phạt"])
    facts = run(spec, "phạt: 5.310.000 đ, tức 15% giá trị")
    assert [f.value for f in facts] == [D(15)]
    assert [f.value for f in run(spec, "phạt theo Điều 8.2 là 15%")] == [D(15)]
    assert [f.value for f in run(spec, "15%. Phạt")] == []


def test_percent_empty_near_returns_all() -> None:
    text = "thuế 10%, phạt 15%"
    facts = run(FactSpec(kind="percent"), text)
    assert [f.value for f in facts] == [D(10), D(15)]


def test_near_case_insensitive_and_either_side() -> None:
    text = "15% là mức PHẠT"
    assert len(run(FactSpec(kind="percent", near=["phạt"]), text)) == 1
    nfd = unicodedata.normalize("NFD", "phạt")
    assert len(run(FactSpec(kind="percent", near=[nfd]), text)) == 1


def test_near_window_boundary() -> None:
    spec = FactSpec(kind="percent", near=["phạt"], window=10)
    assert len(run(spec, "phạt " + "x" * 5 + " 15%")) == 1  # khoảng cách 7
    assert run(spec, "phạt " + "x" * 30 + " 15%") == []


def test_percent_default_per_none_drops_missing_unit() -> None:
    spec = FactSpec(kind="percent", default_per=None)
    assert run(spec, "lãi suất 1,5%") == []
    facts = run(spec, "lãi suất 1,5%/tháng")
    assert len(facts) == 1
    assert facts[0].per == "month"
    assert facts[0].value == D("1.5")


def test_percent_two_levels_both_candidates() -> None:
    text = "phạt 5% nếu giao chậm, 12% nếu giao sai hàng"
    facts = run(FactSpec(kind="percent", near=["phạt"], window=80), text)
    assert [f.value for f in facts] == [D(5), D(12)]


def test_money_amount() -> None:
    text = "Giá thuê là 5.310.000 đ mỗi tháng"
    facts = run(FactSpec(kind="money"), text)
    assert len(facts) == 1
    assert facts[0].amount == 5_310_000
    assert "5.310.000" in span_text(text, facts[0])


def test_money_words() -> None:
    text = "đặt cọc năm trăm triệu đồng chẵn"
    facts = run(FactSpec(kind="money", near=["cọc"]), text)
    assert [f.amount for f in facts] == [500_000_000]


def test_duration_fields() -> None:
    text = "thông báo trước 05 ngày làm việc, thử việc 60 ngày"
    facts = run(FactSpec(kind="duration"), text)
    assert [(f.value, f.unit, f.working_days) for f in facts] == [
        (D(5), "day", True),
        (D(60), "day", False),
    ]
    assert all("ngày" in span_text(text, f) for f in facts)


def test_duration_ignores_other_kinds() -> None:
    assert run(FactSpec(kind="duration"), "phạt 15% và 5.000 đ") == []


def test_amount_pair_mismatch() -> None:
    text = "Tổng giá trị 500.000.000 đ (Bằng chữ: Năm mươi triệu đồng)"
    facts = run(FactSpec(kind="amount_pair"), text)
    assert len(facts) == 1
    f = facts[0]
    assert (f.digits, f.words) == (500_000_000, 50_000_000)
    assert span_text(text, f) == "500.000.000 đ (Bằng chữ: Năm mươi triệu đồng)"


def test_amount_pair_match_style() -> None:
    text = "Giá 500.000.000 (Năm trăm triệu) đồng."
    facts = run(FactSpec(kind="amount_pair"), text)
    assert len(facts) == 1
    assert (facts[0].digits, facts[0].words) == (500_000_000, 500_000_000)
    assert span_text(text, facts[0]) == "500.000.000 (Năm trăm triệu)"


def test_amount_pair_slash_and_chan() -> None:
    text = "5.000.000 đ (bằng chữ năm triệu đồng chẵn./.)"
    facts = run(FactSpec(kind="amount_pair"), text)
    assert [(f.digits, f.words) for f in facts] == [(5_000_000, 5_000_000)]


def test_amount_pair_requires_parsable_words_and_proximity() -> None:
    spec = FactSpec(kind="amount_pair")
    assert run(spec, "500.000 đ (xem phụ lục)") == []
    assert run(spec, "500.000 đ và nhiều chữ khác nữa (năm trăm nghìn)") == []
    assert run(spec, "500.000 đ") == []


def test_phrase_matches() -> None:
    text = "Người lao động phải để công ty giữ bản chính bằng cấp"
    facts = run(FactSpec(kind="phrase", phrases=["giữ bản chính"]), text)
    assert len(facts) == 1
    assert facts[0].matched == "giữ bản chính"
    assert span_text(text, facts[0]) == "giữ bản chính"


def test_phrase_case_insensitive_matched_is_listed_phrase() -> None:
    text = "Công ty GIỮ BẢN CHÍNH giấy tờ"
    facts = run(FactSpec(kind="phrase", phrases=["giữ bản chính"]), text)
    assert len(facts) == 1
    assert facts[0].matched == "giữ bản chính"
    assert span_text(text, facts[0]) == "GIỮ BẢN CHÍNH"


@pytest.mark.parametrize(
    "text",
    [
        "Người sử dụng lao động không được giữ bản chính giấy tờ tùy thân",
        "Công ty không giữ bản chính giấy tờ",
        "Nghiêm cấm giữ bản chính giấy tờ",
        "Cấm giữ bản chính giấy tờ",
    ],
)
def test_phrase_negated_skipped(text: str) -> None:
    assert run(FactSpec(kind="phrase", phrases=["giữ bản chính"]), text) == []


def test_phrase_negation_whole_word_only() -> None:
    spec = FactSpec(kind="phrase", phrases=["giữ bản chính"])
    # "cấm" chỉ là một phần của từ khác: không phải phủ định.
    assert len(run(spec, "Phụ lục cấmđoán, công ty giữ bản chính")) == 1
    assert len(run(spec, "Phụ lục bkhông, công ty giữ bản chính")) == 1


def test_phrase_negation_too_far_not_negating() -> None:
    text = "Bên A không có quyền nào khác ngoài việc sau: công ty giữ bản chính"
    assert len(run(FactSpec(kind="phrase", phrases=["giữ bản chính"]), text)) == 1


def test_phrase_long_negation_same_sentence_skipped_but_not_across_boundary() -> None:
    spec = FactSpec(kind="phrase", phrases=["đặt cọc để bảo đảm"])
    same = "Người sử dụng lao động không được yêu cầu người lao động đặt cọc để bảo đảm."
    assert run(spec, same) == []
    cross = "Hai bên không có thỏa thuận khác. Người lao động phải đặt cọc để bảo đảm."
    assert len(run(spec, cross)) == 1


def test_phrase_multiple_and_sorted_no_duplicates() -> None:
    text = "giữ bản chính; sau đó giữ bản chính bằng cấp"
    spec = FactSpec(kind="phrase", phrases=["giữ bản chính bằng cấp", "giữ bản chính"])
    facts = run(spec, text)
    starts = [f.start for f in facts]
    assert starts == sorted(starts)
    assert len({(f.start, f.end) for f in facts}) == len(facts)
    assert len(facts) >= 2


def test_all_facts_have_nonempty_source_span() -> None:
    text = "Phạt 15% (mười lăm phần trăm), 5.310.000 đ, 30 ngày; giữ bản chính"
    for spec in (
        FactSpec(kind="percent"),
        FactSpec(kind="money"),
        FactSpec(kind="duration"),
        FactSpec(kind="phrase", phrases=["giữ bản chính"]),
    ):
        facts = run(spec, text)
        assert facts
        for f in facts:
            assert span_text(text, f).strip()


def test_amount_pair_currency_unit_dong_before_paren() -> None:
    text = "Giá 12.000.000 đồng (mười hai triệu đồng)."
    facts = run(FactSpec(kind="amount_pair"), text)
    assert [(f.digits, f.words) for f in facts] == [(12_000_000, 12_000_000)]
    assert span_text(text, facts[0]) == "12.000.000 đồng (mười hai triệu đồng)"


def test_amount_pair_currency_unit_vnd_case_insensitive() -> None:
    text = "Giá 12.000.000 VNĐ (mười triệu đồng)."
    facts = run(FactSpec(kind="amount_pair"), text)
    assert [(f.digits, f.words) for f in facts] == [(12_000_000, 10_000_000)]


def test_amount_pair_other_words_between_still_no_pair() -> None:
    assert run(FactSpec(kind="amount_pair"), "500.000.000 cho bên B (năm trăm triệu đồng)") == []
