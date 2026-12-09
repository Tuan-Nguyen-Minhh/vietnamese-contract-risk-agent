"""Bảng điều khoản đã chuẩn hóa cho khớp finding–nhãn."""

from __future__ import annotations

from src.evals.dataset import ContractCase
from src.guardrails.text import normalize_for_match
from src.tools.read_contract import ReadContractInput, read_contract
from src.tools.segment_clauses import segment


def clause_table(case: ContractCase) -> dict[str, str]:
    """Đọc `case.input_path`, segment, trả `clause_id -> normalize_for_match(text)`.

    `read_contract` không nhận `.txt`; với `.txt` ta đọc UTF-8 rồi đưa `text=`
    vào chính `read_contract`. `.docx` / `.pdf` dùng `path=str(case.input_path)`.
    """
    input_path = case.input_path
    if input_path.suffix.lower() == ".txt":
        if input_path.exists():
            text = input_path.read_text(encoding="utf-8")
        else:
            text = case.text
        contract = read_contract(ReadContractInput(text=text))
    else:
        contract = read_contract(ReadContractInput(path=str(input_path)))

    clauses = segment(contract.text)
    return {clause.id: normalize_for_match(clause.text) for clause in clauses}
