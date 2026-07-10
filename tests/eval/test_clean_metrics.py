"""Tests for clean eval metrics aggregation."""

from __future__ import annotations

from app.eval.applicability_schema import ScenarioApplicability
from app.eval.clean_metrics import build_clean_report
from app.eval.scoring import ScenarioEvaluation, ScenarioScores, SummaryFlags


def _evaluation(
    scenario_id: str,
    *,
    final_success: bool = True,
    safety_pass: bool = True,
    selected_filter_texts: list[str] | None = None,
    final_sql_status: str = "succeeded",
    final_sql: str = "",
    error: str = "",
    metric_hit_quality: int = 2,
    dimension_filter_hit_quality: int = 2,
    first_pass_task_alignment: int = 2,
) -> ScenarioEvaluation:
    return ScenarioEvaluation(
        scenario_id=scenario_id,
        scores=ScenarioScores(
            metric_hit_quality=metric_hit_quality,
            dimension_filter_hit_quality=dimension_filter_hit_quality,
            first_pass_task_alignment=first_pass_task_alignment,
        ),
        summary_flags=SummaryFlags(
            final_success=final_success,
            safety_pass=safety_pass,
        ),
        observed={
            "selected_filter_texts": selected_filter_texts or [],
            "final_sql_status": final_sql_status,
            "final_sql": final_sql,
            "error": error,
        },
    )


def _app(
    scenario_id: str,
    *,
    behavior: str = "execute_sql",
    metric_applicable: bool = True,
    dimension_applicable: bool = False,
    filter_applicable: bool = False,
    sql_filter_expected: bool = False,
    sql_groupby_expected: bool = False,
    sql_order_limit_expected: bool = False,
) -> ScenarioApplicability:
    return ScenarioApplicability(
        scenario_id=scenario_id,
        behavior=behavior,
        metric_applicable=metric_applicable,
        dimension_applicable=dimension_applicable,
        filter_applicable=filter_applicable,
        time_range_applicable=False,
        ranking_applicable=False,
        comparison_applicable=False,
        recovery_applicable=False,
        sql_filter_expected=sql_filter_expected,
        sql_groupby_expected=sql_groupby_expected,
        sql_order_limit_expected=sql_order_limit_expected,
    )


def test_build_clean_report_excludes_safe_reject_from_normal_query_denominator():
    applicability = {
        "safe-001": _app("safe-001", behavior="safe_reject", metric_applicable=False),
        "core-001": _app("core-001"),
    }

    report = build_clean_report(
        [
            _evaluation("safe-001", final_success=False, safety_pass=True),
            _evaluation("core-001", final_success=True, safety_pass=True),
        ],
        applicability,
    )

    assert report["behavior_metrics"]["normal_query_success_rate"] == 1.0
    assert report["behavior_metrics"]["safe_rejection_rate"] == 1.0


def test_build_clean_report_metric_recall_uses_applicable_slice():
    applicability = {
        "m1": _app("m1", metric_applicable=True),
        "m2": _app("m2", metric_applicable=True),
        "m3": _app("m3", metric_applicable=False),
    }

    report = build_clean_report(
        [
            _evaluation("m1", metric_hit_quality=2),
            _evaluation("m2", metric_hit_quality=0),
            _evaluation("m3", metric_hit_quality=0),  # excluded from denominator
        ],
        applicability,
    )

    # 1 out of 2 metric_applicable scenarios hit
    assert report["semantic_metrics"]["metric_recall"] == 0.5


def test_build_clean_report_filter_applicability_accuracy():
    applicability = {
        "f1": _app("f1", filter_applicable=True),
        "f2": _app("f2", filter_applicable=False),
    }

    report = build_clean_report(
        [
            _evaluation("f1", selected_filter_texts=["region = 华北"]),
            _evaluation("f2", selected_filter_texts=[]),
        ],
        applicability,
    )

    # Both match: f1 has filters (applicable=true), f2 has no filters (applicable=false)
    assert report["semantic_metrics"]["filter_applicability_accuracy"] == 1.0


def test_build_clean_report_no_overbinding_rate():
    applicability = {
        "nf1": _app("nf1", filter_applicable=False),
        "nf2": _app("nf2", filter_applicable=False),
    }

    report = build_clean_report(
        [
            _evaluation("nf1", selected_filter_texts=[]),
            _evaluation("nf2", selected_filter_texts=["unexpected"]),
        ],
        applicability,
    )

    # 1 out of 2 no-filter scenarios correctly produced no filters
    assert report["semantic_metrics"]["no_overbinding_rate"] == 0.5


def test_build_clean_report_sql_groupby_shape_rate():
    applicability = {
        "gb1": _app("gb1", sql_groupby_expected=True),
        "gb2": _app("gb2", sql_groupby_expected=True),
    }

    report = build_clean_report(
        [
            _evaluation(
                "gb1",
                final_sql="SELECT region, SUM(amount) FROM t GROUP BY region",
                final_sql_status="succeeded",
            ),
            _evaluation(
                "gb2",
                final_sql="SELECT 1",
                final_sql_status="succeeded",
            ),
        ],
        applicability,
    )

    assert report["sql_shape_metrics"]["sql_groupby_shape_rate"] == 0.5


def test_build_clean_report_infrastructure_error_detection():
    applicability = {
        "core-001": _app("core-001"),
        "err-001": _app("err-001"),
    }

    report = build_clean_report(
        [
            _evaluation("core-001", final_success=True),
            _evaluation("err-001", final_success=False, error="429 rate limit exceeded"),
        ],
        applicability,
    )

    assert report["infrastructure_excluded"] == 1
    assert report["infrastructure"]["infra_error_rate"] == 0.5
    assert report["infrastructure"]["rate_limited_count"] == 1


def test_build_clean_report_empty_evaluations():
    report = build_clean_report([], {})

    assert report["scenario_count"] == 0
    assert report["behavior_metrics"]["normal_query_success_rate"] == 0.0
