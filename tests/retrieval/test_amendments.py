"""Chú thích văn bản hợp nhất -> nháp override (văn bản giả)."""

from datetime import date
from pathlib import Path

from src.retrieval.amendments import (
    draft_overrides,
    extract_amendment_notes,
    merge_effective,
    unmatched_footnotes,
)
from src.retrieval.models import EffectiveFile, Override

RAW = Path(__file__).parent.parent / "fixtures" / "laws_pipeline" / "raw"


def _notes():  # type: ignore[no-untyped-def]
    html = (RAW / "03-2026-vbhn-test.html").read_text(encoding="utf-8")
    return extract_amendment_notes(html)


def test_extract_three_notes() -> None:
    notes = _notes()
    assert [(n.article, n.kind) for n in notes] == [
        ("2", "amended"),
        ("3", "repealed"),
        ("4", "amended"),
    ]
    assert all(n.amending_law == "99/2026/TEST" for n in notes)
    assert [n.effective_date for n in notes] == [date(2026, 7, 1), date(2026, 7, 1), None]
    assert notes[1].raw.startswith("[2] Điều 3 được bãi bỏ")


def test_draft_overrides() -> None:
    d = {o.articles: o for o in draft_overrides(_notes())}
    assert d["3"].effective_to == date(2026, 6, 30)
    assert d["3"].effective_from is None
    assert d["2"].effective_from == date(2026, 7, 1)
    assert d["2"].effective_to is None
    assert d["4"].effective_from is None and d["4"].effective_to is None
    for o in d.values():
        assert o.origin == "vbhn_footnote"
        assert o.reviewed_by is None
        assert o.source.startswith("[")


def test_merge_keeps_manual_and_reviewed_replaces_unreviewed() -> None:
    manual = Override(articles="*", effective_to=date(2030, 1, 1), reason="m", source="s")
    reviewed = Override(
        articles="2",
        effective_from=date(2026, 7, 1),
        reason="r",
        source="[1] Điều 2 ...",
        origin="vbhn_footnote",
        reviewed_by="tuan",
    )
    stale = Override(articles="9", reason="x", source="old", origin="vbhn_footnote")
    existing = EffectiveFile(law="03/2026/TEST", overrides=[manual, reviewed, stale])
    drafts = [o for o in draft_overrides(_notes()) if o.articles != "2"]
    merged = merge_effective(existing, drafts)
    assert manual in merged.overrides
    assert reviewed in merged.overrides
    assert stale not in merged.overrides
    assert {o.articles for o in merged.overrides} == {"*", "2", "3", "4"}
    assert merged.versions == existing.versions


def test_extract_amendment_notes_from_rsc_chunk_with_prov_article() -> None:
    import json

    content_html = (
        '<p class="prov-article"><strong>Điều 1. Điều giả được sửa</strong>'
        '<sup>[1]</sup></p><p class="prov-content">Nội dung giả.</p>'
        '<div class="footnotes"><p>[1] Điều 1 được sửa đổi, bổ sung theo quy định tại '
        'Luật số 99/2026/QH15 (văn bản giả), có hiệu lực kể từ ngày 01 tháng 7 năm 2026.</p></div>'
    )
    literal = json.dumps(content_html, ensure_ascii=False).replace("<", "\\u003c").replace(
        ">", "\\u003e"
    )
    html = f"<html><body><script>self.__next_f.push([1,{literal}])</script></body></html>"

    notes = extract_amendment_notes(html)

    assert len(notes) == 1
    note = notes[0]
    assert note.article == "1"
    assert note.kind == "amended"
    assert note.amending_law == "99/2026/QH15"
    assert note.effective_date == date(2026, 7, 1)
    assert note.raw.startswith("[1] Điều 1 được sửa đổi, bổ sung")


def test_unmatched_footnotes_surfaced() -> None:
    html = (RAW / "03-2026-vbhn-test.html").read_text(encoding="utf-8")
    un = unmatched_footnotes(html)
    assert len(un) == 1
    assert un[0].startswith("[4] Khoản 2 Điều 7")
