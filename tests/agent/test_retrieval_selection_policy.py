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
