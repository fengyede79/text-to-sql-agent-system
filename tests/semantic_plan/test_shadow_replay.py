from __future__ import annotations

import json

from app.semantic_plan.shadow.backends import FixtureShadowBackend
from app.semantic_plan.shadow.replay import replay_jsonl
from app.semantic_plan.shadow.runner import SemanticPlanShadowRunner
from app.semantic_plan.shadow.types import ShadowRuntimeConfig


VALID_PLAN = {
    "action": "run_query",
    "intent": "data_query",
    "normalized_query": "最近7天销售额",
    "metrics": ["销售额"],
    "dimensions": [],
    "filters": [],
    "time_range": {"text": "最近7天", "normalized": None, "grain": "day"},
    "comparison": {
        "type": "none",
        "direction": None,
        "limit": None,
        "text": "",
    },
    "missing_slots": [],
    "retrieval_queries": ["销售额", "最近7天"],
    "risk_flags": [],
    "confidence": 0.9,
    "reason": "fixture",
}


def test_replay_jsonl_writes_records_and_summary(tmp_path) -> None:
    input_path = tmp_path / "input.jsonl"
    output_path = tmp_path / "shadow.jsonl"
    summary_path = tmp_path / "summary.json"
    input_path.write_text(
        json.dumps({"sample_id": "s1", "input": "最近7天销售额"}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    runner = SemanticPlanShadowRunner(
        config=ShadowRuntimeConfig(enabled=True),
        backend=FixtureShadowBackend(VALID_PLAN),
    )
    summary = replay_jsonl(
        input_path=input_path,
        output_path=output_path,
        summary_path=summary_path,
        runner=runner,
    )
    assert summary["count"] == 1
    assert summary["schema_valid_rate"] == 1.0
    assert output_path.exists()
    assert summary_path.exists()
