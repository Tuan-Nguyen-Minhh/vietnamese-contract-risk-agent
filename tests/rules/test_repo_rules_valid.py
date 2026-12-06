"""`rules/` và `checklists/` thật phải qua `validate_all` (plan quy tắc Task 7)."""

from src.domain.codes import CODES_PATH, REPO_ROOT, load_codes
from src.rules_engine.validate import validate_all


def test_repo_rules_and_checklists_have_no_errors() -> None:
    issues = validate_all(
        rules_dir=REPO_ROOT / "rules",
        checklists_dir=REPO_ROOT / "checklists",
        codes=load_codes(CODES_PATH),
        laws_dir=REPO_ROOT / "laws",
        strict=False,
    )
    errors = [i for i in issues if i.level == "error"]
    assert errors == [], errors
