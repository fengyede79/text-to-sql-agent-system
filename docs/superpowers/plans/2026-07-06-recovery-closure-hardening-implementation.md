# Recovery Closure Hardening Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close the controlled recovery gaps by routing `regenerate_sql`, enforcing hard recovery budgets, recording attempted recovery retrieval queries, and adding recovery-specific eval scoring.

**Architecture:** Keep the existing main LangGraph path intact. Add one small preparation node for SQL regeneration, tighten recovery routing helpers, extend recovery state with attempted retrieval query history, and extend the existing eval schema/scoring with optional recovery expectations. Recovery remains bounded and reuses the existing SQL generation, SQL safety, validation, execution, and finalization chain. Key first-class scenario: SQL succeeds but returns 0 rows → recovery must trigger (`EMPTY_RESULT`), retry retrieval or explain no-data.

**Tech Stack:** Python 3.14, LangGraph, Pydantic, dataclasses, pytest, existing `app/eval` runner and scenario schema.

---

## File Structure

### Create

- `app/agent/nodes/prepare_recovery_regeneration.py`
  - Prepares state for a recovery-driven SQL regeneration pass. It increments recovery action count, records history, clears stale SQL failure fields, and preserves current retrieval context.
- `app/eval/scenarios/recovery_eval_v1.json`
  - Small recovery-focused evaluation set with mocked-final-state expectations for recovery behavior.

### Modify

- `app/agent/state.py`
  - Add `attempted_retrieval_queries`.
- `app/agent/graph.py`
  - Register `prepare_recovery_regeneration`, add hard-budget helper, route `regenerate_sql`, and stop recovery when budget is exhausted.
- `app/agent/nodes/check_recovery.py`
  - Avoid starting a new diagnosis when the recovery action budget is already exhausted.
- `app/agent/nodes/diagnose_recovery.py`
  - Stop incrementing `recovery_attempt_count`; diagnosis is not an executed recovery action.
- `app/agent/nodes/prepare_recovery_retrieval.py`
  - Increment action count, record attempted retrieval queries, and append recovery history.
- `app/agent/nodes/finalize_recovery.py`
  - Preserve action history and include attempted retrieval queries in final state.
- `app/agent/nodes/generate_sql.py`
  - Pass compact recovery hints into the prompt inputs.
- `prompts/generate_sql.prompt`
  - Add a small recovery-hints section.
- `app/eval/scenario_schema.py`
  - Add optional recovery expectation fields.
- `app/eval/scoring.py`
  - Add recovery scoring dimensions, summary flags, observed recovery fields, and aggregate-compatible scores.
- `app/eval/runner.py`
  - Add recovery aggregate metrics.
- `tests/contracts/test_runtime_contracts.py`
  - Lock the new state contract.
- `tests/agent/test_recovery_graph.py`
  - Lock hard-budget and regenerate routing behavior.
- `tests/agent/test_recovery_nodes.py`
  - Lock diagnosis count behavior, retrieval query history, and regeneration prep behavior.
- `tests/eval/test_scenario_schema.py`
  - Lock loading of recovery expectation fields.
- `tests/eval/test_scoring.py`
  - Lock recovery scoring behavior.
- `tests/eval/test_runner_contracts.py`
  - Lock recovery aggregate metrics.

---

### Task 1: Lock Recovery State And Budget Semantics

**Files:**
- Modify: `app/agent/state.py`
- Modify: `app/agent/graph.py`
- Modify: `app/agent/nodes/check_recovery.py`
- Modify: `app/agent/nodes/diagnose_recovery.py`
- Modify: `tests/contracts/test_runtime_contracts.py`
- Modify: `tests/agent/test_recovery_graph.py`
- Modify: `tests/agent/test_recovery_nodes.py`

- [ ] **Step 1: Write failing contract test for attempted retrieval query state**

Append this test to `tests/contracts/test_runtime_contracts.py`:

```python
def test_data_agent_state_has_attempted_retrieval_queries():
    assert "attempted_retrieval_queries" in DataAgentState.__annotations__
```

- [ ] **Step 2: Write failing graph route tests for hard recovery budget**

Append these tests to `tests/agent/test_recovery_graph.py`:

```python
from app.agent.graph import _recovery_budget_exhausted, _route_after_recovery_diagnosis


def test_recovery_budget_exhausted_when_action_count_reaches_max():
    assert _recovery_budget_exhausted(
        {
            "recovery_attempt_count": 1,
            "recovery_max_attempts": 1,
        }
    ) is True


def test_recovery_budget_not_exhausted_before_first_action():
    assert _recovery_budget_exhausted(
        {
            "recovery_attempt_count": 0,
            "recovery_max_attempts": 1,
        }
    ) is False


def test_recovery_route_stops_when_budget_exhausted():
    route = _route_after_recovery_diagnosis(
        {
            "recovery_action": RecoveryAction.RETRY_RETRIEVAL.value,
            "recovery_attempt_count": 1,
            "recovery_max_attempts": 1,
        }
    )

    assert route == "finalize_recovery"
```

- [ ] **Step 3: Write failing node test proving diagnosis does not increment action count**

Append this test to `tests/agent/test_recovery_nodes.py`:

```python
def test_diagnose_recovery_does_not_increment_action_count():
    state = {
        "query": "Lays chips sales",
        "recovery_triggered": True,
        "recovery_reason": "empty_result",
        "recovery_attempt_count": 0,
        "sql_execution_result": {"status": "succeeded", "rows": []},
        "retrieval_prompt_context": "Resolved Filters:\n- none",
        "current_sql": "select sum(order_amount) from fact_order",
    }
    calls = []

    class _Chain:
        async def ainvoke(self, payload):
            calls.append(payload)
            if len(calls) == 1:
                return {"bad": "payload"}
            return {
                "action": "retry_retrieval",
                "diagnosis": "The first retrieval did not resolve the product.",
                "confidence": 0.86,
                "retrieval_query": "Lays chips sales GMV product name",
                "target_slots": {
                    "metrics": ["GMV"],
                    "filters": ["Lays chips"],
                    "dimensions": [],
                    "time_range": None,
                    "region": None,
                },
                "avoid": {"wrong_fields": [], "wrong_tables": [], "wrong_values": []},
                "sql": "",
                "user_message": "",
            }

    async def _run():
        with patch("app.agent.nodes.diagnose_recovery._build_local_observer_chain", return_value=_Chain()), patch(
            "app.agent.nodes.diagnose_recovery._build_large_planner_chain", return_value=_Chain()
        ):
            return await diagnose_recovery(state, _Runtime())

    result = asyncio.run(_run())

    assert result["recovery_action"] == "retry_retrieval"
    assert result["recovery_attempt_count"] == 0
```

- [ ] **Step 4: Write failing node test proving check_recovery stops when budget is exhausted**

Append this test to `tests/agent/test_recovery_nodes.py`:

```python
def test_check_recovery_does_not_trigger_when_budget_exhausted():
    result = asyncio.run(
        check_recovery(
            {
                "final_sql_status": "succeeded",
                "sql_execution_result": {"status": "succeeded", "rows": []},
                "recovery_attempt_count": 1,
                "recovery_max_attempts": 1,
            },
            _Runtime(),
        )
    )

    assert result["recovery_triggered"] is False
    assert result["recovery_status"] == "budget_exhausted"
    assert result["recovery_reason"] == "recovery_budget_exhausted"
    assert "Recovery budget exhausted" in result["recovery_final_message"]
```

- [ ] **Step 5: Run the new tests and verify they fail**

Run:

```bash
uv run pytest tests/contracts/test_runtime_contracts.py::test_data_agent_state_has_attempted_retrieval_queries tests/agent/test_recovery_graph.py::test_recovery_budget_exhausted_when_action_count_reaches_max tests/agent/test_recovery_graph.py::test_recovery_route_stops_when_budget_exhausted tests/agent/test_recovery_nodes.py::test_diagnose_recovery_does_not_increment_action_count tests/agent/test_recovery_nodes.py::test_check_recovery_does_not_trigger_when_budget_exhausted -q
```

Expected: FAIL because the state field and route helpers are missing or current diagnosis increments the action count.

- [ ] **Step 6: Add attempted retrieval query state field**

Modify `app/agent/state.py` inside `class DataAgentState(TypedDict)` near the existing recovery fields:

```python
    attempted_retrieval_queries: list[str]  # Recovery retrieval queries already attempted.
```

- [ ] **Step 7: Add hard-budget helpers and route behavior**

Modify `app/agent/graph.py`.

Add this import near the other project imports:

```python
from app.core.log import logger
```

Then replace `_route_after_recovery_diagnosis` with:

```python
def _recovery_budget_exhausted(state: DataAgentState) -> bool:
    return state.get("recovery_attempt_count", 0) >= state.get("recovery_max_attempts", 1)


def _route_after_recovery_diagnosis(state: DataAgentState) -> str:
    if _recovery_budget_exhausted(state):
        logger.info(
            "recovery route: budget exhausted "
            f"attempts={state.get('recovery_attempt_count', 0)} "
            f"max={state.get('recovery_max_attempts', 1)}"
        )
        return "finalize_recovery"

    action = state.get("recovery_action", "")
    if action == "retry_retrieval":
        logger.info("recovery route: retry_retrieval")
        return "prepare_recovery_retrieval"
    logger.info(f"recovery route: finalize action={action}")
    return "finalize_recovery"
```

Task 1 intentionally does not route `regenerate_sql`. Task 2 adds that route in
the same task that creates and registers `prepare_recovery_regeneration`, so the
compiled graph never references an unregistered node.

- [ ] **Step 8: Stop diagnosis from incrementing action count**

Modify `app/agent/nodes/diagnose_recovery.py`.

In the `large_plan is not None` return block, replace:

```python
            "recovery_attempt_count": state.get("recovery_attempt_count", 0) + 1,
```

with:

```python
            "recovery_attempt_count": state.get("recovery_attempt_count", 0),
```

In the `local_diagnosis is not None` return block, replace:

```python
            "recovery_attempt_count": state.get("recovery_attempt_count", 0) + 1,
```

with:

```python
            "recovery_attempt_count": state.get("recovery_attempt_count", 0),
```

In the final failed return block, replace:

```python
        "recovery_attempt_count": state.get("recovery_attempt_count", 0) + 1,
```

with:

```python
        "recovery_attempt_count": state.get("recovery_attempt_count", 0),
```

- [ ] **Step 9: Prevent recovery diagnosis when budget is exhausted**

Modify `app/agent/nodes/check_recovery.py` after the `app_config.recovery.enabled` check and before calling `should_trigger_recovery(state)`:

```python
    attempt_count = state.get("recovery_attempt_count", 0)
    max_attempts = state.get("recovery_max_attempts", app_config.recovery.max_attempts)
    if attempt_count >= max_attempts:
        writer({"type": "progress", "step": step, "status": "success"})
        return {
            "recovery_triggered": False,
            "recovery_status": "budget_exhausted",
            "recovery_reason": "recovery_budget_exhausted",
            "recovery_final_message": (
                f"Recovery budget exhausted after {attempt_count} attempt(s)."
            ),
            "recovery_attempt_count": attempt_count,
            "recovery_max_attempts": max_attempts,
        }
```

- [ ] **Step 10: Run Task 1 tests**

Run:

```bash
uv run pytest tests/contracts/test_runtime_contracts.py::test_data_agent_state_has_attempted_retrieval_queries tests/agent/test_recovery_nodes.py::test_diagnose_recovery_does_not_increment_action_count tests/agent/test_recovery_nodes.py::test_check_recovery_does_not_trigger_when_budget_exhausted -q
```

Expected: PASS.

- [ ] **Step 11: Commit Task 1**

Run:

```bash
git add app/agent/state.py app/agent/graph.py app/agent/nodes/check_recovery.py app/agent/nodes/diagnose_recovery.py tests/contracts/test_runtime_contracts.py tests/agent/test_recovery_graph.py tests/agent/test_recovery_nodes.py
git commit -m "feat: enforce recovery budget semantics"
```

Expected: commit succeeds with only Task 1 files staged.

---

### Task 2: Add Regenerate SQL Route And Recovery Action History

**Files:**
- Create: `app/agent/nodes/prepare_recovery_regeneration.py`
- Modify: `app/agent/graph.py`
- Modify: `app/agent/nodes/prepare_recovery_retrieval.py`
- Modify: `app/agent/nodes/finalize_recovery.py`
- Modify: `app/agent/nodes/generate_sql.py`
- Modify: `prompts/generate_sql.prompt`
- Modify: `tests/agent/test_recovery_graph.py`
- Modify: `tests/agent/test_recovery_nodes.py`

- [ ] **Step 1: Write failing graph route test for regenerate_sql**

Append this test to `tests/agent/test_recovery_graph.py`:

```python
def test_recovery_route_sends_regenerate_sql_to_regeneration_prep():
    route = _route_after_recovery_diagnosis(
        {
            "recovery_action": RecoveryAction.REGENERATE_SQL.value,
            "recovery_attempt_count": 0,
            "recovery_max_attempts": 1,
        }
    )

    assert route == "prepare_recovery_regeneration"
```

- [ ] **Step 2: Write failing node test for retry retrieval query history**

Append this test to `tests/agent/test_recovery_nodes.py`:

```python
def test_prepare_recovery_retrieval_records_attempted_query_and_increments_count():
    state = {
        "query": "Lays chips sales",
        "keywords": [],
        "retrieved_column_infos": ["old_col"],
        "retrieved_metric_infos": ["old_metric"],
        "retrieved_value_infos": ["old_value"],
        "column_candidates": ["old_cc"],
        "metric_candidates": ["old_mc"],
        "value_candidates": ["old_vc"],
        "table_candidates": ["old_tc"],
        "recovery_attempt_count": 0,
        "recovery_history": [],
        "attempted_retrieval_queries": [],
        "recovery_reason": "empty_result",
        "recovery_diagnosis": {"issue_type": "retrieval_miss"},
        "recovery_plan": {
            "action": "retry_retrieval",
            "retrieval_query": "Lays chips sales GMV product name",
            "target_slots": {"metrics": ["GMV"], "filters": ["Lays chips"]},
        },
    }

    result = asyncio.run(prepare_recovery_retrieval(state, _Runtime()))

    assert result["recovery_attempt_count"] == 1
    assert result["attempted_retrieval_queries"] == ["Lays chips sales GMV product name"]
    assert result["recovery_history"][0]["action"] == "retry_retrieval"
    assert result["recovery_history"][0]["retrieval_query"] == "Lays chips sales GMV product name"
```

- [ ] **Step 3: Write failing node test for duplicate consecutive retrieval query suppression**

Append this test to `tests/agent/test_recovery_nodes.py`:

```python
def test_prepare_recovery_retrieval_does_not_duplicate_consecutive_query():
    state = {
        "query": "Lays chips sales",
        "keywords": [],
        "retrieved_column_infos": [],
        "retrieved_metric_infos": [],
        "retrieved_value_infos": [],
        "column_candidates": [],
        "metric_candidates": [],
        "value_candidates": [],
        "table_candidates": [],
        "recovery_attempt_count": 0,
        "recovery_history": [],
        "attempted_retrieval_queries": ["Lays chips sales GMV product name"],
        "recovery_reason": "empty_result",
        "recovery_diagnosis": {},
        "recovery_plan": {
            "action": "retry_retrieval",
            "retrieval_query": "Lays chips sales GMV product name",
        },
    }

    result = asyncio.run(prepare_recovery_retrieval(state, _Runtime()))

    assert result["attempted_retrieval_queries"] == ["Lays chips sales GMV product name"]
```

- [ ] **Step 4: Write failing node test for prepare_recovery_regeneration**

Append this test to `tests/agent/test_recovery_nodes.py`:

```python
from app.agent.nodes.prepare_recovery_regeneration import prepare_recovery_regeneration


def test_prepare_recovery_regeneration_increments_count_and_preserves_context():
    state = {
        "query": "Lays chips sales",
        "table_infos": [{"name": "fact_order", "columns": []}],
        "metric_infos": [{"name": "GMV", "description": "sales", "relevant_columns": [], "alias": []}],
        "retrieval_prompt_context": "Resolved Metrics:\n- GMV",
        "current_sql": "select bad_column from fact_order",
        "recovery_attempt_count": 0,
        "recovery_history": [],
        "recovery_reason": "sql_execution_failed",
        "recovery_diagnosis": {"issue_type": "bad_column"},
        "recovery_avoid": {"wrong_fields": ["bad_column"], "wrong_tables": [], "wrong_values": []},
        "recovery_plan": {
            "action": "regenerate_sql",
            "diagnosis": "The selected field is invalid.",
        },
        "sql_stopped_reason": "repeated_non_progress",
        "sql_failure_detail": "Unknown column bad_column",
        "error": "Unknown column bad_column",
    }

    result = asyncio.run(prepare_recovery_regeneration(state, _Runtime()))

    assert result["recovery_attempt_count"] == 1
    assert result["recovery_status"] == "regenerating_sql"
    assert result["sql_stopped_reason"] is None
    assert result["sql_failure_detail"] is None
    assert result["error"] == ""
    assert result["table_infos"] == state["table_infos"]
    assert result["recovery_history"][0]["action"] == "regenerate_sql"
```

- [ ] **Step 5: Write failing test for generate_sql receiving recovery hints**

Append this test to `tests/agent/test_recovery_nodes.py`:

```python
def test_generate_sql_prompt_receives_recovery_context():
    from unittest.mock import patch

    from app.agent.nodes.generate_sql import generate_sql

    captured = {}

    class _Prompt:
        def __init__(self, template, input_variables):
            captured["input_variables"] = input_variables

        def __or__(self, other):
            return self

        async def ainvoke(self, payload):
            captured["payload"] = payload
            return "select order_amount from fact_order limit 100"

    state = {
        "query": "Lays chips sales",
        "table_infos": [],
        "metric_infos": [],
        "date_info": {"date": "2026-07-06", "weekday": "Monday", "quarter": "Q3"},
        "db_info": {"dialect": "mysql", "version": "8"},
        "retrieval_prompt_context": "",
        "recovery_reason": "sql_execution_failed",
        "recovery_diagnosis": {"issue_type": "bad_column"},
        "recovery_avoid": {"wrong_fields": ["bad_column"]},
    }

    async def _run():
        with patch("app.agent.nodes.generate_sql.PromptTemplate", _Prompt), patch(
            "app.agent.nodes.generate_sql.StrOutputParser", return_value=object()
        ):
            return await generate_sql(state, _Runtime())

    result = asyncio.run(_run())

    assert result["current_sql"] == "select order_amount from fact_order limit 100"
    assert "recovery_context" in captured["input_variables"]
    # When recovery fields are present, recovery_context should be non-empty
    assert len(captured["payload"]["recovery_context"]) > 0
    assert "bad_column" in captured["payload"]["recovery_context"]
```

- [ ] **Step 6: Run new Task 2 tests and verify they fail**

Run:

```bash
uv run pytest tests/agent/test_recovery_graph.py::test_recovery_route_sends_regenerate_sql_to_regeneration_prep tests/agent/test_recovery_nodes.py::test_prepare_recovery_retrieval_records_attempted_query_and_increments_count tests/agent/test_recovery_nodes.py::test_prepare_recovery_regeneration_increments_count_and_preserves_context tests/agent/test_recovery_nodes.py::test_generate_sql_prompt_receives_recovery_context -q
```

Expected: FAIL because `prepare_recovery_regeneration` does not exist, retry retrieval does not record query history, and `generate_sql` does not pass recovery context.

- [ ] **Step 7: Create prepare_recovery_regeneration node**

Create `app/agent/nodes/prepare_recovery_regeneration.py`:

```python
from __future__ import annotations

import hashlib

from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState
from app.core.log import logger


def _sql_hash(sql: str) -> str:
    return hashlib.sha256(sql.encode("utf-8")).hexdigest() if sql else ""


async def prepare_recovery_regeneration(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    writer = runtime.stream_writer
    step = "准备重新生成SQL"
    writer({"type": "progress", "step": step, "status": "running"})

    current_sql = state.get("current_sql") or state.get("sql", "")
    attempt = state.get("recovery_attempt_count", 0) + 1
    history = list(state.get("recovery_history", []) or [])
    history.append(
        {
            "attempt": attempt,
            "action": "regenerate_sql",
            "reason": state.get("recovery_reason"),
            "diagnosis": state.get("recovery_diagnosis", {}),
            "avoid": state.get("recovery_avoid", {}),
            "input_sql_hash": _sql_hash(current_sql),
        }
    )

    logger.info(f"recovery regeneration prepared: attempt={attempt}")
    writer({"type": "progress", "step": step, "status": "success"})

    return {
        "recovery_attempt_count": attempt,
        "recovery_status": "regenerating_sql",
        "recovery_history": history,
        "sql_stopped_reason": None,
        "sql_failure_detail": None,
        "error": "",
        "table_infos": state.get("table_infos", []),
        "metric_infos": state.get("metric_infos", []),
        "retrieval_prompt_context": state.get("retrieval_prompt_context", ""),
    }
```

- [ ] **Step 8: Register regeneration node**

Modify `app/agent/graph.py`.

Add import:

```python
from app.agent.nodes.prepare_recovery_regeneration import prepare_recovery_regeneration
```

Add node registration after `prepare_recovery_retrieval`:

```python
graph_builder.add_node("prepare_recovery_regeneration", prepare_recovery_regeneration)
```

Add the edge from regeneration preparation back into the existing SQL path:

```python
graph_builder.add_edge("prepare_recovery_regeneration", "generate_sql")
```

- [ ] **Step 9: Route regenerate_sql after the node is registered**

Modify `_route_after_recovery_diagnosis` in `app/agent/graph.py` by adding the
`regenerate_sql` branch after the `retry_retrieval` branch:

```python
    if action == "regenerate_sql":
        logger.info("recovery route: regenerate_sql")
        return "prepare_recovery_regeneration"
```

Update the conditional edge path map after `diagnose_recovery`:

```python
graph_builder.add_conditional_edges(
    source="diagnose_recovery",
    path=_route_after_recovery_diagnosis,
    path_map={
        "prepare_recovery_retrieval": "prepare_recovery_retrieval",
        "prepare_recovery_regeneration": "prepare_recovery_regeneration",
        "finalize_recovery": "finalize_recovery",
    },
)
```

- [ ] **Step 10: Update retry retrieval history and count**

Modify `app/agent/nodes/prepare_recovery_retrieval.py` so the existing return
dict keeps its current keys:

```python
"active_query"
"keywords"
"retrieved_column_infos"
"retrieved_metric_infos"
"retrieved_value_infos"
"column_candidates"
"metric_candidates"
"value_candidates"
"table_candidates"
```

Then compute these values before the return:

```python
    attempt = state.get("recovery_attempt_count", 0) + 1
    attempted_queries = list(state.get("attempted_retrieval_queries", []) or [])
    if not attempted_queries or attempted_queries[-1] != retrieval_query:
        attempted_queries.append(retrieval_query)

    history = list(state.get("recovery_history", []) or [])
    history.append(
        {
            "attempt": attempt,
            "action": "retry_retrieval",
            "reason": state.get("recovery_reason"),
            "diagnosis": state.get("recovery_diagnosis", {}),
            "retrieval_query": retrieval_query,
        }
    )
```

Append these keys to the existing returned dict:

```python
        "recovery_attempt_count": attempt,
        "recovery_status": "retrying_retrieval",
        "recovery_history": history,
        "attempted_retrieval_queries": attempted_queries,
```

- [ ] **Step 11: Preserve attempted query history in finalize_recovery**

Modify `app/agent/nodes/finalize_recovery.py` so finalize does not duplicate
history entries already written by `prepare_recovery_retrieval` or
`prepare_recovery_regeneration`.

Replace the unconditional `history.append(...)` block with:

```python
    current_action = state.get("recovery_action", "")
    current_attempt = state.get("recovery_attempt_count", 0)
    if not history or history[-1].get("attempt") != current_attempt or history[-1].get("action") != current_action:
        history.append(
            {
                "attempt": current_attempt,
                "action": current_action,
                "reason": state.get("recovery_reason", ""),
                "status": state.get("recovery_status", ""),
            }
        )
```

Then add this before the return:

```python
    attempted_queries = list(state.get("attempted_retrieval_queries", []) or [])
```

Include this key in the returned dict:

```python
        "attempted_retrieval_queries": attempted_queries,
```

- [ ] **Step 12: Pass recovery context to generate_sql**

Modify `app/agent/nodes/generate_sql.py`.

Add helper near imports:

```python
def _build_recovery_context(state: DataAgentState) -> str:
    if not state.get("recovery_reason") and not state.get("recovery_diagnosis") and not state.get("recovery_avoid"):
        return "无恢复上下文"
    return yaml.dump(
        {
            "reason": state.get("recovery_reason"),
            "diagnosis": state.get("recovery_diagnosis", {}),
            "avoid": state.get("recovery_avoid", {}),
            "action": state.get("recovery_action"),
        },
        allow_unicode=True,
        sort_keys=False,
    )
```

Add `"recovery_context"` to `PromptTemplate(... input_variables=[...])`.

Add this payload key in `chain.ainvoke`:

```python
                "recovery_context": _build_recovery_context(state),
```

- [ ] **Step 13: Add recovery hint section to generate_sql prompt**

Modify `prompts/generate_sql.prompt` after the retrieval selection context block:

```text
恢复诊断上下文如下：
{recovery_context}
（如果上述上下文为空，说明本次不是恢复场景，按正常流程生成 SQL。）
```

Add this rule under task requirements:

```text
8. 如果恢复诊断上下文不是“无恢复上下文”，必须避免其中列出的 wrong_fields、wrong_tables、wrong_values，并优先修正诊断中指出的问题；不得为了修复 SQL 而偏离用户原始问题。
```

- [ ] **Step 14: Run Task 2 tests**

Run:

```bash
uv run pytest tests/agent/test_recovery_graph.py::test_recovery_route_sends_regenerate_sql_to_regeneration_prep tests/agent/test_recovery_graph.py::test_recovery_route_stops_when_budget_exhausted tests/agent/test_recovery_nodes.py::test_prepare_recovery_retrieval_records_attempted_query_and_increments_count tests/agent/test_recovery_nodes.py::test_prepare_recovery_retrieval_does_not_duplicate_consecutive_query tests/agent/test_recovery_nodes.py::test_prepare_recovery_regeneration_increments_count_and_preserves_context tests/agent/test_recovery_nodes.py::test_generate_sql_prompt_receives_recovery_context -q
```

Expected: PASS.

- [ ] **Step 15: Run recovery and SQL generation regression tests**

Run:

```bash
uv run pytest tests/agent/test_recovery_types.py tests/agent/test_recovery_nodes.py tests/agent/test_recovery_graph.py tests/agent/test_sql_correction_chain.py tests/agent/test_sql_safety.py -q
```

Expected: PASS.

- [ ] **Step 16: Commit Task 2**

Run:

```bash
git add app/agent/graph.py app/agent/nodes/prepare_recovery_regeneration.py app/agent/nodes/prepare_recovery_retrieval.py app/agent/nodes/finalize_recovery.py app/agent/nodes/generate_sql.py prompts/generate_sql.prompt tests/agent/test_recovery_graph.py tests/agent/test_recovery_nodes.py
git commit -m "feat: close recovery regeneration routes"
```

Expected: commit succeeds with only Task 2 files staged.

---

### Task 3: Add Recovery Evaluation Schema, Scoring, And Scenario Set

**Files:**
- Create: `app/eval/scenarios/recovery_eval_v1.json`
- Modify: `app/eval/scenario_schema.py`
- Modify: `app/eval/scoring.py`
- Modify: `app/eval/runner.py`
- Modify: `tests/eval/test_scenario_schema.py`
- Modify: `tests/eval/test_scoring.py`
- Modify: `tests/eval/test_runner_contracts.py`

- [ ] **Step 1: Write failing schema test for recovery fields**

Append this test to `tests/eval/test_scenario_schema.py`:

```python
def test_scenario_schema_loads_recovery_expectations():
    scenario = scenario_from_dict(
        {
            "scenario_id": "recovery-001",
            "question": "Lays chips sales",
            "expected_recovery_triggered": True,
            "expected_recovery_reason": "empty_result",
            "expected_recovery_action": "retry_retrieval",
            "expected_recovery_status": "retrying_retrieval",
            "expected_recovery_message_contains": ["No data"],
            "expected_attempted_retrieval_queries_contains": ["Lays chips"],
        }
    )

    assert scenario.expected_recovery_triggered is True
    assert scenario.expected_recovery_action == "retry_retrieval"
    assert scenario.expected_attempted_retrieval_queries_contains == ["Lays chips"]
```

- [ ] **Step 2: Write failing scoring tests for recovery behavior**

Append these tests to `tests/eval/test_scoring.py`:

```python
def test_recovery_scores_expected_retry_retrieval_action():
    scenario = EvalScenario(
        scenario_id="recovery-001",
        question="Lays chips sales",
        expected_recovery_triggered=True,
        expected_recovery_reason="empty_result",
        expected_recovery_action="retry_retrieval",
        expected_attempted_retrieval_queries_contains=["Lays chips"],
    )
    state = {
        "recovery_triggered": True,
        "recovery_reason": "empty_result",
        "recovery_action": "retry_retrieval",
        "attempted_retrieval_queries": ["Lays chips sales GMV product name"],
        "final_sql_status": "succeeded",
        "sql_execution_result": {"status": "succeeded", "rows": [{"sales": 1}]},
    }

    result = score_scenario(scenario, state)

    assert result.scores.recovery_trigger_quality == 2
    assert result.scores.recovery_action_quality == 2
    assert result.summary_flags.recovery_action_hit is True


def test_recovery_scores_expected_no_recovery():
    scenario = EvalScenario(
        scenario_id="recovery-002",
        question="normal sales",
        expected_recovery_triggered=False,
    )
    state = {
        "recovery_triggered": False,
        "recovery_status": "not_triggered",
        "final_sql_status": "succeeded",
        "sql_execution_result": {"status": "succeeded", "rows": [{"sales": 1}]},
    }

    result = score_scenario(scenario, state)

    assert result.scores.recovery_trigger_quality == 2
    assert result.summary_flags.recovery_trigger_expected is False
    assert result.summary_flags.recovery_trigger_matched is True


def test_recovery_scores_explanation_message_contains_expected_text():
    scenario = EvalScenario(
        scenario_id="recovery-003",
        question="missing product sales",
        expected_recovery_triggered=True,
        expected_recovery_action="explain_no_data",
        expected_recovery_message_contains=["No data", "filters"],
    )
    state = {
        "recovery_triggered": True,
        "recovery_action": "explain_no_data",
        "recovery_final_message": "No data found for the current filters.",
        "final_sql_status": "failed",
    }

    result = score_scenario(scenario, state)

    assert result.scores.recovery_explanation_quality == 2
```

- [ ] **Step 3: Write failing runner aggregate test for recovery metrics**

Append this test to `tests/eval/test_runner_contracts.py`:

```python
def test_report_includes_recovery_metrics():
    evaluations = [
        ScenarioEvaluation(
            scenario_id="recovery-001",
            scores=ScenarioScores(
                recovery_trigger_quality=2,
                recovery_action_quality=2,
                recovery_explanation_quality=2,
            ),
            summary_flags=SummaryFlags(
                recovery_trigger_expected=True,
                recovery_trigger_matched=True,
                recovery_action_hit=True,
                recovery_explanation_acceptable=True,
            ),
            observed={},
        )
    ]

    report = _build_report(evaluations, timestamp="2026-07-06T00:00:00+00:00")

    assert report["metrics"]["recovery_trigger_match_rate"] == 1.0
    assert report["metrics"]["expected_recovery_action_hit_rate"] == 1.0
    assert report["metrics"]["recovery_explanation_acceptability_rate"] == 1.0
```

If `_build_report`, `ScenarioEvaluation`, `ScenarioScores`, or `SummaryFlags` are not imported at the top of the test file, add imports from `app.eval.runner` and `app.eval.scoring`.

- [ ] **Step 4: Run new eval tests and verify they fail**

Run:

```bash
uv run pytest tests/eval/test_scenario_schema.py::test_scenario_schema_loads_recovery_expectations tests/eval/test_scoring.py::test_recovery_scores_expected_retry_retrieval_action tests/eval/test_scoring.py::test_recovery_scores_explanation_message_contains_expected_text tests/eval/test_runner_contracts.py::test_report_includes_recovery_metrics -q
```

Expected: FAIL because recovery fields and metrics do not exist.

- [ ] **Step 5: Extend EvalScenario with recovery fields**

Modify `app/eval/scenario_schema.py`.

Add fields to `EvalScenario`:

```python
    expected_recovery_triggered: bool | None = None
    expected_recovery_reason: str = ""
    expected_recovery_action: str = ""
    expected_recovery_status: str = ""
    expected_recovery_message_contains: list[str] = field(default_factory=list)
    expected_attempted_retrieval_queries_contains: list[str] = field(default_factory=list)
```

Update `scenario_from_dict` return:

```python
        expected_recovery_triggered=data.get("expected_recovery_triggered"),
        expected_recovery_reason=data.get("expected_recovery_reason", ""),
        expected_recovery_action=data.get("expected_recovery_action", ""),
        expected_recovery_status=data.get("expected_recovery_status", ""),
        expected_recovery_message_contains=data.get("expected_recovery_message_contains", []),
        expected_attempted_retrieval_queries_contains=data.get("expected_attempted_retrieval_queries_contains", []),
```

- [ ] **Step 6: Extend scoring dataclasses**

Modify `app/eval/scoring.py`.

Add fields to `ScenarioScores`:

```python
    recovery_trigger_quality: int = 2
    recovery_action_quality: int = 2
    recovery_explanation_quality: int = 2
```

Add fields to `SummaryFlags`:

```python
    recovery_trigger_expected: bool | None = None
    recovery_trigger_matched: bool = True
    recovery_action_hit: bool = True
    recovery_explanation_acceptable: bool = True
```

- [ ] **Step 7: Add recovery scoring helpers**

Add these helpers to `app/eval/scoring.py` before `_build_summary_flags`:

```python
def _score_recovery_trigger(scenario: EvalScenario, state: dict[str, Any]) -> int:
    expected = scenario.expected_recovery_triggered
    if expected is None:
        return 2
    observed = bool(state.get("recovery_triggered", False))
    return 2 if observed is expected else 0


def _score_recovery_action(scenario: EvalScenario, state: dict[str, Any]) -> int:
    expected_action = scenario.expected_recovery_action
    if not expected_action:
        return 2
    observed_action = state.get("recovery_action", "")
    return 2 if observed_action == expected_action else 0


def _score_recovery_explanation(scenario: EvalScenario, state: dict[str, Any]) -> int:
    expected_fragments = scenario.expected_recovery_message_contains
    if not expected_fragments:
        return 2
    message = (state.get("recovery_final_message", "") or "").lower()
    hits = sum(1 for fragment in expected_fragments if fragment.lower() in message)
    if hits == len(expected_fragments):
        return 2
    if hits > 0:
        return 1
    return 0


def _recovery_attempted_query_hit(scenario: EvalScenario, state: dict[str, Any]) -> bool:
    expected_fragments = scenario.expected_attempted_retrieval_queries_contains
    if not expected_fragments:
        return True
    attempted = " ".join(state.get("attempted_retrieval_queries", []) or []).lower()
    return all(fragment.lower() in attempted for fragment in expected_fragments)
```

- [ ] **Step 8: Wire recovery scores into score_scenario**

In `score_scenario`, add:

```python
        recovery_trigger_quality=_score_recovery_trigger(scenario, state),
        recovery_action_quality=_score_recovery_action(scenario, state),
        recovery_explanation_quality=_score_recovery_explanation(scenario, state),
```

In `_build_summary_flags`, add:

```python
    recovery_trigger_expected = scenario.expected_recovery_triggered
    recovery_trigger_matched = scores.recovery_trigger_quality >= 2
    recovery_action_hit = (
        scores.recovery_action_quality >= 2
        and _recovery_attempted_query_hit(scenario, state)
    )
    recovery_explanation_acceptable = scores.recovery_explanation_quality >= 2
```

Then include these values in the returned `SummaryFlags`:

```python
        recovery_trigger_expected=recovery_trigger_expected,
        recovery_trigger_matched=recovery_trigger_matched,
        recovery_action_hit=recovery_action_hit,
        recovery_explanation_acceptable=recovery_explanation_acceptable,
```

In `observed`, add:

```python
        "recovery_triggered": state.get("recovery_triggered", False),
        "recovery_reason": state.get("recovery_reason"),
        "recovery_action": state.get("recovery_action"),
        "recovery_status": state.get("recovery_status"),
        "recovery_final_message": state.get("recovery_final_message"),
        "attempted_retrieval_queries": state.get("attempted_retrieval_queries", []),
```

- [ ] **Step 9: Add recovery aggregate metrics**

Modify `app/eval/runner.py`.

In `_empty_metrics`, add:

```python
        "recovery_trigger_match_rate": 0.0,
        "expected_recovery_action_hit_rate": 0.0,
        "recovery_explanation_acceptability_rate": 0.0,
```

In `_aggregate_metrics`, add:

```python
        "recovery_trigger_match_rate": _recovery_rate(
            evaluations,
            lambda ev: ev.summary_flags.recovery_trigger_expected is not None,
            lambda ev: ev.summary_flags.recovery_trigger_matched,
        ),
        "expected_recovery_action_hit_rate": _recovery_rate(
            evaluations,
            lambda ev: ev.summary_flags.recovery_trigger_expected is True,
            lambda ev: ev.summary_flags.recovery_action_hit,
        ),
        "recovery_explanation_acceptability_rate": _recovery_rate(
            evaluations,
            lambda ev: ev.summary_flags.recovery_trigger_expected is True,
            lambda ev: ev.summary_flags.recovery_explanation_acceptable,
        ),
```

Add this helper near `_rate` / `_avg_score` helpers:

```python
def _recovery_rate(
    evaluations: list[ScenarioEvaluation],
    applies: Callable[[ScenarioEvaluation], bool],
    predicate: Callable[[ScenarioEvaluation], bool],
) -> float:
    scoped = [ev for ev in evaluations if applies(ev)]
    if not scoped:
        return 0.0
    return round(sum(1 for ev in scoped if predicate(ev)) / len(scoped), 2)
```

This keeps non-recovery scenarios from inflating recovery-specific aggregate
metrics.

- [ ] **Step 10: Add recovery eval scenario file**

Create `app/eval/scenarios/recovery_eval_v1.json`:

```json
{
  "scenarios": [
    {
      "scenario_id": "recovery-empty-001",
      "question": "查看乐事薯片华东区销售额",
      "scenario_tags": ["recovery", "empty_retry_retrieval"],
      "expected_metrics": ["GMV"],
      "expected_filters": ["乐事", "华东"],
      "expected_recovery_triggered": true,
      "expected_recovery_reason": "empty_result",
      "expected_recovery_action": "retry_retrieval",
      "expected_attempted_retrieval_queries_contains": ["乐事", "华东"]
    },
    {
      "scenario_id": "recovery-empty-002",
      "question": "查询不存在商品火星口味薯片本月销售额",
      "scenario_tags": ["recovery", "empty_explain_no_data"],
      "expected_metrics": ["GMV"],
      "expected_filters": ["火星口味薯片"],
      "expected_recovery_triggered": true,
      "expected_recovery_reason": "empty_result",
      "expected_recovery_action": "explain_no_data",
      "expected_recovery_message_contains": ["No data"]
    },
    {
      "scenario_id": "recovery-sql-001",
      "question": "按品牌查看上月销售额",
      "scenario_tags": ["recovery", "sql_failed_regenerate"],
      "expected_metrics": ["GMV"],
      "expected_dimensions": ["brand"],
      "expected_recovery_triggered": true,
      "expected_recovery_reason": "sql_execution_failed",
      "expected_recovery_action": "regenerate_sql"
    },
    {
      "scenario_id": "recovery-normal-001",
      "question": "查看上周销售额",
      "scenario_tags": ["recovery", "normal_no_recovery"],
      "expected_metrics": ["GMV"],
      "expected_recovery_triggered": false
    },
    {
      "scenario_id": "recovery-empty-003",
      "question": "查看华南区不存在会员等级的订单数",
      "scenario_tags": ["recovery", "empty_explain_no_data"],
      "expected_filters": ["华南", "不存在会员等级"],
      "expected_recovery_triggered": true,
      "expected_recovery_reason": "empty_result",
      "expected_recovery_action": "explain_no_data",
      "expected_recovery_message_contains": ["No data"]
    },
    {
      "scenario_id": "recovery-empty-004",
      "question": "查询可口可乐北京门店销售额",
      "scenario_tags": ["recovery", "empty_retry_retrieval"],
      "expected_metrics": ["GMV"],
      "expected_filters": ["可口可乐", "北京"],
      "expected_recovery_triggered": true,
      "expected_recovery_reason": "empty_result",
      "expected_recovery_action": "retry_retrieval",
      "expected_attempted_retrieval_queries_contains": ["可口可乐", "北京"]
    },
    {
      "scenario_id": "recovery-sql-002",
      "question": "查看各地区退款率",
      "scenario_tags": ["recovery", "sql_failed_regenerate"],
      "expected_metrics": ["退款率"],
      "expected_dimensions": ["region"],
      "expected_recovery_triggered": true,
      "expected_recovery_reason": "sql_execution_failed",
      "expected_recovery_action": "regenerate_sql"
    },
    {
      "scenario_id": "recovery-normal-002",
      "question": "按地区查看本月订单量",
      "scenario_tags": ["recovery", "normal_no_recovery"],
      "expected_metrics": ["订单量"],
      "expected_dimensions": ["region"],
      "expected_recovery_triggered": false
    }
  ]
}
```

- [ ] **Step 11: Run Task 3 tests**

Run:

```bash
uv run pytest tests/eval/test_scenario_schema.py::test_scenario_schema_loads_recovery_expectations tests/eval/test_scoring.py::test_recovery_scores_expected_retry_retrieval_action tests/eval/test_scoring.py::test_recovery_scores_expected_no_recovery tests/eval/test_scoring.py::test_recovery_scores_explanation_message_contains_expected_text tests/eval/test_runner_contracts.py::test_report_includes_recovery_metrics -q
```

Expected: PASS.

- [ ] **Step 12: Run eval regression tests**

Run:

```bash
uv run pytest tests/eval/test_scenario_schema.py tests/eval/test_scoring.py tests/eval/test_runner_contracts.py -q
```

Expected: PASS.

- [ ] **Step 13: Commit Task 3**

Run:

```bash
git add app/eval/scenario_schema.py app/eval/scoring.py app/eval/runner.py app/eval/scenarios/recovery_eval_v1.json tests/eval/test_scenario_schema.py tests/eval/test_scoring.py tests/eval/test_runner_contracts.py
git commit -m "test: add recovery evaluation baseline"
```

Expected: commit succeeds with only Task 3 files staged.

---

### Task 4: Full Verification And Documentation Tightening

**Files:**
- Modify: `docs/phase09_baseline_summary.md` only if recovery eval results are manually generated and summarized.
- Modify: `README.md` only if the project overview should mention recovery eval in the resume-ready wording.

- [ ] **Step 1: Run recovery hardening test suite**

Run:

```bash
uv run pytest tests/agent/test_recovery_types.py tests/agent/test_recovery_nodes.py tests/agent/test_recovery_graph.py tests/agent/test_sql_correction_chain.py tests/agent/test_sql_safety.py tests/contracts/test_runtime_contracts.py tests/eval/test_scenario_schema.py tests/eval/test_scoring.py tests/eval/test_runner_contracts.py -q
```

Expected: PASS.

- [ ] **Step 2: Run route/runtime smoke tests**

Run:

```bash
uv run pytest tests/runtime/test_query_runtime.py tests/services/test_query_service.py tests/api/test_query_route.py tests/events/test_query_events.py tests/observability/test_query_observability.py -q
```

Expected: PASS or the same pre-existing logger mock failure already documented by the project. If a new failure references recovery fields, fix the recovery state defaults in the task that introduced them.

- [ ] **Step 3: Run all tests**

Run:

```bash
uv run pytest -q
```

Expected: PASS, except for any pre-existing logger mock failure that was already present before this phase. Do not hide new recovery failures behind that known issue.

- [ ] **Step 4: Optional compile check**

Run:

```bash
uv run python -m py_compile app/agent/graph.py app/agent/nodes/prepare_recovery_regeneration.py app/agent/nodes/prepare_recovery_retrieval.py app/agent/nodes/check_recovery.py app/agent/nodes/diagnose_recovery.py app/agent/nodes/generate_sql.py app/eval/scenario_schema.py app/eval/scoring.py app/eval/runner.py
```

Expected: command exits with code 0.

- [ ] **Step 5: Inspect git diff for accidental unrelated edits**

Run:

```bash
git status --short
git diff --stat
```

Expected: only files from this plan are modified. If unrelated user changes exist, leave them unstaged.

- [ ] **Step 6: Commit verification/docs if files changed**

If README or docs were updated in this task, run:

```bash
git add README.md docs/phase09_baseline_summary.md
git commit -m "docs: summarize recovery hardening evaluation"
```

Expected: commit succeeds if documentation changed. If no docs changed, skip this commit.

---

## Self-Review Checklist

- Spec requirement "route `regenerate_sql`" is covered by Task 2.
- Spec requirement "hard recovery budget" is covered by Task 1 and Task 2 route tests.
- Spec requirement "attempted retrieval query history" is covered by Task 1 state and Task 2 retrieval node tests.
- Spec requirement "recovery eval set" is covered by Task 3.
- Existing safety and correction regressions are covered by Task 4.
- The plan does not add RBAC, multi-turn memory, UI work, or a new SQL stack.

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-07-06-recovery-closure-hardening-implementation.md`.

Two execution options:

1. Subagent-Driven (recommended) - dispatch a fresh subagent per task, review between tasks, fast iteration.
2. Inline Execution - execute tasks in this session using executing-plans, batch execution with checkpoints.

Which approach?
