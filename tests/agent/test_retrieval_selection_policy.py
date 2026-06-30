"""Tests for retrieval selection policy tuning."""

from app.agent.retrieval_selection_types import RetrievalSelectionPolicy


def test_retrieval_selection_policy_exposes_score_and_pruning_knobs():
    policy = RetrievalSelectionPolicy()

    assert policy.type_weights == {
        "metric": 1.0,
        "column": 0.85,
        "value": 0.75,
        "table": 0.60,
    }
    assert policy.match_count_bonus == 0.08
    assert policy.bound_value_bonus == 0.12
    assert policy.unbound_value_penalty == 0.25
    assert policy.metric_support_bonus == 0.10
    assert policy.metadata_missing_penalty == 0.10
    assert policy.max_metrics == 5
    assert policy.max_dimensions == 8
    assert policy.max_filters == 8
    assert policy.max_tables == 5


from app.agent.nodes.retrieval_selection import _apply_policy
from app.agent.retrieval_selection_types import RetrievalCandidate, RetrievalSelectionPolicy


def test_value_with_bound_column_and_multi_keyword_support_outranks_unbound_value():
    policy = RetrievalSelectionPolicy()
    candidates = [
        RetrievalCandidate(
            candidate_type="value",
            source_node="recall_value",
            entity_id="value-north",
            entity_name="华北",
            table_name="region_name",
            raw_score=0.62,
            bound_column_name="region_name",
            sql_hints={"column_id": "col-region", "table_id": "table-region"},
            match_signals=["value_recall_hit"],
            evidence=["华北"],
        ),
        RetrievalCandidate(
            candidate_type="value",
            source_node="recall_value",
            entity_id="value-north-loose",
            entity_name="华北",
            table_name=None,
            raw_score=0.70,
            bound_column_name=None,
            sql_hints={"column_id": "col-missing", "table_id": None},
            match_signals=["value_recall_hit"],
            evidence=["华北"],
        ),
    ]
    candidates[0].sql_hints["match_count"] = 2
    candidates[1].sql_hints["match_count"] = 1

    ranked = _apply_policy(candidates, policy)

    assert ranked[0].entity_id == "value-north"
    assert ranked[1].dropped_reason == "unbound_value"


def test_metric_with_supported_columns_gets_policy_bonus():
    policy = RetrievalSelectionPolicy()
    metric = RetrievalCandidate(
        candidate_type="metric",
        source_node="recall_metric",
        entity_id="metric-gmv",
        entity_name="GMV",
        table_name=None,
        raw_score=0.70,
        sql_hints={
            "relevant_columns": ["col-order-amount"],
            "supported_column_ids": ["col-order-amount"],
            "match_count": 1,
        },
    )
    isolated_metric = RetrievalCandidate(
        candidate_type="metric",
        source_node="recall_metric",
        entity_id="metric-gmv-loose",
        entity_name="GMV",
        table_name=None,
        raw_score=0.74,
        sql_hints={
            "relevant_columns": ["col-order-amount"],
            "supported_column_ids": [],
            "match_count": 1,
        },
    )

    ranked = _apply_policy([isolated_metric, metric], policy)

    assert ranked[0].entity_id == "metric-gmv"
