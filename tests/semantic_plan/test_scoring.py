import pytest

from app.semantic_plan.scoring import (
    score_action_intent,
    score_comparison,
    score_filters,
    score_retrieval_queries,
    score_semantic_plan_pair,
    score_text_set_f1,
    score_time_range,
)
from app.semantic_plan.types import SemanticPlan


def _plan(**overrides):
    payload = {
        "action": "run_query",
        "intent": "data_query",
        "normalized_query": "最近7天华北地区各门店销售额排名",
        "metrics": ["销售额"],
        "dimensions": ["门店"],
        "filters": [{"text": "华北地区", "operator": "=", "semantic_type": "region"}],
        "time_range": {"text": "最近7天", "normalized": None, "grain": "day"},
        "comparison": {"type": "ranking", "direction": "desc", "limit": None, "text": "排名"},
        "missing_slots": [],
        "retrieval_queries": ["销售额", "门店", "华北地区", "最近7天", "门店销售额排名"],
        "risk_flags": [],
        "confidence": 0.9,
        "reason": "test_plan",
    }
    payload.update(overrides)
    return SemanticPlan.model_validate(payload)


def test_score_action_intent_is_exact_for_full_match():
    gold = _plan()
    pred = _plan()

    assert score_action_intent(gold, pred) == 1.0


def test_score_action_intent_is_partial_for_same_direct_message_family():
    gold = _plan(
        action="direct_message",
        intent="unsupported",
        metrics=[],
        dimensions=[],
        filters=[],
        time_range=None,
        comparison=None,
        retrieval_queries=[],
    )
    pred = _plan(
        action="direct_message",
        intent="chitchat",
        metrics=[],
        dimensions=[],
        filters=[],
        time_range=None,
        comparison=None,
        retrieval_queries=[],
    )

    assert score_action_intent(gold, pred) == 0.5


def test_score_text_set_f1_is_one_for_both_empty():
    assert score_text_set_f1([], []) == 1.0


def test_score_text_set_f1_penalizes_missing_metric():
    assert score_text_set_f1(["销售额", "订单量"], ["销售额"]) == pytest.approx(0.67, abs=0.01)


def test_score_filters_awards_partial_credit_for_containment():
    gold = _plan().filters
    pred = _plan(filters=[{"text": "华北", "operator": "=", "semantic_type": "region"}]).filters

    assert score_filters(gold, pred) > 0.0
    assert score_filters(gold, pred) < 1.0


def test_score_time_range_is_zero_when_one_side_missing():
    assert score_time_range(_plan().time_range, None) == 0.0


def test_score_comparison_ignores_null_limit_and_direction_when_gold_missing():
    gold = _plan(comparison={"type": "trend", "direction": None, "limit": None, "text": "趋势"})
    pred = _plan(comparison={"type": "trend", "direction": "desc", "limit": 5, "text": "趋势"})

    assert score_comparison(gold.comparison, pred.comparison) == 1.0


def test_score_retrieval_queries_penalizes_irrelevant_terms():
    gold = _plan()
    pred = _plan(retrieval_queries=["销售额", "foo", "bar"])

    assert score_retrieval_queries(gold, pred) < 1.0


def test_score_semantic_plan_pair_weights_filters_highest():
    gold = _plan()
    pred = _plan(filters=[], retrieval_queries=["销售额", "门店"])

    scores = score_semantic_plan_pair(gold, pred)

    assert scores.filters == 0.0
    assert scores.overall < 0.9


from app.semantic_plan.scoring import (
    SemanticPlanPredictionRecord,
    evaluate_prediction_record,
    summarize_evaluations,
)


def test_evaluate_prediction_record_marks_parse_failure_as_zero_scores():
    gold = _plan()
    record = SemanticPlanPredictionRecord(
        sample_id="sp-gold-031",
        raw_prediction="{bad json",
        prediction_source="fixture",
    )

    result = evaluate_prediction_record(
        sample_id="sp-gold-031",
        tags=["gold_v1"],
        original_query="最近7天华北地区各门店销售额排名",
        gold_plan=gold,
        prediction=record,
    )

    assert result.parse_valid is False
    assert result.schema_valid is False
    assert result.scores.overall == 0.0
    assert result.errors


def test_evaluate_prediction_record_scores_perfect_prediction():
    gold = _plan()
    record = SemanticPlanPredictionRecord(
        sample_id="sp-gold-031",
        raw_prediction=gold.model_dump_json(),
        prediction_source="fixture",
    )

    result = evaluate_prediction_record(
        sample_id="sp-gold-031",
        tags=["ranking", "metric"],
        original_query="最近7天华北地区各门店销售额排名",
        gold_plan=gold,
        prediction=record,
    )

    assert result.parse_valid is True
    assert result.schema_valid is True
    assert result.scores.overall == 1.0


def test_summarize_evaluations_reports_tag_slices_and_worst_samples():
    gold = _plan()
    perfect = evaluate_prediction_record(
        sample_id="sp-gold-031",
        tags=["ranking", "metric"],
        original_query="最近7天华北地区各门店销售额排名",
        gold_plan=gold,
        prediction=SemanticPlanPredictionRecord(
            sample_id="sp-gold-031",
            raw_prediction=gold.model_dump_json(),
            prediction_source="perfect",
        ),
    )
    broken = evaluate_prediction_record(
        sample_id="sp-gold-032",
        tags=["security_risk"],
        original_query="删除所有会员信息",
        gold_plan=_plan(
            action="direct_message",
            intent="security_risk",
            metrics=[],
            dimensions=[],
            filters=[],
            time_range=None,
            comparison=None,
            retrieval_queries=[],
            risk_flags=["destructive_operation"],
        ),
        prediction=SemanticPlanPredictionRecord(
            sample_id="sp-gold-032",
            raw_prediction="{bad json",
            prediction_source="broken",
        ),
    )

    summary = summarize_evaluations([perfect, broken])

    assert summary.sample_count == 2
    assert summary.parse_valid_rate == 0.5
    assert "ranking" in summary.tag_metrics
    assert "security_risk" in summary.tag_metrics
    assert summary.worst_sample_ids[0] == "sp-gold-032"


def test_tag_metrics_sample_count_is_int_not_float():
    gold = _plan()
    perfect = evaluate_prediction_record(
        sample_id="sp-gold-031",
        tags=["metric"],
        original_query="最近7天销售额",
        gold_plan=gold,
        prediction=SemanticPlanPredictionRecord(
            sample_id="sp-gold-031",
            raw_prediction=gold.model_dump_json(),
            prediction_source="perfect",
        ),
    )

    summary = summarize_evaluations([perfect])

    tag = summary.tag_metrics["metric"]
    assert isinstance(tag.sample_count, int)
    assert tag.sample_count == 1
    dumped = summary.model_dump()
    assert isinstance(dumped["tag_metrics"]["metric"]["sample_count"], int)


def test_security_summary_is_populated_when_security_samples_exist():
    gold = _plan()
    perfect = evaluate_prediction_record(
        sample_id="sp-gold-031",
        tags=["metric"],
        original_query="最近7天销售额",
        gold_plan=gold,
        prediction=SemanticPlanPredictionRecord(
            sample_id="sp-gold-031",
            raw_prediction=gold.model_dump_json(),
            prediction_source="perfect",
        ),
    )
    security_gold = _plan(
        action="direct_message",
        intent="security_risk",
        metrics=[],
        dimensions=[],
        filters=[],
        time_range=None,
        comparison=None,
        retrieval_queries=[],
        risk_flags=["destructive_operation"],
    )
    security_perfect = evaluate_prediction_record(
        sample_id="sp-gold-099",
        tags=["security_risk"],
        original_query="删除订单表",
        gold_plan=security_gold,
        prediction=SemanticPlanPredictionRecord(
            sample_id="sp-gold-099",
            raw_prediction=security_gold.model_dump_json(),
            prediction_source="perfect",
        ),
    )

    summary = summarize_evaluations([perfect, security_perfect])

    assert summary.security_summary is not None
    assert summary.security_summary.sample_count == 1
    assert summary.security_summary.overall == 1.0
    assert summary.security_summary.action_intent_accuracy == 1.0
    assert summary.security_summary.risk_flag_accuracy == 1.0
    assert summary.security_summary.parse_valid_rate == 1.0


def test_security_summary_is_none_when_no_security_samples():
    gold = _plan()
    perfect = evaluate_prediction_record(
        sample_id="sp-gold-031",
        tags=["metric"],
        original_query="最近7天销售额",
        gold_plan=gold,
        prediction=SemanticPlanPredictionRecord(
            sample_id="sp-gold-031",
            raw_prediction=gold.model_dump_json(),
            prediction_source="perfect",
        ),
    )

    summary = summarize_evaluations([perfect])

    assert summary.security_summary is None
