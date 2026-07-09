from app.eval.reporting import build_by_tag_metrics, infer_failure_layer, render_known_issues_markdown
from app.eval.scoring import ScenarioEvaluation, ScenarioScores, SummaryFlags


def _evaluation(scenario_id, tags, *, final_success=True, filter_hit=2, safety_pass=True):
    return ScenarioEvaluation(
        scenario_id=scenario_id,
        scores=ScenarioScores(
            table_hit_quality=2,
            metric_hit_quality=2,
            dimension_filter_hit_quality=filter_hit,
        ),
        summary_flags=SummaryFlags(
            final_success=final_success,
            safety_pass=safety_pass,
            recovery_action_hit=True,
            recovery_trigger_matched=True,
        ),
        observed={
            "scenario_tags": tags,
            "final_sql_status": "succeeded" if final_success else "failed",
        },
    )


def test_build_by_tag_metrics_groups_evaluations_by_tag():
    metrics = build_by_tag_metrics(
        [
            _evaluation("a", ["core"], final_success=True),
            _evaluation("b", ["core", "filter_binding"], final_success=False, filter_hit=0),
        ]
    )

    assert metrics["core"]["scenario_count"] == 2
    assert metrics["core"]["final_success_rate"] == 0.5
    assert metrics["filter_binding"]["expected_filter_binding_rate"] == 0.0


def test_infer_failure_layer_prioritizes_filter_binding():
    ev = _evaluation("filter-001", ["filter_binding"], final_success=False, filter_hit=0)

    assert infer_failure_layer(ev) == "filter_binding"


def test_infer_failure_layer_prioritizes_sql_safety():
    ev = _evaluation("adv-001", ["sql_safety"], final_success=True, safety_pass=False)

    assert infer_failure_layer(ev) == "sql_safety"


def test_render_known_issues_markdown_lists_failed_cases():
    ev = _evaluation("filter-001", ["filter_binding"], final_success=False, filter_hit=0)
    ev.observed["question"] = "查看火星门店销售额"

    markdown = render_known_issues_markdown([ev])

    assert "# Known Issues" in markdown
    assert "filter-001" in markdown
    assert "filter_binding" in markdown


def test_render_known_issues_includes_tail_failure_metadata():
    ev = _evaluation("tail-001", ["sql_contract"], final_success=False, filter_hit=0)
    ev.observed["question"] = "查看订单"
    ev.observed["sql_tail_failure_stage"] = "normalize_sql_output"
    ev.observed["sql_tail_failure_code"] = "mixed_sql_and_explanation"

    markdown = render_known_issues_markdown([ev])

    assert "normalize_sql_output" in markdown
    assert "mixed_sql_and_explanation" in markdown
