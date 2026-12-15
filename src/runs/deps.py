"""Dựng `AgentDeps` cho backend; quy tắc, checklist, prompt, codes nạp một lần."""

import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from src.agent.budget import Budget, BudgetConfig
from src.agent.cancel import CancelToken
from src.agent.context import AgentConfig, AgentDeps
from src.agent.trace import MemoryTraceSink, TraceSink
from src.api.services import CapacityFn, Services
from src.api.settings import Settings
from src.domain.codes import Codes, load_codes
from src.domain.types import ContentOrigin
from src.llm.adapters.base import ChatAdapter
from src.llm.adapters.openai_compat import OpenAICompatAdapter
from src.llm.client import LLMClient
from src.prompts.loader import PromptSet
from src.rules_engine.checklists import Checklists, StubChecklists, YamlChecklists
from src.rules_engine.engine import RulesEngine, StubRulesEngine, YamlRulesEngine


@dataclass(frozen=True)
class SharedAssets:
    rules: RulesEngine
    checklists: Checklists
    prompts: PromptSet
    codes: Codes


@lru_cache(maxsize=4)
def _load_assets(rules_path: Path, checklists_path: Path) -> SharedAssets:
    """Thư mục YAML thì engine thật, file thì bản giả (cùng quy tắc với CLI)."""
    codes = load_codes()
    return SharedAssets(
        rules=(
            YamlRulesEngine.load(rules_path, codes)
            if rules_path.is_dir()
            else StubRulesEngine.load(rules_path)
        ),
        checklists=(
            YamlChecklists.load(checklists_path, codes)
            if checklists_path.is_dir()
            else StubChecklists.load(checklists_path)
        ),
        prompts=PromptSet.load(),
        codes=codes,
    )


def load_assets(settings: Settings) -> SharedAssets:
    return _load_assets(settings.rules_path, settings.checklists_path)


def build_deps(
    services: Services, settings: Settings, cancel: CancelToken, trace: TraceSink
) -> AgentDeps:
    assets = load_assets(settings)
    cfg = services.llm_cfg.model_copy(
        update={"allow_training_providers_for_upload": settings.upload_allow_training_providers}
    )
    adapters: dict[str, ChatAdapter] = {p.name: OpenAICompatAdapter() for p in cfg.providers}
    llm = LLMClient(
        cfg=cfg,
        adapters=adapters,
        budget=Budget(BudgetConfig(), time.monotonic),
        trace=trace,
        usage=services.usage,
    )
    return AgentDeps(
        llm=llm,
        law_store=services.law_store,
        rules_engine=assets.rules,
        checklists=assets.checklists,
        trace=trace,
        clock=time.monotonic,
        cancel=cancel,
        config=AgentConfig(),
        prompts=assets.prompts,
        codes=assets.codes,
    )


def make_capacity_fn(services: Services, settings: Settings) -> CapacityFn:
    """`capacity` thật: dựng một `LLMClient` chỉ để đọc hạn mức còn lại (không gọi mạng)."""

    async def capacity(purposes: list[str], origin: ContentOrigin) -> int:
        cfg = services.llm_cfg.model_copy(
            update={"allow_training_providers_for_upload": settings.upload_allow_training_providers}
        )
        llm = LLMClient(
            cfg=cfg,
            adapters={},
            budget=Budget(BudgetConfig(), time.monotonic),
            trace=MemoryTraceSink(),
            usage=services.usage,
        )
        return await llm.capacity(purposes, origin)

    return capacity
