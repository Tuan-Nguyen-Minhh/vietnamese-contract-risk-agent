"""Đọc số, tiền, phần trăm, thời hạn kiểu Việt (spec quy tắc §7.2; CLAUDE.md §8).

Mọi giá trị là `Decimal`, không dùng `float`.

Offset của `NumberSpan` chỉ vào chuỗi **đã chuẩn hóa NFC** của đầu vào. `find_numbers`
tự chuẩn hóa NFC; `Clause.text` vốn đã NFC nên offset trùng với chuỗi người gọi truyền vào.
Người gọi truyền chuỗi NFD sẽ nhận offset theo bản NFC của nó.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from src.rules_engine.models import DurationUnit, Per

__all__ = [
    "NumKind",
    "NumberSpan",
    "find_numbers",
    "format_vn",
    "parse_digits",
    "parse_words",
]

NumKind = Literal["percent", "money", "duration", "plain"]


@dataclass(frozen=True)
class NumberSpan:
    """Một con số tìm thấy. `value` của money là đồng; của percent là số phần trăm (15 cho 15%).

    `per` chỉ có khi văn bản có từ chỉ kỳ; không đặt mặc định ở đây.
    """

    start: int
    end: int
    value: Decimal
    kind: NumKind
    per: Per | None = None
    unit: DurationUnit | None = None
    working_days: bool = False


# ---------------------------------------------------------------------------
# Số bằng chữ số
# ---------------------------------------------------------------------------

_DIGITS_RE = re.compile(r"\d+(?:[.,]\d+)*")


def parse_digits(s: str) -> Decimal | None:
    """Đọc số viết bằng chữ số theo quy ước Việt.

    Dấu phẩy là thập phân. Dấu chấm là hàng nghìn khi mọi nhóm sau nó đúng 3 chữ số
    (và nhóm đầu 1-3 chữ số, khác "0"); ngược lại, một dấu chấm duy nhất là thập phân.
    """
    s = s.strip()
    if not _DIGITS_RE.fullmatch(s):
        return None
    if s.count(",") > 1:
        return None
    int_part, frac = (s.split(",") + [""])[:2] if "," in s else (s, "")
    if "." in int_part:
        groups = int_part.split(".")
        thousands = (
            1 <= len(groups[0]) <= 3 and groups[0] != "0" and all(len(g) == 3 for g in groups[1:])
        )
        if thousands:
            int_part = "".join(groups)
        elif "," not in s and len(groups) == 2:
            return Decimal(f"{groups[0]}.{groups[1]}")
        else:
            return None
    if "," in s and not frac.isdigit():
        return None
    return Decimal(f"{int_part}.{frac}") if frac else Decimal(int_part)


def format_vn(value: Decimal) -> str:
    """`Decimal("7.5")` thành `"7,5"`, `Decimal("5310000")` thành `"5.310.000"`, bỏ `.0`."""
    text = format(value.normalize(), "f")
    sign = ""
    if text.startswith("-"):
        sign, text = "-", text[1:]
    int_part, _, frac = text.partition(".")
    grouped = f"{int(int_part):,}".replace(",", ".")
    return f"{sign}{grouped},{frac}" if frac else f"{sign}{grouped}"


# ---------------------------------------------------------------------------
# Số bằng chữ
# ---------------------------------------------------------------------------

_DIGIT_WORDS: dict[str, int] = {
    "không": 0,
    "một": 1,
    "mốt": 1,
    "hai": 2,
    "ba": 3,
    "bốn": 4,
    "tư": 4,
    "năm": 5,
    "lăm": 5,
    "sáu": 6,
    "bảy": 7,
    "tám": 8,
    "chín": 9,
}
_MULT_WORDS: dict[str, int] = {
    "nghìn": 1_000,
    "ngàn": 1_000,
    "triệu": 1_000_000,
    "tỷ": 1_000_000_000,
}
_FILLER = {"chẵn", "đồng"}
_CONNECTORS = {"linh", "lẻ"}
_ALL_WORDS = set(_DIGIT_WORDS) | set(_MULT_WORDS) | _CONNECTORS | {"mười", "mươi", "trăm", "phẩy"}


def _parse_int_words(tokens: list[str]) -> int | None:
    total = chunk = 0
    cur: int | None = None
    seen = False
    last_connector = False
    for tok in tokens:
        last_connector = False
        if tok in _DIGIT_WORDS:
            if cur is not None:
                return None
            cur = _DIGIT_WORDS[tok]
        elif tok == "mười":
            if cur is not None or chunk % 100 != 0:
                return None
            chunk += 10
        elif tok == "mươi":
            if cur is None or cur < 2 or chunk % 100 != 0:
                return None
            chunk += cur * 10
            cur = None
        elif tok == "trăm":
            if cur is None or chunk != 0:
                return None
            chunk = cur * 100
            cur = None
        elif tok in _CONNECTORS:
            last_connector = True
            continue
        elif tok in _MULT_WORDS:
            chunk += cur or 0
            if cur is None and chunk == 0:
                return None
            total += chunk * _MULT_WORDS[tok]
            chunk, cur = 0, None
        else:
            return None
        seen = True
    if not seen or last_connector:
        return None
    return total + chunk + (cur or 0)


def parse_words(s: str) -> Decimal | None:
    """Đọc số viết bằng chữ ("mười lăm", "bảy phẩy năm"); bỏ "chẵn", "đồng".

    Không đọc được thì trả None.
    """
    text = unicodedata.normalize("NFC", s).lower()
    tokens = [t.strip(".,;:()") for t in text.split()]
    tokens = [t for t in tokens if t and t not in _FILLER]
    if not tokens:
        return None
    if "phẩy" in tokens:
        i = tokens.index("phẩy")
        int_val = _parse_int_words(tokens[:i])
        frac_tokens = tokens[i + 1 :]
        if int_val is None or not frac_tokens:
            return None
        if any(t not in _DIGIT_WORDS for t in frac_tokens):
            return None
        digits = "".join(str(_DIGIT_WORDS[t]) for t in frac_tokens)
        return Decimal(int_val) + Decimal(f"0.{digits}")
    val = _parse_int_words(tokens)
    return None if val is None else Decimal(val)


# ---------------------------------------------------------------------------
# find_numbers
# ---------------------------------------------------------------------------

_SP = r"[^\S\n]*"
_FLAGS = re.IGNORECASE
_PERCENT_RE = re.compile(rf"{_SP}(?:%|phần[^\S\n]+trăm(?!\w))", _FLAGS)
_MULT_RE = re.compile(rf"{_SP}(nghìn|ngàn|triệu|tỷ)(?!\w)", _FLAGS)
_CUR_RE = re.compile(rf"{_SP}(?:vnđ|vnd|đồng|đ)(?!\w)", _FLAGS)
_UNIT_RE = re.compile(rf"{_SP}(ngày|tuần|tháng|năm)(?!\w)", _FLAGS)
_WORKING_RE = re.compile(r"[^\S\n]+làm[^\S\n]+việc(?!\w)", _FLAGS)
_PER_RE = re.compile(rf"(?:mỗi|một|/){_SP}(?:1{_SP})?(ngày|tháng|năm)(?!\w)", _FLAGS)
_GAP_RE = re.compile(r"(?<!\w)gấp[^\S\n]+(đôi|hai|ba)(?!\w)", _FLAGS)
_PAREN_RE = re.compile(rf"{_SP}\(([^()\n]*)\)")
_WORDS_PREFIX_RE = re.compile(r"^\s*bằng\s+chữ\s*:?", _FLAGS)
_DIGIT_NUM_RE = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)*")

_WORD_ALT = "|".join(sorted(_ALL_WORDS, key=len, reverse=True))
_RUN_RE = re.compile(rf"(?<!\w)(?:{_WORD_ALT})(?:[^\S\n]+(?:{_WORD_ALT}))*(?!\w)", _FLAGS)

_UNIT_MAP: dict[str, DurationUnit] = {
    "ngày": "day",
    "tuần": "week",
    "tháng": "month",
    "năm": "year",
}
_PER_MAP: dict[str, Per] = {"ngày": "day", "tháng": "month", "năm": "year"}
_AMBIGUOUS_SINGLE = {"một", "năm", "không"}
_PER_WINDOW = 30


@dataclass
class _Cand:
    span: NumberSpan
    allow_per: bool = True


def _suffix_span(
    text: str, value: Decimal, start: int, pos: int, *, mult_in_value: bool
) -> NumberSpan | None:
    """Gắn đơn vị đứng sau con số (kết thúc ở `pos`); None nếu chỉ là số trơn."""
    m = _PERCENT_RE.match(text, pos)
    if m:
        return NumberSpan(start, m.end(), value, "percent")
    end, money = pos, mult_in_value
    if not mult_in_value:
        mm = _MULT_RE.match(text, end)
        if mm:
            mult = _MULT_WORDS[mm.group(1).lower()]
            value, end, money = value * mult, mm.end(), True
    cm = _CUR_RE.match(text, end)
    if cm:
        end, money = cm.end(), True
    if money:
        return NumberSpan(start, end, value, "money")
    um = _UNIT_RE.match(text, pos)
    if um:
        end = um.end()
        unit = _UNIT_MAP[um.group(1).lower()]
        working = False
        if unit == "day":
            wm = _WORKING_RE.match(text, end)
            if wm:
                end, working = wm.end(), True
        return NumberSpan(start, end, value, "duration", unit=unit, working_days=working)
    return None


def _paren_words_span(text: str, value: Decimal, start: int, pos: int) -> NumberSpan | None:
    """`30 (ba mươi) ngày`: chữ viết lại trong ngoặc rồi mới đến đơn vị; giá trị theo chữ số."""
    pm = _PAREN_RE.match(text, pos)
    if pm is None:
        return None
    inner = _WORDS_PREFIX_RE.sub("", pm.group(1)).replace("./.", " ")
    if parse_words(inner) is None:
        return None
    return _suffix_span(text, value, start, pm.end(), mult_in_value=False)


def _digit_candidates(text: str) -> list[_Cand]:
    out: list[_Cand] = []
    for m in _DIGIT_NUM_RE.finditer(text):
        value = parse_digits(m.group())
        if value is None:
            continue
        span = _suffix_span(text, value, m.start(), m.end(), mult_in_value=False)
        if span is None:
            span = _paren_words_span(text, value, m.start(), m.end())
        out.append(_Cand(span or NumberSpan(m.start(), m.end(), value, "plain")))
    return out


def _run_candidate(text: str, m: re.Match[str]) -> _Cand | None:
    run = m.group()
    tokens = [t.lower() for t in run.split()]
    value = parse_words(run)
    if value is not None:
        last_is_mult = tokens[-1] in _MULT_WORDS
        span = _suffix_span(text, value, m.start(), m.end(), mult_in_value=last_is_mult)
        if span is not None:
            return _Cand(span)
        # "hai mươi năm": "năm" cuối là đơn vị khi phần trước đọc được.
        if tokens[-1] == "năm" and len(tokens) > 1:
            head = parse_words(" ".join(tokens[:-1]))
            if head is not None:
                return _Cand(NumberSpan(m.start(), m.end(), head, "duration", unit="year"))
        if len(tokens) == 1 and tokens[0] in _AMBIGUOUS_SINGLE:
            return None
        return _Cand(NumberSpan(m.start(), m.end(), value, "plain"))
    if tokens[-1] == "năm" and len(tokens) > 1:
        head = parse_words(" ".join(tokens[:-1]))
        if head is not None:
            return _Cand(NumberSpan(m.start(), m.end(), head, "duration", unit="year"))
    return None


def _assign_per(text: str, cands: list[_Cand]) -> list[NumberSpan]:
    spans: list[NumberSpan | None] = [c.span for c in cands]
    for i, cand in enumerate(cands):
        sp = spans[i]
        if sp is None or not cand.allow_per or sp.kind not in ("percent", "money"):
            continue
        pm = _PER_RE.search(text, sp.end, min(len(text), sp.end + _PER_WINDOW))
        if pm is None:
            continue
        # Con số khác nằm giữa thì từ chỉ kỳ thuộc về con số đó.
        blocked = any(
            (o := spans[j]) is not None and sp.end <= o.start < pm.start()
            for j in range(i + 1, len(spans))
        )
        if blocked:
            continue
        per = _PER_MAP[pm.group(1).lower()]
        spans[i] = NumberSpan(sp.start, sp.end, sp.value, sp.kind, per=per)
        for j in range(i + 1, len(spans)):
            o = spans[j]
            if o is not None and o.start < pm.end() and o.end > pm.start():
                spans[j] = None  # "/1 ngày", "một năm": phần của từ chỉ kỳ, không phải thời hạn
    return [s for s in spans if s is not None]


def find_numbers(text: str) -> list[NumberSpan]:
    """Tìm mọi con số trong `text`, theo vị trí, không chồng nhau.

    Offset chỉ vào bản NFC của `text`. Số viết bằng chữ chỉ ra span khi đọc được; riêng một
    từ đơn "một", "năm", "không" không có đơn vị theo sau thì bỏ (là từ thường).
    """
    text = unicodedata.normalize("NFC", text)
    cands = _digit_candidates(text)
    for m in _RUN_RE.finditer(text):
        c = _run_candidate(text, m)
        if c is not None:
            cands.append(c)
    for m in _GAP_RE.finditer(text):
        value = Decimal(300) if m.group(1).lower() == "ba" else Decimal(200)
        cands.append(_Cand(NumberSpan(m.start(), m.end(), value, "percent"), allow_per=False))
    cands.sort(key=lambda c: (c.span.start, -c.span.end))
    kept: list[_Cand] = []
    last_end = 0
    for c in cands:
        if c.span.start >= last_end:
            kept.append(c)
            last_end = c.span.end
    return _assign_per(text, kept)
