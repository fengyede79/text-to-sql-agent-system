from __future__ import annotations

import json
from pathlib import Path

from app.semantic_plan.shadow.types import ShadowSemanticPlanRecord


def append_shadow_record(path: Path, record: ShadowSemanticPlanRecord) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record.model_dump(), ensure_ascii=False) + "\n")


def summarize_shadow_records(records: list[ShadowSemanticPlanRecord]) -> dict:
    count = len(records)
    if count == 0:
        return {
            "count": 0,
            "parse_valid_rate": 0.0,
            "schema_valid_rate": 0.0,
            "latency_ms": {"min": 0, "max": 0, "avg": 0.0},
        }
    latencies = [record.latency_ms for record in records]
    return {
        "count": count,
        "parse_valid_rate": sum(1 for r in records if r.parse_valid) / count,
        "schema_valid_rate": sum(1 for r in records if r.schema_valid) / count,
        "latency_ms": {
            "min": min(latencies),
            "max": max(latencies),
            "avg": sum(latencies) / count,
        },
    }
