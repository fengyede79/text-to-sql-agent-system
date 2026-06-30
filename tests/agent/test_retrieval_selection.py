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


from app.agent.nodes.retrieval_selection import retrieval_selection
from app.entities.column_info import ColumnInfo
from app.entities.metric_info import MetricInfo
from app.entities.value_info import ValueInfo


class _Runtime:
    def __init__(self):
        self.context = {"meta_mysql_repository": _MetaRepository()}
        self.messages = []

    @property
    def stream_writer(self):
        return self.messages.append


class _MetaRepository:
    async def get_column_info_by_id(self, column_id):
        if column_id == "col-order-amount":
            return ColumnInfo(
                id="col-order-amount",
                name="order_amount",
                type="decimal",
                role="metric",
                examples=[],
                description="订单金额",
                alias=["成交额字段"],
                table_id="table-order",
            )
        if column_id == "col-region-id":
            return ColumnInfo(
                id="col-region-id",
                name="region_id",
                type="string",
                role="join_key",
                examples=[],
                description="区域主键",
                alias=["区域ID"],
                table_id="table-region",
            )
        return ColumnInfo(
            id=column_id,
            name="region_name",
            type="string",
            role="dimension",
            examples=["华北"],
            description="大区名称",
            alias=["区域"],
            table_id="table-region",
        )

    async def get_table_info_by_id(self, table_id):
        class _Table:
            def __init__(self, name, role, description):
                self.name = name
                self.role = role
                self.description = description

        if table_id == "table-order":
            return _Table("fact_order", "fact", "订单事实表")
        return _Table("dim_region", "dimension", "区域维表")

    async def get_key_columns_by_table_id(self, table_id):
        if table_id == "table-region":
            return [
                ColumnInfo(
                    id="col-region-id",
                    name="region_id",
                    type="string",
                    role="join_key",
                    examples=[],
                    description="区域主键",
                    alias=["区域ID"],
                    table_id="table-region",
                )
            ]
        return []


def test_retrieval_selection_builds_candidates_and_prompt_context():
    state = {
        "query": "华北地区GMV",
        "retrieved_metric_infos": [
            MetricInfo(
                id="metric-gmv",
                name="GMV",
                description="成交额",
                relevant_columns=["col-region"],
                alias=["销售额"],
            )
        ],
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
        "recalled_metric_hits": [
            {
                "entity_id": "metric-gmv",
                "entity_name": "GMV",
                "score": 0.93,
                "payload": {
                    "id": "metric-gmv",
                    "name": "GMV",
                    "description": "成交额",
                    "relevant_columns": ["col-region"],
                    "alias": ["销售额"],
                },
                "matched_keywords": [],
                "match_count": 0,
                "score_history": [],
            }
        ],
        "recalled_column_hits": [
            {
                "entity_id": "col-region",
                "entity_name": "region_name",
                "score": 0.88,
                "payload": {
                    "id": "col-region",
                    "name": "region_name",
                    "type": "string",
                    "role": "dimension",
                    "examples": [],
                    "description": "区域名称",
                    "alias": ["地区"],
                    "table_id": "table-region",
                },
                "matched_keywords": [],
                "match_count": 0,
                "score_history": [],
            }
        ],
        "recalled_value_hits": [
            {
                "entity_id": "value-north",
                "entity_name": "华北",
                "score": 1.37,
                "payload": {
                    "id": "value-north",
                    "value": "华北",
                    "column_id": "col-region",
                },
                "matched_keywords": [],
                "match_count": 0,
                "score_history": [],
            }
        ],
    }
    runtime = _Runtime()

    result = asyncio.run(retrieval_selection(state, runtime))

    assert "metric_candidates" in result
    assert "retrieval_selection_result" in result
    assert result["retrieval_selection_result"]["selected_metrics"][0]["entity_name"] == "GMV"
    assert result["retrieval_selection_result"]["selected_filters"][0]["bound_column_name"] == "region_name"
    assert result["metric_candidates"][0]["raw_score"] == 0.93
    assert result["column_candidates"][0]["raw_score"] == 0.88
    assert "Resolved Metrics:" in result["retrieval_prompt_context"]
    assert "Resolved Filters:" in result["retrieval_prompt_context"]


def test_retrieval_selection_keeps_legacy_table_infos_and_metric_infos_for_downstream_nodes():
    state = {
        "query": "华北地区GMV",
        "retrieved_metric_infos": [
            MetricInfo(
                id="metric-gmv",
                name="GMV",
                description="成交额",
                relevant_columns=["col-region"],
                alias=["销售额"],
            )
        ],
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
        "retrieved_value_infos": [],
        "recalled_metric_hits": [],
        "recalled_column_hits": [],
        "recalled_value_hits": [],
    }
    runtime = _Runtime()

    result = asyncio.run(retrieval_selection(state, runtime))

    assert result["table_infos"][0]["name"] == "dim_region"
    assert result["metric_infos"][0]["name"] == "GMV"


def test_retrieval_selection_backfills_metric_dependent_columns_and_table_key_columns():
    state = {
        "query": "GMV",
        "retrieved_metric_infos": [
            MetricInfo(
                id="metric-gmv",
                name="GMV",
                description="成交额",
                relevant_columns=["col-order-amount", "col-region-id"],
                alias=["销售额"],
            )
        ],
        "retrieved_column_infos": [
            ColumnInfo(
                id="col-region-name",
                name="region_name",
                type="string",
                role="dimension",
                examples=[],
                description="区域名称",
                alias=["地区"],
                table_id="table-region",
            )
        ],
        "retrieved_value_infos": [],
        "recalled_metric_hits": [
            {
                "entity_id": "metric-gmv",
                "entity_name": "GMV",
                "score": 0.93,
                "payload": {
                    "id": "metric-gmv",
                    "name": "GMV",
                    "description": "成交额",
                    "relevant_columns": ["col-order-amount", "col-region-id"],
                    "alias": ["销售额"],
                },
                "matched_keywords": [],
                "match_count": 0,
                "score_history": [],
            }
        ],
        "recalled_column_hits": [],
        "recalled_value_hits": [],
    }
    runtime = _Runtime()

    result = asyncio.run(retrieval_selection(state, runtime))

    table_columns = {column["name"] for column in result["table_infos"][0]["columns"]}
    assert "region_id" in table_columns
    assert any(
        candidate["entity_id"] == "col-order-amount"
        for candidate in result["column_candidates"]
    )


def test_retrieval_selection_merges_value_hits_back_into_column_examples():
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
        "recalled_value_hits": [
            {
                "entity_id": "value-north",
                "entity_name": "华北",
                "score": 1.37,
                "payload": {
                    "id": "value-north",
                    "value": "华北",
                    "column_id": "col-region",
                },
                "matched_keywords": [],
                "match_count": 0,
                "score_history": [],
            }
        ],
    }
    runtime = _Runtime()

    result = asyncio.run(retrieval_selection(state, runtime))

    region_column = next(
        column
        for table in result["table_infos"]
        for column in table["columns"]
        if column["name"] == "region_name"
    )
    assert "华北" in region_column["examples"]


def test_retrieval_selection_skips_missing_meta_backfill_records():
    class _MissingMetaRepository(_MetaRepository):
        async def get_column_info_by_id(self, column_id):
            return None

        async def get_table_info_by_id(self, table_id):
            return None

    state = {
        "query": "GMV",
        "retrieved_metric_infos": [
            MetricInfo(
                id="metric-gmv",
                name="GMV",
                description="成交额",
                relevant_columns=["col-missing"],
                alias=["销售额"],
            )
        ],
        "retrieved_column_infos": [],
        "retrieved_value_infos": [
            ValueInfo(id="value-missing", value="未知区域", column_id="col-missing")
        ],
        "recalled_metric_hits": [],
        "recalled_column_hits": [],
        "recalled_value_hits": [],
    }
    runtime = _Runtime()
    runtime.context["meta_mysql_repository"] = _MissingMetaRepository()

    result = asyncio.run(retrieval_selection(state, runtime))

    assert result["table_infos"] == []
    assert result["column_candidates"] == []


from unittest.mock import patch

from app.agent.nodes.generate_sql import generate_sql


def test_generate_sql_receives_retrieval_prompt_context():
    state = {
        "query": "华北地区GMV",
        "table_infos": [],
        "metric_infos": [],
        "date_info": {"date": "2026-06-30", "weekday": "Tuesday", "quarter": "Q2"},
        "db_info": {"dialect": "mysql", "version": "8.0"},
        "retrieval_prompt_context": "Resolved Metrics:\n- GMV",
    }

    class _Runtime:
        def __init__(self):
            self.messages = []

        @property
        def stream_writer(self):
            return self.messages.append

    async def _run():
        captured = {}

        class _Chain:
            async def ainvoke(self, payload):
                captured.update(payload)
                return "select 1"

        with patch("app.agent.nodes.generate_sql.load_prompt", return_value="{retrieval_prompt_context}\n{query}"), patch(
            "app.agent.nodes.generate_sql.StrOutputParser"
        ) as parser_mock, patch(
            "app.agent.nodes.generate_sql.PromptTemplate"
        ) as prompt_mock:
            parser_mock.return_value = object()
            prompt_mock.return_value.__or__.return_value.__or__.return_value = _Chain()
            await generate_sql(state, _Runtime())

        assert captured["retrieval_prompt_context"] == "Resolved Metrics:\n- GMV"

    asyncio.run(_run())
