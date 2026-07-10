from __future__ import annotations

import asyncio
import json

from app.semantic_plan.shadow.backends import FixtureShadowBackend
from app.semantic_plan.shadow.runner import SemanticPlanShadowRunner
from app.semantic_plan.shadow.runtime_observer import (
    DisabledShadowRuntimeObserver,
    FileShadowRuntimeObserver,
)
from app.semantic_plan.shadow.types import ShadowRuntimeConfig


VALID_PLAN = {
    "action": "run_query",
    "intent": "data_query",
    "normalized_query": "最近7天销售额",
    "metrics": ["销售额"],
    "dimensions": [],
    "filters": [],
    "time_range": {"text": "最近7天", "normalized": None, "grain": "day"},
    "comparison": {"type": "none", "direction": None, "limit": None, "text": ""},
    "missing_slots": [],
    "retrieval_queries": ["销售额", "最近7天"],
    "risk_flags": [],
    "confidence": 0.9,
    "reason": "fixture",
}


def _build_fixture_runner() -> SemanticPlanShadowRunner:
    return SemanticPlanShadowRunner(
        config=ShadowRuntimeConfig(enabled=True),
        backend=FixtureShadowBackend(VALID_PLAN),
    )


def test_disabled_runtime_observer_writes_nothing(tmp_path) -> None:
    observer = DisabledShadowRuntimeObserver()

    async def run():
        await observer.observe(
            query_id="q-1",
            query="最近7天销售额",
            metadata={"preflight_action": "run_query"},
        )

    asyncio.run(run())
    assert list(tmp_path.iterdir()) == []


def test_file_runtime_observer_writes_shadow_record(tmp_path) -> None:
    runner = _build_fixture_runner()
    observer = FileShadowRuntimeObserver(
        runner=runner,
        output_dir=tmp_path,
        run_name="semantic-plan-sft-v1-1",
    )

    async def run():
        await observer.observe(
            query_id="q-1",
            query="最近7天销售额",
            metadata={
                "preflight_action": "run_query",
                "preflight_intent": "data_query",
                "preflight_confidence": 0.8,
                "preflight_reason": "test",
            },
        )

    asyncio.run(run())

    run_dir = tmp_path / "semantic-plan-sft-v1-1"
    jsonl_files = list(run_dir.glob("runtime_shadow_*.jsonl"))
    assert len(jsonl_files) == 1
    records = [
        json.loads(line)
        for line in jsonl_files[0].read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(records) == 1
    record = records[0]
    assert record["query_id"] == "q-1"
    assert record["query"] == "最近7天销售额"
    assert record["run_name"] == "semantic-plan-sft-v1-1"
    assert record["preflight_action"] == "run_query"
    assert record["shadow"]["parse_valid"] is True
    assert record["shadow"]["schema_valid"] is True
    assert record["observer_error"] is None


def test_file_runtime_observer_contains_runner_exception(tmp_path) -> None:
    class BrokenRunner:
        def run(self, *, query_id: str, input_text: str):
            raise RuntimeError("model exploded")

    observer = FileShadowRuntimeObserver(
        runner=BrokenRunner(),
        output_dir=tmp_path,
        run_name="semantic-plan-sft-v1-1",
    )

    async def run():
        await observer.observe(
            query_id="q-2",
            query="测试异常",
            metadata={
                "preflight_action": "run_query",
                "preflight_intent": "data_query",
                "preflight_confidence": 0.5,
                "preflight_reason": "test",
            },
        )

    asyncio.run(run())

    run_dir = tmp_path / "semantic-plan-sft-v1-1"
    jsonl_files = list(run_dir.glob("runtime_shadow_*.jsonl"))
    assert len(jsonl_files) == 1
    records = [
        json.loads(line)
        for line in jsonl_files[0].read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(records) == 1
    record = records[0]
    assert record["observer_error"] is not None
    assert "model exploded" in record["observer_error"]
