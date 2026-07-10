from __future__ import annotations

import json
from pathlib import Path

from app.semantic_plan.shadow.logging import append_shadow_record, summarize_shadow_records
from app.semantic_plan.shadow.runner import SemanticPlanShadowRunner
from app.semantic_plan.shadow.types import ShadowSemanticPlanRecord


def _load_jsonl(path: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def replay_jsonl(
    *,
    input_path: Path,
    output_path: Path,
    summary_path: Path,
    runner: SemanticPlanShadowRunner,
) -> dict:
    records: list[ShadowSemanticPlanRecord] = []
    if output_path.exists():
        output_path.unlink()
    for index, row in enumerate(_load_jsonl(input_path), start=1):
        query_id = row.get("sample_id") or row.get("id") or f"row-{index}"
        input_text = row["input"]
        record = runner.run(query_id=query_id, input_text=input_text)
        append_shadow_record(output_path, record)
        records.append(record)
    summary = summarize_shadow_records(records)
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return summary
