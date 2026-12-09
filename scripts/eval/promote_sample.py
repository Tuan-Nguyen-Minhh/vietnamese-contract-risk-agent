"""Đưa hợp đồng `dev` đã duyệt lên `samples/` (spec eval mục 5; plan eval Task 10).

Chạy: `uv run python -m scripts.eval.promote_sample <contract_id> --label "<nhãn hiển thị>"
[--root evals/datasets] [--samples-dir samples]`.

Yêu cầu hợp đồng `scorable` và `split: dev` (vi phạm: thoát mã 1). Sinh
`contract.docx` bằng `build_docx`, chép thành `samples/<contract_id>.docx` và
thêm/cập nhật mục trong `samples/samples.yaml` theo schema `SampleCatalog`
(spec backend mục 15.1, cộng `eval_id_ref` để báo cáo eval nhận nhóm mẫu demo).
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

import yaml

from scripts.eval.build_docx import build_docx_for_case, find_case
from src.evals.dataset import DATASET_ROOT

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _use_utf8_stdout() -> None:
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(encoding="utf-8")


def _load_samples(samples_yaml: Path) -> dict:
    if not samples_yaml.exists():
        return {"samples": []}
    with samples_yaml.open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    if not isinstance(data, dict) or not isinstance(data.get("samples", []), list):
        raise ValueError("samples.yaml không đúng dạng {samples: [...]}")
    data.setdefault("samples", [])
    return data


def main(argv: list[str] | None = None) -> int:
    _use_utf8_stdout()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("contract_id", help="Mã hợp đồng, ví dụ mb-01.")
    ap.add_argument("--label", required=True, help="Nhãn hiển thị trong danh mục mẫu.")
    ap.add_argument("--root", type=Path, default=DATASET_ROOT, help="Gốc dataset eval.")
    ap.add_argument(
        "--samples-dir", type=Path, default=Path("samples"), help="Thư mục samples/."
    )
    args = ap.parse_args(argv)
    contract_id = str(args.contract_id)

    try:
        case = find_case(args.root, contract_id)
    except Exception as exc:
        print(f"Không nạp được dataset ({type(exc).__name__}).", file=sys.stderr)
        return 1
    if case is None:
        print(f"Không tìm thấy hợp đồng {contract_id} trong {args.root}.", file=sys.stderr)
        return 1

    manifest = case.manifest
    if manifest.split != "dev":
        print(
            f"Hợp đồng {contract_id} ở tập {manifest.split}; chỉ hợp đồng dev "
            "được đưa lên samples/.",
            file=sys.stderr,
        )
        return 1
    if not manifest.scorable:
        print(
            f"Hợp đồng {contract_id} chưa được duyệt hết nhãn (scorable=false); "
            "duyệt nhãn trước khi đưa lên samples/.",
            file=sys.stderr,
        )
        return 1

    samples_yaml = args.samples_dir / "samples.yaml"
    try:
        data = _load_samples(samples_yaml)
        docx_path = build_docx_for_case(case)
    except Exception as exc:
        print(f"Không sinh được .docx ({type(exc).__name__}).", file=sys.stderr)
        return 1

    args.samples_dir.mkdir(parents=True, exist_ok=True)
    target = args.samples_dir / f"{contract_id}.docx"
    shutil.copyfile(docx_path, target)

    entry = {
        "id": contract_id,
        "label": str(args.label),
        "file": target.as_posix(),
        "mime": DOCX_MIME,
        "default_role": manifest.run_role,
        "eval_id_ref": contract_id,
    }
    entries = data["samples"]
    for index, existing in enumerate(entries):
        if isinstance(existing, dict) and existing.get("id") == contract_id:
            entries[index] = entry
            break
    else:
        entries.append(entry)

    with samples_yaml.open("w", encoding="utf-8", newline="\n") as f:
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)
    print(f"Đã đưa {contract_id} lên {target}; cập nhật {samples_yaml}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
