"""LLM giám khảo và hiệu chỉnh giám khảo (spec eval mục 8; plan eval Task 8).

Chỉ chấm cặp finding–nhãn đã khớp. Mỗi cặp một lời gọi `eval.judge` với
`exclude_families` là họ của mọi model agent đã dùng trong lượt đó, nên giám
khảo khác họ với agent. Chi phí: cộng `cost_usd` từ trace `llm_call` của LLM
khi đọc được (record mới sau lời gọi); nếu trace không có `cost_usd` đọc được
(FakeLLM, sink không giữ record) thì tính từ token của response nhân giá
provider trong `llm_cfg` — ruling cho trường hợp trace không đọc được.
Nội dung hợp đồng chỉ đi vào prompt giám khảo của eval trên mẫu
(`content_origin="sample"`), không vào log/trace của module này.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any, Literal, cast

import yaml
from pydantic import BaseModel

from src.domain.codes import load_codes
from src.domain.types import Clause
from src.evals.dataset import ContractCase, Label
from src.evals.metrics import score_run
from src.evals.runlog import load_run
from src.guardrails.text import normalize_for_match
from src.guardrails.wrap import wrap_clauses
from src.llm.client import LLMBadOutput, LLMLike, LLMUnavailable
from src.llm.config import LLMConfig
from src.llm.types import LLMResponse, Message
from src.prompts.loader import PromptSet, RenderedPrompt
from src.report.schema import Finding
from src.retrieval.store import LawStore
from src.rules_engine.engine import RulesEngine
from src.rules_engine.models import RuleCategory
from src.tools.read_contract import ReadContractInput, read_contract
from src.tools.segment_clauses import segment

JUDGE_PURPOSE = "eval.judge"
JUDGE_PROMPT_ID = "eval_judge"


class JudgeOut(BaseModel):
    """Đầu ra JSON của giám khảo (spec eval mục 8.2)."""

    explanation_score: Literal[1, 2, 3]
    suggestion_score: Literal[1, 2, 3]
    reason: str


class JudgeItem(BaseModel):
    """Kết quả giám khảo của một cặp finding–nhãn đã khớp."""

    eval_id: str
    contract_id: str
    run_index: int
    label_id: str
    finding_id: str
    status: Literal["ok", "judge_error", "judge_skipped"]
    explanation_score: int | None = None
    suggestion_score: int | None = None
    reason: str | None = None
    provider: str | None = None
    model: str | None = None
    cost_usd: float = 0.0
    suggestion_passes_rule: bool | None = None


class CalibrationItem(BaseModel):
    """Một cặp finding–nhãn đã được người dùng chấm để hiệu chỉnh giám khảo."""

    id: str
    contract_id: str
    label_id: str
    clause_text: str
    rationale: str
    law_text: str
    explanation: str
    suggestion: str
    human_explanation: Literal[1, 2, 3]
    human_suggestion: Literal[1, 2, 3]


class CalibrationResult(BaseModel):
    """Mức khớp của giám khảo với người dùng trên bộ hiệu chỉnh."""

    model: str
    prompt_version: int
    n: int
    exact_explanation: float
    exact_suggestion: float
    kappa_explanation: float
    kappa_suggestion: float
    run_on: date


def weighted_kappa(a: list[int], b: list[int], k: int = 3) -> float:
    """Cohen kappa có trọng số tuyến tính, tự viết (thang 1..k)."""
    if len(a) != len(b):
        raise ValueError("weighted_kappa: hai dãy phải cùng độ dài")
    n = len(a)
    if n == 0:
        return 0.0
    if k < 2:
        return 1.0 if a == b else 0.0

    def weight(i: int, j: int) -> float:
        return abs(i - j) / (k - 1)

    observed = sum(weight(x, y) for x, y in zip(a, b, strict=True)) / n
    rows = Counter(a)
    cols = Counter(b)
    expected = (
        sum(
            weight(i, j) * rows.get(i, 0) * cols.get(j, 0)
            for i in range(1, k + 1)
            for j in range(1, k + 1)
        )
        / (n * n)
    )
    if expected == 0.0:
        return 1.0 if observed == 0.0 else 0.0
    return 1.0 - observed / expected


# ---------------------------------------------------------------------------
# Đề xuất có qua được quy tắc không (chỉ dữ kiện code)
# ---------------------------------------------------------------------------


def _engine_rules(engine: RulesEngine) -> list[Any]:
    raw = getattr(engine, "rules", None)
    rules: Any = raw() if callable(raw) else raw
    if rules is None:
        rules = getattr(engine, "_rules", None)
    if rules is None:
        return []
    return list(rules)


def _rule_category_and_topics(engine: RulesEngine, rule_id: str) -> tuple[str | None, list[str]]:
    category: str | None = None
    topics: list[str] = []
    for rule in _engine_rules(engine):
        rule_topics = getattr(rule, "topics", None)
        if rule_topics:
            for topic in rule_topics:
                if str(topic) not in topics:
                    topics.append(str(topic))
        if getattr(rule, "id", None) == rule_id:
            raw_category = getattr(rule, "category", None)
            category = str(raw_category) if raw_category is not None else None
    if not topics:
        # Bộ tách từ/Stub không khai topics: mọi chủ đề trong codes đều lọt
        # phạm vi của quy tắc thật khi chạy `prepare_facts`.
        topics = list(load_codes().clause_topics)
    return category, topics


async def _suggestion_passes_rule_async(
    engine: RulesEngine | None,
    rule_id: str | None,
    suggestion: str,
    contract_type: str,
    on_date: date,
) -> bool | None:
    if rule_id is None or engine is None:
        return None
    clause = Clause(
        id="suggestion",
        label="Đề xuất viết lại",
        heading=None,
        text=suggestion,
        start=0,
        end=len(suggestion),
    )
    category, topics = _rule_category_and_topics(engine, rule_id)
    topics_map = {clause.id: topics}
    clauses = [clause]
    prep = engine.prepare_facts(clauses, topics_map, contract_type, on_date)
    facts = engine.accept_llm_facts(prep, clauses, [])
    categories: list[RuleCategory]
    if category in ("illegal", "unfavorable"):
        categories = [cast(RuleCategory, category)]
    else:
        categories = ["illegal", "unfavorable"]
    for cat in categories:
        hits = await engine.run(clauses, topics_map, contract_type, on_date, cat, facts)
        if any(hit.rule_id == rule_id for hit in hits):
            return False
    return True


def suggestion_passes_rule(
    engine: RulesEngine | None,
    rule_id: str | None,
    suggestion: str,
    contract_type: str,
    on_date: date,
) -> bool | None:
    """Chạy đúng quy tắc `rule_id` trên `suggestion` (chỉ dữ kiện code).

    Không có hit thì `True`; `rule_id` là `None` (nhãn không có quy tắc) thì
    `None`. Engine là code thuần nên coroutine của nó hoàn thành ngay khi
    được bước tới; trường hợp nó thật sự chờ thì đóng coroutine đó và chạy
    lại bằng `asyncio.run` khi không có vòng lặp đang chạy. Trong vòng lặp
    bất đồng bộ (như `judge_eval`), dùng bản async nội bộ.
    """
    if rule_id is None or engine is None:
        return None
    coro = _suggestion_passes_rule_async(engine, rule_id, suggestion, contract_type, on_date)
    try:
        coro.send(None)
    except StopIteration as done:
        return cast(bool | None, done.value)
    coro.close()
    return asyncio.run(
        _suggestion_passes_rule_async(engine, rule_id, suggestion, contract_type, on_date)
    )


# ---------------------------------------------------------------------------
# Chi phí giám khảo: trace trước, token × giá sau
# ---------------------------------------------------------------------------


def _trace_sink(llm: LLMLike) -> Any:
    trace = getattr(llm, "trace", None)
    if trace is None:
        trace = getattr(llm, "_trace", None)
    return trace


def _trace_len(llm: LLMLike) -> int | None:
    records = getattr(_trace_sink(llm), "records", None)
    return len(records) if isinstance(records, list) else None


def _trace_cost(llm: LLMLike, before: int | None) -> float | None:
    """Tổng `cost_usd` của các record `llm_call` mới; `None` nếu không đọc được."""
    if before is None:
        return None
    records = getattr(_trace_sink(llm), "records", None)
    if not isinstance(records, list):
        return None
    costs = [
        float(row["cost_usd"])
        for row in records[before:]
        if isinstance(row, dict)
        and row.get("kind") == "llm_call"
        and isinstance(row.get("cost_usd"), (int, float))
    ]
    return sum(costs) if costs else None


def _token_cost(response: LLMResponse | None, llm_cfg: LLMConfig) -> float:
    if response is None:
        return 0.0
    provider = next(
        (
            p
            for p in llm_cfg.providers
            if p.name == response.provider or p.model == response.model
        ),
        None,
    )
    if provider is None:
        return 0.0
    return (
        response.tokens_in * provider.price_in_per_mtok / 1_000_000
        + response.tokens_out * provider.price_out_per_mtok / 1_000_000
    )


def _call_cost(
    llm: LLMLike,
    before: int | None,
    response: LLMResponse | None,
    llm_cfg: LLMConfig,
) -> float:
    traced = _trace_cost(llm, before)
    if traced is not None:
        return traced
    return _token_cost(response, llm_cfg)


# ---------------------------------------------------------------------------
# Một lời gọi giám khảo (sửa JSON một lần)
# ---------------------------------------------------------------------------


def _coerce_judge_out(response: LLMResponse) -> JudgeOut | None:
    if isinstance(response.parsed, JudgeOut):
        return response.parsed
    if not response.content:
        return None
    try:
        return JudgeOut.model_validate_json(response.content)
    except Exception:
        return None


async def _call_judge(
    llm: LLMLike,
    llm_cfg: LLMConfig,
    messages: list[Message],
    prompt_versions: dict[str, int],
    exclude_families: frozenset[str],
) -> tuple[JudgeOut | None, LLMResponse | None, float, str | None]:
    """Trả `(điểm, response cuối, tổng chi phí, mã lỗi)`; sửa JSON tối đa một lần."""
    total_cost = 0.0
    last_response: LLMResponse | None = None
    current = list(messages)
    for attempt in range(2):
        before = _trace_len(llm)
        try:
            response = await llm.call(
                JUDGE_PURPOSE,
                current,
                response_model=JudgeOut,
                content_origin="sample",
                prompt_versions=prompt_versions,
                exclude_families=exclude_families,
            )
        except LLMBadOutput:
            total_cost += _call_cost(llm, before, last_response, llm_cfg)
            return None, last_response, total_cost, "judge_error"
        except LLMUnavailable:
            total_cost += _call_cost(llm, before, None, llm_cfg)
            return None, last_response, total_cost, "judge_skipped"
        last_response = response
        total_cost += _call_cost(llm, before, response, llm_cfg)
        parsed = _coerce_judge_out(response)
        if parsed is not None:
            return parsed, response, total_cost, None
        if attempt == 0:
            current = current + [
                Message(role="assistant", content=response.content or ""),
                Message(
                    role="user",
                    content=(
                        "JSON không hợp lệ. Trả lại đúng schema "
                        '{"explanation_score": 1, "suggestion_score": 1, "reason": "..."}'
                        " với mỗi điểm là số nguyên 1, 2 hoặc 3."
                    ),
                ),
            ]
    return None, last_response, total_cost, "judge_error"


# ---------------------------------------------------------------------------
# Dựng prompt
# ---------------------------------------------------------------------------


def _judge_prompt(prompts: PromptSet | None = None) -> RenderedPrompt:
    return (prompts or PromptSet.load()).render([JUDGE_PROMPT_ID])


def _law_texts(law_texts: list[str]) -> str:
    return "\n".join(law_texts) if law_texts else "(Nhãn không có điều luật căn cứ.)"


def _pair_user_text(
    *,
    clause: Clause | None,
    label: Label,
    law_texts: list[str],
    finding: Finding,
    passes: bool | None,
) -> str:
    wrapped_clause: Clause
    if clause is not None:
        wrapped_clause = clause
    elif finding.quote:
        wrapped_clause = Clause(
            id=finding.clause_id or "finding",
            label=finding.location or finding.id,
            heading=None,
            text=finding.quote,
            start=0,
            end=len(finding.quote),
        )
    else:
        wrapped_clause = Clause(
            id=finding.clause_id or "finding",
            label=finding.location or finding.id,
            heading=None,
            text="(Finding về điều khoản cần có nhưng hợp đồng thiếu, không có nguyên văn.)",
            start=0,
            end=0,
        )
    if passes is None:
        passes_text = "không áp dụng (nhãn không gắn quy tắc)"
    elif passes:
        passes_text = "đạt, không còn vi phạm quy tắc"
    else:
        passes_text = "không đạt, vẫn còn vi phạm quy tắc"
    return (
        "## Điều khoản bị gắn nhãn\n"
        + wrap_clauses([wrapped_clause])
        + "\n\n## Nhãn đã duyệt\n"
        + f"category: {label.category}\n"
        + f"group: {label.group}\n"
        + f"rationale: {label.rationale}\n\n"
        + "## Nguyên văn điều luật căn cứ của nhãn\n"
        + _law_texts(law_texts)
        + "\n\n## Giải thích của finding\n"
        + finding.explanation
        + "\n\n## Đề xuất viết lại của finding\n"
        + finding.suggestion
        + "\n\n## Đề xuất qua được quy tắc\n"
        + passes_text
    )


def _calibration_user_text(item: CalibrationItem) -> str:
    clause = Clause(
        id=f"calibration-{item.id}",
        label=item.label_id,
        heading=None,
        text=item.clause_text,
        start=0,
        end=len(item.clause_text),
    )
    return (
        "## Điều khoản bị gắn nhãn\n"
        + wrap_clauses([clause])
        + "\n\n## Nhãn đã duyệt\n"
        + f"rationale: {item.rationale}\n\n"
        + "## Nguyên văn điều luật căn cứ của nhãn\n"
        + item.law_text
        + "\n\n## Giải thích của finding\n"
        + item.explanation
        + "\n\n## Đề xuất viết lại của finding\n"
        + item.suggestion
    )


def _clauses_for_case(case: ContractCase) -> list[Clause]:
    """Đọc và tách hợp đồng như `clause_table`, nhưng giữ Clause nguyên văn."""
    input_path = case.input_path
    if input_path.suffix.lower() == ".txt":
        text = input_path.read_text(encoding="utf-8") if input_path.exists() else case.text
        contract = read_contract(ReadContractInput(text=text))
    else:
        contract = read_contract(ReadContractInput(path=str(input_path)))
    return segment(contract.text)


def _families_for_models(
    models: list[str], llm_cfg: LLMConfig
) -> frozenset[str]:
    by_provider = {p.name: p.family for p in llm_cfg.providers}
    by_model = {p.model: p.family for p in llm_cfg.providers}
    families: set[str] = set()
    for entry in models:
        provider_name, sep, model_name = entry.partition("/")
        if sep and provider_name in by_provider:
            families.add(by_provider[provider_name])
        elif sep and model_name in by_model:
            families.add(by_model[model_name])
        elif entry in by_model:
            families.add(by_model[entry])
        elif entry in by_provider:
            families.add(by_provider[entry])
    return frozenset(families)


def _item_key(item: JudgeItem) -> tuple[str, int, str, str]:
    return (item.contract_id, item.run_index, item.label_id, item.finding_id)


def _load_existing(path: Path) -> dict[tuple[str, int, str, str], JudgeItem]:
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        return {}
    items = [JudgeItem.model_validate(row) for row in raw if isinstance(row, dict)]
    return {_item_key(item): item for item in items}


async def _label_law_texts(
    laws: LawStore, label: Label, on_date: date
) -> list[str]:
    texts: list[str] = []
    for basis in label.legal_basis:
        article = await laws.get(basis.law, basis.article, on_date)
        if article is None:
            texts.append(
                f"{basis.law} Điều {basis.article}: "
                "(không lấy được nguyên văn còn hiệu lực tại ngày ký)"
            )
        else:
            texts.append(
                f"{article.law} Điều {article.article} ({article.label}): {article.text}"
            )
    return texts


async def judge_eval(
    eval_id: str,
    *,
    results_root: Path,
    cases: list[ContractCase],
    llm: LLMLike,
    llm_cfg: LLMConfig,
    engine: RulesEngine | None,
    laws: LawStore,
    max_cost_usd: float = 2.0,
) -> list[JudgeItem]:
    """Chấm mọi cặp đã khớp của đợt `eval_id`; ghi `runs/<eval_id>/judge.json`.

    Chạy lại bỏ qua cặp đã có `status == "ok"`. Vượt `max_cost_usd` (chi phí
    cộng dồn của các cặp đã chấm, gồm các cặp `ok` từ lần trước) thì các cặp
    còn lại là `judge_skipped`.
    """
    run_root = results_root / "runs" / eval_id
    judge_path = run_root / "judge.json"
    existing = _load_existing(judge_path)
    total_cost = sum(item.cost_usd for item in existing.values())
    rendered = _judge_prompt()
    collected: list[JudgeItem] = []
    seen: set[tuple[str, int, str, str]] = set()

    if run_root.exists():
        for case in cases:
            contract_id = case.manifest.id
            contract_dir = run_root / contract_id
            if not contract_dir.is_dir():
                continue
            label_by_id = {label.id: label for label in case.manifest.scored_labels}
            clauses = _clauses_for_case(case)
            clause_by_id = {clause.id: clause for clause in clauses}
            normalized = {
                cid: normalize_for_match(clause.text)
                for cid, clause in clause_by_id.items()
            }
            on_date = case.manifest.signed_date or case.manifest.upload_date
            run_dirs = sorted(
                (d for d in contract_dir.iterdir() if d.is_dir() and d.name.isdigit()),
                key=lambda d: int(d.name),
            )
            for run_dir in run_dirs:
                run_index = int(run_dir.name)
                log = load_run(run_dir, contract_id=contract_id, index=run_index)
                score = score_run(case, log, normalized)
                models = list(log.stats.models) if log.stats is not None else []
                exclude_families = _families_for_models(models, llm_cfg)
                finding_by_id = {
                    finding.id: finding for finding in log.findings_final
                }
                finding_by_id.update(score.finding_registry)
                for pair in score.match.pairs:
                    label = label_by_id.get(pair.label_id)
                    finding = finding_by_id.get(pair.finding_id)
                    if label is None or finding is None:
                        continue
                    key = (contract_id, run_index, pair.label_id, pair.finding_id)
                    seen.add(key)
                    prior = existing.get(key)
                    if prior is not None and prior.status == "ok":
                        collected.append(prior)
                        continue
                    passes = await _suggestion_passes_rule_async(
                        engine, label.rule_id, finding.suggestion,
                        case.manifest.contract_type, on_date,
                    )
                    base = JudgeItem(
                        eval_id=eval_id,
                        contract_id=contract_id,
                        run_index=run_index,
                        label_id=pair.label_id,
                        finding_id=pair.finding_id,
                        status="judge_skipped",
                        suggestion_passes_rule=passes,
                    )
                    if total_cost >= max_cost_usd:
                        collected.append(
                            base.model_copy(
                                update={
                                    "reason": "Vượt trần chi phí giám khảo.",
                                    "cost_usd": 0.0,
                                }
                            )
                        )
                        continue
                    law_texts = await _label_law_texts(laws, label, on_date)
                    user_text = _pair_user_text(
                        clause=clause_by_id.get(finding.clause_id or ""),
                        label=label,
                        law_texts=law_texts,
                        finding=finding,
                        passes=passes,
                    )
                    messages = [
                        Message(role="system", content=rendered.text),
                        Message(role="user", content=user_text),
                    ]
                    out, response, cost, error = await _call_judge(
                        llm, llm_cfg, messages, rendered.versions, exclude_families
                    )
                    total_cost += cost
                    if out is not None and error is None:
                        collected.append(
                            base.model_copy(
                                update={
                                    "status": "ok",
                                    "explanation_score": out.explanation_score,
                                    "suggestion_score": out.suggestion_score,
                                    "reason": out.reason,
                                    "provider": response.provider if response else None,
                                    "model": response.model if response else None,
                                    "cost_usd": cost,
                                }
                            )
                        )
                    elif error == "judge_error":
                        collected.append(
                            base.model_copy(
                                update={
                                    "status": "judge_error",
                                    "reason": (
                                        "Giám khảo trả JSON không hợp lệ "
                                        "sau khi sửa một lần."
                                    ),
                                    "provider": response.provider if response else None,
                                    "model": response.model if response else None,
                                    "cost_usd": cost,
                                }
                            )
                        )
                    else:
                        collected.append(
                            base.model_copy(
                                update={
                                    "reason": "LLM giám khảo không khả dụng.",
                                    "cost_usd": cost,
                                }
                            )
                        )
    for key, item in existing.items():
        if key not in seen:
            collected.append(item)

    run_root.mkdir(parents=True, exist_ok=True)
    payload = [item.model_dump(mode="json") for item in collected]
    judge_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return collected


# ---------------------------------------------------------------------------
# Hiệu chỉnh
# ---------------------------------------------------------------------------


def _slug(model: str) -> str:
    slug = re.sub(r"[^0-9A-Za-z]+", "-", model).strip("-").lower()
    return slug or "unknown"


def _load_calibration_items(path: Path) -> list[CalibrationItem]:
    with path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if data is None:
        return []
    if isinstance(data, list):
        rows: Any = data
    elif isinstance(data, dict):
        rows = data.get("items") or data.get("calibration") or []
    else:
        return []
    if not isinstance(rows, list):
        return []
    return [CalibrationItem.model_validate(row) for row in rows if isinstance(row, dict)]


def _fallback_judge_model(llm_cfg: LLMConfig) -> str:
    by_name = {p.name: p for p in llm_cfg.providers}
    for name in llm_cfg.routes.get(JUDGE_PURPOSE, []):
        provider = by_name.get(name)
        if provider is not None:
            return provider.model
    return "unknown"


async def calibrate(
    llm: LLMLike,
    llm_cfg: LLMConfig,
    path: Path = Path("evals/judge/calibration.yaml"),
    *,
    results_dir: Path = Path("evals/results"),
    run_on: date | None = None,
    prompts: PromptSet | None = None,
) -> CalibrationResult:
    """Chạy giám khảo trên bộ hiệu chỉnh; ghi `calibration-<slug>-v<version>.json`."""
    items = _load_calibration_items(path)
    rendered = _judge_prompt(prompts)
    judge_explanation: list[int] = []
    judge_suggestion: list[int] = []
    human_explanation: list[int] = []
    human_suggestion: list[int] = []
    model_name = ""
    for item in items:
        messages = [
            Message(role="system", content=rendered.text),
            Message(role="user", content=_calibration_user_text(item)),
        ]
        out, response, _cost, error = await _call_judge(
            llm, llm_cfg, messages, rendered.versions, frozenset()
        )
        if out is None or error is not None:
            continue
        judge_explanation.append(out.explanation_score)
        judge_suggestion.append(out.suggestion_score)
        human_explanation.append(item.human_explanation)
        human_suggestion.append(item.human_suggestion)
        if not model_name and response is not None and response.model:
            model_name = response.model
    n = len(judge_explanation)
    exact_explanation = (
        sum(1 for j, h in zip(judge_explanation, human_explanation, strict=True) if j == h) / n
        if n
        else 0.0
    )
    exact_suggestion = (
        sum(1 for j, h in zip(judge_suggestion, human_suggestion, strict=True) if j == h) / n
        if n
        else 0.0
    )
    if not model_name:
        model_name = _fallback_judge_model(llm_cfg)
    version = int(rendered.versions.get(JUDGE_PROMPT_ID, 1))
    result = CalibrationResult(
        model=model_name,
        prompt_version=version,
        n=n,
        exact_explanation=exact_explanation,
        exact_suggestion=exact_suggestion,
        kappa_explanation=weighted_kappa(judge_explanation, human_explanation),
        kappa_suggestion=weighted_kappa(judge_suggestion, human_suggestion),
        run_on=run_on or date.today(),
    )
    results_dir.mkdir(parents=True, exist_ok=True)
    out_path = results_dir / f"calibration-{_slug(model_name)}-v{version}.json"
    out_path.write_text(
        json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return result


__all__ = [
    "CalibrationItem",
    "CalibrationResult",
    "JudgeItem",
    "JudgeOut",
    "calibrate",
    "judge_eval",
    "suggestion_passes_rule",
    "weighted_kappa",
]
