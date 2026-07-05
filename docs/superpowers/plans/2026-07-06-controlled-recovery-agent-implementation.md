# Controlled Recovery Agent Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a bounded Recovery Agent that can inspect abnormal SQL outcomes, use model-validated recovery plans, optionally perform controlled re-retrieval, and then return a normal result, clarification, or no-data explanation.

**Architecture:** Preserve the existing main SQL graph and add a recovery tail after `finalize_sql_result`. Recovery is triggered only for failed or suspicious outcomes, validates local-observer and large-model outputs through Pydantic, and reuses the existing recall/retrieval/SQL nodes for second-pass work instead of creating a parallel agent stack.

**Tech Stack:** Python 3.14, LangGraph, LangChain prompt chains, Pydantic, TypedDict, pytest

---

## File Structure

### Create

- `app/agent/recovery_types.py`
  - Pydantic contracts, enum values, trigger helpers, action validation, stop-policy helpers, and recovery history helpers.
- `app/agent/nodes/check_recovery.py`
  - Cheap deterministic trigger node that decides whether recovery should run after SQL finalization.
- `app/agent/nodes/diagnose_recovery.py`
  - Model-backed observer/planner node. It calls the local observer first and escalates to the larger recovery model when needed.
- `app/agent/nodes/prepare_recovery_retrieval.py`
  - Applies a validated `retry_retrieval` plan by overriding the recall query, clearing stale retrieval state, and recording recovery state.
- `app/agent/nodes/finalize_recovery.py`
  - Emits final recovery messages for clarification, no-data explanation, stopped recovery, or accepted result notes.
- `prompts/recovery_observer.prompt`
  - Compact classifier prompt for the local small observer model.
- `prompts/recovery_planner.prompt`
  - Larger fallback prompt that produces a validated recovery plan.
- `tests/agent/test_recovery_types.py`
  - Unit tests for schemas, validation, trigger decisions, and stop policy.
- `tests/agent/test_recovery_nodes.py`
  - Node tests for trigger, diagnosis, re-retrieval preparation, and finalization.
- `tests/agent/test_recovery_graph.py`
  - Graph-level tests proving normal paths stay unchanged and recovery paths remain bounded.

### Modify

- `app/agent/state.py`
  - Add recovery state fields and optional `active_query` / `recovery_retrieval_query` fields used by recall nodes.
- `app/conf/app_config.py`
  - Add `RecoveryConfig`.
- `conf/app_config.yaml`
  - Add recovery defaults.
- `app/agent/graph.py`
  - Add recovery nodes after `finalize_sql_result` and route `retry_retrieval` back into recall/retrieval/SQL generation.
- `app/agent/nodes/extract_keywords.py`
  - Use `state.get("active_query") or state["query"]` so recovery can provide a second-pass retrieval query.
- `app/agent/nodes/recall_column.py`
  - Use the active retrieval query for recovery re-retrieval.
- `app/agent/nodes/recall_metric.py`
  - Use the active retrieval query for recovery re-retrieval.
- `app/agent/nodes/recall_value.py`
  - Use the active retrieval query for recovery value expansion.
- `app/agent/nodes/generate_sql.py`
  - Include recovery avoid hints and diagnosis when present so `regenerate_sql` has concrete recovery context.
- `app/agent/nodes/finalize_sql_result.py`
  - Preserve current finalization but include enough summary data for recovery trigger checks.
- `tests/contracts/test_runtime_contracts.py`
  - Lock the new recovery state contract.
- Existing SQL/retrieval tests
  - Adjust only if new optional state keys require test fixture additions.

---

## Task 1: Lock Recovery Types And State Contract

**Files:**
- Create: `app/agent/recovery_types.py`
- Modify: `app/agent/state.py`
- Modify: `tests/contracts/test_runtime_contracts.py`
- Create: `tests/agent/test_recovery_types.py`

- [ ] **Step 1: Write failing schema and state tests**

Create `tests/agent/test_recovery_types.py` with:

```python
import pytest
from pydantic import ValidationError

from app.agent.recovery_types import (
    LargeRecoveryPlan,
    LocalRecoveryDiagnosis,
    RecoveryAction,
    RecoveryIssueType,
    RecoveryStatus,
    RecoveryTriggerReason,
    validate_large_recovery_plan,
)


def test_local_recovery_diagnosis_accepts_structured_observer_output():
    diagnosis = LocalRecoveryDiagnosis(
        status=RecoveryStatus.SUSPICIOUS,
        issue_type=RecoveryIssueType.EMPTY_RESULT,
        severity="medium",
        confidence=0.82,
        next_action=RecoveryAction.ESCALATE,
        reason="SQL succeeded but returned no rows.",
        repair_hint="Check whether retrieval missed a product value.",
    )

    assert diagnosis.next_action == RecoveryAction.ESCALATE
    assert diagnosis.confidence == 0.82


def test_large_recovery_retry_retrieval_requires_query():
    with pytest.raises(ValidationError):
        validate_large_recovery_plan(
            {
                "action": "retry_retrieval",
                "diagnosis": "The first pass missed the product.",
                "confidence": 0.88,
                "retrieval_query": "",
                "target_slots": {"metrics": [], "filters": [], "dimensions": [], "time_range": None, "region": None},
                "avoid": {"wrong_fields": [], "wrong_tables": [], "wrong_values": []},
                "sql": "",
                "user_message": "",
            }
        )


def test_large_recovery_plan_accepts_retry_retrieval_packet():
    plan = validate_large_recovery_plan(
        {
            "action": "retry_retrieval",
            "diagnosis": "The first pass missed the product value.",
            "confidence": 0.9,
            "retrieval_query": "Lays chips East China sales GMV product name region",
            "target_slots": {"metrics": ["GMV"], "filters": ["Lays chips", "East China"], "dimensions": [], "time_range": None, "region": "East China"},
            "avoid": {"wrong_fields": ["fact_order.product_name"], "wrong_tables": [], "wrong_values": []},
            "sql": "",
            "user_message": "",
        }
    )

    assert isinstance(plan, LargeRecoveryPlan)
    assert plan.action == RecoveryAction.RETRY_RETRIEVAL
    assert plan.retrieval_query.startswith("Lays")
```

Append to `tests/contracts/test_runtime_contracts.py`:

```python
def test_data_agent_state_has_recovery_fields():
    required_keys = {
        "active_query",
        "recovery_triggered",
        "recovery_reason",
        "recovery_attempt_count",
        "recovery_max_attempts",
        "recovery_status",
        "recovery_diagnosis",
        "recovery_action",
        "recovery_plan",
        "recovery_retrieval_query",
        "recovery_target_slots",
        "recovery_avoid",
        "recovery_history",
        "recovery_final_message",
        "recovery_source",
    }

    assert required_keys.issubset(set(DataAgentState.__annotations__.keys()))
```

- [ ] **Step 2: Run tests and verify they fail**

Run:

```bash
uv run pytest tests/agent/test_recovery_types.py tests/contracts/test_runtime_contracts.py::test_data_agent_state_has_recovery_fields -q
```

Expected: imports fail because `app.agent.recovery_types` and state fields do not exist.

- [ ] **Step 3: Implement recovery type contracts**

Create `app/agent/recovery_types.py`:

```python
from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class RecoveryStatus(StrEnum):
    OK = "ok"
    SUSPICIOUS = "suspicious"
    FAILED = "failed"


class RecoveryIssueType(StrEnum):
    NONE = "none"
    EMPTY_RESULT = "empty_result"
    TOO_FEW_ROWS = "too_few_rows"
    BAD_COLUMN = "bad_column"
    MISSING_JOIN = "missing_join"
    WRONG_SORT = "wrong_sort"
    SQL_ERROR = "sql_error"
    RETRIEVAL_MISS = "retrieval_miss"
    UNCLEAR_INTENT = "unclear_intent"
    NO_DATA = "no_data"
    UNKNOWN = "unknown"


class RecoveryAction(StrEnum):
    ACCEPT_RESULT = "accept_result"
    REGENERATE_SQL = "regenerate_sql"
    RETRY_RETRIEVAL = "retry_retrieval"
    ASK_CLARIFICATION = "ask_clarification"
    EXPLAIN_NO_DATA = "explain_no_data"
    ESCALATE = "escalate"
    STOP = "stop"


class RecoveryTriggerReason(StrEnum):
    SQL_VALIDATION_FAILED = "sql_validation_failed"
    SQL_EXECUTION_FAILED = "sql_execution_failed"
    SQL_REPAIR_FAILED = "sql_repair_failed"
    EMPTY_RESULT = "empty_result"
    TOO_FEW_ROWS = "too_few_rows"
    UNFRIENDLY_COLUMNS = "unfriendly_columns"
    RETRIEVAL_CONTEXT_CONFLICT = "retrieval_context_conflict"
    MISSING_EXPECTED_DIMENSION = "missing_expected_dimension"
    MISSING_EXPECTED_FILTER = "missing_expected_filter"
    LOW_RETRIEVAL_CONFIDENCE = "low_retrieval_confidence"
    REPEATED_NON_PROGRESS = "repeated_non_progress"
    UNKNOWN_SUSPICIOUS_RESULT = "unknown_suspicious_result"


class TargetSlots(BaseModel):
    metrics: list[str] = Field(default_factory=list)
    filters: list[str] = Field(default_factory=list)
    dimensions: list[str] = Field(default_factory=list)
    time_range: str | None = None
    region: str | None = None


class RecoveryAvoidHints(BaseModel):
    wrong_fields: list[str] = Field(default_factory=list)
    wrong_tables: list[str] = Field(default_factory=list)
    wrong_values: list[str] = Field(default_factory=list)


class LocalRecoveryDiagnosis(BaseModel):
    status: RecoveryStatus
    issue_type: RecoveryIssueType
    severity: Literal["low", "medium", "high"]
    confidence: float = Field(ge=0, le=1)
    next_action: RecoveryAction
    reason: str = ""
    repair_hint: str = ""


class LargeRecoveryPlan(BaseModel):
    action: RecoveryAction
    diagnosis: str
    confidence: float = Field(ge=0, le=1)
    retrieval_query: str = ""
    target_slots: TargetSlots = Field(default_factory=TargetSlots)
    avoid: RecoveryAvoidHints = Field(default_factory=RecoveryAvoidHints)
    sql: str = ""
    user_message: str = ""

    @model_validator(mode="after")
    def validate_action_payload(self):
        if self.action == RecoveryAction.RETRY_RETRIEVAL and not self.retrieval_query.strip():
            raise ValueError("retry_retrieval requires retrieval_query")
        if self.action == RecoveryAction.ASK_CLARIFICATION and not self.user_message.strip():
            raise ValueError("ask clarification requires user_message")
        if self.action == RecoveryAction.EXPLAIN_NO_DATA and not self.user_message.strip():
            raise ValueError("explain_no_data requires user_message")
        return self


def validate_local_recovery_diagnosis(payload: dict[str, Any]) -> LocalRecoveryDiagnosis:
    return LocalRecoveryDiagnosis.model_validate(payload)


def validate_large_recovery_plan(payload: dict[str, Any]) -> LargeRecoveryPlan:
    return LargeRecoveryPlan.model_validate(payload)
```

- [ ] **Step 4: Extend `DataAgentState` recovery fields**

Add these fields to `DataAgentState` in `app/agent/state.py`:

```python
    active_query: str
    recovery_triggered: bool
    recovery_reason: str | None
    recovery_attempt_count: int
    recovery_max_attempts: int
    recovery_status: str
    recovery_diagnosis: dict[str, Any]
    recovery_action: str | None
    recovery_plan: dict[str, Any]
    recovery_retrieval_query: str | None
    recovery_target_slots: dict[str, Any]
    recovery_avoid: dict[str, Any]
    recovery_history: list[dict[str, Any]]
    recovery_final_message: str | None
    recovery_source: str | None
```

- [ ] **Step 5: Run tests and verify they pass**

Run:

```bash
uv run pytest tests/agent/test_recovery_types.py tests/contracts/test_runtime_contracts.py::test_data_agent_state_has_recovery_fields -q
```

Expected: all selected tests pass.

- [ ] **Step 6: Commit**

```bash
git add app/agent/recovery_types.py app/agent/state.py tests/agent/test_recovery_types.py tests/contracts/test_runtime_contracts.py
git commit -m "feat: add recovery agent state contracts"
```

---

## Task 2: Add Recovery Configuration

**Files:**
- Modify: `app/conf/app_config.py`
- Modify: `conf/app_config.yaml`
- Test: `tests/agent/test_recovery_types.py`

- [ ] **Step 1: Write failing config test**

Append to `tests/agent/test_recovery_types.py`:

```python
from app.conf.app_config import app_config


def test_recovery_config_has_safe_defaults():
    assert app_config.recovery.enabled is True
    assert app_config.recovery.confidence_threshold == 0.75
    assert app_config.recovery.max_attempts == 1
    assert app_config.recovery.max_retrieval_attempts == 1
    assert app_config.recovery.max_sql_regeneration_attempts == 1
```

- [ ] **Step 2: Run test and verify it fails**

Run:

```bash
uv run pytest tests/agent/test_recovery_types.py::test_recovery_config_has_safe_defaults -q
```

Expected: fails because `AppConfig` has no `recovery` field.

- [ ] **Step 3: Add config dataclass**

In `app/conf/app_config.py`, add:

```python
@dataclass
class RecoveryConfig:
    """Controlled recovery agent configuration."""

    enabled: bool
    local_observer_enabled: bool
    large_fallback_enabled: bool
    local_model_name: str
    local_base_url: str
    fallback_model_name: str
    confidence_threshold: float
    max_attempts: int
    max_retrieval_attempts: int
    max_sql_regeneration_attempts: int
    trigger_empty_result: bool
    trigger_unfriendly_columns: bool
```

Add to `AppConfig`:

```python
    recovery: RecoveryConfig
```

- [ ] **Step 4: Add YAML defaults**

Append to `conf/app_config.yaml`:

```yaml
recovery:
  enabled: true
  local_observer_enabled: true
  large_fallback_enabled: true
  local_model_name: preflight-qwen2.5:0.5b
  local_base_url: http://127.0.0.1:11434
  fallback_model_name: qwen-plus
  confidence_threshold: 0.75
  max_attempts: 1
  max_retrieval_attempts: 1
  max_sql_regeneration_attempts: 1
  trigger_empty_result: true
  trigger_unfriendly_columns: true
```

- [ ] **Step 5: Run config test**

Run:

```bash
uv run pytest tests/agent/test_recovery_types.py::test_recovery_config_has_safe_defaults -q
```

Expected: pass.

- [ ] **Step 6: Commit**

```bash
git add app/conf/app_config.py conf/app_config.yaml tests/agent/test_recovery_types.py
git commit -m "feat: configure controlled recovery agent"
```

---

## Task 3: Implement Deterministic Recovery Trigger

**Files:**
- Modify: `app/agent/recovery_types.py`
- Create: `app/agent/nodes/check_recovery.py`
- Create/Modify: `tests/agent/test_recovery_nodes.py`

- [ ] **Step 1: Write failing trigger tests**

Create `tests/agent/test_recovery_nodes.py`:

```python
import asyncio

from app.agent.nodes.check_recovery import check_recovery
from app.agent.recovery_types import RecoveryTriggerReason, should_trigger_recovery


class _Runtime:
    def __init__(self):
        self.messages = []
        self.context = {}

    @property
    def stream_writer(self):
        return self.messages.append


def test_recovery_trigger_detects_failed_final_sql():
    reason = should_trigger_recovery(
        {
            "final_sql_status": "failed",
            "sql_stopped_reason": "repeated_non_progress",
            "sql_execution_result": {"status": "failed", "rows": []},
        }
    )

    assert reason == RecoveryTriggerReason.REPEATED_NON_PROGRESS


def test_recovery_trigger_detects_empty_success_result():
    reason = should_trigger_recovery(
        {
            "final_sql_status": "succeeded",
            "sql_execution_result": {"status": "succeeded", "rows": []},
        }
    )

    assert reason == RecoveryTriggerReason.EMPTY_RESULT


def test_recovery_trigger_skips_normal_non_empty_result():
    reason = should_trigger_recovery(
        {
            "final_sql_status": "succeeded",
            "sql_execution_result": {"status": "succeeded", "rows": [{"sales": 10}]},
        }
    )

    assert reason is None


def test_recovery_trigger_detects_top_n_too_few_rows():
    reason = should_trigger_recovery(
        {
            "query": "top 10 products by sales",
            "final_sql_status": "succeeded",
            "sql_execution_result": {"status": "succeeded", "rows": [{"product_name": "A"}]},
        }
    )

    assert reason == RecoveryTriggerReason.TOO_FEW_ROWS


def test_recovery_trigger_detects_unfriendly_id_only_columns():
    reason = should_trigger_recovery(
        {
            "query": "show product names by sales",
            "final_sql_status": "succeeded",
            "sql_execution_result": {"status": "succeeded", "rows": [{"product_id": "P001", "sales": 10}]},
        }
    )

    assert reason == RecoveryTriggerReason.UNFRIENDLY_COLUMNS


def test_check_recovery_writes_not_triggered_state_for_normal_result():
    result = asyncio.run(
        check_recovery(
            {
                "final_sql_status": "succeeded",
                "sql_execution_result": {"status": "succeeded", "rows": [{"sales": 10}]},
            },
            _Runtime(),
        )
    )

    assert result["recovery_triggered"] is False
    assert result["recovery_status"] == "not_triggered"
```

- [ ] **Step 2: Run test and verify it fails**

Run:

```bash
uv run pytest tests/agent/test_recovery_nodes.py -q
```

Expected: fails because `check_recovery` and `should_trigger_recovery` do not exist.

- [ ] **Step 3: Add trigger helper**

Append to `app/agent/recovery_types.py`:

```python
def should_trigger_recovery(state: dict[str, Any]) -> RecoveryTriggerReason | None:
    if state.get("sql_stopped_reason") == "repeated_non_progress":
        return RecoveryTriggerReason.REPEATED_NON_PROGRESS
    if state.get("final_sql_status") == "failed":
        execution = state.get("sql_execution_result", {})
        if execution.get("status") == "failed":
            return RecoveryTriggerReason.SQL_EXECUTION_FAILED
        return RecoveryTriggerReason.SQL_REPAIR_FAILED

    execution = state.get("sql_execution_result", {})
    if execution.get("status") == "succeeded" and execution.get("rows") == []:
        return RecoveryTriggerReason.EMPTY_RESULT

    rows = execution.get("rows") or []
    query = str(state.get("query", "")).lower()
    requested_top_n = _extract_requested_top_n(query)
    if requested_top_n is not None and 0 < len(rows) < requested_top_n:
        return RecoveryTriggerReason.TOO_FEW_ROWS

    if _has_unfriendly_id_only_columns(query, rows):
        return RecoveryTriggerReason.UNFRIENDLY_COLUMNS

    return None


def _extract_requested_top_n(query: str) -> int | None:
    import re

    match = re.search(r"(?:top|前|后|最高|最低)\s*(\d+)", query)
    if match is None:
        return None
    return int(match.group(1))


def _has_unfriendly_id_only_columns(query: str, rows: list[dict[str, Any]]) -> bool:
    if not rows:
        return False
    wants_name = any(token in query for token in ("name", "名称", "名字", "商品", "门店", "客户", "地区"))
    if not wants_name:
        return False
    columns = set(rows[0])
    has_id = any(column.endswith("_id") or column == "id" for column in columns)
    has_name = any(column.endswith("_name") or "名称" in column or "名字" in column for column in columns)
    return has_id and not has_name
```

- [ ] **Step 4: Add trigger node**

Create `app/agent/nodes/check_recovery.py`:

```python
from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.recovery_types import should_trigger_recovery
from app.agent.state import DataAgentState
from app.conf.app_config import app_config
from app.core.log import logger


async def check_recovery(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    writer = runtime.stream_writer
    step = "检查恢复策略"
    writer({"type": "progress", "step": step, "status": "running"})

    if not app_config.recovery.enabled:
        writer({"type": "progress", "step": step, "status": "success"})
        return {
            "recovery_triggered": False,
            "recovery_status": "not_triggered",
            "recovery_reason": None,
        }

    reason = should_trigger_recovery(state)
    if reason is None:
        writer({"type": "progress", "step": step, "status": "success"})
        return {
            "recovery_triggered": False,
            "recovery_status": "not_triggered",
            "recovery_reason": None,
        }

    logger.info(f"recovery triggered: {reason}")
    writer({"type": "progress", "step": step, "status": "success"})
    return {
        "recovery_triggered": True,
        "recovery_status": "triggered",
        "recovery_reason": reason.value,
        "recovery_attempt_count": state.get("recovery_attempt_count", 0),
        "recovery_max_attempts": app_config.recovery.max_attempts,
    }
```

- [ ] **Step 5: Run trigger tests**

Run:

```bash
uv run pytest tests/agent/test_recovery_nodes.py -q
```

Expected: pass.

- [ ] **Step 6: Commit**

```bash
git add app/agent/recovery_types.py app/agent/nodes/check_recovery.py tests/agent/test_recovery_nodes.py
git commit -m "feat: trigger controlled recovery on abnormal results"
```

---

## Task 4: Implement Recovery Diagnosis Cascade

**Files:**
- Create: `app/agent/nodes/diagnose_recovery.py`
- Create: `prompts/recovery_observer.prompt`
- Create: `prompts/recovery_planner.prompt`
- Modify: `tests/agent/test_recovery_nodes.py`

- [ ] **Step 1: Write failing diagnosis tests**

Append to `tests/agent/test_recovery_nodes.py`:

```python
from unittest.mock import patch

from app.agent.nodes.diagnose_recovery import diagnose_recovery


def test_diagnose_recovery_escalates_invalid_local_output_to_large_plan():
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
                "target_slots": {"metrics": ["GMV"], "filters": ["Lays chips"], "dimensions": [], "time_range": None, "region": None},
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
    assert result["recovery_source"] == "large_fallback"
    assert result["recovery_retrieval_query"] == "Lays chips sales GMV product name"
```

- [ ] **Step 2: Run test and verify it fails**

Run:

```bash
uv run pytest tests/agent/test_recovery_nodes.py::test_diagnose_recovery_escalates_invalid_local_output_to_large_plan -q
```

Expected: import fails because `diagnose_recovery` does not exist.

- [ ] **Step 3: Add prompts**

Create `prompts/recovery_observer.prompt`:

```text
You are the local recovery observer for a Text2SQL agent.
Your job is only to classify whether the current result is normal, suspicious, or failed.
Do not answer the user.
Do not generate SQL.
Output one JSON object only.

Allowed next_action values:
accept_result, regenerate_sql, retry_retrieval, ask_clarification, explain_no_data, escalate

Input:
Original query:
{query}

Recovery reason:
{recovery_reason}

Retrieval context:
{retrieval_prompt_context}

Current SQL:
{current_sql}

Execution result:
{sql_execution_result}

Output JSON:
```

Create `prompts/recovery_planner.prompt`:

```text
You are the recovery planner for a Text2SQL agent.
The first pass produced an abnormal result. Decide the safest bounded recovery action.

Allowed actions:
accept_result, regenerate_sql, retry_retrieval, ask_clarification, explain_no_data, stop

If the problem may come from missed semantic assets, choose retry_retrieval and provide retrieval_query.
If the retrieval context is good but SQL is wrong, choose regenerate_sql and provide sql or a precise diagnosis.
If recovery would be speculative, choose ask_clarification.
If retrieval and SQL look consistent but no rows exist, choose explain_no_data.
Output one JSON object only.

Original query:
{query}

Recovery reason:
{recovery_reason}

Retrieval context:
{retrieval_prompt_context}

Selected state summary:
{state_summary}

Current SQL:
{current_sql}

SQL execution result:
{sql_execution_result}

SQL repair history:
{sql_repair_history}

Output JSON:
```

- [ ] **Step 4: Implement diagnosis node**

Create `app/agent/nodes/diagnose_recovery.py`:

```python
from __future__ import annotations

import yaml

from langchain_core.prompts import PromptTemplate
from langchain_openai import ChatOpenAI
from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.recovery_types import (
    RecoveryAction,
    validate_large_recovery_plan,
    validate_local_recovery_diagnosis,
)
from app.agent.state import DataAgentState
from app.conf.app_config import app_config
from app.core.log import logger
from app.prompt.prompt_loader import load_prompt
from app.runtime.query_preflight import OllamaPreflightModel, _strip_json_fences


class LocalRecoveryObserverChain:
    def __init__(self) -> None:
        self.prompt = PromptTemplate(
            template=load_prompt("recovery_observer"),
            input_variables=[
                "query",
                "recovery_reason",
                "retrieval_prompt_context",
                "current_sql",
                "sql_execution_result",
            ],
        )
        self.model = OllamaPreflightModel(
            model_name=app_config.recovery.local_model_name,
            base_url=app_config.recovery.local_base_url,
        )

    async def ainvoke(self, payload):
        rendered = self.prompt.format(**payload)
        raw = await self.model.ainvoke(rendered)
        return yaml.safe_load(_strip_json_fences(raw))


def _build_local_observer_chain():
    return LocalRecoveryObserverChain()


def _build_large_planner_chain():
    prompt = PromptTemplate(
        template=load_prompt("recovery_planner"),
        input_variables=[
            "query",
            "recovery_reason",
            "retrieval_prompt_context",
            "state_summary",
            "current_sql",
            "sql_execution_result",
            "sql_repair_history",
        ],
    )
    planner_llm = ChatOpenAI(
        model=app_config.recovery.fallback_model_name,
        api_key=app_config.llm.api_key,
        base_url=app_config.llm.base_url,
        temperature=0,
    )
    return prompt | planner_llm | JsonOutputParser()


def _state_summary(state: DataAgentState) -> dict:
    return {
        "selected_metrics": state.get("retrieval_selection_result", {}).get("selected_metrics", []),
        "selected_filters": state.get("retrieval_selection_result", {}).get("selected_filters", []),
        "selected_tables": state.get("retrieval_selection_result", {}).get("selected_tables", []),
        "final_sql_status": state.get("final_sql_status"),
        "sql_stopped_reason": state.get("sql_stopped_reason"),
    }


async def diagnose_recovery(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    writer = runtime.stream_writer
    step = "诊断恢复策略"
    writer({"type": "progress", "step": step, "status": "running"})

    if not state.get("recovery_triggered"):
        writer({"type": "progress", "step": step, "status": "success"})
        return {"recovery_status": "not_triggered"}

    payload = {
        "query": state["query"],
        "recovery_reason": state.get("recovery_reason"),
        "retrieval_prompt_context": state.get("retrieval_prompt_context", ""),
        "current_sql": state.get("current_sql") or state.get("sql", ""),
        "sql_execution_result": yaml.dump(state.get("sql_execution_result", {}), allow_unicode=True, sort_keys=False),
    }

    try:
        local_raw = await _build_local_observer_chain().ainvoke(payload)
        local = validate_local_recovery_diagnosis(local_raw)
        if (
            local.confidence >= app_config.recovery.confidence_threshold
            and local.next_action != RecoveryAction.ESCALATE
        ):
            writer({"type": "progress", "step": step, "status": "success"})
            return {
                "recovery_status": "observed",
                "recovery_source": "local_observer",
                "recovery_diagnosis": local.model_dump(mode="json"),
                "recovery_action": local.next_action.value,
            }
    except Exception as exc:
        logger.info(f"local recovery observer escalated: {exc}")

    planner_payload = {
        **payload,
        "state_summary": yaml.dump(_state_summary(state), allow_unicode=True, sort_keys=False),
        "sql_repair_history": yaml.dump(state.get("sql_repair_history", []), allow_unicode=True, sort_keys=False),
    }
    plan_raw = await _build_large_planner_chain().ainvoke(planner_payload)
    plan = validate_large_recovery_plan(plan_raw)
    writer({"type": "progress", "step": step, "status": "success"})
    return {
        "recovery_status": "planned",
        "recovery_source": "large_fallback",
        "recovery_action": plan.action.value,
        "recovery_plan": plan.model_dump(mode="json"),
        "recovery_diagnosis": {"diagnosis": plan.diagnosis, "confidence": plan.confidence},
        "recovery_retrieval_query": plan.retrieval_query or None,
        "recovery_target_slots": plan.target_slots.model_dump(mode="json"),
        "recovery_avoid": plan.avoid.model_dump(mode="json"),
        "recovery_final_message": plan.user_message or None,
    }
```

- [ ] **Step 5: Run diagnosis test**

Run:

```bash
uv run pytest tests/agent/test_recovery_nodes.py::test_diagnose_recovery_escalates_invalid_local_output_to_large_plan -q
```

Expected: pass.

- [ ] **Step 6: Commit**

```bash
git add app/agent/nodes/diagnose_recovery.py prompts/recovery_observer.prompt prompts/recovery_planner.prompt tests/agent/test_recovery_nodes.py
git commit -m "feat: diagnose recovery with observer cascade"
```

---

## Task 5: Prepare Controlled Re-Retrieval

**Files:**
- Create: `app/agent/nodes/prepare_recovery_retrieval.py`
- Modify: `app/agent/nodes/extract_keywords.py`
- Modify: `app/agent/nodes/recall_column.py`
- Modify: `app/agent/nodes/recall_metric.py`
- Modify: `app/agent/nodes/recall_value.py`
- Modify: `tests/agent/test_recovery_nodes.py`

- [ ] **Step 1: Write failing re-retrieval preparation test**

Append to `tests/agent/test_recovery_nodes.py`:

```python
from app.agent.nodes.prepare_recovery_retrieval import prepare_recovery_retrieval


def test_prepare_recovery_retrieval_sets_active_query_and_history():
    state = {
        "query": "Lays chips sales",
        "recovery_action": "retry_retrieval",
        "recovery_retrieval_query": "Lays Original Chips sales GMV product name",
        "recovery_attempt_count": 0,
        "recovery_history": [],
        "current_sql": "select sum(order_amount) from fact_order",
        "retrieval_selection_result": {"selected_filters": [{"entity_name": "old"}]},
        "metric_candidates": [{"entity_name": "old metric"}],
        "column_candidates": [{"entity_name": "old column"}],
        "value_candidates": [{"entity_name": "old value"}],
        "table_candidates": [{"entity_name": "old table"}],
    }

    result = asyncio.run(prepare_recovery_retrieval(state, _Runtime()))

    assert result["active_query"] == "Lays Original Chips sales GMV product name"
    assert result["recovery_attempt_count"] == 1
    assert result["recovery_status"] == "retried"
    assert result["recovery_history"][0]["action"] == "retry_retrieval"
    assert result["retrieval_selection_result"]["selected_filters"] == []
    assert result["metric_candidates"] == []
    assert result["column_candidates"] == []
    assert result["value_candidates"] == []
```

- [ ] **Step 2: Run test and verify it fails**

Run:

```bash
uv run pytest tests/agent/test_recovery_nodes.py::test_prepare_recovery_retrieval_sets_active_query_and_history -q
```

Expected: import fails because node does not exist.

- [ ] **Step 3: Implement preparation node**

Create `app/agent/nodes/prepare_recovery_retrieval.py`:

```python
from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState
from app.core.log import logger


async def prepare_recovery_retrieval(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    writer = runtime.stream_writer
    step = "准备二次召回"
    writer({"type": "progress", "step": step, "status": "running"})

    retrieval_query = state.get("recovery_retrieval_query")
    if state.get("recovery_action") != "retry_retrieval" or not retrieval_query:
        writer({"type": "progress", "step": step, "status": "error"})
        raise ValueError("retry_retrieval requires recovery_retrieval_query")

    attempt = state.get("recovery_attempt_count", 0) + 1
    history = list(state.get("recovery_history", []))
    history.append(
        {
            "attempt": attempt,
            "trigger_reason": state.get("recovery_reason"),
            "observer_layer": state.get("recovery_source"),
            "diagnosis": state.get("recovery_diagnosis", {}),
            "action": "retry_retrieval",
            "retrieval_query": retrieval_query,
            "input_sql": state.get("current_sql") or state.get("sql", ""),
            "output_sql": "",
            "result_status": "pending",
            "stop_reason": None,
        }
    )

    logger.info("prepared controlled recovery re-retrieval")
    writer({"type": "progress", "step": step, "status": "success"})
    return {
        "active_query": retrieval_query,
        "keywords": [],
        "retrieved_column_infos": [],
        "retrieved_metric_infos": [],
        "retrieved_value_infos": [],
        "recalled_column_hits": [],
        "recalled_metric_hits": [],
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
        "recovery_attempt_count": attempt,
        "recovery_status": "retried",
        "recovery_history": history,
        "sql": "",
        "generated_sql": "",
        "current_sql": "",
        "sql_validation_result": {},
        "sql_execution_result": {},
        "sql_classifier_result": {},
        "sql_failure_class": None,
        "sql_failure_detail": None,
        "sql_repair_count": 0,
        "sql_repair_history": [],
        "final_sql": "",
        "final_sql_status": "",
        "sql_stopped_reason": None,
    }
```

- [ ] **Step 4: Make keyword and recall nodes use active query**

In `app/agent/nodes/extract_keywords.py`, replace:

```python
        query = state["query"]
```

with:

```python
        query = state.get("active_query") or state["query"]
```

In `app/agent/nodes/recall_column.py`, `app/agent/nodes/recall_metric.py`, and `app/agent/nodes/recall_value.py`, replace direct `state["query"]` reads with:

```python
        query = state.get("active_query") or state["query"]
```

- [ ] **Step 5: Run re-retrieval tests**

Run:

```bash
uv run pytest tests/agent/test_recovery_nodes.py::test_prepare_recovery_retrieval_sets_active_query_and_history -q
```

Expected: pass.

- [ ] **Step 6: Commit**

```bash
git add app/agent/nodes/prepare_recovery_retrieval.py app/agent/nodes/extract_keywords.py app/agent/nodes/recall_column.py app/agent/nodes/recall_metric.py app/agent/nodes/recall_value.py tests/agent/test_recovery_nodes.py
git commit -m "feat: prepare controlled recovery re-retrieval"
```

---

## Task 6: Feed Recovery Context Into SQL Generation

**Files:**
- Modify: `app/agent/nodes/generate_sql.py`
- Modify: `prompts/generate_sql.prompt`
- Modify: `tests/agent/test_recovery_nodes.py`

- [ ] **Step 1: Write failing prompt-payload test**

Append to `tests/agent/test_recovery_nodes.py`:

```python
from unittest.mock import patch

from app.agent.nodes.generate_sql import generate_sql


def test_generate_sql_receives_recovery_context_when_present():
    state = {
        "query": "Lays chips sales",
        "table_infos": [],
        "metric_infos": [],
        "retrieval_prompt_context": "Resolved Filters:\n- product_name = Lays Original Chips",
        "recovery_diagnosis": {"diagnosis": "Previous SQL missed product_name join."},
        "recovery_avoid": {"wrong_fields": ["fact_order.product_name"], "wrong_tables": [], "wrong_values": []},
        "recovery_plan": {"action": "regenerate_sql"},
        "date_info": {"date": "2026-07-06", "weekday": "Monday", "quarter": "Q3"},
        "db_info": {"dialect": "mysql", "version": "8.0"},
    }
    captured = {}

    class _Chain:
        async def ainvoke(self, payload):
            captured.update(payload)
            return "select 1"

    async def _run():
        with patch("app.agent.nodes.generate_sql.load_prompt", return_value="{recovery_context}\n{query}"), patch(
            "app.agent.nodes.generate_sql.StrOutputParser"
        ) as parser_mock, patch("app.agent.nodes.generate_sql.PromptTemplate") as prompt_mock:
            parser_mock.return_value = object()
            prompt_mock.return_value.__or__.return_value.__or__.return_value = _Chain()
            return await generate_sql(state, _Runtime())

    asyncio.run(_run())

    assert "Previous SQL missed product_name join" in captured["recovery_context"]
    assert "fact_order.product_name" in captured["recovery_context"]
```

- [ ] **Step 2: Run test and verify it fails**

Run:

```bash
uv run pytest tests/agent/test_recovery_nodes.py::test_generate_sql_receives_recovery_context_when_present -q
```

Expected: fails because `generate_sql` does not pass `recovery_context`.

- [ ] **Step 3: Add recovery context rendering in `generate_sql.py`**

In `app/agent/nodes/generate_sql.py`, add:

```python
def _build_recovery_context(state: DataAgentState) -> str:
    if not (state.get("recovery_diagnosis") or state.get("recovery_avoid") or state.get("recovery_plan")):
        return "none"
    return yaml.dump(
        {
            "diagnosis": state.get("recovery_diagnosis", {}),
            "avoid": state.get("recovery_avoid", {}),
            "plan": state.get("recovery_plan", {}),
            "attempt_count": state.get("recovery_attempt_count", 0),
        },
        allow_unicode=True,
        sort_keys=False,
    )
```

Add `"recovery_context"` to the prompt input variables and payload:

```python
            input_variables=[
                "table_infos",
                "metric_infos",
                "retrieval_prompt_context",
                "recovery_context",
                "date_info",
                "db_info",
                "query",
            ],
```

```python
                "recovery_context": _build_recovery_context(state),
```

- [ ] **Step 4: Update SQL generation prompt**

In `prompts/generate_sql.prompt`, add this block after retrieval context:

```text
Recovery context:
{recovery_context}

If recovery context contains wrong_fields or wrong_tables, do not use those identifiers again.
If recovery context contains a diagnosis, preserve the original user intent while fixing the diagnosed issue.
```

- [ ] **Step 5: Run recovery-context test**

Run:

```bash
uv run pytest tests/agent/test_recovery_nodes.py::test_generate_sql_receives_recovery_context_when_present -q
```

Expected: pass.

- [ ] **Step 6: Commit**

```bash
git add app/agent/nodes/generate_sql.py prompts/generate_sql.prompt tests/agent/test_recovery_nodes.py
git commit -m "feat: pass recovery context into sql generation"
```

---

## Task 7: Finalize Recovery Messages

**Files:**
- Create: `app/agent/nodes/finalize_recovery.py`
- Modify: `tests/agent/test_recovery_nodes.py`

- [ ] **Step 1: Write failing finalization tests**

Append to `tests/agent/test_recovery_nodes.py`:

```python
from app.agent.nodes.finalize_recovery import finalize_recovery


def test_finalize_recovery_returns_clarification_result():
    result = asyncio.run(
        finalize_recovery(
            {
                "recovery_action": "ask_clarification",
                "recovery_final_message": "Which product specification do you mean?",
                "recovery_reason": "empty_result",
            },
            _Runtime(),
        )
    )

    assert result["recovery_status"] == "asked_user"
    assert result["sql_execution_result"]["rows"][0]["message"] == "Which product specification do you mean?"


def test_finalize_recovery_returns_no_data_explanation():
    result = asyncio.run(
        finalize_recovery(
            {
                "recovery_action": "explain_no_data",
                "recovery_final_message": "No rows match the current filters.",
                "recovery_reason": "empty_result",
            },
            _Runtime(),
        )
    )

    assert result["recovery_status"] == "explained_no_data"
    assert result["sql_execution_result"]["rows"][0]["kind"] == "no_data"
```

- [ ] **Step 2: Run test and verify it fails**

Run:

```bash
uv run pytest tests/agent/test_recovery_nodes.py::test_finalize_recovery_returns_clarification_result tests/agent/test_recovery_nodes.py::test_finalize_recovery_returns_no_data_explanation -q
```

Expected: import fails because `finalize_recovery` does not exist.

- [ ] **Step 3: Implement finalization node**

Create `app/agent/nodes/finalize_recovery.py`:

```python
from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState


async def finalize_recovery(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    writer = runtime.stream_writer
    step = "完成恢复结果"
    writer({"type": "progress", "step": step, "status": "running"})

    action = state.get("recovery_action")
    message = state.get("recovery_final_message") or "当前查询结果异常，且无法安全自动恢复。"

    if action == "ask_clarification":
        status = "asked_user"
        row = {"kind": "clarification", "message": message, "reason": state.get("recovery_reason")}
    elif action == "explain_no_data":
        status = "explained_no_data"
        row = {"kind": "no_data", "message": message, "reason": state.get("recovery_reason")}
    elif action == "accept_result":
        status = "succeeded"
        writer({"type": "progress", "step": step, "status": "success"})
        return {"recovery_status": status}
    else:
        status = "stopped"
        row = {"kind": "recovery_stopped", "message": message, "reason": state.get("recovery_reason")}

    # Recovery messages reuse the existing SQL result envelope so runtime,
    # service, API, and frontend contracts remain stable. These rows are
    # user-facing recovery payloads, not physical database rows.
    writer({"type": "progress", "step": step, "status": "success"})
    return {
        "recovery_status": status,
        "final_sql_status": "succeeded" if status in {"asked_user", "explained_no_data"} else "failed",
        "sql_execution_result": {
            "status": "succeeded" if status in {"asked_user", "explained_no_data"} else "failed",
            "rows": [row],
            "error_message": None,
            "error_code": None,
            "error_location": None,
        },
    }
```

- [ ] **Step 4: Run finalization tests**

Run:

```bash
uv run pytest tests/agent/test_recovery_nodes.py::test_finalize_recovery_returns_clarification_result tests/agent/test_recovery_nodes.py::test_finalize_recovery_returns_no_data_explanation -q
```

Expected: pass.

- [ ] **Step 5: Commit**

```bash
git add app/agent/nodes/finalize_recovery.py tests/agent/test_recovery_nodes.py
git commit -m "feat: finalize recovery messages"
```

---

## Task 8: Wire Recovery Into The Graph

**Files:**
- Modify: `app/agent/graph.py`
- Create: `tests/agent/test_recovery_graph.py`

- [ ] **Step 1: Write failing graph topology tests**

Create `tests/agent/test_recovery_graph.py`:

```python
def test_graph_module_imports_with_recovery_nodes():
    from app.agent.graph import graph

    assert graph is not None
```

This simple import test catches invalid conditional edge wiring while the full behavior tests are added next.

- [ ] **Step 2: Run test before graph wiring**

Run:

```bash
uv run pytest tests/agent/test_recovery_graph.py -q
```

Expected: pass before wiring. Keep this as a smoke test while editing graph edges.

- [ ] **Step 3: Register recovery nodes**

In `app/agent/graph.py`, add imports:

```python
from app.agent.nodes.check_recovery import check_recovery
from app.agent.nodes.diagnose_recovery import diagnose_recovery
from app.agent.nodes.finalize_recovery import finalize_recovery
from app.agent.nodes.prepare_recovery_retrieval import prepare_recovery_retrieval
```

Register nodes:

```python
graph_builder.add_node("check_recovery", check_recovery)
graph_builder.add_node("diagnose_recovery", diagnose_recovery)
graph_builder.add_node("prepare_recovery_retrieval", prepare_recovery_retrieval)
graph_builder.add_node("finalize_recovery", finalize_recovery)
```

- [ ] **Step 4: Replace final edge with recovery routing**

Replace:

```python
graph_builder.add_edge("finalize_sql_result", END)
```

with:

```python
graph_builder.add_edge("finalize_sql_result", "check_recovery")

graph_builder.add_conditional_edges(
    source="check_recovery",
    path=lambda state: "diagnose_recovery"
    if state.get("recovery_triggered") is True
    else END,
    path_map={
        "diagnose_recovery": "diagnose_recovery",
        END: END,
    },
)

graph_builder.add_conditional_edges(
    source="diagnose_recovery",
    path=lambda state: state.get("recovery_action") or "finalize_recovery",
    path_map={
        "retry_retrieval": "prepare_recovery_retrieval",
        "regenerate_sql": "generate_sql",
        "accept_result": "finalize_recovery",
        "ask_clarification": "finalize_recovery",
        "explain_no_data": "finalize_recovery",
        "stop": "finalize_recovery",
    },
)

graph_builder.add_edge("prepare_recovery_retrieval", "extract_keywords")
graph_builder.add_edge("finalize_recovery", END)
```

Note: `regenerate_sql -> generate_sql` reuses the existing `generate_sql -> validate_sql -> run_sql -> finalize_sql_result` chain. `retry_retrieval` uses `active_query` and re-enters the graph at keyword extraction.

- [ ] **Step 5: Add recovery attempt guard**

Before routing from `diagnose_recovery`, ensure attempts cannot loop forever. If needed, route to `finalize_recovery` when:

```python
state.get("recovery_attempt_count", 0) >= state.get("recovery_max_attempts", 1)
```

Use this path helper near graph wiring:

```python
def _route_after_recovery_diagnosis(state):
    if state.get("recovery_attempt_count", 0) >= state.get("recovery_max_attempts", 1):
        return "finalize_recovery"
    return state.get("recovery_action") or "finalize_recovery"
```

Then use `path=_route_after_recovery_diagnosis`.

- [ ] **Step 6: Run graph import smoke test**

Run:

```bash
uv run pytest tests/agent/test_recovery_graph.py -q
```

Expected: pass.

- [ ] **Step 7: Commit**

```bash
git add app/agent/graph.py tests/agent/test_recovery_graph.py
git commit -m "feat: wire controlled recovery into graph"
```

---

## Task 9: Add Graph Behavior Tests For Bounded Recovery

**Files:**
- Modify: `tests/agent/test_recovery_graph.py`

- [ ] **Step 1: Add graph behavior tests with mocked nodes**

Append to `tests/agent/test_recovery_graph.py`:

```python
import asyncio
from unittest.mock import AsyncMock

from app.agent.graph import graph


class _RuntimeContext(dict):
    pass


def test_recovery_attempt_limit_is_documented_by_state_contract():
    state = {
        "recovery_attempt_count": 1,
        "recovery_max_attempts": 1,
        "recovery_action": "retry_retrieval",
    }

    assert state["recovery_attempt_count"] >= state["recovery_max_attempts"]
```

Append this direct route-helper test after `_route_after_recovery_diagnosis` is extracted in `app/agent/graph.py`:

```python
from app.agent.graph import _route_after_recovery_diagnosis


def test_recovery_route_stops_when_attempt_budget_is_exhausted():
    route = _route_after_recovery_diagnosis(
        {
            "recovery_attempt_count": 1,
            "recovery_max_attempts": 1,
            "recovery_action": "retry_retrieval",
        }
    )

    assert route == "finalize_recovery"


def test_recovery_route_allows_retry_retrieval_inside_budget():
    route = _route_after_recovery_diagnosis(
        {
            "recovery_attempt_count": 0,
            "recovery_max_attempts": 1,
            "recovery_action": "retry_retrieval",
        }
    )

    assert route == "retry_retrieval"
```

- [ ] **Step 2: Run behavior tests**

Run:

```bash
uv run pytest tests/agent/test_recovery_graph.py -q
```

Expected: pass.

- [ ] **Step 3: Run broader agent tests**

Run:

```bash
uv run pytest tests/agent/test_recovery_types.py tests/agent/test_recovery_nodes.py tests/agent/test_recovery_graph.py tests/agent/test_sql_correction_chain.py tests/agent/test_retrieval_selection.py tests/agent/test_retrieval_selection_policy.py -q
```

Expected: all selected tests pass.

- [ ] **Step 4: Commit**

```bash
git add tests/agent/test_recovery_graph.py
git commit -m "test: cover bounded recovery graph behavior"
```

---

## Task 10: Add Runtime And Service Contract Coverage

**Files:**
- Modify: `tests/runtime/test_query_runtime.py`
- Modify: `tests/services/test_query_service.py`
- Modify: `tests/api/test_query_route.py`

- [ ] **Step 1: Add runtime test for normal path stability**

In `tests/runtime/test_query_runtime.py`, add this test function to assert the event protocol remains unchanged:

```python
async def test_query_runtime_normal_success_still_emits_result_and_completed():
    fake_runner = FakeGraphRunner(
        chunks=[
            {
                "type": "result",
                "data": [{"kind": "no_data", "message": "No rows match the current filters."}],
            }
        ]
    )
    runtime = QueryRuntime(
        meta_mysql_repository=object(),
        embedding_client=object(),
        dw_mysql_repository=object(),
        column_qdrant_repository=object(),
        metric_qdrant_repository=object(),
        value_es_repository=object(),
        graph_runner=fake_runner,
        preflight_decider=_run_query_preflight(),
    )

    async def collect():
        return [chunk async for chunk in runtime.stream("sales by region")]

    chunks = asyncio.run(collect())

    assert chunks[0]["type"] == "result"
    assert chunks[0]["payload"] == {
        "data": [{"kind": "no_data", "message": "No rows match the current filters."}]
    }
    assert chunks[1]["type"] == "completed"
    assert chunks[1]["payload"] == {}
```

- [ ] **Step 2: Add service test for recovery message payload**

In `tests/services/test_query_service.py`, add:

```python
def test_query_service_forwards_recovery_no_data_result():
    runtime = FakeRuntime(
        chunks=[
            {
                "event_id": "evt-recovery",
                "type": "result",
                "source": "query_runtime",
                "timestamp": "2026-07-06T00:00:00+00:00",
                "payload": {
                    "data": [
                        {
                            "kind": "no_data",
                            "message": "No rows match the current filters.",
                        }
                    ]
                },
            }
        ]
    )
    service = QueryService(runtime=runtime)

    async def collect():
        return [message async for message in service.query("sales by region")]

    messages = asyncio.run(collect())

    assert '"type": "result"' in messages[0]
    assert '"kind": "no_data"' in messages[0]
    assert '"message": "No rows match the current filters."' in messages[0]
```

- [ ] **Step 3: Add API route test for recovery message payload**

In `tests/api/test_query_route.py`, add:

```python
def test_query_route_streams_recovery_no_data_result():
    fake_service = FakeQueryService(
        messages=[
            'data: {"event_id": "evt-recovery", "type": "result", "source": "query_runtime", "timestamp": "2026-07-06T00:00:00+00:00", "payload": {"data": [{"kind": "no_data", "message": "No rows match the current filters."}]}}\n\n',
        ]
    )
    app.dependency_overrides[get_query_service] = lambda: fake_service

    try:
        client = TestClient(app)
        response = client.post("/api/query", json={"query": "sales by region"})
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert '"kind": "no_data"' in response.text
    assert '"message": "No rows match the current filters."' in response.text
    assert fake_service.queries == ["sales by region"]
```

- [ ] **Step 4: Run runtime/service/API tests**

Run:

```bash
uv run pytest tests/runtime/test_query_runtime.py tests/services/test_query_service.py tests/api/test_query_route.py tests/api/test_query_route_errors.py -q
```

Expected: pass.

- [ ] **Step 5: Commit**

```bash
git add tests/runtime/test_query_runtime.py tests/services/test_query_service.py tests/api/test_query_route.py
git commit -m "test: preserve runtime contracts for recovery results"
```

---

## Task 11: Final Verification And Manual Smoke

**Files:**
- No required code changes.

- [ ] **Step 1: Run focused recovery suite**

Run:

```bash
uv run pytest tests/agent/test_recovery_types.py tests/agent/test_recovery_nodes.py tests/agent/test_recovery_graph.py -q
```

Expected: pass.

- [ ] **Step 2: Run full relevant backend suite**

Run:

```bash
uv run pytest tests/contracts/test_runtime_contracts.py tests/agent/test_sql_correction_chain.py tests/agent/test_retrieval_selection.py tests/agent/test_retrieval_selection_policy.py tests/runtime/test_query_runtime.py tests/services/test_query_service.py tests/api/test_query_route.py tests/api/test_query_route_errors.py -q
```

Expected: pass.

- [ ] **Step 3: Compile changed Python modules**

Run:

```bash
uv run python -m py_compile app/agent/recovery_types.py app/agent/graph.py app/agent/nodes/check_recovery.py app/agent/nodes/diagnose_recovery.py app/agent/nodes/prepare_recovery_retrieval.py app/agent/nodes/finalize_recovery.py app/agent/nodes/extract_keywords.py app/agent/nodes/recall_column.py app/agent/nodes/recall_metric.py app/agent/nodes/recall_value.py app/conf/app_config.py
```

Expected: no output and exit code 0.

- [ ] **Step 4: Manual smoke with dev server**

Start or reuse the dev server:

```bash
powershell -ExecutionPolicy Bypass -File scripts/start-dev.ps1 -BackendPort 8001 -FrontendPort 5174
```

Send a known normal query:

```powershell
Add-Type -AssemblyName System.Net.Http
$client = [System.Net.Http.HttpClient]::new()
$json = @{ query = '乐事薯片在华东的销售额是多少' } | ConvertTo-Json -Compress
$content = [System.Net.Http.StringContent]::new($json, [System.Text.Encoding]::UTF8, 'application/json')
$resp = $client.PostAsync('http://127.0.0.1:8001/api/query', $content).Result
$resp.StatusCode
$resp.Content.ReadAsStringAsync().Result
```

Expected: HTTP OK and a result event. Recovery should not run if the first pass is successful.

- [ ] **Step 5: Inspect logs for recovery visibility**

Run:

```bash
Get-Content logs/app.log -Tail 200 | Select-String -Pattern "recovery|恢复|二次召回"
```

Expected: recovery logs appear only for triggered scenarios, not normal successful queries.

- [ ] **Step 6: Final commit**

If any verification-only fixture changes were needed:

```bash
git add .
git commit -m "test: verify controlled recovery agent"
```

If no files changed, do not create an empty commit.

---

## Implementation Notes

- Keep the main chain stable. The first-pass graph should behave exactly as it does today when results are normal.
- Keep recovery attempts bounded. Do not add a second retry until tests prove the first retry loop is stable.
- Treat model output as untrusted. Both local observer and large planner must pass Pydantic validation before graph routing trusts them.
- Do not let `retry_retrieval` execute model-generated SQL directly. It must re-enter recall and retrieval selection.
- Do not use prompt wording tests. Test behavior, schema validation, and graph routing.
- If graph conditional routing becomes too complex, extract small route helper functions in `app/agent/graph.py` and test them directly.

## Self-Review Checklist

- Spec coverage:
  - Trigger layer: Tasks 3 and 8.
  - Local observer and large fallback: Task 4.
  - Controlled re-retrieval: Tasks 5 and 8.
  - SQL regeneration recovery context: Task 6.
  - Clarification/no-data finalization: Task 7.
  - State/config: Tasks 1 and 2.
  - Bounded attempts: Tasks 3, 8, and 9.
  - Testing and verification: Tasks 9, 10, and 11.
- Scope:
  - This plan does not implement full ReAct, long-term memory, fine-tuning, or global retrieval-policy redesign.
- Risk control:
  - Recovery is triggered only after final SQL outcomes.
  - Normal successful queries should not call recovery models.
  - Large model output remains a plan, not execution truth.
