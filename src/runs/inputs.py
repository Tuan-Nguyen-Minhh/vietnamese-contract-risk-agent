"""Dựng `RunInput` cho một lượt chạy từ session và yêu cầu (spec backend mục 8.1)."""

import tempfile
from datetime import date
from pathlib import Path

from pydantic import BaseModel, field_validator, model_validator

from src.agent.context import AssumptionEdit, ContractSource, PreviousRun, RunInput
from src.api.errors import ApiError
from src.api.samples import SampleCatalog
from src.api.uploads import DOCX_MIME
from src.domain.types import ContentOrigin, RoleCode, RunKind
from src.guardrails.text import nfc
from src.storage.models import SessionRow
from src.storage.store import Store

MAX_QUESTION_CHARS = 2000

# Mục đích LLM mỗi loại run dùng, để kiểm `capacity` trước khi tạo run.
_FULL = ["b1.metadata", "b2.plan", "b3.loop", "b4.loop", "b5.critique"]
RUN_PURPOSES: dict[RunKind, list[str]] = {
    "initial": _FULL,
    "rerun": _FULL[1:],
    "followup": ["qa.loop"],
}


class EditBody(BaseModel):
    assumption_id: str
    value: str


class RunRequest(BaseModel):
    """Thân `POST /runs`; trùng kiểu `RunRequest` của frontend (`events.ts`)."""

    kind: RunKind
    role: RoleCode | None = None
    edits: list[EditBody] | None = None
    text: str | None = None

    @field_validator("text")
    @classmethod
    def _strip(cls, v: str | None) -> str | None:
        return v.strip() if v is not None else None

    @model_validator(mode="after")
    def _check(self) -> "RunRequest":
        if self.kind == "followup":
            if not self.text or len(self.text) > MAX_QUESTION_CHARS:
                raise ValueError("followup cần text 1..2000 ký tự")
            if self.role is not None or self.edits:
                raise ValueError("followup không nhận role/edits")
        else:
            if self.text is not None:
                raise ValueError("chỉ followup nhận text")
            if self.kind == "initial" and self.edits:
                raise ValueError("initial không nhận edits")
        return self

    def stored(self) -> dict[str, object]:
        return self.model_dump(exclude_none=True, mode="json")


def content_origin(session: SessionRow) -> ContentOrigin:
    return "sample" if session.source_kind == "sample" else "upload"


async def build_run_input(
    store: Store,
    session: SessionRow,
    run_id: str,
    req: RunRequest,
    report_version: int | None,
    today: date,
    samples: SampleCatalog | None,
) -> tuple[RunInput, Path | None]:
    """Trả `RunInput` và đường dẫn file tạm cần xóa sau run (nếu có)."""
    temp: Path | None = None
    contract: ContractSource
    if session.source_kind == "sample":
        sample = samples.get(session.sample_id) if samples and session.sample_id else None
        if sample is None:
            raise ApiError(404, "sample_not_found", "Không có hợp đồng mẫu này")
        if sample.file.suffix.lower() in (".pdf", ".docx"):
            contract = ContractSource(path=str(sample.file))
        else:
            contract = ContractSource(text=nfc(sample.file.read_text(encoding="utf-8")))
    else:
        source = await store.get_source(session.id)
        if source is None:
            raise ApiError(404, "session_not_found", "Không tìm thấy phiên rà soát")
        if source.text is not None:
            contract = ContractSource(text=nfc(source.text))
        else:
            suffix = ".docx" if source.mime == DOCX_MIME else ".pdf"
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as f:
                f.write(source.data or b"")
            temp = Path(f.name)
            contract = ContractSource(path=str(temp))

    previous: PreviousRun | None = None
    if req.kind != "initial":
        snap = await store.latest_snapshot(session.id)
        if snap is None:
            if temp is not None:
                temp.unlink(missing_ok=True)
            raise ApiError(409, "invalid_run_kind", "Chưa có báo cáo để tiếp tục")
        previous = PreviousRun.model_validate(snap)

    inp = RunInput(
        run_id=run_id,
        kind=req.kind,
        contract=contract,
        content_origin=content_origin(session),
        role=req.role or session.role,
        upload_date=today,
        report_version=None if req.kind == "followup" else report_version,
        previous=previous,
        edits=[AssumptionEdit(**e.model_dump()) for e in req.edits or ()],
        question=req.text if req.kind == "followup" else None,
    )
    return inp, temp


__all__ = ["RUN_PURPOSES", "RunRequest", "build_run_input", "content_origin"]
