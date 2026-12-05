"""Tests for `parse_edit` (plan agent Task 18)."""

from __future__ import annotations

import pytest

from src.agent.context import AgentError
from src.agent.edits import parse_edit
from src.domain.codes import Codes, load_codes


class TestParseEdit:
    """Tests for `parse_edit` function."""

    @pytest.fixture
    def codes(self) -> Codes:
        return load_codes()

    # signed_date: nhiều dạng phổ biến (plan Task 18 Review Focus; spec §8)
    @pytest.mark.parametrize(
        "value",
        [
            "2026-03-15",
            "15/03/2026",
            "15-03-2026",
            "15.03.2026",
            "15-3-2026",
            "15/3/2026",
            # Review Focus: hai dạng này phải hiểu được
            "Ngày ký là 15/03/2026",
            "15-3-2026",
            # "ngày d tháng m năm yyyy" tiếng Việt CÓ dấu
            "ngày 15 tháng 3 năm 2026",
            # không dấu
            "ngay 15 thang 3 nam 2026",
        ],
    )
    def test_parse_edit_signed_date_valid(self, codes: Codes, value: str) -> None:
        result = parse_edit("signed_date", value, codes)
        assert result == "2026-03-15"

    def test_parse_edit_signed_date_review_focus_four_forms(self, codes: Codes) -> None:
        """Review Focus Task 18: 4 dạng -> '2026-03-15'."""
        for v in ["Ngày ký là 15/03/2026", "15-3-2026", "ngày 15 tháng 3 năm 2026", "2026-03-15"]:
            assert parse_edit("signed_date", v, codes) == "2026-03-15"

    def test_parse_edit_signed_date_vietnamese_nfd_normalized(self, codes: Codes) -> None:
        """Dạng có dấu tiếng Việt được chuẩn hóa NFC trước khi so regex."""
        import unicodedata

        nfd = unicodedata.normalize("NFD", "ngày 15 tháng 3 năm 2026")
        assert parse_edit("signed_date", nfd, codes) == "2026-03-15"

    def test_parse_edit_signed_date_invalid_month_after(self, codes: Codes) -> None:
        with pytest.raises(AgentError) as exc_info:
            parse_edit("signed_date", "tháng sau", codes)
        assert exc_info.value.code == "invalid_edit"
        assert "signed_date" in exc_info.value.message
        # message chứa tên trường, KHÔNG chứa giá trị nhập
        assert "tháng sau" not in exc_info.value.message

    def test_parse_edit_signed_date_invalid_other(self, codes: Codes) -> None:
        with pytest.raises(AgentError) as exc_info:
            parse_edit("signed_date", "abc", codes)
        assert exc_info.value.code == "invalid_edit"
        assert "signed_date" in exc_info.value.message
        assert "abc" not in exc_info.value.message

    def test_parse_edit_signed_date_invalid_calendar(self, codes: Codes) -> None:
        with pytest.raises(AgentError) as exc_info:
            parse_edit("signed_date", "32/13/2026", codes)
        assert exc_info.value.code == "invalid_edit"

    # contract_type: mã hoặc nhãn (không phân biệt hoa thường)
    def test_parse_edit_contract_type_by_code(self, codes: Codes) -> None:
        assert parse_edit("contract_type", "mua_ban_hang_hoa", codes) == "mua_ban_hang_hoa"

    def test_parse_edit_contract_type_by_label(self, codes: Codes) -> None:
        assert parse_edit("contract_type", "Mua bán hàng hóa", codes) == "mua_ban_hang_hoa"

    def test_parse_edit_contract_type_case_insensitive(self, codes: Codes) -> None:
        assert parse_edit("contract_type", "MUA_BAN_HANG_HOA", codes) == "mua_ban_hang_hoa"
        assert parse_edit("contract_type", "mua bán hàng hóa".upper(), codes) == "mua_ban_hang_hoa"

    def test_parse_edit_contract_type_invalid(self, codes: Codes) -> None:
        with pytest.raises(AgentError) as exc_info:
            parse_edit("contract_type", "invalid_type", codes)
        assert exc_info.value.code == "invalid_edit"
        assert "contract_type" in exc_info.value.message

    # user_party: mã RoleCode
    @pytest.mark.parametrize(
        "role",
        [
            "auto",
            "ben_ban",
            "ben_mua",
            "ben_cung_cap_dich_vu",
            "ben_su_dung_dich_vu",
            "nguoi_lao_dong",
            "nguoi_su_dung_lao_dong",
            "ben_cho_thue",
            "ben_thue",
        ],
    )
    def test_parse_edit_user_party_valid(self, codes: Codes, role: str) -> None:
        assert parse_edit("user_party", role, codes) == role

    def test_parse_edit_user_party_case_insensitive(self, codes: Codes) -> None:
        assert parse_edit("user_party", "BEN_MUA", codes) == "ben_mua"

    def test_parse_edit_user_party_invalid(self, codes: Codes) -> None:
        with pytest.raises(AgentError) as exc_info:
            parse_edit("user_party", "invalid_role", codes)
        assert exc_info.value.code == "invalid_edit"
        assert "user_party" in exc_info.value.message

    # unknown field
    def test_parse_edit_unknown_field(self, codes: Codes) -> None:
        with pytest.raises(AgentError) as exc_info:
            parse_edit("unknown_field", "value", codes)
        assert exc_info.value.code == "invalid_edit"
        assert "unknown_field" in exc_info.value.message
