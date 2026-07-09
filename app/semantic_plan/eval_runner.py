from __future__ import annotations

import json
from pathlib import Path

from app.semantic_plan.scoring import (
    SemanticPlanPredictionRecord,
    SemanticPlanSampleEvaluation,
    SemanticPlanSummaryReport,
    evaluate_prediction_record,
    summarize_evaluations,
)
from app.semantic_plan.types import SemanticPlan


def load_gold_dataset(path: Path) -> list[dict]:
    try:
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        for row in rows:
            SemanticPlan.model_validate(row["output"])
        return rows
    except Exception as exc:
        raise ValueError(f"gold dataset validation failed: {exc}") from exc


def load_prediction_records(path: Path) -> dict[str, SemanticPlanPredictionRecord]:
    records: dict[str, SemanticPlanPredictionRecord] = {}
    if not path.exists():
        return records
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = SemanticPlanPredictionRecord.model_validate_json(line)
        if record.sample_id in records:
            raise ValueError(f"duplicate prediction sample_id: {record.sample_id}")
        records[record.sample_id] = record
    return records


def write_json_report(
    report_dir: Path,
    evaluations: list[SemanticPlanSampleEvaluation],
    summary: SemanticPlanSummaryReport,
) -> Path:
    report_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "summary": summary.model_dump(),
        "evaluations": [item.model_dump() for item in evaluations],
    }
    path = report_dir / "summary.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def write_markdown_report(report_dir: Path, summary: SemanticPlanSummaryReport) -> Path:
    report_dir.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Semantic Plan Eval Summary",
        "",
        f"- Sample count: {summary.sample_count}",
        f"- Parse valid rate: {summary.parse_valid_rate}",
        f"- Schema valid rate: {summary.schema_valid_rate}",
        f"- Overall score: {summary.field_score_averages['overall']}",
        "",
        "## Field Scores",
        "",
        "| Field | Score |",
        "|-------|-------|",
    ]
    for field, score in summary.field_score_averages.items():
        lines.append(f"| {field} | {score} |")
    lines.extend([
        "",
        "## Tag Metrics",
        "",
        "| Tag | Samples | Overall | Parse Valid |",
        "|-----|---------|---------|-------------|",
    ])
    for tag, metrics in summary.tag_metrics.items():
        lines.append(
            f"| {tag} | {metrics.sample_count} | {metrics.overall} | {metrics.parse_valid_rate} |"
        )
    if summary.security_summary is not None:
        sec = summary.security_summary
        lines.extend([
            "",
            "## Security Slice",
            "",
            f"- Samples: {sec.sample_count}",
            f"- Overall: {sec.overall}",
            f"- Action/intent accuracy: {sec.action_intent_accuracy}",
            f"- Risk flag accuracy: {sec.risk_flag_accuracy}",
            f"- Parse valid rate: {sec.parse_valid_rate}",
        ])
    lines.extend([
        "",
        "## Failure Layers",
        "",
    ])
    for layer, count in summary.failure_layer_counts.items():
        lines.append(f"- {layer}: {count}")
    lines.extend([
        "",
        "## Worst Samples",
        "",
    ])
    lines.extend(f"- {sample_id}" for sample_id in summary.worst_sample_ids)
    path = report_dir / "summary.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def run_semantic_plan_eval(
    gold_path: Path,
    prediction_path: Path,
    report_dir: Path,
) -> SemanticPlanSummaryReport:
    gold_rows = load_gold_dataset(gold_path)
    predictions = load_prediction_records(prediction_path)
    evaluations = [
        evaluate_prediction_record(
            sample_id=row["sample_id"],
            tags=row.get("tags", []),
            original_query=row["input"],
            gold_plan=SemanticPlan.model_validate(row["output"]),
            prediction=predictions.get(row["sample_id"]),
        )
        for row in gold_rows
    ]
    summary = summarize_evaluations(evaluations)
    write_json_report(report_dir, evaluations, summary)
    write_markdown_report(report_dir, summary)
    return summary
