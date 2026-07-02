# Phase 08 SQL Failure-Aware Correction Chain Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Upgrade the existing `validate_sql -> correct_sql -> run_sql` loop into a bounded SQL failure-aware correction chain with explicit validation, failure classification, repair state, and final result status.

**Architecture:** Reuse the existing SQL-chain boundary instead of replacing it wholesale. Extend graph state with structured correction fields, refactor `validate_sql` and `run_sql` to emit structured results, split failure classification and finalization into explicit nodes, and evolve `correct_sql` into a bounded repair step driven by failure class and repair history rather than a blind retry prompt.

**Tech Stack:** Python 3.14, LangGraph, TypedDict, LangChain prompt chains, pytest

---

## File Structure

### Create

- `app/agent/sql_correction_types.py`
  - correction-specific typed structures and helper functions for validation, classification, repair history, and stop-policy decisions
- `app/agent/nodes/classify_sql_failure.py`
  - converts raw validation or execution failure output into a bounded correction class plus retryability
- `app/agent/nodes/finalize_sql_result.py`
  - normalizes the end state of the correction chain into stable final fields
- `tests/agent/test_sql_correction_chain.py`
  - behavior tests for validation, failure classification, repair budgeting, finalize behavior, and graph-level bounded correction

### Modify

- `app/agent/state.py`
  - extend the graph state with structured SQL correction fields without breaking current consumers
- `app/agent/graph.py`
  - rewire the SQL tail of the graph from the old `validate -> correct -> run` loop into the bounded correction chain
- `app/agent/nodes/generate_sql.py`
  - preserve current output while also writing the first-pass SQL into the new correction fields
- `app/agent/nodes/validate_sql.py`
  - return structured validation output instead of only the legacy `error` string
- `app/agent/nodes/correct_sql.py`
  - evolve from blind prompt repair into bounded repair behavior driven by failure class and repair history
- `app/agent/nodes/run_sql.py`
  - emit structured execution results and avoid raising retryable SQL failures prematurely
- `tests/contracts/test_runtime_contracts.py`
  - lock the new correction-related state fields
- `tests/agent/test_retrieval_selection.py`
  - keep retrieval-selection tests compatible if any shared downstream SQL fields change
- `tests/runtime/test_query_runtime.py`
  - adjust runtime-level expectations only if the SQL tail topology change leaks into runtime assertions
- `tests/services/test_query_service.py`
  - keep service-level guardrails focused on stable stream/output contract rather than old internal node adjacency
- `tests/api/test_query_route.py`
  - keep HTTP-level success-path guardrails focused on stable API behavior rather than old correction-branch ordering
- `tests/api/test_query_route_errors.py`
  - keep HTTP-level error guardrails focused on stable surfaced behavior rather than old correction-branch ordering

---

## Task 1: Lock The SQL Correction State Contract

**Files:**
- Modify: `app/agent/state.py`
- Create: `app/agent/sql_correction_types.py`
- Modify: `tests/contracts/test_runtime_contracts.py`
- Create: `tests/agent/test_sql_correction_chain.py`

- [ ] **Step 1: Write the failing state-contract tests**

Create `tests/agent/test_sql_correction_chain.py` with:

```python
from app.agent.sql_correction_types import (
    SQLExecutionResult,
    SQLRepairAttempt,
    SQLValidationResult,
)


def test_sql_correction_types_capture_structured_chain_state():
    validation = SQLValidationResult(
        is_valid=False,
        validation_errors=["unknown column region"],
        validation_warnings=[],
        normalized_sql="select region from fact_order",
        validator_summary="identifier mismatch",
    )
    execution = SQLExecutionResult(
        status="failed",
        rows=[],
        error_message="Unknown column 'region'",
        error_code="1054",
        error_location="field list",
    )
    repair = SQLRepairAttempt(
        attempt=1,
        input_sql="select region from fact_order",
        failure_class="identifier_error",
        repair_strategy="replace_unknown_identifier",
        output_sql="select region_name from fact_order",
        execution_status="repaired",
    )

    assert validation.is_valid is False
    assert execution.status == "failed"
    assert repair.failure_class == "identifier_error"
```

Append to `tests/contracts/test_runtime_contracts.py`:

```python
from app.agent.state import DataAgentState


def test_data_agent_state_has_sql_correction_fields():
    required_keys = {
        "sql",
        "generated_sql",
        "current_sql",
        "sql_validation_result",
        "sql_execution_result",
        "sql_classifier_result",
        "sql_failure_class",
        "sql_failure_detail",
        "sql_repair_count",
        "sql_repair_history",
        "final_sql",
        "final_sql_status",
        "sql_stopped_reason",
        "sql_correction_summary",
        "error",
    }

    assert required_keys.issubset(set(DataAgentState.__annotations__.keys()))
```

- [ ] **Step 2: Run the state-contract tests to verify they fail**

Run:

```bash
uv run pytest tests/agent/test_sql_correction_chain.py::test_sql_correction_types_capture_structured_chain_state tests/contracts/test_runtime_contracts.py::test_data_agent_state_has_sql_correction_fields -q
```

Expected: FAIL because the correction type module and the new state fields do not exist yet

- [ ] **Step 3: Add structured correction types and state fields**

Create `app/agent/sql_correction_types.py`:

```python
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


SQLFailureClass = Literal[
    "syntax_error",
    "identifier_error",
    "function_error",
    "join_error",
    "empty_result_or_suspicious_result",
    "unknown_error",
    "non_retryable_error",
]


@dataclass
class SQLValidationResult:
    is_valid: bool
    validation_errors: list[str] = field(default_factory=list)
    validation_warnings: list[str] = field(default_factory=list)
    normalized_sql: str = ""
    validator_summary: str = ""


@dataclass
class SQLExecutionResult:
    status: Literal["succeeded", "failed"] = "failed"
    rows: list[dict] = field(default_factory=list)
    error_message: str | None = None
    error_code: str | None = None
    error_location: str | None = None


@dataclass
class SQLRepairAttempt:
    attempt: int
    input_sql: str
    failure_class: SQLFailureClass | None
    repair_strategy: str
    output_sql: str
    execution_status: str
```

Modify `app/agent/state.py` to add typed state blocks:

```python
class SQLValidationResultState(TypedDict):
    is_valid: bool
    validation_errors: list[str]
    validation_warnings: list[str]
    normalized_sql: str
    validator_summary: str


class SQLExecutionResultState(TypedDict):
    status: str
    rows: list[dict[str, Any]]
    error_message: str | None
    error_code: str | None
    error_location: str | None


class SQLRepairAttemptState(TypedDict):
    attempt: int
    input_sql: str
    failure_class: str | None
    repair_strategy: str
    output_sql: str
    execution_status: str


class SQLClassifierResultState(TypedDict):
    failure_class: str
    failure_message: str | None
    failure_location: str | None
    retryable: bool
    classifier_summary: str
```

Then extend `DataAgentState`:

```python
    generated_sql: str
    current_sql: str
    sql_validation_result: SQLValidationResultState
    sql_execution_result: SQLExecutionResultState
    sql_classifier_result: SQLClassifierResultState
    sql_failure_class: str | None
    sql_failure_detail: str | None
    sql_repair_count: int
    sql_repair_history: list[SQLRepairAttemptState]
    final_sql: str
    final_sql_status: str
    sql_stopped_reason: str | None
    sql_correction_summary: dict[str, Any]
```

Keep the legacy `sql` and `error` fields for compatibility during this phase.

- [ ] **Step 4: Re-run the state-contract tests**

Run:

```bash
uv run pytest tests/agent/test_sql_correction_chain.py::test_sql_correction_types_capture_structured_chain_state tests/contracts/test_runtime_contracts.py::test_data_agent_state_has_sql_correction_fields -q
```

Expected: PASS

- [ ] **Step 5: Commit the correction-state contract**

```bash
git add app/agent/sql_correction_types.py app/agent/state.py tests/agent/test_sql_correction_chain.py tests/contracts/test_runtime_contracts.py
git commit -m "feat: add sql correction state contract"
```

---

## Task 2: Upgrade `generate_sql` And `validate_sql` Into Structured Correction Inputs

**Files:**
- Modify: `app/agent/nodes/generate_sql.py`
- Modify: `app/agent/nodes/validate_sql.py`
- Modify: `tests/agent/test_sql_correction_chain.py`

- [ ] **Step 1: Write the failing validation-input tests**

Append to `tests/agent/test_sql_correction_chain.py`:

```python
import asyncio
from unittest.mock import patch

from app.agent.nodes.generate_sql import generate_sql
from app.agent.nodes.validate_sql import validate_sql


class _Runtime:
    def __init__(self, context | None = None):
        self.context = context or {}
        self.messages = []

    @property
    def stream_writer(self):
        return self.messages.append


class _DWRepository:
    def __init__(self):
        self.validated_sql = None

    async def validate(self, sql):
        self.validated_sql = sql
        raise Exception("Unknown column 'region'")


def test_generate_sql_populates_generated_and_current_sql():
    state = {
        "query": "GMV",
        "table_infos": [],
        "metric_infos": [],
        "date_info": {"date": "2026-07-01", "weekday": "Wednesday", "quarter": "Q3"},
        "db_info": {"dialect": "mysql", "version": "8.0"},
        "retrieval_prompt_context": "Resolved Metrics:\n- GMV",
    }

    async def _run():
        with patch("app.agent.nodes.generate_sql.load_prompt", return_value="{query}"), patch(
            "app.agent.nodes.generate_sql.StrOutputParser"
        ) as parser_mock, patch(
            "app.agent.nodes.generate_sql.PromptTemplate"
        ) as prompt_mock:
            parser_mock.return_value = object()

            class _Chain:
                async def ainvoke(self, payload):
                    return "select 1"

            prompt_mock.return_value.__or__.return_value.__or__.return_value = _Chain()
            return await generate_sql(state, _Runtime())

    result = asyncio.run(_run())

    assert result["sql"] == "select 1"
    assert result["generated_sql"] == "select 1"
    assert result["current_sql"] == "select 1"
    assert result["sql_repair_count"] == 0
    assert result["sql_repair_history"] == []


def test_validate_sql_returns_structured_validation_result_for_retryable_error():
    repository = _DWRepository()
    state = {
        "sql": "select stale_column from fact_order",
        "current_sql": "select region from fact_order",
    }
    runtime = _Runtime({"dw_mysql_repository": repository})

    result = asyncio.run(validate_sql(state, runtime))

    assert result["error"] == "Unknown column 'region'"
    assert result["sql_validation_result"]["is_valid"] is False
    assert result["sql_validation_result"]["normalized_sql"] == "select region from fact_order"
    assert result["sql_failure_detail"] == "Unknown column 'region'"
    assert repository.validated_sql == "select region from fact_order"
```

- [ ] **Step 2: Run the validation-input tests to verify they fail**

Run:

```bash
uv run pytest tests/agent/test_sql_correction_chain.py::test_generate_sql_populates_generated_and_current_sql tests/agent/test_sql_correction_chain.py::test_validate_sql_returns_structured_validation_result_for_retryable_error -q
```

Expected: FAIL because `generate_sql` does not populate the new correction fields and `validate_sql` only returns the legacy `error` value

- [ ] **Step 3: Extend `generate_sql` and `validate_sql` minimally**

Modify `app/agent/nodes/generate_sql.py` so the return block includes:

```python
return {
    "sql": result,
    "generated_sql": result,
    "current_sql": result,
    "sql_repair_count": 0,
    "sql_repair_history": [],
    "sql_failure_class": None,
    "sql_failure_detail": None,
    "final_sql": "",
    "final_sql_status": "",
    "sql_stopped_reason": None,
}
```

Modify `app/agent/nodes/validate_sql.py` so it validates `state.get("current_sql") or state["sql"]` and returns structured output:

```python
from dataclasses import asdict

from app.agent.sql_correction_types import SQLValidationResult
```

Success path:

```python
validation_result = SQLValidationResult(
    is_valid=True,
    validation_errors=[],
    validation_warnings=[],
    normalized_sql=sql,
    validator_summary="validation_passed",
)
return {
    "error": None,
    "current_sql": sql,
    "sql_validation_result": asdict(validation_result),
    "sql_failure_detail": None,
}
```

Failure path:

```python
validation_result = SQLValidationResult(
    is_valid=False,
    validation_errors=[str(e)],
    validation_warnings=[],
    normalized_sql=sql,
    validator_summary="validation_failed",
)
return {
    "error": str(e),
    "current_sql": sql,
    "sql_validation_result": asdict(validation_result),
    "sql_failure_detail": str(e),
}
```

Do not remove the legacy `error` field in this task.

- [ ] **Step 4: Re-run the validation-input tests**

Run:

```bash
uv run pytest tests/agent/test_sql_correction_chain.py::test_generate_sql_populates_generated_and_current_sql tests/agent/test_sql_correction_chain.py::test_validate_sql_returns_structured_validation_result_for_retryable_error -q
```

Expected: PASS

- [ ] **Step 5: Commit the structured validation inputs**

```bash
git add app/agent/nodes/generate_sql.py app/agent/nodes/validate_sql.py tests/agent/test_sql_correction_chain.py
git commit -m "feat: add structured sql validation inputs"
```

---

## Task 3: Add Failure Classification And Structured Execution Results

**Files:**
- Create: `app/agent/nodes/classify_sql_failure.py`
- Modify: `app/agent/nodes/run_sql.py`
- Modify: `tests/agent/test_sql_correction_chain.py`

- [ ] **Step 1: Write the failing classification tests**

Append to `tests/agent/test_sql_correction_chain.py`:

```python
import asyncio

from app.agent.nodes.classify_sql_failure import classify_sql_failure
from app.agent.nodes.run_sql import run_sql


class _DWFailureRepository:
    async def run(self, sql):
        raise Exception("Unknown column 'region' in 'field list'")


class _DWSuccessRepository:
    async def run(self, sql):
        return [{"gmv": 100}]


def test_run_sql_captures_structured_failure_without_raising_retryable_sql_error():
    state = {"sql": "select region from fact_order", "current_sql": "select region from fact_order"}
    runtime = _Runtime({"dw_mysql_repository": _DWFailureRepository()})

    result = asyncio.run(run_sql(state, runtime))

    assert result["sql_execution_result"]["status"] == "failed"
    assert "Unknown column" in result["sql_execution_result"]["error_message"]
    assert result["sql_failure_detail"] == result["sql_execution_result"]["error_message"]


def test_classify_sql_failure_marks_unknown_column_as_retryable_identifier_error():
    state = {
        "sql_validation_result": {
            "is_valid": False,
            "validation_errors": ["Unknown column 'region' in 'field list'"],
            "validation_warnings": [],
            "normalized_sql": "select region from fact_order",
            "validator_summary": "validation_failed",
        },
        "sql_execution_result": {
            "status": "failed",
            "rows": [],
            "error_message": "Unknown column 'region' in 'field list'",
            "error_code": None,
            "error_location": None,
        },
        "sql_failure_detail": "Unknown column 'region' in 'field list'",
    }

    result = asyncio.run(classify_sql_failure(state, _Runtime()))

    assert result["sql_failure_class"] == "identifier_error"
    assert result["sql_classifier_result"]["retryable"] is True
```

- [ ] **Step 2: Run the classification tests to verify they fail**

Run:

```bash
uv run pytest tests/agent/test_sql_correction_chain.py::test_run_sql_captures_structured_failure_without_raising_retryable_sql_error tests/agent/test_sql_correction_chain.py::test_classify_sql_failure_marks_unknown_column_as_retryable_identifier_error -q
```

Expected: FAIL because `run_sql` currently raises on execution failure and the classifier node does not exist

- [ ] **Step 3: Implement structured execution and classification**

Create `app/agent/nodes/classify_sql_failure.py`:

```python
from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState
from app.core.log import logger


def _classify(message: str | None) -> tuple[str, bool, str]:
    text = (message or "").lower()
    if "unknown column" in text or "unknown table" in text:
        return "identifier_error", True, "identifier_lookup_failed"
    if "syntax" in text or "parse" in text:
        return "syntax_error", True, "sql_parse_failed"
    if "function" in text:
        return "function_error", True, "function_resolution_failed"
    if "join" in text:
        return "join_error", True, "join_resolution_failed"
    if "permission" in text or "access denied" in text or "timeout" in text:
        return "non_retryable_error", False, "infra_or_access_failure"
    if not text:
        return "unknown_error", False, "missing_failure_detail"
    return "unknown_error", False, "unclassified_failure"


async def classify_sql_failure(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    writer = runtime.stream_writer
    step = "分类SQL失败"
    writer({"type": "progress", "step": step, "status": "running"})

    try:
        message = state.get("sql_failure_detail")
        failure_class, retryable, summary = _classify(message)
        writer({"type": "progress", "step": step, "status": "success"})
        logger.info(f"sql failure classified as {failure_class}")
        return {
            "sql_failure_class": failure_class,
            "sql_classifier_result": {
                "failure_class": failure_class,
                "failure_message": message,
                "failure_location": None,
                "retryable": retryable,
                "classifier_summary": summary,
            },
        }
    except Exception as exc:
        logger.error(f"{step} failed: {exc}")
        writer({"type": "progress", "step": step, "status": "error"})
        raise
```

Modify `app/agent/nodes/run_sql.py`:

```python
from dataclasses import asdict

from app.agent.sql_correction_types import SQLExecutionResult
```

Success path:

```python
execution_result = SQLExecutionResult(
    status="succeeded",
    rows=result,
    error_message=None,
    error_code=None,
    error_location=None,
)
writer({"type": "result", "data": result})
return {
    "sql_execution_result": asdict(execution_result),
    "sql_failure_detail": None,
}
```

Failure path:

```python
execution_result = SQLExecutionResult(
    status="failed",
    rows=[],
    error_message=str(e),
    error_code=None,
    error_location=None,
)
writer({"type": "progress", "step": step, "status": "success"})
return {
    "sql_execution_result": asdict(execution_result),
    "sql_failure_detail": str(e),
}
```

During this phase, only unexpected node-level failures should raise. Retryable SQL execution failures should return structured state.

Be explicit when implementing this change:

- replace the current `except Exception ... raise` failure path in `run_sql`
- do not leave the old `raise` in place after adding the structured failure return
- the retryable SQL failure path must end in `return {...}` rather than re-raising

- [ ] **Step 4: Re-run the classification tests**

Run:

```bash
uv run pytest tests/agent/test_sql_correction_chain.py::test_run_sql_captures_structured_failure_without_raising_retryable_sql_error tests/agent/test_sql_correction_chain.py::test_classify_sql_failure_marks_unknown_column_as_retryable_identifier_error -q
```

Expected: PASS

- [ ] **Step 5: Commit classification and execution structure**

```bash
git add app/agent/nodes/classify_sql_failure.py app/agent/nodes/run_sql.py tests/agent/test_sql_correction_chain.py
git commit -m "feat: add sql failure classification"
```

---

## Task 4: Bound `correct_sql` With Repair History And Stop Policy

**Files:**
- Modify: `app/agent/nodes/correct_sql.py`
- Modify: `app/agent/sql_correction_types.py`
- Modify: `tests/agent/test_sql_correction_chain.py`

- [ ] **Step 1: Write the failing repair-policy tests**

Append to `tests/agent/test_sql_correction_chain.py`:

```python
import asyncio
from unittest.mock import patch

from app.agent.nodes.correct_sql import correct_sql


def test_correct_sql_skips_non_retryable_failure():
    state = {
        "query": "GMV",
        "table_infos": [],
        "metric_infos": [],
        "date_info": {"date": "2026-07-01", "weekday": "Wednesday", "quarter": "Q3"},
        "db_info": {"dialect": "mysql", "version": "8.0"},
        "sql": "select 1",
        "current_sql": "select 1",
        "error": "Access denied",
        "sql_failure_detail": "Access denied",
        "sql_failure_class": "non_retryable_error",
        "sql_classifier_result": {
            "retryable": False,
            "classifier_summary": "infra_or_access_failure",
        },
        "sql_repair_count": 0,
        "sql_repair_history": [],
    }

    result = asyncio.run(correct_sql(state, _Runtime()))

    assert result["sql_stopped_reason"] == "non_retryable_error"
    assert result["sql_repair_count"] == 0


def test_correct_sql_records_repair_attempt_and_updates_current_sql():
    state = {
        "query": "GMV by region",
        "table_infos": [],
        "metric_infos": [],
        "date_info": {"date": "2026-07-01", "weekday": "Wednesday", "quarter": "Q3"},
        "db_info": {"dialect": "mysql", "version": "8.0"},
        "sql": "select region from fact_order",
        "current_sql": "select region from fact_order",
        "error": "Unknown column 'region'",
        "sql_failure_detail": "Unknown column 'region'",
        "sql_failure_class": "identifier_error",
        "sql_classifier_result": {
            "retryable": True,
            "classifier_summary": "identifier_lookup_failed",
        },
        "sql_repair_count": 0,
        "sql_repair_history": [],
    }

    async def _run():
        with patch("app.agent.nodes.correct_sql.load_prompt", return_value="{sql}\n{error}"), patch(
            "app.agent.nodes.correct_sql.StrOutputParser"
        ) as parser_mock, patch(
            "app.agent.nodes.correct_sql.PromptTemplate"
        ) as prompt_mock:
            parser_mock.return_value = object()

            class _Chain:
                async def ainvoke(self, payload):
                    return "select region_name from fact_order"

            prompt_mock.return_value.__or__.return_value.__or__.return_value = _Chain()
            return await correct_sql(state, _Runtime())

    result = asyncio.run(_run())

    assert result["current_sql"] == "select region_name from fact_order"
    assert result["sql_repair_count"] == 1
    assert result["sql_repair_history"][0]["failure_class"] == "identifier_error"
```

- [ ] **Step 2: Run the repair-policy tests to verify they fail**

Run:

```bash
uv run pytest tests/agent/test_sql_correction_chain.py::test_correct_sql_skips_non_retryable_failure tests/agent/test_sql_correction_chain.py::test_correct_sql_records_repair_attempt_and_updates_current_sql -q
```

Expected: FAIL because `correct_sql` currently always prompts and does not enforce stop policy or repair history

- [ ] **Step 3: Add stop-policy helpers and bounded repair behavior**

Append to `app/agent/sql_correction_types.py`:

```python
def should_stop_repair(
    failure_class: str | None,
    retryable: bool,
    repair_count: int,
    repair_history: list[dict],
    current_sql: str,
) -> str | None:
    if not retryable:
        return "non_retryable_error"
    if repair_count >= 2:
        return "repair_budget_exhausted"
    if repair_history:
        last = repair_history[-1]
        if last.get("failure_class") == failure_class and last.get("output_sql") == current_sql:
            return "repeated_non_progress"
    if failure_class == "unknown_error":
        return "unknown_error"
    return None
```

Modify `app/agent/nodes/correct_sql.py`:

```python
from dataclasses import asdict

from app.agent.sql_correction_types import SQLRepairAttempt, should_stop_repair
```

At the start of the node, evaluate the stop policy:

```python
classifier_result = state.get("sql_classifier_result", {})
repair_count = state.get("sql_repair_count", 0)
repair_history = state.get("sql_repair_history", [])
current_sql = state.get("current_sql") or state["sql"]
failure_class = state.get("sql_failure_class")
retryable = classifier_result.get("retryable", False)

stopped_reason = should_stop_repair(
    failure_class=failure_class,
    retryable=retryable,
    repair_count=repair_count,
    repair_history=repair_history,
    current_sql=current_sql,
)
if stopped_reason is not None:
    writer({"type": "progress", "step": step, "status": "success"})
    return {
        "sql_stopped_reason": stopped_reason,
        "final_sql": current_sql,
        "final_sql_status": "failed",
    }
```

After generating repaired SQL, append structured history:

```python
attempt = SQLRepairAttempt(
    attempt=repair_count + 1,
    input_sql=current_sql,
    failure_class=failure_class,
    repair_strategy=classifier_result.get("classifier_summary", "repair_sql"),
    output_sql=result,
    execution_status="repaired",
)
return {
    "sql": result,
    "current_sql": result,
    "sql_repair_count": repair_count + 1,
    "sql_repair_history": repair_history + [asdict(attempt)],
    "sql_stopped_reason": None,
}
```

Keep the existing prompt inputs, but switch from `sql = state["sql"]` to `current_sql`.

- [ ] **Step 4: Re-run the repair-policy tests**

Run:

```bash
uv run pytest tests/agent/test_sql_correction_chain.py::test_correct_sql_skips_non_retryable_failure tests/agent/test_sql_correction_chain.py::test_correct_sql_records_repair_attempt_and_updates_current_sql -q
```

Expected: PASS

- [ ] **Step 5: Commit the bounded repair policy**

```bash
git add app/agent/nodes/correct_sql.py app/agent/sql_correction_types.py tests/agent/test_sql_correction_chain.py
git commit -m "feat: bound sql repair attempts"
```

---

## Task 5: Rewire The Graph Into A Failure-Aware Correction Chain

**Files:**
- Modify: `app/agent/graph.py`
- Create: `app/agent/nodes/finalize_sql_result.py`
- Modify: `tests/agent/test_sql_correction_chain.py`

- [ ] **Step 1: Write the failing graph-level correction tests**

Append to `tests/agent/test_sql_correction_chain.py`:

```python
from app.agent.graph import graph


class _DWChainRepository:
    def __init__(self):
        self.run_calls = 0

    async def validate(self, sql):
        return None

    async def run(self, sql):
        self.run_calls += 1
        if self.run_calls == 1:
            raise Exception("Unknown column 'region'")
        return [{"gmv": 100}]


def test_graph_repairs_retryable_identifier_failure_and_finishes_successfully():
    runtime_context = {
        "meta_mysql_repository": object(),
        "dw_mysql_repository": _DWChainRepository(),
    }
    state = {
        "query": "GMV by region",
        "keywords": [],
        "retrieved_column_infos": [],
        "retrieved_metric_infos": [],
        "retrieved_value_infos": [],
        "recalled_metric_hits": [],
        "recalled_column_hits": [],
        "recalled_value_hits": [],
        "metric_candidates": [],
        "column_candidates": [],
        "value_candidates": [],
        "table_candidates": [],
        "retrieval_selection_result": {
            "selected_metrics": [],
            "selected_dimensions": [],
            "selected_filters": [],
            "selected_tables": [],
            "dropped_candidates": [],
            "selection_summary": {},
            "prompt_context": "",
        },
        "retrieval_prompt_context": "",
        "table_infos": [],
        "metric_infos": [],
        "date_info": {"date": "2026-07-01", "weekday": "Wednesday", "quarter": "Q3"},
        "db_info": {"dialect": "mysql", "version": "8.0"},
        "sql": "select region from fact_order",
        "generated_sql": "select region from fact_order",
        "current_sql": "select region from fact_order",
        "error": None,
        "sql_repair_count": 0,
        "sql_repair_history": [],
    }

    async def _run():
        return await graph.ainvoke(
            state,
            context=runtime_context,
        )

    result = asyncio.run(_run())

    assert result["final_sql_status"] == "succeeded"
    assert result["sql_repair_count"] == 1
```

- [ ] **Step 2: Run the graph-level correction test to verify it fails**

Run:

```bash
uv run pytest tests/agent/test_sql_correction_chain.py::test_graph_repairs_retryable_identifier_failure_and_finishes_successfully -q
```

Expected: FAIL because the graph still uses the old conditional branch and has no explicit failure-classification or finalization nodes

- [ ] **Step 3: Add finalization node and rewire the SQL tail**

Create `app/agent/nodes/finalize_sql_result.py`:

```python
from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState
from app.core.log import logger


async def finalize_sql_result(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    writer = runtime.stream_writer
    step = "完成SQL结果"
    writer({"type": "progress", "step": step, "status": "running"})

    try:
        execution_result = state.get("sql_execution_result", {})
        current_sql = state.get("current_sql") or state.get("sql", "")
        succeeded = execution_result.get("status") == "succeeded"
        final_status = "succeeded" if succeeded else "failed"
        writer({"type": "progress", "step": step, "status": "success"})
        logger.info(f"sql correction finalized with status={final_status}")
        return {
            "final_sql": current_sql,
            "final_sql_status": final_status,
        }
    except Exception as exc:
        logger.error(f"{step} failed: {exc}")
        writer({"type": "progress", "step": step, "status": "error"})
        raise
```

Modify `app/agent/graph.py`:

```python
from app.agent.nodes.classify_sql_failure import classify_sql_failure
from app.agent.nodes.finalize_sql_result import finalize_sql_result
```

Register:

```python
graph_builder.add_node("classify_sql_failure", classify_sql_failure)
graph_builder.add_node("finalize_sql_result", finalize_sql_result)
```

Replace the old SQL tail:

```python
graph_builder.add_edge("generate_sql", "validate_sql")
graph_builder.add_conditional_edges(
    source="validate_sql",
    path=lambda state: "classify_sql_failure"
    if state["sql_validation_result"]["is_valid"] is False
    else "run_sql",
    path_map={
        "classify_sql_failure": "classify_sql_failure",
        "run_sql": "run_sql",
    },
)
graph_builder.add_conditional_edges(
    source="run_sql",
    path=lambda state: "classify_sql_failure"
    if state["sql_execution_result"]["status"] == "failed"
    else "finalize_sql_result",
    path_map={
        "classify_sql_failure": "classify_sql_failure",
        "finalize_sql_result": "finalize_sql_result",
    },
)
graph_builder.add_conditional_edges(
    source="classify_sql_failure",
    path=lambda state: "correct_sql"
    if state["sql_classifier_result"]["retryable"] is True
    else "finalize_sql_result",
    path_map={
        "correct_sql": "correct_sql",
        "finalize_sql_result": "finalize_sql_result",
    },
)
graph_builder.add_edge("correct_sql", "validate_sql")
graph_builder.add_edge("finalize_sql_result", END)
```

This preserves the current node names where they already exist, but upgrades the graph into a bounded correction chain.

This graph-topology change is intentional:

- old tail: `validate_sql -> correct_sql -> run_sql`
- new tail: `validate_sql -> classify_sql_failure -> correct_sql -> validate_sql -> run_sql -> finalize_sql_result`

Because of that change, downstream guardrail tests may fail even when external behavior is still correct.
If `tests/runtime/test_query_runtime.py`, `tests/services/test_query_service.py`, `tests/api/test_query_route.py`, or `tests/api/test_query_route_errors.py` fail after this rewiring, update them only to remove hidden assumptions about the old `correct_sql -> run_sql` adjacency.

Do not weaken those tests into “anything passes.”
Keep them asserting stable external behavior:

- runtime still completes the graph correctly
- service still streams the correct SSE contract
- route still returns the correct HTTP behavior
- error surfaces remain stable

- [ ] **Step 4: Re-run the graph-level correction test**

Run:

```bash
uv run pytest tests/agent/test_sql_correction_chain.py::test_graph_repairs_retryable_identifier_failure_and_finishes_successfully -q
```

Expected: PASS

- [ ] **Step 5: Commit the failure-aware graph chain**

```bash
git add app/agent/graph.py app/agent/nodes/finalize_sql_result.py tests/agent/test_sql_correction_chain.py
git commit -m "feat: wire sql failure-aware correction chain"
```

---

## Task 6: Lock Final Status, Stop Conditions, And Observability Summaries

**Files:**
- Modify: `app/agent/nodes/finalize_sql_result.py`
- Modify: `app/agent/nodes/classify_sql_failure.py`
- Modify: `tests/agent/test_sql_correction_chain.py`

- [ ] **Step 1: Write the failing finalization and stop-condition tests**

Append to `tests/agent/test_sql_correction_chain.py`:

```python
import asyncio

from app.agent.nodes.finalize_sql_result import finalize_sql_result


def test_finalize_sql_result_marks_failed_chain_with_stop_reason():
    state = {
        "sql": "select region from fact_order",
        "current_sql": "select region from fact_order",
        "sql_execution_result": {
            "status": "failed",
            "rows": [],
            "error_message": "Unknown column 'region'",
            "error_code": None,
            "error_location": None,
        },
        "sql_repair_count": 2,
        "sql_repair_history": [
            {
                "attempt": 1,
                "input_sql": "select region from fact_order",
                "failure_class": "identifier_error",
                "repair_strategy": "replace_unknown_identifier",
                "output_sql": "select region from fact_order",
                "execution_status": "repaired",
            }
        ],
        "sql_stopped_reason": "repair_budget_exhausted",
    }

    result = asyncio.run(finalize_sql_result(state, _Runtime()))

    assert result["final_sql_status"] == "failed"
    assert result["final_sql"] == "select region from fact_order"
    assert result["sql_correction_summary"]["repair_attempt_count"] == 2
    assert result["sql_correction_summary"]["stopped_reason"] == "repair_budget_exhausted"
```

- [ ] **Step 2: Run the finalization test to verify it fails**

Run:

```bash
uv run pytest tests/agent/test_sql_correction_chain.py::test_finalize_sql_result_marks_failed_chain_with_stop_reason -q
```

Expected: FAIL because finalization does not yet emit a structured correction summary

- [ ] **Step 3: Expand finalization output**

Modify `app/agent/nodes/finalize_sql_result.py`:

```python
import hashlib
```

Return:

```python
initial_sql = state.get("generated_sql") or state.get("sql", "")
final_sql = current_sql
repair_history = state.get("sql_repair_history", [])
failure_class_sequence = [
    item.get("failure_class")
    for item in repair_history
    if item.get("failure_class") is not None
]
sql_correction_summary = {
    "repair_attempt_count": state.get("sql_repair_count", 0),
    "failure_class_sequence": failure_class_sequence,
    "stopped_reason": state.get("sql_stopped_reason"),
    "was_repaired": state.get("sql_repair_count", 0) > 0,
    "initial_sql_hash": hashlib.sha256(initial_sql.encode("utf-8")).hexdigest() if initial_sql else "",
    "final_sql_hash": hashlib.sha256(final_sql.encode("utf-8")).hexdigest() if final_sql else "",
    "validation_error_count": len(state.get("sql_validation_result", {}).get("validation_errors", [])),
    "execution_error_count": 1 if execution_result.get("status") == "failed" else 0,
}
return {
    "final_sql": final_sql,
    "final_sql_status": final_status,
    "sql_correction_summary": sql_correction_summary,
}
```

Keep this lightweight and deterministic.

- [ ] **Step 4: Re-run the finalization test**

Run:

```bash
uv run pytest tests/agent/test_sql_correction_chain.py::test_finalize_sql_result_marks_failed_chain_with_stop_reason -q
```

Expected: PASS

- [ ] **Step 5: Commit the final correction summary**

```bash
git add app/agent/nodes/finalize_sql_result.py tests/agent/test_sql_correction_chain.py
git commit -m "feat: add sql correction final summaries"
```

---

## Task 7: Run The Phase 08 Verification Set

**Files:**
- Modify: `tests/agent/test_sql_correction_chain.py`
- Modify: `tests/contracts/test_runtime_contracts.py`
- Modify if needed: `tests/runtime/test_query_runtime.py`
- Modify if needed: `tests/services/test_query_service.py`
- Modify if needed: `tests/api/test_query_route.py`
- Modify if needed: `tests/api/test_query_route_errors.py`

- [ ] **Step 1: Run the focused Phase 08 suite**

Run:

```bash
uv run pytest tests/agent/test_sql_correction_chain.py tests/contracts/test_runtime_contracts.py -q
```

Expected: PASS

- [ ] **Step 2: Run the retrieval-selection and SQL-tail regression suite**

Run:

```bash
uv run pytest tests/agent/test_retrieval_selection.py tests/agent/test_recall_signal_plumbing.py tests/agent/test_sql_correction_chain.py -q
```

Expected: PASS

- [ ] **Step 3: Run the existing lightweight chain guardrail**

Run:

```bash
uv run pytest tests/observability/test_query_observability.py tests/runtime/test_query_runtime.py tests/services/test_query_service.py tests/api/test_query_route.py tests/api/test_query_route_errors.py -q
```

Expected: PASS

If this step fails specifically because older tests assumed the old `correct_sql -> run_sql` topology, update those tests narrowly so they assert stable observable behavior rather than old internal ordering.

Allowed adjustments:

- replace brittle node-order assertions with final outcome assertions
- replace hidden branch-shape assumptions with event/output assertions

Disallowed adjustments:

- deleting the tests
- broadening assertions so far that the correction chain behavior is no longer meaningful

- [ ] **Step 4: Commit the final Phase 08 guardrails**

```bash
git add tests/agent/test_sql_correction_chain.py tests/contracts/test_runtime_contracts.py
git commit -m "test: lock sql failure-aware correction chain"
```

---

## Self-Review Notes

- Spec coverage:
  - bounded validation / classify / repair / finalize chain: Tasks 2 through 6
  - execution-error-first recovery strategy: Tasks 3 and 4
  - explicit stop policy: Task 4
  - explicit final result status: Tasks 5 and 6
  - observability-oriented correction summary: Task 6
  - graph-level integration without re-entangling route/service/runtime: Task 5
- Existing-code alignment:
  - reuses `validate_sql.py`, `correct_sql.py`, and `run_sql.py` rather than pretending the SQL tail is greenfield
  - preserves the legacy `sql` and `error` fields during this phase for compatibility
  - upgrades the existing graph tail instead of redesigning the whole graph
- Placeholder scan:
  - no `TODO`, `TBD`, or vague “handle errors appropriately” steps remain
  - every task includes explicit files, test code, commands, expected failures, and expected passes
- Type consistency:
  - correction field names are stable across state, node outputs, and tests
  - `current_sql` is the active candidate throughout the chain
  - `sql_repair_history` remains structured from the first task onward
- Scope discipline:
  - this plan does not introduce full semantic correction
  - this plan does not redesign retrieval selection or first-pass SQL prompting
  - this plan stops at bounded SQL failure recovery, which matches the Phase 08 spec
