from app.agent.recall_result_types import ColumnRecallHit, MetricRecallHit, ValueRecallHit
from app.agent.retrieval_selection_types import (
    RetrievalCandidate,
    RetrievalSelectionPolicy,
    RetrievalSelectionResult,
)


def test_recall_hits_keep_entity_and_backend_score_together():
    metric_hit = MetricRecallHit(
        entity_id="metric-gmv",
        entity_name="GMV",
        score=0.93,
        payload={"description": "成交额"},
    )
    column_hit = ColumnRecallHit(
        entity_id="col-region",
        entity_name="region_name",
        score=0.81,
        payload={"table_id": "table-region"},
    )
    value_hit = ValueRecallHit(
        entity_id="value-north",
        entity_name="华北",
        score=1.42,
        payload={"column_id": "col-region"},
    )

    assert metric_hit.score == 0.93
    assert column_hit.payload["table_id"] == "table-region"
    assert value_hit.payload["column_id"] == "col-region"


def test_retrieval_candidate_defaults_are_selection_friendly():
    candidate = RetrievalCandidate(
        candidate_type="metric",
        source_node="recall_metric",
        entity_id="metric-gmv",
        entity_name="GMV",
        table_name="fact_order",
        raw_score=0.91,
    )

    assert candidate.normalized_score is None
    assert candidate.selection_score is None
    assert candidate.match_signals == []
    assert candidate.evidence == []
    assert candidate.sql_hints == {}
    assert candidate.bound_column_name is None
    assert candidate.dropped_reason is None


def test_retrieval_selection_policy_has_stable_default_weights_and_limits():
    policy = RetrievalSelectionPolicy()

    assert policy.type_weights == {
        "metric": 1.0,
        "column": 0.85,
        "value": 0.75,
        "table": 0.60,
    }
    assert policy.max_metrics == 5
    assert policy.max_dimensions == 8
    assert policy.max_filters == 8
    assert policy.max_tables == 5


def test_retrieval_selection_result_keeps_structured_outputs_and_prompt_context():
    result = RetrievalSelectionResult(
        selected_metrics=[],
        selected_dimensions=[],
        selected_filters=[],
        selected_tables=[],
        dropped_candidates=[],
        selection_summary={"selected_total": 0},
        prompt_context="Resolved Metrics:\n- none",
    )

    assert result.selection_summary["selected_total"] == 0
    assert result.prompt_context.startswith("Resolved Metrics:")
