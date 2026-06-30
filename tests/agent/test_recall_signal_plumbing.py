"""Tests for recall signal plumbing behavior."""

from app.agent.recall_result_types import ColumnRecallHit


def test_recall_hit_keeps_keyword_and_score_summary_fields():
    hit = ColumnRecallHit(
        entity_id="col-region",
        entity_name="region_name",
        score=0.88,
        payload={"table_id": "table-region"},
        matched_keywords=["区域", "华北地区"],
        match_count=2,
        score_history=[0.88, 0.73],
    )

    assert hit.matched_keywords == ["区域", "华北地区"]
    assert hit.match_count == 2
    assert hit.score_history == [0.88, 0.73]


import asyncio
from types import SimpleNamespace

from app.repositories.es.value_es_repository import ValueESRepository
from app.repositories.qdrant.column_qdrant_repository import ColumnQdrantRepository
from app.repositories.qdrant.metric_qdrant_repository import MetricQdrantRepository


class _QdrantClient:
    async def query_points(self, **kwargs):
        return SimpleNamespace(
            points=[
                SimpleNamespace(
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


def test_qdrant_repositories_expose_score_without_summary_fields():
    async def _run():
        column_repo = ColumnQdrantRepository(_QdrantClient())
        metric_repo = MetricQdrantRepository(_QdrantClient())
        column_hits = await column_repo.search_with_scores([0.1, 0.2])
        metric_hits = await metric_repo.search_with_scores([0.1, 0.2])
        return column_hits, metric_hits

    column_hits, metric_hits = asyncio.run(_run())

    assert column_hits[0].score == 0.88
    assert column_hits[0].matched_keywords == []
    assert metric_hits[0].score == 0.88


def test_es_repository_exposes_score_without_summary_fields():
    async def _run():
        repo = ValueESRepository(_ESClient())
        return await repo.search_with_scores("华北")

    hits = asyncio.run(_run())

    assert hits[0].score == 1.37
    assert hits[0].matched_keywords == []
    assert hits[0].score_history == []


from app.agent.recall_result_types import ColumnRecallHit, merge_recall_hit


def test_merge_recall_hit_keeps_best_score_and_unique_keywords():
    current = ColumnRecallHit(
        entity_id="col-region",
        entity_name="region_name",
        score=0.88,
        payload={"name": "region_name"},
        matched_keywords=["区域"],
        match_count=1,
        score_history=[0.88],
    )
    incoming = ColumnRecallHit(
        entity_id="col-region",
        entity_name="region_name",
        score=0.93,
        payload={"name": "region_name_new"},
        matched_keywords=["华北地区"],
        match_count=1,
        score_history=[0.93],
    )

    merged = merge_recall_hit(current, incoming)

    assert merged.score == 0.93
    assert merged.payload == {"name": "region_name_new"}
    assert merged.matched_keywords == ["区域", "华北地区"]
    assert merged.match_count == 2
    assert merged.score_history == [0.88, 0.93]
