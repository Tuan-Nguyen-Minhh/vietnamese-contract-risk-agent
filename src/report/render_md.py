"""`render_markdown(report)` (README §3; plan agent Task 17).

Bố cục:

```
# Báo cáo rà soát: <tên hợp đồng>
Loại hợp đồng / Ngày ký / Vai trò / Giả định
Tóm tắt: N lỗi sai luật; M điểm bất lợi
## Phần 1. Sai luật
## Phần 2. Bất lợi
---
Các trích dẫn pháp luật đã được đối chiếu với nguyên văn tại ngày <ngày ký>.
<dòng miễn trừ>
```

Mọi finding `severity="critical"` kèm dòng `Nên hỏi ý kiến luật sư trước khi ký hoặc
sửa điều khoản này.`. Bất lợi nhóm theo bên (bên `is_user` trước; nhóm "cả hai bên"
cuối) như `build_report` sắp xếp. Không thêm nội dung ngoài báo cáo.
"""

from __future__ import annotations

from src.agent.steps.b1 import ROLE_LABELS
from src.domain.types import Assumption, Metadata, Party
from src.report.schema import Finding, Report

SEVERITY_LABELS = {
    "critical": "Nghiêm trọng",
    "medium": "Trung bình",
    "low": "Thấp",
}

LAWYER_ADVICE = "Nên hỏi ý kiến luật sư trước khi ký hoặc sửa điều khoản này."
MISSING_ASSUMPTIONS = "Không có"
MULTI_PARTY_GROUP_TITLE = "Bất lợi cho cả hai bên"
USER_ROLE_SUFFIX = "vai trò của bạn"
_UNKNOWN_PARTY = "không rõ bên"


def _format_date(value: object) -> str:
    return value.strftime("%d/%m/%Y") if hasattr(value, "strftime") else str(value)


def _role_label(metadata: Metadata) -> str:
    return ROLE_LABELS.get(metadata.user_party, metadata.user_party)


def _assumption_line(assumptions: list[Assumption]) -> str:
    if not assumptions:
        return MISSING_ASSUMPTIONS
    return "; ".join(f"{a.text}".strip() for a in assumptions)


def _party_name(party: Party | None, party_id: str) -> str:
    if party is not None and party.name.strip():
        return party.name.strip()
    return party_id or _UNKNOWN_PARTY


def _party_group_title(finding: Finding, parties_by_id: dict[str, Party]) -> str:
    ids = finding.disadvantaged_parties
    if len(ids) > 1:
        return MULTI_PARTY_GROUP_TITLE
    party = parties_by_id.get(ids[0]) if ids else None
    name = _party_name(party, ids[0] if ids else "")
    title = f"Bất lợi cho {name}"
    if party is not None and party.is_user:
        title += f" ({USER_ROLE_SUFFIX})"
    return title


def _quote_block(finding: Finding) -> list[str]:
    if finding.quote is None or not finding.quote.strip():
        return []
    return [f'> "{finding.quote.strip()}"', ""]


def _render_illegal(finding: Finding) -> list[str]:
    severity = SEVERITY_LABELS.get(finding.severity, finding.severity)
    lines = [f"### [{finding.group} · {severity}] {finding.location}: {finding.title}", ""]
    lines += _quote_block(finding)
    if finding.legal_basis:
        for ref in finding.legal_basis:
            label = ref.label or f"Điều {ref.article} {ref.law}"
            lines.append(f"- Căn cứ: {label} ({ref.law}, Điều {ref.article})")
        lines.append("")
    lines += [f"- Vì sao sai: {finding.explanation}", f"- Đề xuất viết lại: {finding.suggestion}"]
    if finding.severity == "critical":
        lines.append(f"- {LAWYER_ADVICE}")
    lines.append("")
    return lines


def _render_unfavorable(finding: Finding) -> list[str]:
    severity = SEVERITY_LABELS.get(finding.severity, finding.severity)
    lines = [f"#### [{finding.group} · {severity}] {finding.location}: {finding.title}", ""]
    lines += _quote_block(finding)
    lines += [f"- Vì sao bất lợi: {finding.explanation}", f"- Đề xuất: {finding.suggestion}", ""]
    return lines


def render_markdown(report: Report) -> str:
    """Xuất báo cáo Markdown theo bố cục README §3."""
    meta = report.metadata
    parties_by_id = {party.id: party for party in meta.parties}
    illegal = [f for f in report.findings if f.category == "illegal"]
    unfavorable = [f for f in report.findings if f.category == "unfavorable"]

    signed = _format_date(meta.signed_date)
    lines: list[str] = [
        f"# Báo cáo rà soát: {meta.title}",
        "",
        f"Loại hợp đồng: {meta.contract_type_label}",
        f"Ngày ký:       {signed} (áp dụng luật có hiệu lực tại ngày này)",
        f"Vai trò:       {_role_label(meta)}",
        f"Giả định:      {_assumption_line(report.assumptions)}",
        "",
    ]

    n_illegal = len(illegal)
    n_unfavorable = len(unfavorable)
    lines += [f"Tóm tắt: {n_illegal} lỗi sai luật; {n_unfavorable} điểm bất lợi", ""]

    # ---- Phần 1. Sai luật ----
    lines += ["## Phần 1. Sai luật", ""]
    if not illegal:
        lines += ["Không có.", ""]
    for finding in illegal:
        lines += _render_illegal(finding)

    # ---- Phần 2. Bất lợi ----
    lines += ["## Phần 2. Bất lợi", ""]
    if not unfavorable:
        lines += ["Không có.", ""]
    current_group: str | None = None
    for finding in unfavorable:
        group_title = _party_group_title(finding, parties_by_id)
        if group_title != current_group:
            lines += [f"### {group_title}", ""]
            current_group = group_title
        lines += _render_unfavorable(finding)

    # ---- Footer ----
    verified = _format_date(report.verified_on)
    lines += [
        "---",
        f"Các trích dẫn pháp luật đã được đối chiếu với nguyên văn tại ngày {verified}.",
        report.disclaimer,
        "",
    ]
    return "\n".join(lines)


__all__ = ["LAWYER_ADVICE", "SEVERITY_LABELS", "render_markdown"]
