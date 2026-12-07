"""Bộ đánh giá biểu thức `condition` an toàn (spec quy tắc §8.3; plan quy tắc Task 5).

`ast.parse(mode="eval")` rồi tự duyệt cây theo danh sách trắng; không `eval`/`exec`/`compile`.

Ngữ pháp được phép:
- Gốc và mọi toán hạng của `and`/`or` là phép so sánh hoặc `and`/`or` khác (không có
  "truthiness"; `not` bị từ chối).
- So sánh: `==`, `!=`, `<`, `<=`, `>`, `>=`, `in`, `not in`; xâu chuỗi (`a < b < c`) theo Python.
  Vế phải của `in`/`not in` là tuple/list hằng; tuple/list không xuất hiện ở chỗ khác.
- Giá trị: `Constant` (số, chuỗi, `None`; không `bool`, `bytes`, số phức, `...`), `x.field`
  (`x` là dữ kiện đã khai báo, `field` là trường của `Fact`, không bắt đầu bằng `_`),
  `params.p` (`p` đã khai báo), `+ - * /`, `-` một ngôi. Tên trần (`x`, `params`) bị từ chối.

Ngữ nghĩa giá trị thiếu (`MISSING`): dữ kiện không có, hoặc thuộc tính là `None`.
- Phép tính có `MISSING` ra `MISSING`; chia cho 0 ra `MISSING`.
- Mọi phép so sánh có `MISSING` ra `False`, kể cả `!=` và `== None`. Do đó `x.matched != None`
  nghĩa là "dữ kiện có và `matched` có giá trị"; `x.matched == None` không bao giờ đúng.
- Hai giá trị khác kiểu (số với chuỗi, số với `bool`...) so sánh ra `False`, không ném lỗi
  (ngoại lệ: so với hằng `None` bằng `==`/`!=`).
- `and`/`or` đoản mạch trên bool; toán hạng luôn là phép so sánh nên không bao giờ là `MISSING`
  (phép so sánh có `MISSING` đã ra `False`, tức là coi như `False`).
"""

from __future__ import annotations

import ast
import re
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from src.rules_engine.models import Fact
from src.rules_engine.vn_numbers import format_vn

__all__ = ["MISSING", "Condition", "ConditionError", "compile_condition", "render_template"]

_PARAMS: Final = "params"
_PLACEHOLDER: Final = "[thiếu]"
_FACT_FIELDS: Final = frozenset(Fact.model_fields)


class ConditionError(Exception):
    """Biểu thức `condition` không hợp lệ (cú pháp, node ngoài danh sách trắng, tên lạ)."""


class _Missing:
    __slots__ = ()

    def __repr__(self) -> str:
        return "MISSING"


MISSING: Final = _Missing()

Value = Decimal | str | bool | None | _Missing

_BIN_OPS: Final[dict[type[ast.operator], Callable[[Decimal, Decimal], Decimal]]] = {
    ast.Add: lambda a, b: a + b,
    ast.Sub: lambda a, b: a - b,
    ast.Mult: lambda a, b: a * b,
    ast.Div: lambda a, b: a / b,
}
_COMPARE_OPS: Final = (ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.In, ast.NotIn)


def _describe(node: ast.AST) -> str:
    name = type(node).__name__
    if isinstance(node, ast.UnaryOp | ast.BinOp | ast.BoolOp | ast.Compare):
        ops = node.ops if isinstance(node, ast.Compare) else [node.op]
        name += "(" + ", ".join(type(o).__name__ for o in ops) + ")"
    return name


def _error(node: ast.AST, why: str = "không được phép trong condition") -> ConditionError:
    return ConditionError(f"{_describe(node)}: {why}")


# ---------------------------------------------------------------------------
# Biên dịch (kiểm tra danh sách trắng)
# ---------------------------------------------------------------------------


class _Checker:
    def __init__(self, fact_names: set[str], param_names: set[str]) -> None:
        self.fact_names = fact_names
        self.param_names = param_names
        self.used: set[str] = set()

    def boolean(self, node: ast.expr) -> None:
        if isinstance(node, ast.BoolOp):
            for v in node.values:
                self.boolean(v)
        elif isinstance(node, ast.Compare):
            self.compare(node)
        else:
            raise _error(node, "cần phép so sánh hoặc and/or")

    def compare(self, node: ast.Compare) -> None:
        for op in node.ops:
            if not isinstance(op, _COMPARE_OPS):
                raise _error(node, f"toán tử {type(op).__name__} không được phép")
        if len(node.ops) > 1 and any(isinstance(o, ast.In | ast.NotIn) for o in node.ops):
            raise _error(node, "không xâu chuỗi so sánh với in/not in")
        self.value(node.left)
        for op, right in zip(node.ops, node.comparators, strict=True):
            if isinstance(op, ast.In | ast.NotIn):
                self.const_sequence(right)
            else:
                self.value(right)

    def const_sequence(self, node: ast.expr) -> None:
        if not isinstance(node, ast.Tuple | ast.List):
            raise _error(node, "vế phải của in/not in phải là tuple hoặc list hằng")
        for el in node.elts:
            if not isinstance(el, ast.Constant):
                raise _error(el, "phần tử của tuple/list phải là hằng")
            self.constant(el)

    def constant(self, node: ast.Constant) -> None:
        v = node.value
        if isinstance(v, bool):
            raise _error(node, "hằng bool không được phép")
        if v is None or isinstance(v, str | int):
            return
        if isinstance(v, float):
            if v != v or v in (float("inf"), float("-inf")):
                raise _error(node, "số không hữu hạn")
            return
        raise _error(node, "kiểu hằng không được phép (chỉ số, chuỗi, None)")

    def value(self, node: ast.expr) -> None:
        if isinstance(node, ast.Constant):
            self.constant(node)
        elif isinstance(node, ast.Attribute):
            self.attribute(node)
        elif isinstance(node, ast.BinOp):
            if type(node.op) not in _BIN_OPS:
                raise _error(node, "chỉ cho phép + - * /")
            self.value(node.left)
            self.value(node.right)
        elif isinstance(node, ast.UnaryOp):
            if not isinstance(node.op, ast.USub):
                raise _error(node, "chỉ cho phép dấu trừ một ngôi")
            self.value(node.operand)
        else:
            raise _error(node)

    def attribute(self, node: ast.Attribute) -> None:
        if not isinstance(node.value, ast.Name):
            raise _error(node, "chỉ cho phép x.y một cấp")
        base, attr = node.value.id, node.attr
        if attr.startswith("_"):
            raise _error(node, f"thuộc tính {attr!r} không được phép")
        if base == _PARAMS:
            if attr not in self.param_names:
                raise ConditionError(f"params.{attr}: tham số không khai báo")
            return
        if base not in self.fact_names:
            raise ConditionError(f"{base}: tên dữ kiện không khai báo")
        if attr not in _FACT_FIELDS:
            raise ConditionError(f"{base}.{attr}: {attr} không phải trường của dữ kiện")
        self.used.add(base)


def compile_condition(src: str, fact_names: set[str], param_names: set[str]) -> Condition:
    """Phân tích và kiểm tra `src`; ném `ConditionError` nếu có node/tên ngoài danh sách trắng."""
    if not src.strip():
        raise ConditionError("condition rỗng")
    try:
        tree = ast.parse(src.strip(), mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError) as exc:
        raise ConditionError(f"cú pháp không hợp lệ: {exc}") from exc
    checker = _Checker(fact_names, param_names)
    checker.boolean(tree.body)
    return Condition(src=src, names=frozenset(checker.used), _body=tree.body)


# ---------------------------------------------------------------------------
# Đánh giá
# ---------------------------------------------------------------------------

Binding = dict[str, Fact | None]


def _fact_value(fact: Fact | None, attr: str) -> Value:
    if fact is None:
        return MISSING
    raw = getattr(fact, attr)
    if raw is None:
        return MISSING
    if isinstance(raw, bool | Decimal | str):
        return raw
    if isinstance(raw, int):
        return Decimal(raw)
    return str(raw)


def _constant(v: object) -> Value:
    if v is None or isinstance(v, str):
        return v
    return Decimal(str(v))  # int hoặc float; không bao giờ Decimal(float)


def _same_kind(a: Value, b: Value) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool)
    return (isinstance(a, Decimal) and isinstance(b, Decimal)) or (
        isinstance(a, str) and isinstance(b, str)
    )


def _equal(a: Value, b: Value) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return _same_kind(a, b) and a == b


def _compare(op: ast.cmpop, a: Value, b: Value) -> bool:
    if isinstance(a, _Missing) or isinstance(b, _Missing):
        return False
    if isinstance(op, ast.Eq | ast.NotEq):
        if a is None or b is None:
            return _equal(a, b) == isinstance(op, ast.Eq)
        return _same_kind(a, b) and (a == b) == isinstance(op, ast.Eq)
    if a is None or b is None or isinstance(a, bool) or isinstance(b, bool):
        return False
    order = _order(a, b)
    if order is None:
        return False
    if isinstance(op, ast.Lt):
        return order < 0
    if isinstance(op, ast.LtE):
        return order <= 0
    if isinstance(op, ast.Gt):
        return order > 0
    return order >= 0  # GtE


def _order(a: Value, b: Value) -> int | None:
    """-1, 0, 1 cho hai số hoặc hai chuỗi; None nếu khác kiểu."""
    if isinstance(a, Decimal) and isinstance(b, Decimal):
        return (a > b) - (a < b)
    if isinstance(a, str) and isinstance(b, str):
        return (a > b) - (a < b)
    return None


@dataclass(frozen=True)
class Condition:
    """Biểu thức đã kiểm tra. `names`: các dữ kiện được dùng."""

    src: str
    names: frozenset[str]
    _body: ast.expr

    def evaluate(self, binding: Binding, params: dict[str, Decimal]) -> bool:
        return self._bool(self._body, binding, params)

    def _bool(self, node: ast.expr, binding: Binding, params: dict[str, Decimal]) -> bool:
        if isinstance(node, ast.BoolOp):
            if isinstance(node.op, ast.And):
                return all(self._bool(v, binding, params) for v in node.values)
            return any(self._bool(v, binding, params) for v in node.values)
        assert isinstance(node, ast.Compare)  # đã kiểm ở compile
        left = self._value(node.left, binding, params)
        for op, comp in zip(node.ops, node.comparators, strict=True):
            if isinstance(op, ast.In | ast.NotIn):
                assert isinstance(comp, ast.Tuple | ast.List)
                if isinstance(left, _Missing):
                    return False
                found = any(
                    _equal(left, _constant(el.value))
                    for el in comp.elts
                    if isinstance(el, ast.Constant)
                )
                if found != isinstance(op, ast.In):
                    return False
                continue
            right = self._value(comp, binding, params)
            if not _compare(op, left, right):
                return False
            left = right
        return True

    def _value(self, node: ast.expr, binding: Binding, params: dict[str, Decimal]) -> Value:
        if isinstance(node, ast.Constant):
            return _constant(node.value)
        if isinstance(node, ast.Attribute):
            assert isinstance(node.value, ast.Name)
            if node.value.id == _PARAMS:
                p = params.get(node.attr)
                return MISSING if p is None else p
            return _fact_value(binding.get(node.value.id), node.attr)
        if isinstance(node, ast.UnaryOp):
            v = self._value(node.operand, binding, params)
            return -v if isinstance(v, Decimal) and not isinstance(v, bool) else MISSING
        assert isinstance(node, ast.BinOp)
        a = self._value(node.left, binding, params)
        b = self._value(node.right, binding, params)
        if not (isinstance(a, Decimal) and isinstance(b, Decimal)):
            return MISSING
        if isinstance(node.op, ast.Div) and b == 0:
            return MISSING
        try:
            return _BIN_OPS[type(node.op)](a, b)
        except ArithmeticError:
            return MISSING


# ---------------------------------------------------------------------------
# Mẫu `explanation` / `suggestion`
# ---------------------------------------------------------------------------

_PLACEHOLDER_RE = re.compile(r"\{(\w+)\.(\w+)\}")


def _format(v: Value) -> str:
    if isinstance(v, _Missing) or v is None:
        return _PLACEHOLDER
    if isinstance(v, bool):
        return "có" if v else "không"
    if isinstance(v, Decimal):
        return format_vn(v)
    return v


def render_template(tpl: str, binding: Binding, params: dict[str, Decimal]) -> str:
    """Thay `{name.field}` và `{params.x}`; số qua `format_vn`.

    Giá trị thiếu, tên lạ, trường không có: `[thiếu]` (không ném lỗi). `{...}` khác giữ nguyên.
    """

    def sub(m: re.Match[str]) -> str:
        name, field = m.group(1), m.group(2)
        if name == _PARAMS:
            p = params.get(field)
            return _PLACEHOLDER if p is None else format_vn(p)
        if field not in _FACT_FIELDS:
            return _PLACEHOLDER
        return _format(_fact_value(binding.get(name), field))

    return _PLACEHOLDER_RE.sub(sub, tpl)
