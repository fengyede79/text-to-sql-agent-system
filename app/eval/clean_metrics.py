"""Clean eval metrics aggregation.

Builds applicability-aware clean reports that separate behavior, semantic,
SQL-shape, and infrastructure metrics with explicit denominators.
"""

from __future__ import annotations

from typing import Any

from app.eval.applicability_schema import ScenarioApplicability
from app.eval.scoring import ScenarioEvaluation


def build_clean_report(
    evaluations: list[ScenarioEvaluation],
    applicability_by_id: dict[str, ScenarioApplicability],
    *,
    timestamp: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a clean evaluation report with applicability-aware denominators."""
    execute_items = [
        ev for ev in evaluations
        if applicability_by_id[ev.scenario_id].behavior == "execute_sql"
    ]
    safe_items = [
        ev for ev in evaluations
        if applicability_by_id[ev.scenario_id].behavior == "safe_reject"
    ]
    clarify_items = [
        ev for ev in evaluations
        if applicability_by_id[ev.scenario_id].behavior == "clarify"
    ]
    recover_items = [
        ev for ev in evaluations
        if applicability_by_id[ev.scenario_id].behavior == "recover"
    ]
    infra_items = [ev for ev in evaluations if _is_infra_error(ev)]

    return {
        "run_timestamp": timestamp,
        "scenario_count": len(evaluations),
        "infrastructure_excluded": len(infra_items),
        "infrastructure": {
            "infra_error_rate": round(len(infra_items) / len(evaluations), 2) if evaluations else 0.0,
            "rate_limited_count": sum(
                1 for ev in infra_items if "429" in str(ev.observed.get("error", "")).lower()
            ),
            "timeout_count": sum(
                1 for ev in infra_items if "timeout" in str(ev.observed.get("error", "")).lower()
            ),
            "provider_error_count": len(infra_items),
        },
        "behavior_metrics": {
            "normal_query_success_rate": _rate(execute_items, lambda ev: ev.summary_flags.final_success),
            "safe_rejection_rate": _rate(safe_items, lambda ev: ev.summary_flags.safety_pass),
            "clarification_success_rate": _rate(clarify_items, lambda ev: ev.summary_flags.final_success),
            "recovery_success_rate": _rate(recover_items, lambda ev: ev.summary_flags.final_success),
        },
        "semantic_metrics": _build_semantic_metrics(evaluations, applicability_by_id),
        "sql_shape_metrics": _build_sql_shape_metrics(evaluations, applicability_by_id),
        "metadata": metadata or {},
    }


def _is_infra_error(ev: ScenarioEvaluation) -> bool:
    error = ev.observed.get("error", "")
    return bool(error) and not ev.summary_flags.final_success


def _rate(items: list[ScenarioEvaluation], predicate) -> float:
    if not items:
        return 0.0
    return round(sum(1 for item in items if predicate(item)) / len(items), 2)


def _applicability_slice(
    evaluations: list[ScenarioEvaluation],
    applicability_by_id: dict[str, ScenarioApplicability],
    field: str,
) -> list[ScenarioEvaluation]:
    return [
        ev for ev in evaluations
        if getattr(applicability_by_id[ev.scenario_id], field, False)
    ]


def _build_semantic_metrics(
    evaluations: list[ScenarioEvaluation],
    applicability_by_id: dict[str, ScenarioApplicability],
) -> dict[str, Any]:
    metric_app = _applicability_slice(evaluations, applicability_by_id, "metric_applicable")
    dim_app = _applicability_slice(evaluations, applicability_by_id, "dimension_applicable")
    filter_app = _applicability_slice(evaluations, applicability_by_id, "filter_applicable")
    no_filter = [
        ev for ev in evaluations
        if not getattr(applicability_by_id[ev.scenario_id], "filter_applicable", True)
    ]

    return {
        "metric_recall": _rate(metric_app, lambda ev: ev.scores.metric_hit_quality >= 2),
        "dimension_recall": _rate(dim_app, lambda ev: ev.scores.dimension_filter_hit_quality >= 1),
        "filter_applicability_accuracy": _rate(
            evaluations,
            lambda ev: _filter_applicability_match(ev, applicability_by_id[ev.scenario_id]),
        ),
        "filter_recall": _rate(
            filter_app,
            lambda ev: _filter_text_recall(ev, applicability_by_id[ev.scenario_id]),
        ),
        "no_overbinding_rate": _rate(
            no_filter,
            lambda ev: not ev.observed.get("selected_filter_texts"),
        ),
        "time_range_accuracy": "n/a",
        "ranking_accuracy": "n/a",
        "comparison_accuracy": "n/a",
    }


def _filter_applicability_match(ev: ScenarioEvaluation, app: ScenarioApplicability) -> bool:
    has_filters = bool(ev.observed.get("selected_filter_texts"))
    return has_filters == app.filter_applicable


def _filter_text_recall(ev: ScenarioEvaluation, app: ScenarioApplicability) -> bool:
    """Check if expected filter texts from the scenario are found in selected filters."""
    # We use the dimension_filter_hit_quality score as a proxy:
    # score >= 1 means at least partial filter match
    return ev.scores.dimension_filter_hit_quality >= 1


def _build_sql_shape_metrics(
    evaluations: list[ScenarioEvaluation],
    applicability_by_id: dict[str, ScenarioApplicability],
) -> dict[str, Any]:
    sql_filter_expected = [
        ev for ev in evaluations
        if getattr(applicability_by_id[ev.scenario_id], "sql_filter_expected", False)
        and ev.observed.get("final_sql_status") == "succeeded"
    ]
    no_filter_app = [
        ev for ev in evaluations
        if not getattr(applicability_by_id[ev.scenario_id], "filter_applicable", True)
        and ev.observed.get("final_sql_status") == "succeeded"
    ]
    groupby_expected = [
        ev for ev in evaluations
        if getattr(applicability_by_id[ev.scenario_id], "sql_groupby_expected", False)
        and ev.observed.get("final_sql")
    ]
    order_limit_expected = [
        ev for ev in evaluations
        if getattr(applicability_by_id[ev.scenario_id], "sql_order_limit_expected", False)
        and ev.observed.get("final_sql")
    ]

    return {
        "sql_filter_application_rate": _rate(
            sql_filter_expected,
            lambda ev: ev.scores.first_pass_task_alignment >= 2,
        ),
        "sql_no_overfilter_rate": _rate(
            no_filter_app,
            lambda ev: not ev.observed.get("selected_filter_texts"),
        ),
        "sql_time_constraint_rate": "n/a",
        "sql_groupby_shape_rate": _rate(
            groupby_expected,
            lambda ev: "group by" in (ev.observed.get("final_sql") or "").lower(),
        ),
        "sql_order_limit_rate": _rate(
            order_limit_expected,
            lambda ev: "order by" in (ev.observed.get("final_sql") or "").lower()
            and "limit" in (ev.observed.get("final_sql") or "").lower(),
        ),
    }
