# Phase 07 Retrieval Selection Policy Tuning Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn `retrieval_selection` from a score-aware first-pass selector into a deterministic policy layer with explicit score rules, pruning rules, and behavior-level guardrails.

**Architecture:** Keep the existing retrieval path unchanged upstream and downstream. `recall_*` nodes continue to provide entities plus recall-hit summaries, `retrieval_selection` becomes the only place where signal interpretation and candidate survival policy are tuned, and `filter_table` / `filter_metric` / `generate_sql` remain role-stable consumers of cleaner prompt context.

**Tech Stack:** Python 3.14, LangGraph, TypedDict and dataclasses, pytest

---

## File Structure

### Create

- `tests/agent/test_retrieval_selection_policy.py`
  - locks score policy, pruning policy, and selection-summary behavior with deterministic cases

### Modify

- `app/agent/retrieval_selection_types.py`
  - formalize tunable policy knobs for score and pruning behavior
- `app/agent/nodes/retrieval_selection.py`
  - split score computation, pruning, table assembly, and summary emission into explicit policy helpers
- `tests/agent/test_retrieval_selection.py`
  - keep existing business-level retrieval-selection coverage aligned with the refined policy outputs
- `tests/agent/test_recall_signal_plumbing.py`
  - preserve the Phase 06 signal contract while checking Phase 07 summary semantics where relevant

---

## Task 1: Lock The Policy Configuration Surface

**Files:**
- Create: `tests/agent/test_retrieval_selection_policy.py`
- Modify: `app/agent/retrieval_selection_types.py`

- [ ] **Step 1: Write the failing policy-default tests**

Create `tests/agent/test_retrieval_selection_policy.py` with:

```python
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
```

- [ ] **Step 2: Run the policy-default test to verify it fails**

Run:

```bash
uv run pytest tests/agent/test_retrieval_selection_policy.py::test_retrieval_selection_policy_exposes_score_and_pruning_knobs -q
```

Expected: FAIL because the current policy only exposes `type_weights` and max-count limits

- [ ] **Step 3: Extend the policy dataclass with explicit tuning knobs**

Modify `app/agent/retrieval_selection_types.py`:

```python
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
    match_count_bonus: float = 0.08
    bound_value_bonus: float = 0.12
    unbound_value_penalty: float = 0.25
    metric_support_bonus: float = 0.10
    metadata_missing_penalty: float = 0.10
    max_metrics: int = 5
    max_dimensions: int = 8
    max_filters: int = 8
    max_tables: int = 5
```

Important:

- keep the policy shape lightweight
- do not introduce a new framework or registry abstraction
- keep every knob directly inspectable in one dataclass

- [ ] **Step 4: Re-run the policy-default test**

Run:

```bash
uv run pytest tests/agent/test_retrieval_selection_policy.py::test_retrieval_selection_policy_exposes_score_and_pruning_knobs -q
```

Expected: PASS

- [ ] **Step 5: Commit the policy-surface contract**

```bash
git add app/agent/retrieval_selection_types.py tests/agent/test_retrieval_selection_policy.py
git commit -m "feat: formalize retrieval selection policy knobs"
```

---

## Task 2: Implement The Score Policy

**Files:**
- Modify: `app/agent/nodes/retrieval_selection.py`
- Modify: `tests/agent/test_retrieval_selection_policy.py`

- [ ] **Step 1: Write the failing score-policy behavior tests**

Append to `tests/agent/test_retrieval_selection_policy.py`:

```python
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
```

- [ ] **Step 2: Run the score-policy tests to verify they fail**

Run:

```bash
uv run pytest tests/agent/test_retrieval_selection_policy.py::test_value_with_bound_column_and_multi_keyword_support_outranks_unbound_value tests/agent/test_retrieval_selection_policy.py::test_metric_with_supported_columns_gets_policy_bonus -q
```

Expected: FAIL because the current policy only applies raw-score normalization, type weights, and a single unbound-value penalty

- [ ] **Step 3: Refactor score computation into explicit helpers**

Modify `app/agent/nodes/retrieval_selection.py` so score policy is split into small helpers:

```python
def _match_count(candidate: RetrievalCandidate) -> int:
    return int(candidate.sql_hints.get("match_count", 0) or 0)


def _has_metric_support(candidate: RetrievalCandidate) -> bool:
    supported = candidate.sql_hints.get("supported_column_ids", [])
    return bool(supported)


def _has_missing_metadata(candidate: RetrievalCandidate) -> bool:
    if candidate.candidate_type == "value":
        return candidate.bound_column_name is None or candidate.sql_hints.get("table_id") is None
    if candidate.candidate_type == "column":
        return candidate.sql_hints.get("table_id") is None
    return False


def _selection_score(candidate: RetrievalCandidate, policy: RetrievalSelectionPolicy) -> float:
    normalized = _normalize_score(candidate.raw_score)
    score = normalized * policy.type_weights[candidate.candidate_type]
    score += min(_match_count(candidate), 3) * policy.match_count_bonus
    if candidate.candidate_type == "value" and candidate.bound_column_name is not None:
        score += policy.bound_value_bonus
    if candidate.candidate_type == "metric" and _has_metric_support(candidate):
        score += policy.metric_support_bonus
    if _has_missing_metadata(candidate):
        score -= policy.metadata_missing_penalty
    if candidate.candidate_type == "value" and candidate.bound_column_name is None:
        score -= policy.unbound_value_penalty
    return score
```

Then update `_apply_policy(...)` to:

- populate `normalized_score`
- populate `selection_score` with `_selection_score(...)`
- preserve `dropped_reason="unbound_value"` for value candidates lacking binding

Also enrich candidate builders so they carry signal inputs through `sql_hints`.
Do not leave this implicit; change the candidate-builder signatures and payload wiring explicitly.

Update `_metric_candidates(...)` to accept `columns_by_id`:

```python
def _metric_candidates(
    metric_infos: list[MetricInfo],
    recalled_metric_hits: dict[str, dict],
    columns_by_id: dict[str, ColumnInfo],
) -> list[RetrievalCandidate]:
```

Then compute supported columns from already-available metadata:

```python
supported_column_ids = [
    column_id
    for column_id in metric.relevant_columns
    if column_id in columns_by_id
]
```

and include them in `sql_hints`:

```python
sql_hints={
    "relevant_columns": metric.relevant_columns,
    "alias": metric.alias,
    "supported_column_ids": supported_column_ids,
    "match_count": recalled_metric_hits.get(metric.id, {}).get("match_count", 0),
    "matched_keywords": recalled_metric_hits.get(metric.id, {}).get("matched_keywords", []),
}
```

Apply the same signal pass-through rule to `_column_candidates(...)` and `_value_candidates(...)`:

- `match_count`
- `matched_keywords`
- `supported_column_ids` for metrics whose `relevant_columns` are present after backfill

For example:

```python
sql_hints={
    ...,
    "match_count": recalled_column_hits.get(column.id, {}).get("match_count", 0),
    "matched_keywords": recalled_column_hits.get(column.id, {}).get("matched_keywords", []),
}
```

and:

```python
sql_hints={
    "column_id": value.column_id,
    "table_id": bound_column.table_id if bound_column else None,
    "match_count": recalled_value_hits.get(value.id, {}).get("match_count", 0),
    "matched_keywords": recalled_value_hits.get(value.id, {}).get("matched_keywords", []),
}
```

Finally, update the call site in `retrieval_selection(...)` so metric candidates are built only after backfill is complete:

```python
metric_candidates = _apply_policy(
    _metric_candidates(retrieved_metrics, recalled_metric_hits, columns_by_id),
    policy,
)
```

- [ ] **Step 4: Re-run the score-policy tests**

Run:

```bash
uv run pytest tests/agent/test_retrieval_selection_policy.py::test_value_with_bound_column_and_multi_keyword_support_outranks_unbound_value tests/agent/test_retrieval_selection_policy.py::test_metric_with_supported_columns_gets_policy_bonus -q
```

Expected: PASS

- [ ] **Step 5: Commit the score-policy upgrade**

```bash
git add app/agent/nodes/retrieval_selection.py tests/agent/test_retrieval_selection_policy.py
git commit -m "feat: tune retrieval selection score policy"
```

---

## Task 3: Implement The Pruning Policy

**Files:**
- Modify: `app/agent/nodes/retrieval_selection.py`
- Modify: `tests/agent/test_retrieval_selection_policy.py`
- Modify: `tests/agent/test_retrieval_selection.py`

- [ ] **Step 1: Write the failing pruning-policy tests**

Append to `tests/agent/test_retrieval_selection_policy.py`:

```python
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


def test_retrieval_selection_prunes_unbound_value_when_bound_value_exists():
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
```

- [ ] **Step 2: Run the pruning-policy tests to verify they fail**

Run:

```bash
uv run pytest tests/agent/test_retrieval_selection_policy.py::test_retrieval_selection_prunes_unbound_value_when_bound_value_exists tests/agent/test_retrieval_selection_policy.py::test_retrieval_selection_keeps_only_tables_backing_surviving_dimensions -q
```

Expected: FAIL because the current implementation slices top-N candidates but does not yet apply explicit conflict or table-survival pruning

- [ ] **Step 3: Add deterministic pruning helpers**

Modify `app/agent/nodes/retrieval_selection.py` to add explicit helpers such as:

```python
def _prune_value_conflicts(candidates: list[RetrievalCandidate]) -> tuple[list[RetrievalCandidate], list[RetrievalCandidate]]:
    winners: dict[tuple[str, str | None], RetrievalCandidate] = {}
    dropped: list[RetrievalCandidate] = []
    for candidate in candidates:
        key = (
            candidate.entity_name,
            candidate.sql_hints.get("column_id") or candidate.bound_column_name,
        )
        current = winners.get(key)
        if current is None:
            winners[key] = candidate
            continue
        better = candidate if (candidate.selection_score or 0.0) > (current.selection_score or 0.0) else current
        loser = current if better is candidate else candidate
        if loser.dropped_reason is None:
            loser.dropped_reason = "conflict_pruned"
        winners[key] = better
        dropped.append(loser)
    return list(winners.values()), dropped


def _slice_with_budget(
    candidates: list[RetrievalCandidate],
    max_items: int,
    dropped_reason: str,
) -> tuple[list[RetrievalCandidate], list[RetrievalCandidate]]:
    selected = candidates[:max_items]
    dropped = []
    for item in candidates[max_items:]:
        if item.dropped_reason is None:
            item.dropped_reason = dropped_reason
        dropped.append(item)
    return selected, dropped
```

Apply the pruning flow in this order:

1. score all candidates
2. prune value conflicts
3. budget metrics, dimensions, and filters separately
4. derive table candidates only from surviving:
   - selected dimensions
   - metric-supported columns
   - bound filter table ids
5. budget tables last

`max_tables` must not remain a dead config field.
When table candidates have been derived and scored, apply the same budget slicing rule:

```python
selected_tables, budget_dropped_tables = _slice_with_budget(
    table_candidates,
    policy.max_tables,
    "budget_pruned",
)
```

and include those budget-dropped tables in `dropped_candidates`.

Important:

- do not start pruning by giant generic abstractions
- keep the rules local and explicit
- every dropped candidate must have a concrete `dropped_reason`
- value conflict keys must not be `entity_name` alone, because the same literal can legally belong to different columns

- [ ] **Step 4: Re-run the pruning-policy tests**

Run:

```bash
uv run pytest tests/agent/test_retrieval_selection_policy.py::test_retrieval_selection_prunes_unbound_value_when_bound_value_exists tests/agent/test_retrieval_selection_policy.py::test_retrieval_selection_keeps_only_tables_backing_surviving_dimensions -q
```

Expected: PASS

- [ ] **Step 5: Align the existing retrieval-selection tests**

Update `tests/agent/test_retrieval_selection.py` only where existing assertions are now too loose or outdated. Add or tighten assertions for:

- `dropped_candidates`
- stable table survival
- preserved value-to-example enrichment after pruning

Keep the existing backward-compatibility expectations:

- `table_infos` still exists for downstream nodes
- `metric_infos` still exists for downstream nodes
- `retrieval_prompt_context` still exists

- [ ] **Step 6: Commit the pruning-policy upgrade**

```bash
git add app/agent/nodes/retrieval_selection.py tests/agent/test_retrieval_selection.py tests/agent/test_retrieval_selection_policy.py
git commit -m "feat: add retrieval selection pruning policy"
```

---

## Task 4: Expand Selection Summary And Prompt-Context Evaluation Signals

**Files:**
- Modify: `app/agent/nodes/retrieval_selection.py`
- Modify: `tests/agent/test_retrieval_selection_policy.py`
- Modify: `tests/agent/test_recall_signal_plumbing.py`

- [ ] **Step 1: Write the failing summary-observability tests**

Append to `tests/agent/test_retrieval_selection_policy.py`:

```python
import asyncio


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
```

- [ ] **Step 2: Run the summary-observability test to verify it fails**

Run:

```bash
uv run pytest tests/agent/test_retrieval_selection_policy.py::test_retrieval_selection_emits_before_after_counts_and_prompt_size -q
```

Expected: FAIL because the current summary only exposes top-level candidate counts plus Phase 06 degrade fields

- [ ] **Step 3: Expand selection summary emission**

Modify `app/agent/nodes/retrieval_selection.py` so `selection_summary` explicitly includes:

```python
selection_summary = {
    "score_strategy": "backend_scores_plus_policy_bonuses",
    "selection_mode": selection_mode,
    "candidate_counts_before_pruning": {
        "metrics": len(metric_candidates_before_pruning),
        "dimensions": len(column_candidates_before_pruning),
        "filters": len(value_candidates_before_pruning),
        "tables": len(table_candidates_before_pruning),
    },
    "candidate_counts_after_pruning": {
        "metrics": len(selected_metrics),
        "dimensions": len(selected_dimensions),
        "filters": len(selected_filters),
        "tables": len(selected_tables),
    },
    "pruned_for_conflict_count": conflict_pruned_count,
    "pruned_for_budget_count": budget_pruned_count,
    "unbound_value_count": sum(
        1 for item in value_candidates_before_pruning if item.bound_column_name is None
    ),
    "missing_tables_count": missing_tables_count,
    "missing_columns_count": missing_columns_count,
    "selected_total": len(selected_metrics) + len(selected_dimensions) + len(selected_filters),
    "prompt_context_line_count": len(result.prompt_context.splitlines()),
}
```

Guidelines:

- keep the old Phase 06 summary fields unless they become misleading
- change `score_strategy` now that policy bonuses are real
- summary values must be deterministic and testable without logs

This renaming is intentional:

- Phase 06 value: `"backend_scores_plus_type_weights"`
- Phase 07 value: `"backend_scores_plus_policy_bonuses"`

Phase 07 implementation must update any existing test that asserts the old label.
If no existing tests assert it, keep the rename documented here anyway so the semantic shift is explicit rather than accidental.

- [ ] **Step 4: Re-run the summary-observability test**

Run:

```bash
uv run pytest tests/agent/test_retrieval_selection_policy.py::test_retrieval_selection_emits_before_after_counts_and_prompt_size -q
```

Expected: PASS

- [ ] **Step 5: Align the Phase 06 summary tests**

Update `tests/agent/test_recall_signal_plumbing.py` only if needed so Phase 06 expectations remain true while accepting the richer Phase 07 summary.

Do not weaken the existing guarantees around:

- `selection_mode`
- degrade-safe behavior
- missing metadata counts

- [ ] **Step 6: Commit the summary and evaluation signals**

```bash
git add app/agent/nodes/retrieval_selection.py tests/agent/test_retrieval_selection_policy.py tests/agent/test_recall_signal_plumbing.py
git commit -m "feat: expand retrieval selection summaries"
```

---

## Task 5: Run The Phase 07 Verification Set

**Files:**
- Modify: `tests/agent/test_retrieval_selection.py`
- Modify: `tests/agent/test_recall_signal_plumbing.py`
- Modify: `tests/agent/test_retrieval_selection_policy.py`

- [ ] **Step 1: Run the focused Phase 07 behavior suite**

Run:

```bash
uv run pytest tests/agent/test_retrieval_selection_policy.py -q
```

Expected: PASS

- [ ] **Step 2: Run the retrieval-selection regression suite**

Run:

```bash
uv run pytest tests/agent/test_retrieval_selection.py tests/agent/test_recall_signal_plumbing.py tests/contracts/test_runtime_contracts.py -q
```

Expected: PASS

- [ ] **Step 3: Run the existing lightweight chain guardrail**

Run:

```bash
uv run pytest tests/observability/test_query_observability.py tests/runtime/test_query_runtime.py tests/services/test_query_service.py tests/api/test_query_route.py tests/api/test_query_route_errors.py -q
```

Expected: PASS

- [ ] **Step 4: Commit the final Phase 07 guardrails**

```bash
git add tests/agent/test_retrieval_selection.py tests/agent/test_recall_signal_plumbing.py tests/agent/test_retrieval_selection_policy.py
git commit -m "test: lock retrieval selection policy tuning"
```

---

## Self-Review Notes

- Spec coverage:
  - explicit score policy knobs: Task 1
  - `raw_score` plus `match_count` policy: Task 2
  - binding-aware and metadata-aware scoring: Task 2
  - deterministic pruning rules: Task 3
  - table survival based on winning evidence only: Task 3
  - richer evaluation-oriented selection summary: Task 4
  - downstream node roles unchanged: Tasks 3, 4, and 5
- Scope discipline:
  - no new retrieval backend
  - no LLM reranking
  - no SQL prompt redesign
  - no graph orchestration redesign
- Placeholder scan:
  - no `TODO`, `TBD`, or vague “future optimization” placeholders remain in the plan
  - every task has a concrete failing test, implementation target, verification command, and expected result
- Backward-compatibility guard:
  - `table_infos`, `metric_infos`, and `retrieval_prompt_context` remain preserved outputs
  - Phase 06 degrade behavior remains locked instead of being rewritten
- Evaluation intent:
  - this phase measures cleaner candidate survival and cleaner prompt context first
  - it does not overclaim downstream SQL quality gains without later dedicated SQL-phase validation
