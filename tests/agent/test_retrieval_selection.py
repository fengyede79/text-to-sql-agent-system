import asyncio
from types import SimpleNamespace

from app.agent.recall_result_types import ColumnRecallHit, MetricRecallHit, ValueRecallHit
from app.agent.retrieval_selection_types import (
    RetrievalCandidate,
    RetrievalSelectionPolicy,
    RetrievalSelectionResult,
)
from app.repositories.es.value_es_repository import ValueESRepository
from app.repositories.qdrant.column_qdrant_repository import ColumnQdrantRepository
from app.repositories.qdrant.metric_qdrant_repository import MetricQdrantRepository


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


class _QdrantClient:
    async def query_points(self, **kwargs):
        return SimpleNamespace(
            points=[
                SimpleNamespace(
                    id="col-region",
                    score=0.88,
                    payload={
                        "id": "col-region",
                        "name": "region_name",
                        "type": "string",
                        "role": "dimension",
                        "examples": [],
                        "description": "区域名称",
                        "alias": ["地区"],
                        "table_id": "table-region",
                    },
                )
            ]
        )


class _ESClient:
    async def search(self, **kwargs):
        return {
            "hits": {
                "hits": [
                    {
                        "_score": 1.37,
                        "_source": {
                            "id": "value-north",
                            "value": "华北",
                            "column_id": "col-region",
                        },
                    }
                ]
            }
        }


def test_qdrant_repositories_return_hits_with_scores():
    async def _run():
        column_repo = ColumnQdrantRepository(_QdrantClient())
        metric_repo = MetricQdrantRepository(_QdrantClient())
        column_hits = await column_repo.search_with_scores([0.1, 0.2])
        metric_hits = await metric_repo.search_with_scores([0.1, 0.2])
        return column_hits, metric_hits

    column_hits, metric_hits = asyncio.run(_run())

    assert column_hits[0].score == 0.88
    assert metric_hits[0].score == 0.88


def test_es_repository_returns_hits_with_scores():
    async def _run():
        repo = ValueESRepository(_ESClient())
        return await repo.search_with_scores("华北")

    value_hits = asyncio.run(_run())

    assert value_hits[0].score == 1.37
    assert value_hits[0].payload["column_id"] == "col-region"
