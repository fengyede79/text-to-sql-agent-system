# Phase 05 Retrieval Selection Optimization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an explicit `retrieval_selection` graph node that converts raw recall outputs and their backend relevance scores into structured, trimmed, SQL-facing retrieval context without changing the stable runtime, service, route, or event boundaries.

**Architecture:** Keep the existing recall branches and downstream SQL pipeline intact, but replace the current merge-heavy recall handoff with a dedicated selection layer. The first implementation should surface raw backend scores from Qdrant and Elasticsearch into the recall stage, preserve the retired merge node's three critical enrichment behaviors (metric-dependent column backfill, value-to-column examples backfill, and table key-column backfill), build `RetrievalCandidate` and `RetrievalSelectionResult`, emit compatibility-friendly `table_infos` and `metric_infos` for current downstream nodes, and preserve structured selection state for later SQL and orchestration work.

**Tech Stack:** Python 3.14, LangGraph, TypedDict and dataclasses, existing entity models (`ColumnInfo`, `MetricInfo`, `ValueInfo`), Qdrant, Elasticsearch, pytest

---

## File Structure

### Create

- `app/agent/recall_result_types.py`
  - defines lightweight score-carrying recall result objects shared by repositories and recall nodes
- `app/agent/retrieval_selection_types.py`
  - defines `RetrievalCandidate`, `RetrievalSelectionResult`, and `RetrievalSelectionPolicy`
- `app/agent/nodes/retrieval_selection.py`
  - contains the new retrieval-governance node plus the migrated enrichment logic from the retired merge path
- `tests/agent/__init__.py`
  - marks the new agent-behavior test package
- `tests/agent/test_retrieval_selection.py`
  - locks score propagation, candidate conversion, binding, deduplication, context assembly, and SQL handoff

### Modify

- `app/repositories/qdrant/column_qdrant_repository.py`
  - return column recall hits together with raw Qdrant scores
- `app/repositories/qdrant/metric_qdrant_repository.py`
  - return metric recall hits together with raw Qdrant scores
- `app/repositories/es/value_es_repository.py`
  - return value recall hits together with raw Elasticsearch scores
- `app/agent/nodes/recall_column.py`
  - preserve backend score information in graph state
- `app/agent/nodes/recall_metric.py`
  - preserve backend score information in graph state
- `app/agent/nodes/recall_value.py`
  - preserve backend score information in graph state
- `app/agent/state.py`
  - add score-aware recall fields plus candidate and selection-result state while preserving current downstream fields
- `app/agent/graph.py`
  - register `retrieval_selection` and route recall branches into it instead of `merge_retrieved_info`
- `app/agent/nodes/generate_sql.py`
  - accept structured retrieval-selection context in the prompt handoff
- `app/agent/nodes/merge_retrieved_info.py`
  - retire explicitly so accidental continued usage fails loudly
- `prompts/generate_sql.prompt`
  - include a dedicated retrieval-selection context block
- `tests/contracts/test_runtime_contracts.py`
  - lock new state and contract fields needed by the selection layer
- `tests/runtime/test_query_runtime.py`
  - ensure the runtime still streams the graph successfully after the graph rewiring

---

## Task 1: Add Score-Aware Recall And Selection Types

**Files:**
- Create: `app/agent/recall_result_types.py`
- Create: `app/agent/retrieval_selection_types.py`
- Modify: `app/agent/state.py`
- Create: `tests/agent/__init__.py`
- Create: `tests/agent/test_retrieval_selection.py`

- [ ] **Step 1: Write the failing type-model tests**

Create `tests/agent/test_retrieval_selection.py` with:

```python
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
```

- [ ] **Step 2: Run the type tests to verify they fail**

Run:

```bash
uv run pytest tests/agent/test_retrieval_selection.py -q
```

Expected: FAIL with `ModuleNotFoundError` for `app.agent.recall_result_types` or `app.agent.retrieval_selection_types`

- [ ] **Step 3: Implement the score-aware type modules**

Create `app/agent/recall_result_types.py` with:

```python
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class RecallHit:
    entity_id: str
    entity_name: str
    score: float
    payload: dict[str, Any]


@dataclass
class MetricRecallHit(RecallHit):
    pass


@dataclass
class ColumnRecallHit(RecallHit):
    pass


@dataclass
class ValueRecallHit(RecallHit):
    pass
```

Create `app/agent/retrieval_selection_types.py` with:

```python
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal


CandidateType = Literal["metric", "column", "value", "table"]


@dataclass
class RetrievalCandidate:
    candidate_type: CandidateType
    source_node: str
    entity_id: str | None
    entity_name: str
    table_name: str | None
    raw_score: float | None
    normalized_score: float | None = None
    selection_score: float | None = None
    match_signals: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    sql_hints: dict[str, Any] = field(default_factory=dict)
    bound_column_name: str | None = None
    bound_metric_name: str | None = None
    dropped_reason: str | None = None


@dataclass
class RetrievalSelectionPolicy:
    type_weights: dict[CandidateType, float] = field(
        default_factory=lambda: {
            "metric": 1.0,
            "column": 0.85,
            "value": 0.75,
            "table": 0.60,
        }
    )
    max_metrics: int = 5
    max_dimensions: int = 8
    max_filters: int = 8
    max_tables: int = 5


@dataclass
class RetrievalSelectionResult:
    selected_metrics: list[RetrievalCandidate]
    selected_dimensions: list[RetrievalCandidate]
    selected_filters: list[RetrievalCandidate]
    selected_tables: list[RetrievalCandidate]
    dropped_candidates: list[RetrievalCandidate]
    selection_summary: dict[str, Any]
    prompt_context: str
```

Create `tests/agent/__init__.py` with:

```python
"""Tests for business-level agent behavior."""
```

- [ ] **Step 4: Add score-aware state fields**

Modify `app/agent/state.py` to add typed state fields without removing the current downstream contract:

```python
from typing import Any, TypedDict


class RecallHitState(TypedDict):
    entity_id: str
    entity_name: str
    score: float
    payload: dict[str, Any]


class RetrievalCandidateState(TypedDict, total=False):
    candidate_type: str
    source_node: str
    entity_id: str | None
    entity_name: str
    table_name: str | None
    raw_score: float | None
    normalized_score: float | None
    selection_score: float | None
    match_signals: list[str]
    evidence: list[str]
    sql_hints: dict[str, Any]
    bound_column_name: str | None
    bound_metric_name: str | None
    dropped_reason: str | None


class RetrievalSelectionResultState(TypedDict):
    selected_metrics: list[RetrievalCandidateState]
    selected_dimensions: list[RetrievalCandidateState]
    selected_filters: list[RetrievalCandidateState]
    selected_tables: list[RetrievalCandidateState]
    dropped_candidates: list[RetrievalCandidateState]
    selection_summary: dict[str, Any]
    prompt_context: str


class DataAgentState(TypedDict):
    ...
    recalled_metric_hits: list[RecallHitState]
    recalled_column_hits: list[RecallHitState]
    recalled_value_hits: list[RecallHitState]
    metric_candidates: list[RetrievalCandidateState]
    column_candidates: list[RetrievalCandidateState]
    value_candidates: list[RetrievalCandidateState]
    table_candidates: list[RetrievalCandidateState]
    retrieval_selection_result: RetrievalSelectionResultState
    retrieval_prompt_context: str
    ...
```

Do not remove:

- `retrieved_column_infos`
- `retrieved_metric_infos`
- `retrieved_value_infos`
- `table_infos`
- `metric_infos`

- [ ] **Step 5: Run the type and state tests**

Run:

```bash
uv run pytest tests/agent/test_retrieval_selection.py -q
```

Expected: PASS

- [ ] **Step 6: Commit the type and state foundation**

```bash
git add app/agent/recall_result_types.py app/agent/retrieval_selection_types.py app/agent/state.py tests/agent/__init__.py tests/agent/test_retrieval_selection.py
git commit -m "feat: add recall result and retrieval selection types"
```

---

## Task 2: Surface Backend Scores Through Repository And Recall Layers

**Files:**
- Modify: `app/repositories/qdrant/column_qdrant_repository.py`
- Modify: `app/repositories/qdrant/metric_qdrant_repository.py`
- Modify: `app/repositories/es/value_es_repository.py`
- Modify: `app/agent/nodes/recall_column.py`
- Modify: `app/agent/nodes/recall_metric.py`
- Modify: `app/agent/nodes/recall_value.py`
- Modify: `tests/agent/test_retrieval_selection.py`

- [ ] **Step 1: Write the failing backend-score tests**

Append to `tests/agent/test_retrieval_selection.py`:

```python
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
```

- [ ] **Step 2: Run the score tests to verify they fail**

Run:

```bash
uv run pytest tests/agent/test_retrieval_selection.py::test_qdrant_repositories_return_hits_with_scores tests/agent/test_retrieval_selection.py::test_es_repository_returns_hits_with_scores -q
```

Expected: FAIL because the repositories do not yet expose `search_with_scores`

- [ ] **Step 3: Add score-carrying repository methods**

Modify `app/repositories/qdrant/column_qdrant_repository.py`:

```python
from app.agent.recall_result_types import ColumnRecallHit


async def search_with_scores(
    self, embedding: list[float], score_threshold: float = 0.6, limit: int = 20
) -> list[ColumnRecallHit]:
    result = await self.client.query_points(
        collection_name=self.collection_name,
        query=embedding,
        limit=limit,
        score_threshold=score_threshold,
    )
    return [
        ColumnRecallHit(
            entity_id=point.payload["id"],
            entity_name=point.payload["name"],
            score=point.score,
            payload=point.payload,
        )
        for point in result.points
    ]


async def search(
    self, embedding: list[float], score_threshold: float = 0.6, limit: int = 20
) -> list[ColumnInfo]:
    hits = await self.search_with_scores(
        embedding,
        score_threshold=score_threshold,
        limit=limit,
    )
    return [ColumnInfo(**hit.payload) for hit in hits]
```

Modify `app/repositories/qdrant/metric_qdrant_repository.py`:

```python
from app.agent.recall_result_types import MetricRecallHit


async def search_with_scores(
    self, embedding: list[float], score_threshold: float = 0.6, limit: int = 20
) -> list[MetricRecallHit]:
    result = await self.client.query_points(
        collection_name=self.collection_name,
        query=embedding,
        limit=limit,
        score_threshold=score_threshold,
    )
    return [
        MetricRecallHit(
            entity_id=point.payload["id"],
            entity_name=point.payload["name"],
            score=point.score,
            payload=point.payload,
        )
        for point in result.points
    ]


async def search(
    self, embedding: list[float], score_threshold: float = 0.6, limit: int = 20
) -> list[MetricInfo]:
    hits = await self.search_with_scores(
        embedding,
        score_threshold=score_threshold,
        limit=limit,
    )
    return [MetricInfo(**hit.payload) for hit in hits]
```

Modify `app/repositories/es/value_es_repository.py`:

```python
from app.agent.recall_result_types import ValueRecallHit


async def search_with_scores(
    self, keyword: str, score_threshold: float = 0.6, limit: int = 20
) -> list[ValueRecallHit]:
    resp = await self.client.search(
        index=self.index_name,
        query={"match": {"value": keyword}},
        size=limit,
        min_score=score_threshold,
    )
    return [
        ValueRecallHit(
            entity_id=hit["_source"]["id"],
            entity_name=hit["_source"]["value"],
            score=hit["_score"],
            payload=hit["_source"],
        )
        for hit in resp["hits"]["hits"]
    ]


async def search(
    self, keyword: str, score_threshold: float = 0.6, limit: int = 20
) -> list[ValueInfo]:
    hits = await self.search_with_scores(
        keyword,
        score_threshold=score_threshold,
        limit=limit,
    )
    return [ValueInfo(**hit.payload) for hit in hits]
```

- [ ] **Step 4: Preserve score information in recall nodes**

Modify `app/agent/nodes/recall_column.py`, `app/agent/nodes/recall_metric.py`, and `app/agent/nodes/recall_value.py` so they call the new `search_with_scores(...)` methods, deduplicate by `entity_id`, and write both the legacy entity lists and the new hit lists into state.

For example in `app/agent/nodes/recall_column.py`:

```python
from dataclasses import asdict

...

column_hits_map = {}
column_info_map: dict[str, ColumnInfo] = {}
for keyword in keywords:
    embedding = await embedding_client.embed_query(keyword)
    current_hits = await column_qdrant_repository.search_with_scores(embedding)
    for hit in current_hits:
        if hit.entity_id not in column_hits_map or hit.score > column_hits_map[hit.entity_id].score:
            column_hits_map[hit.entity_id] = hit
            column_info_map[hit.entity_id] = ColumnInfo(**hit.payload)

retrieved_column_infos = list(column_info_map.values())
recalled_column_hits = [asdict(hit) for hit in column_hits_map.values()]
return {
    "retrieved_column_infos": retrieved_column_infos,
    "recalled_column_hits": recalled_column_hits,
}
```

Apply the same pattern to metric and value recall nodes:

- keep the old `retrieved_*_infos` fields for compatibility
- add `recalled_*_hits` with the best score per deduplicated entity

- [ ] **Step 5: Run the repository and recall score tests**

Run:

```bash
uv run pytest tests/agent/test_retrieval_selection.py::test_qdrant_repositories_return_hits_with_scores tests/agent/test_retrieval_selection.py::test_es_repository_returns_hits_with_scores -q
```

Expected: PASS

- [ ] **Step 6: Commit the score propagation layer**

```bash
git add app/repositories/qdrant/column_qdrant_repository.py app/repositories/qdrant/metric_qdrant_repository.py app/repositories/es/value_es_repository.py app/agent/nodes/recall_column.py app/agent/nodes/recall_metric.py app/agent/nodes/recall_value.py tests/agent/test_retrieval_selection.py
git commit -m "feat: surface recall backend scores"
```

---

## Task 3: Implement The Retrieval Selection Node

**Files:**
- Create: `app/agent/nodes/retrieval_selection.py`
- Modify: `tests/agent/test_retrieval_selection.py`

- [ ] **Step 1: Write the failing selection-behavior tests**

Append to `tests/agent/test_retrieval_selection.py`:

```python
import asyncio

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
```

- [ ] **Step 2: Run the selection tests to verify they fail**

Run:

```bash
uv run pytest tests/agent/test_retrieval_selection.py -q
```

Expected: FAIL with `ModuleNotFoundError: No module named 'app.agent.nodes.retrieval_selection'`

- [ ] **Step 3: Implement the new node with focused helper functions**

Create `app/agent/nodes/retrieval_selection.py` with:

```python
from __future__ import annotations

from dataclasses import asdict

from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.retrieval_selection_types import (
    RetrievalCandidate,
    RetrievalSelectionPolicy,
    RetrievalSelectionResult,
)
from app.agent.state import ColumnInfoState, DataAgentState, MetricInfoState, TableInfoState
from app.core.log import logger
from app.entities.column_info import ColumnInfo
from app.entities.metric_info import MetricInfo
from app.entities.table_info import TableInfo
from app.entities.value_info import ValueInfo


def _normalize_score(raw_score: float | None) -> float:
    if raw_score is None:
        return 0.5
    return max(0.0, min(1.0, raw_score))


def _metric_candidates(
    metric_infos: list[MetricInfo], recalled_metric_hits: dict[str, dict]
) -> list[RetrievalCandidate]:
    return [
        RetrievalCandidate(
            candidate_type="metric",
            source_node="recall_metric",
            entity_id=metric.id,
            entity_name=metric.name,
            table_name=None,
            raw_score=recalled_metric_hits.get(metric.id, {}).get("score"),
            match_signals=["metric_recall_hit", "backend_score_available"],
            evidence=[metric.description],
            sql_hints={"relevant_columns": metric.relevant_columns, "alias": metric.alias},
        )
        for metric in metric_infos
    ]


def _column_candidates(
    column_infos: list[ColumnInfo], recalled_column_hits: dict[str, dict]
) -> list[RetrievalCandidate]:
    return [
        RetrievalCandidate(
            candidate_type="column",
            source_node="recall_column",
            entity_id=column.id,
            entity_name=column.name,
            table_name=column.name,
            raw_score=recalled_column_hits.get(column.id, {}).get("score"),
            match_signals=["column_recall_hit", "backend_score_available"],
            evidence=[column.description],
            sql_hints={
                "role": column.role,
                "examples": column.examples,
                "alias": column.alias,
                "table_id": column.table_id,
            },
        )
        for column in column_infos
    ]


def _value_candidates(
    value_infos: list[ValueInfo],
    columns_by_id: dict[str, ColumnInfo],
    recalled_value_hits: dict[str, dict],
) -> list[RetrievalCandidate]:
    candidates: list[RetrievalCandidate] = []
    for value in value_infos:
        bound_column = columns_by_id.get(value.column_id)
        candidates.append(
            RetrievalCandidate(
                candidate_type="value",
                source_node="recall_value",
                entity_id=value.id,
                entity_name=value.value,
                table_name=bound_column.name if bound_column else None,
                raw_score=recalled_value_hits.get(value.id, {}).get("score"),
                match_signals=["value_recall_hit", "backend_score_available"],
                evidence=[value.value],
                sql_hints={
                    "column_id": value.column_id,
                    "table_id": bound_column.table_id if bound_column else None,
                },
                bound_column_name=bound_column.name if bound_column else None,
            )
        )
    return candidates


async def _backfill_metric_columns(
    metric_infos: list[MetricInfo],
    columns_by_id: dict[str, ColumnInfo],
    meta_mysql_repository,
) -> dict[str, ColumnInfo]:
    for metric in metric_infos:
        for column_id in metric.relevant_columns:
            if column_id not in columns_by_id:
                column_info = await meta_mysql_repository.get_column_info_by_id(column_id)
                if column_info is not None:
                    columns_by_id[column_id] = column_info
    return columns_by_id


async def _merge_value_examples(
    value_infos: list[ValueInfo],
    columns_by_id: dict[str, ColumnInfo],
    meta_mysql_repository,
) -> dict[str, ColumnInfo]:
    for value_info in value_infos:
        column_id = value_info.column_id
        if column_id not in columns_by_id:
            column_info = await meta_mysql_repository.get_column_info_by_id(column_id)
            if column_info is not None:
                columns_by_id[column_id] = column_info
        column_info = columns_by_id.get(column_id)
        if column_info is None:
            continue
        if value_info.value not in column_info.examples:
            column_info.examples.append(value_info.value)
    return columns_by_id


async def _backfill_key_columns(
    columns_by_id: dict[str, ColumnInfo],
    meta_mysql_repository,
) -> dict[str, ColumnInfo]:
    table_ids = {column.table_id for column in columns_by_id.values()}
    for table_id in table_ids:
        key_columns = await meta_mysql_repository.get_key_columns_by_table_id(table_id)
        for key_column in key_columns:
            if key_column.id not in columns_by_id:
                columns_by_id[key_column.id] = key_column
    return columns_by_id


def _apply_policy(candidates: list[RetrievalCandidate], policy: RetrievalSelectionPolicy) -> list[RetrievalCandidate]:
    for candidate in candidates:
        candidate.normalized_score = _normalize_score(candidate.raw_score)
        candidate.selection_score = (
            candidate.normalized_score * policy.type_weights[candidate.candidate_type]
        )
        if candidate.candidate_type == "value" and candidate.bound_column_name is None:
            candidate.selection_score -= 0.25
            candidate.dropped_reason = "unbound_value"
    return sorted(candidates, key=lambda item: item.selection_score or 0.0, reverse=True)


def _build_prompt_context(result: RetrievalSelectionResult) -> str:
    def _lines(title: str, values: list[str]) -> str:
        body = values or ["none"]
        return "\n".join([f"{title}:"] + [f"- {value}" for value in body])

    return "\n\n".join(
        [
            _lines("Resolved Metrics", [item.entity_name for item in result.selected_metrics]),
            _lines("Resolved Dimensions", [item.entity_name for item in result.selected_dimensions]),
            _lines(
                "Resolved Filters",
                [
                    f"{item.bound_column_name} = {item.entity_name}" if item.bound_column_name else item.entity_name
                    for item in result.selected_filters
                ],
            ),
            _lines("Relevant Tables", [item.entity_name for item in result.selected_tables]),
            _lines("Notes", []),
        ]
    )


async def retrieval_selection(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    writer = runtime.stream_writer
    step = "召回结果选择"
    writer({"type": "progress", "step": step, "status": "running"})

    try:
        meta_mysql_repository = runtime.context["meta_mysql_repository"]
        policy = RetrievalSelectionPolicy()
        retrieved_columns: list[ColumnInfo] = state["retrieved_column_infos"]
        retrieved_metrics: list[MetricInfo] = state["retrieved_metric_infos"]
        retrieved_values: list[ValueInfo] = state["retrieved_value_infos"]
        recalled_metric_hits = {
            hit["entity_id"]: hit for hit in state.get("recalled_metric_hits", [])
        }
        recalled_column_hits = {
            hit["entity_id"]: hit for hit in state.get("recalled_column_hits", [])
        }
        recalled_value_hits = {
            hit["entity_id"]: hit for hit in state.get("recalled_value_hits", [])
        }

        columns_by_id = {column.id: column for column in retrieved_columns}
        columns_by_id = await _backfill_metric_columns(
            retrieved_metrics,
            columns_by_id,
            meta_mysql_repository,
        )
        columns_by_id = await _merge_value_examples(
            retrieved_values,
            columns_by_id,
            meta_mysql_repository,
        )
        columns_by_id = await _backfill_key_columns(
            columns_by_id,
            meta_mysql_repository,
        )
        retrieved_columns = list(columns_by_id.values())

        metric_candidates = _apply_policy(
            _metric_candidates(retrieved_metrics, recalled_metric_hits),
            policy,
        )
        column_candidates = _apply_policy(
            _column_candidates(retrieved_columns, recalled_column_hits),
            policy,
        )
        value_candidates = _apply_policy(
            _value_candidates(retrieved_values, columns_by_id, recalled_value_hits),
            policy,
        )

        selected_metrics = metric_candidates[: policy.max_metrics]
        selected_dimensions = column_candidates[: policy.max_dimensions]
        selected_filters = [
            candidate
            for candidate in value_candidates
            if candidate.dropped_reason is None
        ][: policy.max_filters]

        selected_table_ids = {
            column.sql_hints["table_id"]
            for column in selected_dimensions
            if column.sql_hints.get("table_id") is not None
        }
        selected_tables: list[RetrievalCandidate] = []
        table_infos: list[TableInfoState] = []
        for table_id in selected_table_ids:
            table: TableInfo | None = await meta_mysql_repository.get_table_info_by_id(table_id)
            if table is None:
                logger.warning(f"skip missing table metadata during retrieval selection: {table_id}")
                continue
            columns = [
                ColumnInfoState(
                    name=column.name,
                    type=column.type,
                    role=column.role,
                    examples=column.examples,
                    description=column.description,
                    alias=column.alias,
                )
                for column in retrieved_columns
                if column.table_id == table_id
            ]
            table_infos.append(
                TableInfoState(
                    name=table.name,
                    role=table.role,
                    description=table.description,
                    columns=columns,
                )
            )
            selected_tables.append(
                RetrievalCandidate(
                    candidate_type="table",
                    source_node="retrieval_selection",
                    entity_id=table_id,
                    entity_name=table.name,
                    table_name=table.name,
                    raw_score=None,
                    normalized_score=1.0,
                    selection_score=policy.type_weights["table"],
                )
            )

        metric_infos = [
            MetricInfoState(
                name=metric.name,
                description=metric.description,
                relevant_columns=metric.relevant_columns,
                alias=metric.alias,
            )
            for metric in retrieved_metrics
        ]

        result = RetrievalSelectionResult(
            selected_metrics=selected_metrics,
            selected_dimensions=selected_dimensions,
            selected_filters=selected_filters,
            selected_tables=selected_tables,
            dropped_candidates=[item for item in value_candidates if item.dropped_reason is not None],
            selection_summary={
                "metric_candidates": len(metric_candidates),
                "column_candidates": len(column_candidates),
                "value_candidates": len(value_candidates),
                "score_strategy": "backend_scores_plus_type_weights",
                "selected_total": len(selected_metrics) + len(selected_dimensions) + len(selected_filters),
            },
            prompt_context="",
        )
        result.prompt_context = _build_prompt_context(result)

        writer({"type": "progress", "step": step, "status": "success"})
        logger.info("retrieval selection completed")
        return {
            "metric_candidates": [asdict(item) for item in metric_candidates],
            "column_candidates": [asdict(item) for item in column_candidates],
            "value_candidates": [asdict(item) for item in value_candidates],
            "table_candidates": [asdict(item) for item in selected_tables],
            "retrieval_selection_result": {
                "selected_metrics": [asdict(item) for item in result.selected_metrics],
                "selected_dimensions": [asdict(item) for item in result.selected_dimensions],
                "selected_filters": [asdict(item) for item in result.selected_filters],
                "selected_tables": [asdict(item) for item in result.selected_tables],
                "dropped_candidates": [asdict(item) for item in result.dropped_candidates],
                "selection_summary": result.selection_summary,
                "prompt_context": result.prompt_context,
            },
            "retrieval_prompt_context": result.prompt_context,
            "table_infos": table_infos,
            "metric_infos": metric_infos,
        }
    except Exception as exc:
        logger.error(f"{step} failed: {exc}")
        writer({"type": "progress", "step": step, "status": "error"})
        raise
```

- [ ] **Step 4: Run the retrieval-selection tests**

Run:

```bash
uv run pytest tests/agent/test_retrieval_selection.py -q
```

Expected: PASS

- [ ] **Step 5: Commit the new node**

```bash
git add app/agent/nodes/retrieval_selection.py tests/agent/test_retrieval_selection.py
git commit -m "feat: add retrieval selection node"
```

---

## Task 4: Rewire The Graph And Retire Merge-First Ownership

**Files:**
- Modify: `app/agent/graph.py`
- Modify: `app/agent/nodes/merge_retrieved_info.py`
- Modify: `tests/runtime/test_query_runtime.py`

- [ ] **Step 1: Write the failing graph-wiring test**

Append to `tests/runtime/test_query_runtime.py`:

```python
def test_query_runtime_uses_graph_with_retrieval_selection_node():
    from app.agent.graph import graph_builder

    assert "retrieval_selection" in graph_builder.nodes
    assert "merge_retrieved_info" not in graph_builder.nodes
```

- [ ] **Step 2: Run the runtime test to verify it fails**

Run:

```bash
uv run pytest tests/runtime/test_query_runtime.py::test_query_runtime_uses_graph_with_retrieval_selection_node -q
```

Expected: FAIL because `retrieval_selection` is not yet registered in the graph

- [ ] **Step 3: Rewire the graph to use retrieval selection**

Modify `app/agent/graph.py`:

```python
from app.agent.nodes.retrieval_selection import retrieval_selection

graph_builder.add_node("retrieval_selection", retrieval_selection)

graph_builder.add_edge("recall_column", "retrieval_selection")
graph_builder.add_edge("recall_value", "retrieval_selection")
graph_builder.add_edge("recall_metric", "retrieval_selection")

graph_builder.add_edge("retrieval_selection", "filter_table")
graph_builder.add_edge("retrieval_selection", "filter_metric")
```

Remove:

```python
from app.agent.nodes.merge_retrieved_info import merge_retrieved_info

graph_builder.add_node("merge_retrieved_info", merge_retrieved_info)

graph_builder.add_edge("recall_column", "merge_retrieved_info")
graph_builder.add_edge("recall_value", "merge_retrieved_info")
graph_builder.add_edge("recall_metric", "merge_retrieved_info")

graph_builder.add_edge("merge_retrieved_info", "filter_table")
graph_builder.add_edge("merge_retrieved_info", "filter_metric")
```

- [ ] **Step 4: Retire the old merge node explicitly**

Modify `app/agent/nodes/merge_retrieved_info.py`:

```python
"""Retired merge-first retrieval path."""


async def merge_retrieved_info(*args, **kwargs):
    raise NotImplementedError("merge_retrieved_info is retired; use retrieval_selection")


__all__ = ["merge_retrieved_info"]
```

- [ ] **Step 5: Run the focused runtime test again**

Run:

```bash
uv run pytest tests/runtime/test_query_runtime.py::test_query_runtime_uses_graph_with_retrieval_selection_node -q
```

Expected: PASS

- [ ] **Step 6: Commit the graph rewiring**

```bash
git add app/agent/graph.py app/agent/nodes/merge_retrieved_info.py tests/runtime/test_query_runtime.py
git commit -m "feat: wire retrieval selection into query graph"
```

---

## Task 5: Preserve Downstream Compatibility And Expose Selection Context

**Files:**
- Modify: `app/agent/nodes/generate_sql.py`
- Modify: `prompts/generate_sql.prompt`
- Modify: `tests/agent/test_retrieval_selection.py`

- [ ] **Step 1: Write the failing SQL-context test**

Append to `tests/agent/test_retrieval_selection.py`:

```python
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
```

- [ ] **Step 2: Run the SQL-context test to verify it fails**

Run:

```bash
uv run pytest tests/agent/test_retrieval_selection.py::test_generate_sql_receives_retrieval_prompt_context -q
```

Expected: FAIL because `generate_sql` does not yet pass `retrieval_prompt_context` into its prompt inputs

- [ ] **Step 3: Extend SQL generation to accept retrieval-selection context**

Modify `app/agent/nodes/generate_sql.py`:

```python
prompt = PromptTemplate(
    template=load_prompt("generate_sql"),
    input_variables=[
        "table_infos",
        "metric_infos",
        "retrieval_prompt_context",
        "date_info",
        "db_info",
        "query",
    ],
)

...

result = await chain.ainvoke(
    {
        "table_infos": yaml.dump(table_infos, allow_unicode=True, sort_keys=False),
        "metric_infos": yaml.dump(metric_infos, allow_unicode=True, sort_keys=False),
        "retrieval_prompt_context": state.get("retrieval_prompt_context", ""),
        "date_info": yaml.dump(date_info, allow_unicode=True, sort_keys=False),
        "db_info": yaml.dump(db_info, allow_unicode=True, sort_keys=False),
        "query": query,
    }
)
```

Modify `prompts/generate_sql.prompt` by inserting a dedicated retrieval-selection block ahead of the date and database sections:

```text
召回选择结果如下：
{retrieval_prompt_context}

当前的时间信息如下：
{date_info}
```

Do not remove the existing `table_infos` or `metric_infos` sections in this phase.
The first rollout should be additive rather than disruptive.
Keep the existing `filter_table` and `filter_metric` stages in place as a deliberate second-stage narrowing layer:

- `retrieval_selection` handles deterministic candidate cleanup, enrichment preservation, score-based lightweight reranking, and prompt-budget shaping
- `filter_table` and `filter_metric` continue to do query-specific semantic narrowing through the current LLM path

Do not merge these stages in Phase 5.

- [ ] **Step 4: Run the SQL-context test**

Run:

```bash
uv run pytest tests/agent/test_retrieval_selection.py::test_generate_sql_receives_retrieval_prompt_context -q
```

Expected: PASS

- [ ] **Step 5: Commit the SQL handoff update**

```bash
git add app/agent/nodes/generate_sql.py prompts/generate_sql.prompt tests/agent/test_retrieval_selection.py
git commit -m "feat: pass retrieval selection context into sql generation"
```

---

## Task 6: Lock Contracts And Run The Lightweight Phase 05 Verification Set

**Files:**
- Modify: `tests/contracts/test_runtime_contracts.py`
- Modify: `tests/runtime/test_query_runtime.py`
- Modify: `tests/agent/test_retrieval_selection.py`

- [ ] **Step 1: Add the failing state-contract test**

Append to `tests/contracts/test_runtime_contracts.py`:

```python
from app.agent.state import DataAgentState


def test_data_agent_state_includes_retrieval_selection_fields():
    expected_keys = {
        "query",
        "keywords",
        "retrieved_column_infos",
        "retrieved_metric_infos",
        "retrieved_value_infos",
        "recalled_metric_hits",
        "recalled_column_hits",
        "recalled_value_hits",
        "metric_candidates",
        "column_candidates",
        "value_candidates",
        "table_candidates",
        "retrieval_selection_result",
        "retrieval_prompt_context",
        "table_infos",
        "metric_infos",
        "date_info",
        "db_info",
        "sql",
        "error",
    }

    assert expected_keys.issubset(set(DataAgentState.__annotations__.keys()))
```

- [ ] **Step 2: Run the contract test to verify the final state shape**

Run:

```bash
uv run pytest tests/contracts/test_runtime_contracts.py::test_data_agent_state_includes_retrieval_selection_fields -q
```

Expected: PASS once the state changes from Task 1 are in place

- [ ] **Step 3: Run the focused Phase 05 regression set**

Run:

```bash
uv run pytest tests/agent/test_retrieval_selection.py tests/contracts/test_runtime_contracts.py tests/runtime/test_query_runtime.py -q
```

Expected: PASS

- [ ] **Step 4: Run the existing lightweight regression guardrail**

Run:

```bash
uv run pytest tests/observability/test_query_observability.py tests/runtime/test_query_runtime.py tests/services/test_query_service.py tests/api/test_query_route.py tests/api/test_query_route_errors.py -q
```

Expected: PASS

- [ ] **Step 5: Commit the final guardrails**

```bash
git add tests/contracts/test_runtime_contracts.py tests/runtime/test_query_runtime.py tests/agent/test_retrieval_selection.py
git commit -m "test: lock retrieval selection contracts"
```

---

## Self-Review Notes

- Spec coverage:
  - explicit `retrieval_selection` node: Tasks 3 and 4
  - standardized types `RetrievalCandidate`, `RetrievalSelectionResult`, `RetrievalSelectionPolicy`: Task 1
  - score-carrying recall results from Qdrant and Elasticsearch: Tasks 1 and 2
  - metric-dependent column backfill from the old merge path: Task 3
  - value-to-column examples backfill from the old merge path: Task 3
  - table key-column backfill from the old merge path: Task 3
  - graph-domain-only scope: Tasks 2, 3, 4, and 5
  - prompt-context budgeting and structured output: Task 3
  - downstream compatibility for current SQL pipeline: Tasks 3 and 5
  - test guardrails for score propagation, selection behavior, and state contract: Tasks 1, 2, 3, and 6
- Placeholder scan:
  - no `TODO`, `TBD`, or unspecified “handle appropriately” steps remain
  - every task includes explicit file paths, commands, and expected outcomes
- Type consistency:
  - `RecallHit`, `MetricRecallHit`, `ColumnRecallHit`, and `ValueRecallHit` are introduced once and reused consistently
  - `RetrievalCandidate`, `RetrievalSelectionResult`, and `RetrievalSelectionPolicy` are introduced once and reused consistently
  - graph ownership moves from `merge_retrieved_info` to `retrieval_selection` while the retired node fails loudly if reused
  - retired merge enrichment responsibilities are preserved as three explicit helpers: metric-column backfill, value-example merge, and key-column backfill
  - `recalled_*_hits` and `retrieval_prompt_context` are added once in state and then reused consistently through recall, selection, and SQL-generation steps
