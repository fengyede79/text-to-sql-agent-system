from __future__ import annotations

import json

from app.semantic_plan.shadow.logging import append_shadow_record, summarize_shadow_records
from app.semantic_plan.shadow.types import ShadowInferenceResult, ShadowSemanticPlanRecord


def make_record(parse_valid: bool, schema_valid: bool) -> ShadowSemanticPlanRecord:
    return ShadowSemanticPlanRecord.from_result(
        query_id="q-1",
        input="最近7天销售额",
        run_name="semantic-plan-sft-v1-1",
        result=ShadowInferenceResult(
            raw_prediction="{}",
            parse_valid=parse_valid,
            schema_valid=schema_valid,
            semantic_plan=None,
            error=None if schema_valid else "failed",
            latency_ms=10,
        ),
    )


def test_append_shadow_record_writes_jsonl(tmp_path) -> None:
    path = tmp_path / "shadow.jsonl"
    append_shadow_record(path, make_record(True, True))
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 1
    assert rows[0]["run_name"] == "semantic-plan-sft-v1-1"


def test_summarize_shadow_records() -> None:
    summary = summarize_shadow_records([
        make_record(True, True),
        make_record(False, False),
    ])
    assert summary["count"] == 2
    assert summary["parse_valid_rate"] == 0.5
    assert summary["schema_valid_rate"] == 0.5
    assert summary["latency_ms"]["max"] == 10
