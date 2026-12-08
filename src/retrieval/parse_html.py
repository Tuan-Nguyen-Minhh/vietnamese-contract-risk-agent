"""Tách HTML văn bản luật thành chương / điều / khoản (văn bản thô từ `laws/raw/`)."""

from __future__ import annotations

import re

from src.retrieval.amendments import extract_amendment_notes, html_to_lines
from src.retrieval.models import ParsedArticle, ParsedClause, ParsedLaw

_CHAPTER_RE = re.compile(r"^Chương\s+([IVXLC]+)\b", re.IGNORECASE)
_SECTION_RE = re.compile(r"^Mục\s+\d+", re.IGNORECASE)
_ARTICLE_RE = re.compile(r"^Điều\s+(\d+[a-z]*)\s*[.:]\s*(.*)$", re.IGNORECASE)
_CLAUSE_RE = re.compile(r"^(\d+)\.\s+(.*)$")
_APPENDIX_RE = re.compile(r"^Phụ lục\b", re.IGNORECASE)
_APPENDIX_HEAD_RE = re.compile(
    r"^Phụ lục(\s+số)?(\s+[IVXLC\d]+(\s*[:.\-–].*)?)?$", re.IGNORECASE
)
_APPENDED_DOCUMENT_RE = re.compile(r"^Số\s*:\s*\S", re.IGNORECASE)
_DETECT_RE = re.compile(
    r"^(?:Luật\s+số|Bộ\s+luật\s+số|Nghị\s+định\s+số|Số)\s*:\s*(\d+/\d{4}/\S+)",
    re.IGNORECASE,
)


def _is_appendix(line: str) -> bool:
    # Chỉ dòng tiêu đề phụ lục (viết hoa toàn bộ hoặc "Phụ lục II"), không phải câu thường
    return bool(_APPENDIX_RE.match(line)) and (
        line == line.upper() or bool(_APPENDIX_HEAD_RE.match(line))
    )


class _Builder:
    def __init__(self, number: str, title: str, chapter: str | None) -> None:
        self.number = number
        self.title = title
        self.chapter = chapter
        self.lines: list[str] = []
        self.clauses: list[tuple[str, list[str]]] = []

    def add(self, line: str) -> None:
        self.lines.append(line)
        m = _CLAUSE_RE.match(line)
        if m:
            self.clauses.append((m.group(1), [m.group(2)]))
        elif self.clauses:
            self.clauses[-1][1].append(line)

    def build(self) -> ParsedArticle:
        return ParsedArticle(
            article=self.number,
            title=self.title,
            chapter=self.chapter,
            text="\n".join(self.lines),
            clauses=[ParsedClause(clause=n, text="\n".join(ls)) for n, ls in self.clauses],
        )


def parse_law_html(html: str, law: str) -> ParsedLaw:
    lines = html_to_lines(html, drop_footnotes=True)
    detected: str | None = None
    articles: list[ParsedArticle] = []
    current: _Builder | None = None
    chapter: str | None = None

    def close() -> None:
        nonlocal current
        if current is not None:
            articles.append(current.build())
            current = None

    for line in lines:
        if _is_appendix(line):
            break
        if current is not None and _APPENDED_DOCUMENT_RE.match(line):
            close()
            break
        if (m := _CHAPTER_RE.match(line)) is not None:
            close()
            chapter = m.group(1).upper()
            continue
        if _SECTION_RE.match(line):
            close()
            continue
        if (m := _ARTICLE_RE.match(line)) is not None:
            close()
            current = _Builder(m.group(1).lower(), m.group(2).strip(), chapter)
            continue
        if current is not None:
            current.add(line)
        elif detected is None and chapter is None and not articles:
            dm = _DETECT_RE.match(line)
            if dm:
                detected = dm.group(1)
    close()
    return ParsedLaw(
        law=law,
        detected_law=detected,
        articles=articles,
        notes=extract_amendment_notes(html),
    )
