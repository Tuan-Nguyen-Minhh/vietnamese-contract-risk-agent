"""Prompt versioned: file Markdown + frontmatter + Jinja2 StrictUndefined (spec §11, H3).

Cấu trúc `src/prompts/`:

- `base.md`, `<step>.md` (`b1_metadata`, `b2_plan`, `b3_loop`, `b4_loop`, `b5_critique`, `qa`);
- `types/<contract_type>.md` tùy chọn, ghép thêm khi `system_for` thấy file.

Frontmatter:

```markdown
---
id: b3_loop
version: 1
---
```

Đổi nội dung prompt thì tăng `version`; `check_lock` so hash với `versions.lock`.
Ngưỡng và số liệu luật KHÔNG viết trong prompt; lấy từ `rules/`, `laws/`.
"""

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, get_args

import yaml
from jinja2 import Environment, StrictUndefined

from src.domain.types import RoleCode

PROMPTS_DIR = Path(__file__).resolve().parent

# Mã vai trò có một nguồn duy nhất: `RoleCode` (CLAUDE.md mục 6). Tự đưa vào template
# `b1_metadata` qua biến `role_codes`, caller có thể ghi đè.
ROLE_CODES: list[str] = list(get_args(RoleCode))

_FRONTMATTER_RE = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*\n?(.*)\Z", re.DOTALL)

_JINJA_ENV = Environment(undefined=StrictUndefined, autoescape=False)


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _normalize(text: str) -> str:
    """Chuẩn hóa NFC + kiểu dòng mới `\\n` để hash ổn định giữa các hệ điều hành."""
    return _nfc(text).replace("\r\n", "\n").replace("\r", "\n")


@dataclass(frozen=True)
class RenderedPrompt:
    """Prompt đã ghép + render; `versions` là `{id: version}` của mọi phần đã ghép."""

    text: str
    versions: dict[str, int]


@dataclass(frozen=True)
class _PromptFile:
    id: str
    version: int
    body: str
    sha256: str


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _parse_file(path: Path, prompt_id: str) -> _PromptFile:
    raw = _normalize(path.read_text(encoding="utf-8"))
    match = _FRONTMATTER_RE.match(raw)
    if match is None:
        raise ValueError(f"Prompt thiếu frontmatter YAML: {path}")
    meta = yaml.safe_load(match.group(1)) or {}
    if not isinstance(meta, dict):
        raise ValueError(f"Frontmatter không hợp lệ: {path}")
    declared_id = meta.get("id")
    if declared_id is not None and str(declared_id) != prompt_id:
        raise ValueError(f"id trong frontmatter ({declared_id}) khác id file ({prompt_id}): {path}")
    version_raw = meta.get("version")
    if version_raw is None:
        raise ValueError(f"Prompt thiếu `version` trong frontmatter: {path}")
    body = match.group(2)
    return _PromptFile(
        id=prompt_id,
        version=int(version_raw),
        body=body,
        sha256=_sha256(raw),
    )


def _prompt_id(path: Path, root: Path) -> str:
    return path.relative_to(root).with_suffix("").as_posix()


class PromptSet:
    """Bộ prompt đã nạp từ một thư mục."""

    def __init__(self, root: Path, prompts: dict[str, _PromptFile]) -> None:
        self.root = root
        self.prompts = prompts

    @classmethod
    def load(cls, dir: Path = PROMPTS_DIR) -> "PromptSet":
        """Nạp mọi `*.md` trong `dir` (đệ quy), key theo đường dẫn tương đối sans `.md`."""
        root = dir.resolve()
        prompts: dict[str, _PromptFile] = {}
        for path in sorted(root.glob("**/*.md")):
            prompt_id = _prompt_id(path, root)
            prompts[prompt_id] = _parse_file(path, prompt_id)
        return cls(root, prompts)

    def render(self, ids: list[str], **vars: Any) -> RenderedPrompt:
        """Render từng id rồi ghép theo thứ tự, phân cách bằng một dòng trống.

        Jinja2 `StrictUndefined`: biến thiếu sẽ ném `UndefinedError`. `versions` là
        `{id: version}` của mọi phần đã ghép.
        """
        parts: list[str] = []
        versions: dict[str, int] = {}
        merged_vars: dict[str, Any] = {"role_codes": ROLE_CODES, **vars}
        for prompt_id in ids:
            prompt = self.prompts[prompt_id]  # KeyError nếu id không tồn tại
            template = _JINJA_ENV.from_string(prompt.body)
            rendered = template.render(**merged_vars).strip()
            parts.append(rendered)
            versions[prompt_id] = prompt.version
        return RenderedPrompt(text="\n\n".join(parts), versions=versions)

    def system_for(self, step_id: str, contract_type: str, **vars: Any) -> RenderedPrompt:
        """Ghép `base` + `step_id` + `types/<contract_type>` nếu có file types tương ứng.

        `types/<contract_type>` được thêm vào `ids` khi file `types/<contract_type>.md` tồn tại.
        """
        ids = ["base", step_id]
        type_id = f"types/{contract_type}"
        if type_id in self.prompts or (self.root / "types" / f"{contract_type}.md").is_file():
            ids.append(type_id)
        vars.setdefault("contract_type", contract_type)
        return self.render(ids, **vars)


def check_lock(ps: PromptSet, lock_path: Path) -> list[str]:
    """Trả danh sách id có vấn đề với file khóa `versions.lock`.

    Một id bị trả về nếu:
    - id không có trong lock; hoặc
    - hash nội dung đổi mà `version` không đổi.
    """
    if lock_path.exists():
        lock: dict[str, Any] = json.loads(lock_path.read_text(encoding="utf-8"))
    else:
        lock = {}
    problems: list[str] = []
    for prompt_id, prompt in ps.prompts.items():
        entry = lock.get(prompt_id)
        if not isinstance(entry, dict):
            problems.append(prompt_id)
            continue
        if prompt.version == entry.get("version") and prompt.sha256 != entry.get("sha256"):
            problems.append(prompt_id)
    return problems
