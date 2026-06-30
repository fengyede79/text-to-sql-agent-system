# Phase 06 Recall Signal Plumbing Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Complete the retrieval-signal plumbing layer so recall nodes emit both compatibility entities and score-aware hit summaries that `retrieval_selection` can consume reliably.

**Architecture:** Keep the existing `retrieved_*_infos` outputs intact while upgrading the signal track into a stable `recalled_*_hits` model. Repositories continue to expose additive `search_with_scores(...)` APIs, recall nodes become responsible for per-entity hit aggregation and degrade-safe signal emission, and downstream consumers remain compatible until a later migration phase.

**Tech Stack:** Python 3.14, LangGraph, TypedDict and dataclasses, Qdrant, Elasticsearch, pytest

---

## File Structure

### Create

- `tests/agent/__init__.py`
  - marks the agent-level test package if it does not already exist
- `tests/agent/test_recall_signal_plumbing.py`
  - locks repository score exposure, recall-hit aggregation, degrade behavior, and state contract expectations

### Modify

- `app/agent/recall_result_types.py`
  - extend the score-carrying hit model with keyword and score-summary fields
- `app/agent/state.py`
  - expand `RecallHitState` so the graph contract matches the richer hit summary shape
- `app/repositories/qdrant/column_qdrant_repository.py`
  - keep additive score-return behavior consistent with the final hit model
- `app/repositories/qdrant/metric_qdrant_repository.py`
  - keep additive score-return behavior consistent with the final hit model
- `app/repositories/es/value_es_repository.py`
  - keep additive score-return behavior consistent with the final hit model
- `app/agent/nodes/recall_column.py`
  - aggregate scored backend hits by entity, preserve unique matched keywords, and degrade safely
- `app/agent/nodes/recall_metric.py`
  - aggregate scored backend hits by entity, preserve unique matched keywords, and degrade safely
- `app/agent/nodes/recall_value.py`
  - aggregate scored backend hits by entity, preserve unique matched keywords, and degrade safely
- `app/agent/nodes/retrieval_selection.py`
  - consume the richer hit summaries without requiring them for correctness
- `tests/contracts/test_runtime_contracts.py`
  - lock the richer `RecallHitState` contract

---

## Task 1: Lock The Final Recall Hit Model

**Files:**
- Modify: `app/agent/recall_result_types.py`
- Modify: `app/agent/state.py`
- Create: `tests/agent/__init__.py`
- Create: `tests/agent/test_recall_signal_plumbing.py`
- Modify: `tests/contracts/test_runtime_contracts.py`

- [ ] **Step 1: Write the failing recall-hit model tests**

Create `tests/agent/test_recall_signal_plumbing.py` with:

```python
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
```

Append to `tests/contracts/test_runtime_contracts.py`:

```python
from app.agent.state import RecallHitState


def test_recall_hit_state_has_score_and_keyword_summary_fields():
    assert set(RecallHitState.__annotations__.keys()) == {
        "entity_id",
        "entity_name",
        "score",
        "payload",
        "matched_keywords",
        "match_count",
        "score_history",
    }
```

- [ ] **Step 2: Run the type-contract tests to verify they fail**

Run:

```bash
uv run pytest tests/agent/test_recall_signal_plumbing.py tests/contracts/test_runtime_contracts.py::test_recall_hit_state_has_score_and_keyword_summary_fields -q
```

Expected: FAIL because the current hit model only carries `entity_id`, `entity_name`, `score`, and `payload`

- [ ] **Step 3: Extend the hit model and graph-state contract**

Modify `app/agent/recall_result_types.py`:

```python
from dataclasses import dataclass, field


@dataclass
class RecallHit:
    entity_id: str
    entity_name: str
    score: float
    payload: dict[str, Any]
    matched_keywords: list[str] = field(default_factory=list)
    match_count: int = 0
    score_history: list[float] = field(default_factory=list)
```

Modify `app/agent/state.py`:

```python
class RecallHitState(TypedDict):
    entity_id: str
    entity_name: str
    score: float
    payload: dict[str, Any]
    matched_keywords: list[str]
    match_count: int
    score_history: list[float]
```

Create `tests/agent/__init__.py` with:

```python
"""Tests for agent-level behavior and signal plumbing."""
```

- [ ] **Step 4: Run the type-contract tests again**

Run:

```bash
uv run pytest tests/agent/test_recall_signal_plumbing.py tests/contracts/test_runtime_contracts.py::test_recall_hit_state_has_score_and_keyword_summary_fields -q
```

Expected: PASS

- [ ] **Step 5: Commit the hit-model contract**

```bash
git add app/agent/recall_result_types.py app/agent/state.py tests/agent/__init__.py tests/agent/test_recall_signal_plumbing.py tests/contracts/test_runtime_contracts.py
git commit -m "feat: extend recall hit summaries"
```

---

## Task 2: Lock Repository Score Exposure As Additive Behavior

**Files:**
- Modify: `app/repositories/qdrant/column_qdrant_repository.py`
- Modify: `app/repositories/qdrant/metric_qdrant_repository.py`
- Modify: `app/repositories/es/value_es_repository.py`
- Modify: `tests/agent/test_recall_signal_plumbing.py`

- [ ] **Step 1: Write the failing repository score tests**

Append to `tests/agent/test_recall_signal_plumbing.py`:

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
```

- [ ] **Step 2: Run the repository tests to verify current behavior**

Run:

```bash
uv run pytest tests/agent/test_recall_signal_plumbing.py::test_qdrant_repositories_expose_score_without_summary_fields tests/agent/test_recall_signal_plumbing.py::test_es_repository_exposes_score_without_summary_fields -q
```

Expected: PASS once Task 1 is complete, confirming repository methods stay additive and do not perform aggregation themselves

- [ ] **Step 3: Tighten repository implementations only if needed**

If any repository does not instantiate the extended hit dataclasses cleanly, modify it so the returned hit objects rely on the new dataclass defaults:

```python
return [
    ColumnRecallHit(
        entity_id=point.payload["id"],
        entity_name=point.payload["name"],
        score=point.score,
        payload=point.payload,
    )
    for point in result.points
]
```

Apply the same rule to metric and value repositories: repositories must not populate `matched_keywords`, `match_count`, or `score_history`.

- [ ] **Step 4: Re-run the repository tests**

Run:

```bash
uv run pytest tests/agent/test_recall_signal_plumbing.py::test_qdrant_repositories_expose_score_without_summary_fields tests/agent/test_recall_signal_plumbing.py::test_es_repository_exposes_score_without_summary_fields -q
```

Expected: PASS

- [ ] **Step 5: Commit the repository contract**

```bash
git add app/repositories/qdrant/column_qdrant_repository.py app/repositories/qdrant/metric_qdrant_repository.py app/repositories/es/value_es_repository.py tests/agent/test_recall_signal_plumbing.py
git commit -m "test: lock repository score exposure"
```

---

## Task 3: Add Shared Recall-Hit Aggregation Helpers

**Files:**
- Modify: `app/agent/recall_result_types.py`
- Modify: `tests/agent/test_recall_signal_plumbing.py`

- [ ] **Step 1: Write the failing aggregation-helper tests**

Append to `tests/agent/test_recall_signal_plumbing.py`:

```python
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
```

- [ ] **Step 2: Run the aggregation-helper test to verify it fails**

Run:

```bash
uv run pytest tests/agent/test_recall_signal_plumbing.py::test_merge_recall_hit_keeps_best_score_and_unique_keywords -q
```

Expected: FAIL with `ImportError` because `merge_recall_hit` does not exist yet

- [ ] **Step 3: Implement a shared hit-merge helper**

Modify `app/agent/recall_result_types.py`:

```python
from dataclasses import replace


def merge_recall_hit(current: RecallHit, incoming: RecallHit) -> RecallHit:
    best = incoming if incoming.score > current.score else current
    keywords = list(dict.fromkeys(current.matched_keywords + incoming.matched_keywords))
    scores = current.score_history + incoming.score_history
    return replace(
        best,
        matched_keywords=keywords,
        match_count=len(keywords),
        score_history=scores,
    )
```

This helper should preserve the highest-scoring payload while combining keyword support and score history.

- [ ] **Step 4: Run the aggregation-helper test**

Run:

```bash
uv run pytest tests/agent/test_recall_signal_plumbing.py::test_merge_recall_hit_keeps_best_score_and_unique_keywords -q
```

Expected: PASS

- [ ] **Step 5: Commit the aggregation helper**

```bash
git add app/agent/recall_result_types.py tests/agent/test_recall_signal_plumbing.py
git commit -m "feat: add recall hit aggregation helper"
```

---

## Task 4: Upgrade Recall Nodes To Emit Final Hit Summaries

**Files:**
- Modify: `app/agent/nodes/recall_column.py`
- Modify: `app/agent/nodes/recall_metric.py`
- Modify: `app/agent/nodes/recall_value.py`
- Modify: `tests/agent/test_recall_signal_plumbing.py`

- [ ] **Step 1: Write the failing recall-node aggregation tests**

Append to `tests/agent/test_recall_signal_plumbing.py`:

```python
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
            "column_qdrant_repository": object(),
            "embedding_client": object(),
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
            prompt_mock.return_value.__or__.return_value.__or__.return_value = AsyncMock(return_value=["华北地区"])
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
```

- [ ] **Step 2: Run the recall-node aggregation test to verify it fails**

Run:

```bash
uv run pytest tests/agent/test_recall_signal_plumbing.py::test_recall_column_aggregates_hits_by_entity_and_keyword -q
```

Expected: FAIL because the current recall nodes keep only the highest hit and do not preserve keyword summaries

- [ ] **Step 3: Upgrade recall-node aggregation logic**

Modify `app/agent/nodes/recall_column.py`, `app/agent/nodes/recall_metric.py`, and `app/agent/nodes/recall_value.py` so they:

- annotate every raw backend hit with the current keyword
- initialize each first-seen hit with:
  - `matched_keywords=[keyword]`
  - `match_count=1`
  - `score_history=[hit.score]`
- merge repeated entities with `merge_recall_hit(...)`
- continue to build `retrieved_*_infos` from the winning payload

For example in `app/agent/nodes/recall_column.py`:

```python
from dataclasses import asdict, replace

from app.agent.recall_result_types import merge_recall_hit

...

for keyword in keywords:
    embedding = await embedding_client.embed_query(keyword)
    current_hits = await column_qdrant_repository.search_with_scores(embedding)
    for hit in current_hits:
        annotated_hit = replace(
            hit,
            matched_keywords=[keyword],
            match_count=1,
            score_history=[hit.score],
        )
        if hit.entity_id not in column_hits_map:
            column_hits_map[hit.entity_id] = annotated_hit
        else:
            column_hits_map[hit.entity_id] = merge_recall_hit(
                column_hits_map[hit.entity_id],
                annotated_hit,
            )
        column_info_map[hit.entity_id] = ColumnInfo(**column_hits_map[hit.entity_id].payload)
```

Apply the same aggregation pattern to metric and value recall nodes.

Important:

- do not let the test or implementation depend on `set(...)` iteration order
- when asserting aggregated `matched_keywords`, compare as a set
- when asserting aggregated `score_history`, compare with `sorted(...)` unless the implementation explicitly stabilizes keyword order before iteration

- [ ] **Step 4: Add degrade-safe signal emission**

If hit aggregation fails but entity construction still succeeds, recall nodes should degrade the signal track instead of failing the whole path.

Use a local structure like:

```python
try:
    recalled_column_hits = [asdict(hit) for hit in column_hits_map.values()]
except Exception as exc:
    logger.warning(f"degrade recalled_column_hits because aggregation failed: {exc}")
    recalled_column_hits = []
```

Keep the node failing only when the underlying entity recall itself fails.

Also update existing Phase 05 retrieval-selection tests that manually construct `recalled_*_hits` dictionaries so they include the new default summary fields:

```python
{
    "entity_id": "metric-gmv",
    "entity_name": "GMV",
    "score": 0.93,
    "payload": {...},
    "matched_keywords": [],
    "match_count": 0,
    "score_history": [],
}
```

This keeps the older tests semantically aligned with the richer Phase 06 hit-state contract.

- [ ] **Step 5: Run the recall-node aggregation test**

Run:

```bash
uv run pytest tests/agent/test_recall_signal_plumbing.py::test_recall_column_aggregates_hits_by_entity_and_keyword -q
```

Expected: PASS

- [ ] **Step 6: Commit the recall-node upgrade**

```bash
git add app/agent/nodes/recall_column.py app/agent/nodes/recall_metric.py app/agent/nodes/recall_value.py tests/agent/test_recall_signal_plumbing.py
git commit -m "feat: aggregate recall hit summaries"
```

---

## Task 5: Lock Degrade Behavior And Selection Consumption

**Files:**
- Modify: `app/agent/nodes/retrieval_selection.py`
- Modify: `tests/agent/test_recall_signal_plumbing.py`

- [ ] **Step 1: Write the failing degrade-and-consumption tests**

Append to `tests/agent/test_recall_signal_plumbing.py`:

```python
import asyncio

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
```

- [ ] **Step 2: Run the degrade-and-consumption tests to verify they fail if needed**
- [ ] **Step 2: Run the degrade-and-consumption tests to verify the current gap**

Run:

```bash
uv run pytest tests/agent/test_recall_signal_plumbing.py::test_retrieval_selection_degrades_when_signal_track_is_missing tests/agent/test_recall_signal_plumbing.py::test_retrieval_selection_skips_missing_meta_records_without_crashing -q
```

Expected: FAIL because the current `retrieval_selection` summary does not yet expose `selection_mode`

- [ ] **Step 3: Tighten retrieval-selection summary and degrade mode**

Modify `app/agent/nodes/retrieval_selection.py` so `selection_summary` explicitly includes:

```python
"selection_mode": "score_enhanced" if any(
    candidate.raw_score is not None
    for candidate in metric_candidates + column_candidates + value_candidates
) else "rule_only_fallback",
"missing_tables_count": missing_tables_count,
"missing_columns_count": missing_columns_count,
```

Use these definitions:

- `missing_columns_count`: the number of times metadata backfill attempted `get_column_info_by_id(...)` and received `None`
- `missing_tables_count`: the number of times `get_table_info_by_id(...)` returned `None` while assembling final `table_infos`

Implement this explicitly in the node:

```python
missing_columns_count = 0
missing_tables_count = 0
```

Then increment them in the relevant places:

```python
column_info = await meta_mysql_repository.get_column_info_by_id(column_id)
if column_info is not None:
    columns_by_id[column_id] = column_info
else:
    missing_columns_count += 1
```

and:

```python
table = await meta_mysql_repository.get_table_info_by_id(table_id)
if table is None:
    missing_tables_count += 1
    logger.warning(...)
    continue
```

Preserve the current rule-first degrade semantics when hit summaries are missing.

- [ ] **Step 4: Re-run the degrade-and-consumption tests**

Run:

```bash
uv run pytest tests/agent/test_recall_signal_plumbing.py::test_retrieval_selection_degrades_when_signal_track_is_missing tests/agent/test_recall_signal_plumbing.py::test_retrieval_selection_skips_missing_meta_records_without_crashing -q
```

Expected: PASS

- [ ] **Step 5: Commit the degrade behavior lock**

```bash
git add app/agent/nodes/retrieval_selection.py tests/agent/test_recall_signal_plumbing.py
git commit -m "test: lock recall signal degrade behavior"
```

---

## Task 6: Run The Phase 06 Verification Set

**Files:**
- Modify: `tests/agent/test_recall_signal_plumbing.py`
- Modify: `tests/contracts/test_runtime_contracts.py`

- [ ] **Step 1: Run the focused Phase 06 suite**

Run:

```bash
uv run pytest tests/agent/test_recall_signal_plumbing.py tests/contracts/test_runtime_contracts.py -q
```

Expected: PASS

- [ ] **Step 2: Run the retrieval-selection regression suite**

Run:

```bash
uv run pytest tests/agent/test_recall_signal_plumbing.py tests/contracts/test_runtime_contracts.py tests/runtime/test_query_runtime.py -q
```

Expected: PASS

- [ ] **Step 3: Run the existing lightweight chain guardrail**

Run:

```bash
uv run pytest tests/observability/test_query_observability.py tests/runtime/test_query_runtime.py tests/services/test_query_service.py tests/api/test_query_route.py tests/api/test_query_route_errors.py -q
```

Expected: PASS

- [ ] **Step 4: Commit the final Phase 06 guardrails**

```bash
git add tests/agent/test_recall_signal_plumbing.py tests/contracts/test_runtime_contracts.py
git commit -m "test: lock recall signal plumbing"
```

---

## Self-Review Notes

- Spec coverage:
  - additive scored-hit repository APIs: Task 2
  - dual-track recall outputs: Task 4
  - `matched_keywords`, `match_count`, and `score_history`: Tasks 1, 3, and 4
  - unique-keyword aggregation semantics: Tasks 3 and 4
  - compatibility-first degrade strategy: Tasks 4 and 5
  - `retrieval_selection` consumption of the richer signal track: Task 5
  - downstream compatibility preserved: Tasks 4, 5, and 6
  - existing Phase 05 hit dictionaries stay aligned with the richer signal contract: Task 4
- Placeholder scan:
  - no `TODO`, `TBD`, or vague follow-up placeholders remain
  - every task includes file paths, code snippets, commands, and expected outcomes
- Type consistency:
  - `RecallHitState` and `RecallHit` use the same final field set
  - `merge_recall_hit` is introduced once and reused consistently by recall nodes
  - aggregated keyword and score assertions do not rely on unstable `set` iteration ordering
  - `selection_mode` and missing-metadata summary fields are introduced only in the selection-summary layer
