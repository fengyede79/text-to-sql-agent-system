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


import asyncio
from unittest.mock import AsyncMock, patch

from app.agent.nodes.recall_column import recall_column
from app.agent.recall_result_types import ColumnRecallHit


class _Runtime:
    def __init__(self, context):
        self.context = context
        self.messages = []

    @property
    def stream_writer(self):
        return self.messages.append


def test_recall_column_aggregates_hits_by_entity_and_keyword():
    state = {"query": "华北地区GMV", "keywords": ["区域"]}
    runtime = _Runtime(
        {
            "column_qdrant_repository": SimpleNamespace(),
            "embedding_client": SimpleNamespace(client=None),
        }
    )

    async def _run():
        with patch("app.agent.nodes.recall_column.load_prompt", return_value="{query}"), patch(
            "app.agent.nodes.recall_column.PromptTemplate"
        ) as prompt_mock, patch(
            "app.agent.nodes.recall_column.JsonOutputParser"
        ) as parser_mock, patch(
            "app.agent.nodes.recall_column.llm"
        ) as llm_mock:
            parser_mock.return_value = object()
            chain_mock = AsyncMock()
            chain_mock.ainvoke = AsyncMock(return_value=["华北地区"])
            prompt_mock.return_value.__or__.return_value.__or__.return_value = chain_mock
            llm_mock.__or__ = None

            runtime.context["embedding_client"].client = object()
            runtime.context["embedding_client"].embed_query = AsyncMock(side_effect=[[0.1], [0.2]])
            runtime.context["column_qdrant_repository"].search_with_scores = AsyncMock(
                side_effect=[
                    [
                        ColumnRecallHit(
                            entity_id="col-region",
                            entity_name="region_name",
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
                    ],
                    [
                        ColumnRecallHit(
                            entity_id="col-region",
                            entity_name="region_name",
                            score=0.93,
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
                    ],
                ]
            )

            return await recall_column(state, runtime)

    result = asyncio.run(_run())

    assert result["recalled_column_hits"][0]["score"] == 0.93
    assert set(result["recalled_column_hits"][0]["matched_keywords"]) == {"区域", "华北地区"}
    assert result["recalled_column_hits"][0]["match_count"] == 2
    assert sorted(result["recalled_column_hits"][0]["score_history"]) == [0.88, 0.93]


from app.agent.nodes.retrieval_selection import retrieval_selection
from app.entities.column_info import ColumnInfo
from app.entities.metric_info import MetricInfo
from app.entities.value_info import ValueInfo


class _MetaRepository:
    async def get_column_info_by_id(self, column_id):
        return None

    async def get_table_info_by_id(self, table_id):
        return None

    async def get_key_columns_by_table_id(self, table_id):
        return []


class _SelectionRuntime:
    def __init__(self):
        self.context = {"meta_mysql_repository": _MetaRepository()}
        self.messages = []

    @property
    def stream_writer(self):
        return self.messages.append


def test_retrieval_selection_degrades_when_signal_track_is_missing():
    state = {
        "query": "GMV",
        "retrieved_metric_infos": [
            MetricInfo(
                id="metric-gmv",
                name="GMV",
                description="成交额",
                relevant_columns=[],
                alias=["销售额"],
            )
        ],
        "retrieved_column_infos": [],
        "retrieved_value_infos": [],
        "recalled_metric_hits": [],
        "recalled_column_hits": [],
        "recalled_value_hits": [],
    }

    result = asyncio.run(retrieval_selection(state, _SelectionRuntime()))

    assert result["retrieval_selection_result"]["selection_summary"]["selection_mode"] == "rule_only_fallback"
    assert result["metric_candidates"][0]["entity_name"] == "GMV"


def test_retrieval_selection_skips_missing_meta_records_without_crashing():
    state = {
        "query": "华北地区GMV",
        "retrieved_metric_infos": [],
        "retrieved_column_infos": [
            ColumnInfo(
                id="col-region",
                name="region_name",
                type="string",
                role="dimension",
                examples=[],
                description="区域名称",
                alias=["地区"],
                table_id="table-region",
            )
        ],
        "retrieved_value_infos": [
            ValueInfo(id="value-north", value="华北", column_id="col-region")
        ],
        "recalled_metric_hits": [],
        "recalled_column_hits": [],
        "recalled_value_hits": [],
    }

    result = asyncio.run(retrieval_selection(state, _SelectionRuntime()))

    assert result["table_infos"] == []
