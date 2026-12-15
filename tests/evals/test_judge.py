"""Test giám khảo LLM và hiệu chỉnh (plan eval Task 8 Step 1; FakeLLM, không mạng)."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from src.agent.events import RunStats
from src.evals.dataset import (
    ContractCase,
    Frame,
    Label,
    LegalRefLabel,
    Manifest,
    PartySpec,
)
from src.evals.judge import (
    CalibrationItem,
    calibrate,
    judge_eval,
    suggestion_passes_rule,
    weighted_kappa,
)
from src.llm.client import LLMUnavailable
from src.llm.config import LLMConfig, ProviderConfig
from src.llm.fake import FakeLLM
from src.llm.routing import candidates
from src.llm.types import LLMResponse
from src.report.schema import Finding
from src.retrieval.store import Article, InMemoryLawStore
from src.rules_engine.engine import StubRulesEngine, YamlRulesEngine
from src.rules_engine.models import Rule

CONTRACT_TEXT = (
    "Điều 1. Phạt vi phạm\n"
    "Bên mua phải chịu phạt vi phạm 15% giá trị hợp đồng nếu giao hàng chậm.\n"
    "Bên mua phải chịu toàn bộ phí vận chuyển khi nhận hàng.\n"
    "Hợp đồng này có hiệu lực mà không cần chữ ký của Bên bán.\n"
)
DAY = date(2026, 9, 15)


def _provider(
    name: str,
    family: str,
    model: str,
    *,
    paid: bool = False,
    price_in: float = 0.0,
) -> ProviderConfig:
    return ProviderConfig(
        name=name,
        base_url="https://example.invalid/v1",
        model=model,
        api_key_env="TEST_API_KEY",
        supports_tools=True,
        supports_json=True,
        rpm=60,
        rpd=1000,
        trains_on_data=False,
        price_in_per_mtok=price_in,
        price_out_per_mtok=0.0,
        family=family,
        paid=paid,
    )


def _llm_cfg() -> LLMConfig:
    return LLMConfig(
        providers=[
            _provider("agent_prov", "fam_a", "model_a"),
            _provider("judge_free", "fam_a", "model_a2"),
            _provider("judge_paid", "fam_b", "model_b", paid=True, price_in=1500.0),
        ],
        routes={
            "b3.loop": ["agent_prov"],
            "eval.judge": ["judge_free", "judge_paid"],
        },
    )


def _judge_response(
    explanation: int = 3,
    suggestion: int = 3,
    *,
    reason: str = "Đúng căn cứ.",
    tokens_in: int = 0,
) -> LLMResponse:
    return LLMResponse(
        content=json.dumps(
            {
                "explanation_score": explanation,
                "suggestion_score": suggestion,
                "reason": reason,
            },
            ensure_ascii=False,
        ),
        tool_calls=[],
        tokens_in=tokens_in,
        tokens_out=0,
        provider="judge_paid",
        model="model_b",
        latency_ms=0,
    )


def _bad_response() -> LLMResponse:
    return LLMResponse(
        content="không phải JSON",
        tool_calls=[],
        tokens_in=0,
        tokens_out=0,
        provider="judge_paid",
        model="model_b",
        latency_ms=0,
    )


def _label(
    label_id: str,
    *,
    category: str = "illegal",
    group: str = "L1",
    anchor: str,
    rule_id: str | None = None,
    disadvantaged: list[str] | None = None,
) -> Label:
    return Label.model_validate(
        {
            "id": label_id,
            "category": category,
            "group": group,
            "anchor": anchor,
            "legal_basis": (
                [LegalRefLabel(law="01/2026/TEST", article="1")]
                if category == "illegal"
                else []
            ),
            "rule_id": rule_id,
            "disadvantaged": disadvantaged or [],
            "severity": "critical" if category == "illegal" else "medium",
            "rationale": f"Lý do của nhãn {label_id}.",
            "status": "reviewed",
        }
    )


def _case(labels: list[Label], contract_id: str = "tst-judge") -> ContractCase:
    return ContractCase(
        manifest=Manifest(
            id=contract_id,
            split="dev",
            kind="seeded",
            contract_type="mua_ban_hang_hoa",
            run_role="ben_mua",
            signed_date=DAY,
            upload_date=date(2026, 10, 1),
            frame=Frame(kind="llm_frame", ref="Khung kiểm thử"),
            parties=[
                PartySpec(key="A", role_code="ben_ban"),
                PartySpec(key="B", role_code="ben_mua"),
            ],
            labels=labels,
        ),
        dir=Path("."),
        text=CONTRACT_TEXT,
        input_path=Path("contract.txt"),
    )


def _finding(
    finding_id: str,
    *,
    category: str = "illegal",
    group: str = "L1",
    quote: str,
    disadvantaged: list[str] | None = None,
) -> Finding:
    return Finding.model_validate(
        {
            "id": finding_id,
            "category": category,
            "group": group,
            "severity": "critical" if category == "illegal" else "medium",
            "title": finding_id,
            "clause_id": "c1",
            "location": "Điều 1",
            "quote": quote,
            "legal_basis": (
                [{"law": "01/2026/TEST", "article": "1", "label": ""}]
                if category == "illegal"
                else []
            ),
            "disadvantaged_parties": disadvantaged or [],
            "explanation": "Giải thích của finding.",
            "suggestion": "Đề xuất viết lại của finding.",
            "confidence": "high",
            "source": "llm",
        }
    )


def _three_pair_case() -> tuple[ContractCase, list[Finding]]:
    labels = [
        _label(
            "j-l1",
            anchor="Bên mua phải chịu phạt vi phạm 15% giá trị hợp đồng",
            rule_id="TEST-PENALTY-CAP",
        ),
        _label(
            "j-l2",
            group="L2",
            anchor="Hợp đồng này có hiệu lực mà không cần chữ ký của Bên bán",
        ),
        _label(
            "j-b1",
            category="unfavorable",
            group="B1",
            anchor="Bên mua phải chịu toàn bộ phí vận chuyển",
            disadvantaged=["B"],
        ),
    ]
    findings = [
        _finding(
            "f-l1", quote="Bên mua phải chịu phạt vi phạm 15% giá trị hợp đồng nếu giao hàng chậm"
        ),
        _finding(
            "f-l2",
            group="L2",
            quote="Hợp đồng này có hiệu lực mà không cần chữ ký của Bên bán",
        ),
        _finding(
            "f-b1",
            category="unfavorable",
            group="B1",
            quote="Bên mua phải chịu toàn bộ phí vận chuyển khi nhận hàng",
            disadvantaged=["p2"],
        ),
    ]
    return _case(labels), findings


def _write_run(
    results_root: Path,
    eval_id: str,
    contract_id: str,
    index: int,
    findings: list[Finding],
    models: list[str],
) -> Path:
    run_dir = results_root / "runs" / eval_id / contract_id / str(index)
    run_dir.mkdir(parents=True, exist_ok=True)
    stats = RunStats(
        steps=5,
        tool_calls=0,
        llm_calls=0,
        tokens_in=0,
        tokens_out=0,
        duration_ms=1,
        models=models,
        incomplete=False,
    )
    events: list[dict[str, Any]] = [
        {"event": "run_started", "run_id": "r", "seq": 1, "data": {"kind": "initial"}},
        {
            "event": "metadata",
            "run_id": "r",
            "seq": 2,
            "data": {
                "parties": [
                    {"id": "p1", "name": "A", "role_code": "ben_ban", "is_user": False},
                    {"id": "p2", "name": "B", "role_code": "ben_mua", "is_user": True},
                ]
            },
        },
    ]
    seq = 3
    for finding in findings:
        events.append(
            {
                "event": "finding",
                "run_id": "r",
                "seq": seq,
                "data": finding.model_dump(mode="json"),
            }
        )
        seq += 1
    events.append(
        {
            "event": "run_finished",
            "run_id": "r",
            "seq": seq,
            "data": {"stats": stats.model_dump(mode="json")},
        }
    )
    with (run_dir / "events.jsonl").open("w", encoding="utf-8") as f:
        for event in events:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
    return run_dir


def _laws() -> InMemoryLawStore:
    return InMemoryLawStore(
        articles=[
            Article(
                law="01/2026/TEST",
                article="1",
                label="Điều 1 Luật giả",
                title="Luật giả",
                text="Điều 1 giả: mức phạt vi phạm không vượt trần luật định.",
                effective_from=date(2020, 1, 1),
                effective_to=None,
            )
        ]
    )


async def _judge(
    tmp_path: Path,
    case: ContractCase,
    llm: FakeLLM,
    *,
    max_cost_usd: float = 2.0,
) -> list[Any]:
    return await judge_eval(
        "eval-test",
        results_root=tmp_path / "results",
        cases=[case],
        llm=llm,
        llm_cfg=_llm_cfg(),
        engine=StubRulesEngine(rules=[]),
        laws=_laws(),
        max_cost_usd=max_cost_usd,
    )


def test_weighted_kappa_perfect_and_opposite() -> None:
    assert weighted_kappa([1, 2, 3, 3], [1, 2, 3, 3]) == 1.0
    assert weighted_kappa([1, 1, 3, 3], [3, 3, 1, 1]) < 0


async def test_judge_bad_json_twice_is_judge_error(tmp_path: Path) -> None:
    case, findings = _three_pair_case()
    case = _case(case.manifest.labels[:1])
    _write_run(
        tmp_path / "results", "eval-test", "tst-judge", 0, findings[:1], ["agent_prov/model_a"]
    )
    llm = FakeLLM({"eval.judge": [_bad_response(), _bad_response()]})

    items = await _judge(tmp_path, case, llm)

    assert len(items) == 1
    assert items[0].status == "judge_error"
    assert items[0].explanation_score is None
    assert items[0].suggestion_score is None
    assert len([c for c in llm.calls if c[0] == "eval.judge"]) == 2
    saved = json.loads(
        (tmp_path / "results" / "runs" / "eval-test" / "judge.json").read_text(encoding="utf-8")
    )
    assert saved[0]["status"] == "judge_error"


async def test_family_exclusion_sends_call_to_other_family(tmp_path: Path) -> None:
    cfg = _llm_cfg()
    remaining = candidates(
        cfg,
        "eval.judge",
        need_tools=False,
        need_json=True,
        origin="sample",
        exclude_families=frozenset({"fam_a"}),
    )
    assert [p.family for p in remaining] == ["fam_b"]
    assert remaining[0].paid is True

    case, findings = _three_pair_case()
    case = _case(case.manifest.labels[:1])
    _write_run(
        tmp_path / "results", "eval-test", "tst-judge", 0, findings[:1], ["agent_prov/model_a"]
    )
    llm = FakeLLM({"eval.judge": [_judge_response()]})

    items = await _judge(tmp_path, case, llm)

    assert items[0].status == "ok"
    assert items[0].provider == "judge_paid"
    assert llm.exclude_families_calls == [frozenset({"fam_a"})]


async def test_cost_cap_one_point_five_per_call_skips_third(tmp_path: Path) -> None:
    case, findings = _three_pair_case()
    _write_run(
        tmp_path / "results", "eval-test", "tst-judge", 0, findings, ["agent_prov/model_a"]
    )
    llm = FakeLLM(
        {"eval.judge": [_judge_response(tokens_in=1000) for _ in range(3)]}
    )

    items = await _judge(tmp_path, case, llm, max_cost_usd=2.0)

    assert [item.status for item in items] == ["ok", "ok", "judge_skipped"]
    assert items[0].cost_usd == 1.5
    assert items[1].cost_usd == 1.5
    assert items[2].cost_usd == 0.0
    assert len([c for c in llm.calls if c[0] == "eval.judge"]) == 2


async def test_rerun_judge_does_not_call_llm_for_ok_pairs(tmp_path: Path) -> None:
    case, findings = _three_pair_case()
    case = _case(case.manifest.labels[:1])
    _write_run(
        tmp_path / "results", "eval-test", "tst-judge", 0, findings[:1], ["agent_prov/model_a"]
    )
    first_llm = FakeLLM({"eval.judge": [_judge_response()]})
    first = await _judge(tmp_path, case, first_llm)
    assert first[0].status == "ok"

    second_llm = FakeLLM({"eval.judge": [_judge_response()]})
    second = await _judge(tmp_path, case, second_llm)

    assert second_llm.calls == []
    assert second[0].status == "ok"
    assert second[0].explanation_score == 3


async def test_unavailable_is_judge_skipped(tmp_path: Path) -> None:
    case, findings = _three_pair_case()
    case = _case(case.manifest.labels[:1])
    _write_run(
        tmp_path / "results", "eval-test", "tst-judge", 0, findings[:1], ["agent_prov/model_a"]
    )
    llm = FakeLLM({"eval.judge": [LLMUnavailable("hết provider")]})

    items = await _judge(tmp_path, case, llm)

    assert [item.status for item in items] == ["judge_skipped"]


def test_suggestion_passes_rule_penalty_cap() -> None:
    rule = Rule.model_validate(
        {
            "id": "TEST-PENALTY-CAP",
            "category": "illegal",
            "group": "L1",
            "title": "Mức phạt vượt trần",
            "contract_types": ["mua_ban_hang_hoa"],
            "topics": ["phat_vi_pham"],
            "severity": "critical",
            "confidence": "high",
            "legal_basis": [{"law": "01/2026/TEST", "article": "1"}],
            "basis_kind": "mandatory",
            "effective_from": date(2000, 1, 1),
            "params": {"cap": 8},
            "facts": {
                "penalty_rate": {
                    "kind": "percent",
                    "near": ["phạt"],
                    "hint": "mức phạt",
                    "llm_fallback": True,
                }
            },
            "condition": "penalty_rate.per == 'total' and penalty_rate.value > params.cap",
            "explanation": "Mức phạt vượt trần.",
            "suggestion": "Giảm mức phạt xuống tối đa 8%.",
            "tests": [
                {
                    "text": "phải chịu phạt 15% giá trị hợp đồng",
                    "topics": ["phat_vi_pham"],
                    "expect": {"hit": True},
                },
                {
                    "text": "phải chịu phạt 5% giá trị hợp đồng",
                    "topics": ["phat_vi_pham"],
                    "expect": {"hit": False},
                },
            ],
        }
    )
    engine = YamlRulesEngine.from_rules([rule])

    assert (
        suggestion_passes_rule(
            engine,
            "TEST-PENALTY-CAP",
            "phạt 8% giá trị phần nghĩa vụ bị vi phạm",
            "mua_ban_hang_hoa",
            DAY,
        )
        is True
    )
    assert (
        suggestion_passes_rule(
            engine,
            "TEST-PENALTY-CAP",
            "phạt 10% giá trị phần nghĩa vụ bị vi phạm",
            "mua_ban_hang_hoa",
            DAY,
        )
        is False
    )
    assert (
        suggestion_passes_rule(
            engine,
            None,  # type: ignore[arg-type]
            "phạt 10%",
            "mua_ban_hang_hoa",
            DAY,
        )
        is None
    )


async def test_calibrate_exact_explanation_three_of_four(tmp_path: Path) -> None:
    items = [
        CalibrationItem(
            id=f"cal-{i}",
            contract_id="tst-judge",
            label_id=f"j-l{i}",
            clause_text="Bên mua phải chịu phạt vi phạm 15% giá trị hợp đồng.",
            rationale="Mức phạt vượt trần.",
            law_text="Điều 1 giả: mức phạt không vượt trần luật định.",
            explanation="Giải thích mẫu.",
            suggestion="Giảm xuống 8%.",
            human_explanation=human_exp,
            human_suggestion=3,
        )
        for i, human_exp in enumerate([3, 2, 1, 3])
    ]
    path = tmp_path / "calibration.yaml"
    with path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(
            {"items": [item.model_dump(mode="json") for item in items]},
            f,
            allow_unicode=True,
        )
    llm = FakeLLM(
        {
            "eval.judge": [
                _judge_response(3, 3),
                _judge_response(2, 3),
                _judge_response(1, 3),
                _judge_response(2, 1),
            ]
        }
    )

    result = await calibrate(llm, _llm_cfg(), path, results_dir=tmp_path / "results")

    assert result.n == 4
    assert result.exact_explanation == 0.75
    assert result.exact_suggestion == 0.75
    assert result.model == "model_b"
    assert result.prompt_version == 1
    written = list((tmp_path / "results").glob("calibration-*-v1.json"))
    assert len(written) == 1
