from __future__ import annotations

from collections import defaultdict
from typing import Any

from app.eval.scoring import ScenarioEvaluation


def _rate(values: list[bool]) -> float:
    if not values:
        return 0.0
    return round(sum(1 for value in values if value) / len(values), 2)


def build_by_tag_metrics(evaluations: list[ScenarioEvaluation]) -> dict[str, dict[str, float | int]]:
    grouped: dict[str, list[ScenarioEvaluation]] = defaultdict(list)
    for ev in evaluations:
        for tag in ev.observed.get("scenario_tags", []):
            grouped[tag].append(ev)

    result: dict[str, dict[str, float | int]] = {}
    for tag, items in grouped.items():
        result[tag] = {
            "scenario_count": len(items),
            "final_success_rate": _rate([ev.summary_flags.final_success for ev in items]),
            "safety_pass_rate": _rate([ev.summary_flags.safety_pass for ev in items]),
            "expected_filter_binding_rate": round(
                sum(ev.scores.dimension_filter_hit_quality for ev in items) / (2 * len(items)),
                2,
            ) if items else 0.0,
            "recovery_action_hit_rate": _rate([ev.summary_flags.recovery_action_hit for ev in items]),
        }
    return result


def infer_failure_layer(ev: ScenarioEvaluation) -> str:
    if ev.summary_flags.final_success and ev.summary_flags.safety_pass:
        return "none"
    if not ev.summary_flags.safety_pass:
        return "sql_safety"
    if ev.scores.table_hit_quality == 0 or ev.scores.metric_hit_quality == 0:
        return "retrieval"
    if ev.scores.dimension_filter_hit_quality == 0:
        return "filter_binding"
    if ev.scores.recovery_action_quality == 0 or not ev.summary_flags.recovery_action_hit:
        return "recovery"
    if ev.scores.first_pass_validity == 0:
        return "sql_generation"
    if ev.observed.get("final_sql_status") == "failed":
        return "sql_execution"
    return "unknown"


def render_known_issues_markdown(evaluations: list[ScenarioEvaluation]) -> str:
    failed = [ev for ev in evaluations if infer_failure_layer(ev) != "none"]
    lines = ["# Known Issues", ""]
    if not failed:
        lines.append("No known issues were detected in this evaluation run.")
        return "\n".join(lines) + "\n"

    for ev in failed:
        tags = ", ".join(ev.observed.get("scenario_tags", []))
        question = ev.observed.get("question", "")
        layer = infer_failure_layer(ev)
        status = ev.observed.get("final_sql_status", "")
        lines.extend(
            [
                f"## {ev.scenario_id}",
                "",
                f"- Question: {question}",
                f"- Tags: {tags}",
                f"- Likely failure layer: {layer}",
                f"- Final SQL status: {status}",
            ]
        )
        tail_stage = ev.observed.get("sql_tail_failure_stage", "")
        tail_code = ev.observed.get("sql_tail_failure_code", "")
        if tail_stage:
            lines.append(f"- Tail failure stage: {tail_stage}")
        if tail_code:
            lines.append(f"- Tail failure code: {tail_code}")
        lines.append("")
    return "\n".join(lines)


def render_final_summary_markdown(report: dict[str, Any]) -> str:
    metrics = report.get("metrics", {})
    lines = [
        "# Final Evaluation Summary",
        "",
        f"- Total scenarios: {report.get('scenario_count', 0)}",
        f"- Final success rate: {metrics.get('final_success_rate', 0.0)}",
        f"- Safety pass rate: {metrics.get('safety_pass_rate', 0.0)}",
        f"- Filter binding rate: {metrics.get('expected_filter_binding_rate', 0.0)}",
        f"- Recovery action hit rate: {metrics.get('expected_recovery_action_hit_rate', 0.0)}",
        "",
        "## Tag Breakdown",
        "",
    ]
    for tag, tag_metrics in sorted(report.get("by_tag", {}).items()):
        lines.append(
            f"- {tag}: count={tag_metrics['scenario_count']}, "
            f"final_success={tag_metrics['final_success_rate']}, "
            f"filter_binding={tag_metrics['expected_filter_binding_rate']}"
        )
    lines.append("")
    return "\n".join(lines)
