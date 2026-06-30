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


import asyncio

from app.agent.nodes.retrieval_selection import retrieval_selection
from app.entities.column_info import ColumnInfo
from app.entities.metric_info import MetricInfo
from app.entities.value_info import ValueInfo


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
        return None

    async def get_table_info_by_id(self, table_id):
        class _Table:
            def __init__(self, name):
                self.name = name
                self.role = "fact"
                self.description = "table"

        return _Table("fact_order") if table_id == "table-order" else None

    async def get_key_columns_by_table_id(self, table_id):
        return []


class _Runtime:
    def __init__(self):
        self.context = {"meta_mysql_repository": _MetaRepository()}
        self.messages = []

    @property
    def stream_writer(self):
        return self.messages.append


def test_retrieval_selection_conflict_prunes_lower_scoring_bound_value_on_same_column():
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
                table_id="table-order",
            )
        ],
        "retrieved_value_infos": [
            ValueInfo(id="value-north-1", value="华北", column_id="col-region"),
            ValueInfo(id="value-north-2", value="华北", column_id="col-region"),
        ],
        "recalled_metric_hits": [],
        "recalled_column_hits": [
            {
                "entity_id": "col-region",
                "entity_name": "region_name",
                "score": 0.83,
                "payload": {},
                "matched_keywords": ["区域"],
                "match_count": 1,
                "score_history": [0.83],
            }
        ],
        "recalled_value_hits": [
            {
                "entity_id": "value-north-1",
                "entity_name": "华北",
                "score": 0.64,
                "payload": {},
                "matched_keywords": ["华北"],
                "match_count": 1,
                "score_history": [0.64],
            },
            {
                "entity_id": "value-north-2",
                "entity_name": "华北",
                "score": 0.72,
                "payload": {},
                "matched_keywords": ["华北地区", "区域"],
                "match_count": 2,
                "score_history": [0.72],
            },
        ],
    }

    result = asyncio.run(retrieval_selection(state, _Runtime()))

    assert [item["entity_id"] for item in result["retrieval_selection_result"]["selected_filters"]] == ["value-north-2"]
    assert any(
        item["entity_id"] == "value-north-1" and item["dropped_reason"] == "conflict_pruned"
        for item in result["retrieval_selection_result"]["dropped_candidates"]
    )


def test_retrieval_selection_keeps_only_tables_backing_surviving_dimensions():
    state = {
        "query": "GMV",
        "retrieved_metric_infos": [
            MetricInfo(
                id="metric-gmv",
                name="GMV",
                description="成交额",
                relevant_columns=["col-order-amount"],
                alias=["销售额"],
            )
        ],
        "retrieved_column_infos": [
            ColumnInfo(
                id="col-noise",
                name="noise_name",
                type="string",
                role="dimension",
                examples=[],
                description="噪音维度",
                alias=["噪音"],
                table_id="table-noise",
            )
        ],
        "retrieved_value_infos": [],
        "recalled_metric_hits": [
            {
                "entity_id": "metric-gmv",
                "entity_name": "GMV",
                "score": 0.91,
                "payload": {},
                "matched_keywords": ["GMV"],
                "match_count": 1,
                "score_history": [0.91],
            }
        ],
        "recalled_column_hits": [],
        "recalled_value_hits": [],
    }

    result = asyncio.run(retrieval_selection(state, _Runtime()))

    assert [table["name"] for table in result["table_infos"]] == ["fact_order"]


def test_retrieval_selection_emits_before_after_counts_and_prompt_size():
    state = {
        "query": "华北地区GMV",
        "retrieved_metric_infos": [],
        "retrieved_column_infos": [],
        "retrieved_value_infos": [],
        "recalled_metric_hits": [],
        "recalled_column_hits": [],
        "recalled_value_hits": [],
    }

    result = asyncio.run(retrieval_selection(state, _Runtime()))
    summary = result["retrieval_selection_result"]["selection_summary"]

    assert summary["selection_mode"] == "rule_only_fallback"
    assert summary["score_strategy"] == "backend_scores_plus_policy_bonuses"
    assert summary["candidate_counts_before_pruning"] == {
        "metrics": 0,
        "dimensions": 0,
        "filters": 0,
        "tables": 0,
    }
    assert summary["candidate_counts_after_pruning"] == {
        "metrics": 0,
        "dimensions": 0,
        "filters": 0,
        "tables": 0,
    }
    assert summary["pruned_for_conflict_count"] == 0
    assert summary["pruned_for_budget_count"] == 0
    assert summary["unbound_value_count"] == 0
    assert summary["prompt_context_line_count"] >= 5


def test_retrieval_selection_keeps_table_infos_in_sync_with_table_budget():
    class _ManyTablesMetaRepository(_MetaRepository):
        async def get_table_info_by_id(self, table_id):
            class _Table:
                def __init__(self, name):
                    self.name = name
                    self.role = "dimension"
                    self.description = "table"

            return _Table(table_id)

    class _ManyTablesRuntime:
        def __init__(self):
            self.context = {"meta_mysql_repository": _ManyTablesMetaRepository()}
            self.messages = []

        @property
        def stream_writer(self):
            return self.messages.append

    state = {
        "query": "all regions GMV",
        "retrieved_metric_infos": [],
        "retrieved_column_infos": [
            ColumnInfo(
                id=f"col-{index}",
                name=f"region_{index}",
                type="string",
                role="dimension",
                examples=[],
                description=f"region {index}",
                alias=[],
                table_id=f"table-{index}",
            )
            for index in range(6)
        ],
        "retrieved_value_infos": [],
        "recalled_metric_hits": [],
        "recalled_column_hits": [
            {
                "entity_id": f"col-{index}",
                "entity_name": f"region_{index}",
                "score": 0.95 - index * 0.01,
                "payload": {},
                "matched_keywords": [f"region_{index}"],
                "match_count": 1,
                "score_history": [0.95 - index * 0.01],
            }
            for index in range(6)
        ],
        "recalled_value_hits": [],
    }

    result = asyncio.run(retrieval_selection(state, _ManyTablesRuntime()))

    assert len(result["retrieval_selection_result"]["selected_tables"]) == 5
    assert len(result["table_infos"]) == 5
    assert [table["name"] for table in result["table_infos"]] == [
        table["entity_name"] for table in result["retrieval_selection_result"]["selected_tables"]
    ]
