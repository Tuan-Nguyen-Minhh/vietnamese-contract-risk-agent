"""Hồi quy: LLM trả `value` dạng số (int/float) thay vì chuỗi.

Thực tế live 2026-12-16: groq/gemini/cohere đều trả
`{"value": 500000000, ...}` cho hợp đồng mua bán mẫu; `MetadataLLMOut`
khai `value: str | None` nên Pydantic loại toàn bộ response, client rơi
vào vòng sửa JSON và nhận về metadata rỗng/hết thời gian tool.
Schema phải chấp nhận số và ép về chuỗi.
"""

import pytest

from src.agent.budget import BudgetExhausted
from src.domain.codes import Codes
from src.domain.types import Clause
from src.llm.fake import FakeLLM
from src.prompts.loader import PromptSet
from src.tools.extract_metadata import (
    EXTRACT_METADATA,
    ExtractMetadataInput,
    MetadataLLMOut,
    MetadataOut,
    TopicsLLMOut,
    _normalize_topics_for_clauses,
)
from src.tools.registry import ToolContext


def test_value_int_is_coerced_to_str() -> None:
    out = MetadataLLMOut.model_validate_json('{"value": 500000000}')
    assert out.value == "500000000"


def test_value_integral_float_is_coerced_to_int_str() -> None:
    out = MetadataLLMOut.model_validate_json('{"value": 500000000.0}')
    assert out.value == "500000000"


def test_value_string_and_null_unchanged() -> None:
    assert MetadataLLMOut.model_validate_json('{"value": "500.000.000 đồng"}').value == (
        "500.000.000 đồng"
    )
    assert MetadataLLMOut.model_validate_json('{"value": null}').value is None
    assert MetadataLLMOut.model_validate_json("{}").value is None


def test_null_list_and_dict_fields_become_empty() -> None:
    # Live 2026-12-16: groq gpt-oss-20b trả `uncertain: null` cho payload B1
    # thật; các model khác cũng hay trả null cho parties/clause_topics.
    # Field đặt default_factory nhưng Pydantic không nhận null tường minh.
    out = MetadataOut.model_validate_json(
        '{"parties": null, "uncertain": null, "clause_topics": null}'
    )
    assert out.parties == []
    assert out.uncertain == []
    assert out.clause_topics == {}


def test_full_payload_with_numeric_value_validates() -> None:
    payload = (
        '{"contract_type": "mua_ban_hang_hoa", "title": "HỢP ĐỒNG MUA BÁN HÀNG HÓA",'
        ' "signed_date": "2026-03-15", "value": 500000000,'
        ' "parties": [{"id": "p1", "name": "Bên bán", "role_code": "ben_ban"}],'
        ' "clause_topics": {"c1": ["gia"]}}'
    )
    out = MetadataOut.model_validate_json(payload)
    assert out.value == "500000000"
    assert out.contract_type == "mua_ban_hang_hoa"
    assert len(out.parties) == 1


def test_normalize_topics_accepts_clause_label_keys() -> None:
    clauses = [
        Clause(
            id="c1", label="Điều 1", heading="Đối tượng", text="Điều 1. Đối tượng", start=0, end=17
        ),
        Clause(
            id="c2",
            label="Điều 2",
            heading="Thanh toán",
            text="Điều 2. Thanh toán",
            start=18,
            end=36,
        ),
    ]
    out = _normalize_topics_for_clauses(
        {"Điều 1": ["doi_tuong"], "c2": ["thanh_toan"]},
        clauses,
        {"doi_tuong", "thanh_toan", "khac"},
    )
    assert out == {"c1": ["doi_tuong"], "c2": ["thanh_toan"]}


async def test_short_contract_empty_clause_topics_triggers_fallback_pass() -> None:
    clauses = [
        Clause(
            id="c1", label="Điều 1", heading="Đối tượng", text="Điều 1. Đối tượng", start=0, end=17
        ),
        Clause(
            id="c2",
            label="Điều 2",
            heading="Thanh toán",
            text="Điều 2. Thanh toán",
            start=18,
            end=36,
        ),
        Clause(
            id="c3",
            label="Điều 3",
            heading="Phạt vi phạm",
            text="Điều 3. Phạt vi phạm 10%",
            start=37,
            end=60,
        ),
    ]
    llm = FakeLLM(
        {
            "b1.metadata": [
                FakeLLM.json(
                    {
                        "contract_type": "mua_ban_hang_hoa",
                        "title": "Hợp đồng mua bán",
                        "parties": [{"id": "p1", "name": "A", "role_code": "ben_ban"}],
                        "clause_topics": {},
                    }
                ),
                FakeLLM.json(
                    {
                        "clause_topics": {
                            "c1": ["doi_tuong"],
                            "c2": ["thanh_toan"],
                            "c3": ["phat_vi_pham"],
                        }
                    }
                ),
            ]
        }
    )

    class _Deps:
        def __init__(self) -> None:
            self.llm = llm
            self.codes = Codes(
                contract_types={"mua_ban_hang_hoa": "Mua bán hàng hóa", "khac": "Khác"},
                clause_topics={
                    "doi_tuong": "Đối tượng",
                    "thanh_toan": "Thanh toán",
                    "phat_vi_pham": "Phạt vi phạm",
                    "khac": "Khác",
                },
            )
            self.prompts = PromptSet.load()

    ctx = ToolContext(
        signed_date=None,
        contract_text="\n".join(c.text for c in clauses),
        clauses=clauses,
        topics={},
        metadata=None,
        provenance={},
        deps=_Deps(),
    )
    res = await EXTRACT_METADATA.fn(ctx, ExtractMetadataInput())
    assert isinstance(res, MetadataOut)
    assert res.clause_topics == {
        "c1": ["doi_tuong"],
        "c2": ["thanh_toan"],
        "c3": ["phat_vi_pham"],
    }
    assert len(llm.calls) == 2
    # Đảm bảo không bọc kép _wrap_contract(wrap_clauses(...)) làm hỏng thẻ <clause>
    first_user_msg = llm.calls[0][1][1].content or ""
    assert '<clause id="c1"' in first_user_msg
    assert "‹clause" not in first_user_msg


def test_topics_llm_out_null_becomes_empty() -> None:
    assert TopicsLLMOut.model_validate_json('{"clause_topics": null}').clause_topics == {}


async def test_fallback_topic_pass_propagates_budget_exhausted() -> None:
    clauses = [
        Clause(
            id="c1", label="Điều 1", heading="Đối tượng", text="Điều 1. Đối tượng", start=0, end=17
        ),
        Clause(
            id="c2",
            label="Điều 2",
            heading="Thanh toán",
            text="Điều 2. Thanh toán",
            start=18,
            end=36,
        ),
        Clause(
            id="c3",
            label="Điều 3",
            heading="Phạt vi phạm",
            text="Điều 3. Phạt vi phạm 10%",
            start=37,
            end=60,
        ),
    ]
    llm = FakeLLM(
        {
            "b1.metadata": [
                FakeLLM.json(
                    {
                        "contract_type": "mua_ban_hang_hoa",
                        "title": "Hợp đồng",
                        "parties": [],
                        "clause_topics": {},
                    }
                ),
                BudgetExhausted("hết ngân sách"),
            ]
        }
    )

    class _Deps:
        def __init__(self) -> None:
            self.llm = llm
            self.codes = Codes(
                contract_types={"mua_ban_hang_hoa": "Mua bán hàng hóa", "khac": "Khác"},
                clause_topics={"doi_tuong": "Đối tượng", "khac": "Khác"},
            )
            self.prompts = PromptSet.load()

    ctx = ToolContext(
        signed_date=None,
        contract_text="\n".join(c.text for c in clauses),
        clauses=clauses,
        topics={},
        metadata=None,
        provenance={},
        deps=_Deps(),
    )
    with pytest.raises(BudgetExhausted):
        await EXTRACT_METADATA.fn(ctx, ExtractMetadataInput())
