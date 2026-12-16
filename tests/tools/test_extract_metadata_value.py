"""Hồi quy: LLM trả `value` dạng số (int/float) thay vì chuỗi.

Thực tế live 2026-12-16: groq/gemini/cohere đều trả
`{"value": 500000000, ...}` cho hợp đồng mua bán mẫu; `MetadataLLMOut`
khai `value: str | None` nên Pydantic loại toàn bộ response, client rơi
vào vòng sửa JSON và nhận về metadata rỗng/hết thời gian tool.
Schema phải chấp nhận số và ép về chuỗi.
"""

from src.tools.extract_metadata import MetadataLLMOut, MetadataOut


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
