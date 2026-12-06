"""Test bộ đánh giá biểu thức `condition` (plan quy tắc Task 5)."""

from decimal import Decimal

import pytest

from src.rules_engine.condition import ConditionError, compile_condition, render_template
from src.rules_engine.models import Fact

D = Decimal


def pct(value: str | int, per: str = "total") -> Fact:
    return Fact(
        rule_id="R",
        name="p",
        kind="percent",
        clause_id="c1",
        start=0,
        end=1,
        extracted_by="code",
        value=Decimal(str(value)),
        per=per,  # type: ignore[arg-type]
    )


def money(amount: int) -> Fact:
    return Fact(
        rule_id="R",
        name="m",
        kind="money",
        clause_id="c1",
        start=0,
        end=1,
        extracted_by="code",
        amount=amount,
    )


def phrase(matched: str) -> Fact:
    return Fact(
        rule_id="R",
        name="t",
        kind="phrase",
        clause_id="c1",
        start=0,
        end=1,
        extracted_by="code",
        matched=matched,
    )


def ev(src: str, binding: dict[str, Fact | None], params: dict[str, Decimal] | None = None) -> bool:
    params = params or {}
    cond = compile_condition(src, set(binding), set(params))
    return cond.evaluate(binding, params)


def test_value_over_cap() -> None:
    src = "penalty_rate.value > params.cap"
    assert ev(src, {"penalty_rate": pct(15)}, {"cap": D(8)}) is True


def test_decimal_value_under_cap() -> None:
    src = "penalty_rate.value > params.cap"
    assert ev(src, {"penalty_rate": pct("7.5")}, {"cap": D(8)}) is False


def test_numeric_literal_is_decimal_not_float() -> None:
    # 0.1 + 0.2 == 0.3 chỉ đúng khi dùng Decimal(str(...)).
    assert ev("x.value == 0.3", {"x": pct("0.3")}) is True
    assert ev("x.value > 7.5", {"x": pct("7.5")}) is False
    assert ev("x.value >= 7.5", {"x": pct("7.5")}) is True


def test_string_compare_per_total() -> None:
    src = "penalty_rate.per == 'total' and penalty_rate.value > params.cap"
    params = {"cap": D(8)}
    assert ev(src, {"penalty_rate": pct(15, "total")}, params) is True
    assert ev(src, {"penalty_rate": pct(15, "day")}, params) is False


def test_ratio_arithmetic() -> None:
    src = "a.amount / b.amount * 100 < params.min_pct"
    params = {"min_pct": D(85)}
    assert ev(src, {"a": money(4_000_000), "b": money(5_000_000)}, params) is True
    assert ev(src, {"a": money(4_500_000), "b": money(5_000_000)}, params) is False


def test_missing_fact_makes_compare_false() -> None:
    src = "a.amount / b.amount * 100 < params.min_pct"
    assert ev(src, {"a": money(4_000_000), "b": None}, {"min_pct": D(85)}) is False


def test_division_by_zero_is_missing() -> None:
    src = "a.amount / b.amount * 100 < params.min_pct"
    assert ev(src, {"a": money(4_000_000), "b": money(0)}, {"min_pct": D(85)}) is False


def test_or_with_one_side_missing() -> None:
    src = "x.value > 8 or y.value > 8"
    assert ev(src, {"x": None, "y": pct(9)}) is True
    assert ev(src, {"x": None, "y": pct(7)}) is False


def test_and_with_missing_side_is_false() -> None:
    assert ev("x.value > 8 and y.value > 8", {"x": pct(9), "y": None}) is False


def test_missing_attribute_is_missing() -> None:
    # `per` None (fact có nhưng thuộc tính rỗng): so sánh ra False, kể cả `!=`.
    f = money(5)
    assert ev("m.per == 'year'", {"m": f}) is False
    assert ev("m.per != 'year'", {"m": f}) is False
    assert ev("m.value > 0", {"m": f}) is False


def test_not_equal_none_means_present() -> None:
    src = "term.matched != None"
    assert ev(src, {"term": phrase("sẽ thỏa thuận sau")}) is True
    assert ev(src, {"term": None}) is False
    assert ev(src, {"term": pct(1)}) is False  # matched là None


def test_equal_none_never_true() -> None:
    assert ev("term.matched == None", {"term": pct(1)}) is False
    assert ev("term.matched == None", {"term": phrase("x")}) is False


def test_incompatible_types_are_false_not_error() -> None:
    assert ev("p.per > 3", {"p": pct(1)}) is False
    assert ev("p.per == 3", {"p": pct(1)}) is False
    assert ev("p.value == 'total'", {"p": pct(1)}) is False
    assert ev("p.value != 'total'", {"p": pct(1)}) is False


def test_chained_comparison() -> None:
    src = "5 < x.value < 10"
    assert ev(src, {"x": pct(7)}) is True
    assert ev(src, {"x": pct(12)}) is False
    assert ev(src, {"x": pct(3)}) is False
    assert ev(src, {"x": None}) is False


def test_in_and_not_in() -> None:
    assert ev("p.per in ('day', 'month')", {"p": pct(1, "day")}) is True
    assert ev("p.per in ['day', 'month']", {"p": pct(1, "year")}) is False
    assert ev("p.per not in ('day', 'month')", {"p": pct(1, "year")}) is True
    assert ev("p.per not in ('day', 'month')", {"p": pct(1, "day")}) is False
    assert ev("p.value in (1, 2.5)", {"p": pct("2.5")}) is True
    assert ev("p.per in ('day',)", {"p": money(1)}) is False  # MISSING
    assert ev("p.per not in ('day',)", {"p": money(1)}) is False  # MISSING


def test_unary_minus_and_arithmetic() -> None:
    assert ev("-x.value + 10 > 2 * 3", {"x": pct(3)}) is True
    assert ev("x.value - 1 + 2 * 3 / 2 == 5", {"x": pct(3)}) is True


def test_amount_pair_int_fields_become_decimal() -> None:
    f = Fact(
        rule_id="R",
        name="a",
        kind="amount_pair",
        clause_id="c1",
        start=0,
        end=1,
        extracted_by="code",
        digits=500,
        words=50,
    )
    assert ev("a.digits != a.words", {"a": f}) is True
    assert ev("a.digits / a.words == 10", {"a": f}) is True


def test_working_days_bool() -> None:
    f = Fact(
        rule_id="R",
        name="d",
        kind="duration",
        clause_id="c1",
        start=0,
        end=1,
        extracted_by="code",
        value=D(3),
        unit="day",
        working_days=True,
    )
    assert ev("d.working_days == 1", {"d": f}) is False  # bool khác số
    assert ev("d.unit == 'day' and d.value <= 3", {"d": f}) is True


def test_names_are_fact_names_only() -> None:
    cond = compile_condition(
        "a.amount / b.amount * 100 < params.min_pct", {"a", "b", "c"}, {"min_pct"}
    )
    assert cond.names == {"a", "b"}


def test_missing_param_value_at_evaluation_is_false() -> None:
    cond = compile_condition("x.value > params.cap", {"x"}, {"cap"})
    assert cond.evaluate({"x": pct(9)}, {}) is False


@pytest.mark.parametrize(
    "src",
    [
        "not x.value > 8",
        "__import__('os')",
        "x.value.real > 1",
        "[i for i in x]",
        "lambda: 1",
        "x.value > params.khong_co",
        "z.value > 1",
        "x.khong_co > 1",  # không phải trường của Fact
        "x.__class__ == 1",
        "x._private > 1",
        "x > 1",  # tên dữ kiện trần
        "params > 1",  # params trần
        "params.cap.real > 1",
        "x.value > 1 if y.value else 2",
        "abs(x.value) > 1",  # Call
        "x.value[0] > 1",  # Subscript
        "*x",  # Starred
        "x.value // 2 > 1",  # FloorDiv
        "x.value % 2 > 1",
        "x.value ** 2 > 1",
        "+x.value > 1",  # UAdd
        "x.value is None",
        "x.value is not None",
        "x.value > 1 and 2",  # toán hạng and không phải so sánh
        "x.value",  # không phải biểu thức đúng/sai
        "x.value + 1",
        "True",
        "x.working_days == True",
        "x.matched == b'a'",
        "x.matched == 1j",
        "x.matched == ...",
        "x.value in x.matched",  # `in` cần tuple/list hằng
        "x.value in (1, y.value)",
        "x.value in ((1, 2), 3)",
        "x.value == (1, 2)",  # tuple ngoài `in`
        "(x := 3) > 1",
        "f'{x.value}' == 'a'",
        "x.value > 1e999",
        "",
        "   ",
        "x.value >",
    ],
)
def test_rejected_expressions(src: str) -> None:
    with pytest.raises(ConditionError):
        compile_condition(src, {"x", "y"}, {"cap"})


def test_error_message_names_node_or_name() -> None:
    with pytest.raises(ConditionError, match="khong_co"):
        compile_condition("x.value > params.khong_co", {"x"}, {"cap"})
    with pytest.raises(ConditionError, match="z"):
        compile_condition("z.value > 1", {"x"}, set())
    with pytest.raises(ConditionError, match="Call"):
        compile_condition("abs(x.value) > 1", {"x"}, set())
    with pytest.raises(ConditionError, match="Not"):
        compile_condition("not x.value > 8", {"x"}, set())


def test_render_template_numbers_vn_format() -> None:
    out = render_template("Mức {p.value}% vượt {params.cap}%", {"p": pct("7.5")}, {"cap": D(8)})
    assert out == "Mức 7,5% vượt 8%"


def test_render_template_money_and_text() -> None:
    out = render_template(
        "Tiền {m.amount} đ, cụm {t.matched}, kỳ {p.per}",
        {"m": money(5_310_000), "t": phrase("tùy ý"), "p": pct(1, "day")},
        {},
    )
    assert out == "Tiền 5.310.000 đ, cụm tùy ý, kỳ day"


def test_render_template_missing_is_visible_placeholder() -> None:
    out = render_template(
        "A {x.value} B {m.value} C {params.khong_co} D {y.amount}",
        {"x": None, "m": money(1)},
        {},
    )
    assert out == "A [thiếu] B [thiếu] C [thiếu] D [thiếu]"


def test_render_template_unknown_field_does_not_crash() -> None:
    assert render_template("{x.__class__} {x.khong_co}", {"x": pct(1)}, {}) == "[thiếu] [thiếu]"


def test_render_template_leaves_other_braces() -> None:
    assert render_template("{} {abc} {a.b.c}", {}, {}) == "{} {abc} {a.b.c}"
