from src.domain.codes import load_codes


def test_codes_load_with_diacritics() -> None:
    codes = load_codes()
    assert codes.contract_types["mua_ban_hang_hoa"] == "Mua bán hàng hóa"
    assert "khac" in codes.contract_types and "khac" in codes.clause_topics
    assert "phat_vi_pham" in codes.clause_topics
