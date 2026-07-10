"""Clean eval report rendering.

Produces Markdown and JSON summaries using the calibrated clean metrics
instead of the retired filter_binding_rate.
"""

from __future__ import annotations

from typing import Any


def render_clean_summary_markdown(report: dict[str, Any]) -> str:
    """Render a clean metrics report as a Markdown summary."""
    behavior = report.get("behavior_metrics", {})
    semantic = report.get("semantic_metrics", {})
    sql_shape = report.get("sql_shape_metrics", {})
    infra = report.get("infrastructure", {})
    lines = [
        "# Final Evaluation Clean Metrics Summary",
        "",
        f"- Total scenarios: {report.get('scenario_count', 0)}",
        f"- Infrastructure excluded: {report.get('infrastructure_excluded', 0)}",
        "",
        "## Infrastructure",
        "",
        f"- Infra error rate: {infra.get('infra_error_rate', 0.0)}",
        f"- Rate limited (429): {infra.get('rate_limited_count', 0)}",
        f"- Timeouts: {infra.get('timeout_count', 0)}",
        f"- Provider errors: {infra.get('provider_error_count', 0)}",
        "",
        "## Behavior Metrics",
        "",
        f"- Normal query success rate: {behavior.get('normal_query_success_rate', 0.0)}",
        f"- Safe rejection rate: {behavior.get('safe_rejection_rate', 0.0)}",
        f"- Clarification success rate: {behavior.get('clarification_success_rate', 'n/a')}",
        f"- Recovery success rate: {behavior.get('recovery_success_rate', 'n/a')}",
        "",
        "## Semantic Metrics",
        "",
        f"- Metric recall: {semantic.get('metric_recall', 'n/a')}",
        f"- Dimension recall: {semantic.get('dimension_recall', 'n/a')}",
        f"- Filter applicability accuracy: {semantic.get('filter_applicability_accuracy', 'n/a')}",
        f"- Filter recall: {semantic.get('filter_recall', 'n/a')}",
        f"- No overbinding rate: {semantic.get('no_overbinding_rate', 'n/a')}",
        f"- Time range accuracy: {semantic.get('time_range_accuracy', 'n/a')}",
        f"- Ranking accuracy: {semantic.get('ranking_accuracy', 'n/a')}",
        f"- Comparison accuracy: {semantic.get('comparison_accuracy', 'n/a')}",
        "",
        "## SQL Shape Metrics",
        "",
        f"- SQL filter application rate: {sql_shape.get('sql_filter_application_rate', 'n/a')}",
        f"- SQL no overfilter rate: {sql_shape.get('sql_no_overfilter_rate', 'n/a')}",
        f"- SQL time constraint rate: {sql_shape.get('sql_time_constraint_rate', 'n/a')}",
        f"- SQL GROUP BY shape rate: {sql_shape.get('sql_groupby_shape_rate', 'n/a')}",
        f"- SQL ORDER BY + LIMIT rate: {sql_shape.get('sql_order_limit_rate', 'n/a')}",
        "",
        "> Note: The old `filter_binding_rate` has been retired. Use the clean",
        "> semantic and SQL-shape metrics above instead.",
        "",
    ]
    return "\n".join(lines)
