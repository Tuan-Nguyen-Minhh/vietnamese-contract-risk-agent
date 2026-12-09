"""Sinh `contract.docx` từ `contract.txt` bằng python-docx (plan eval Task 10).

Chạy: `uv run python -m scripts.eval.build_docx <contract_id> [--root evals/datasets]`.
Mỗi dòng một đoạn; dòng bắt đầu bằng "Điều" in đậm.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import docx

from src.evals.dataset import DATASET_ROOT, ContractCase, load_dataset
from src.guardrails.text import nfc


def _use_utf8_stdout() -> None:
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(encoding="utf-8")


def convert_text_to_docx(text: str, out_path: Path) -> Path:
    """Ghi văn bản thành `.docx`: mỗi dòng một đoạn, dòng "Điều..." in đậm."""
    document = docx.Document()
    for line in nfc(text).splitlines():
        paragraph = document.add_paragraph()
        run = paragraph.add_run(line)
        if line.startswith("Điều"):
            run.bold = True
    out_path.parent.mkdir(parents=True, exist_ok=True)
    document.save(str(out_path))
    return out_path


def build_docx_for_case(case: ContractCase) -> Path:
    """Sinh `contract.docx` trong thư mục của hợp đồng từ `contract.txt` của case."""
    return convert_text_to_docx(case.text, case.dir / "contract.docx")


def find_case(root: Path, contract_id: str) -> ContractCase | None:
    for case in load_dataset(root):
        if case.manifest.id == contract_id:
            return case
    return None


def main(argv: list[str] | None = None) -> int:
    _use_utf8_stdout()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("contract_id", help="Mã hợp đồng, ví dụ mb-01.")
    ap.add_argument("--root", type=Path, default=DATASET_ROOT, help="Gốc dataset eval.")
    args = ap.parse_args(argv)

    try:
        case = find_case(args.root, str(args.contract_id))
    except Exception as exc:
        print(f"Không nạp được dataset ({type(exc).__name__}).", file=sys.stderr)
        return 1
    if case is None:
        print(f"Không tìm thấy hợp đồng {args.contract_id} trong {args.root}.", file=sys.stderr)
        return 1

    out_path = build_docx_for_case(case)
    print(f"Đã ghi {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
