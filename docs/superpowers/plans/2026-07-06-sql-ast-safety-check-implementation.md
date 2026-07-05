# SQL AST Safety Check Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a deterministic AST-backed SQL safety gate that blocks unsafe SQL before database validation or execution.

**Architecture:** Introduce `sqlglot`, a focused `sql_safety` policy module, and a `check_sql_safety` graph node as the mandatory gate before `validate_sql`. Both first-pass SQL from `generate_sql` and repaired SQL from `correct_sql` must pass this node. Safe SQL continues with normalized SQL; unsafe SQL writes structured failure state and routes into existing failure handling.

**Tech Stack:** Python 3.14, sqlglot, LangGraph, TypedDict, pytest

---

## File Structure

### Create

- `app/agent/sql_safety_types.py`
  - Dataclasses and helper functions for SQL safety result, whitelist building, AST policy validation, and limit rewriting.
- `app/agent/nodes/check_sql_safety.py`
  - LangGraph node that applies the safety policy to `current_sql`.
- `tests/agent/test_sql_safety.py`
  - Unit tests for SQL safety policy.

### Modify

- `pyproject.toml`
  - Add `sqlglot`.
- `app/conf/app_config.py`
  - Add `SQLSafetyConfig`.
- `conf/app_config.yaml`
  - Add default SQL safety config.
- `app/agent/state.py`
  - Add SQL safety state fields.
- `app/agent/graph.py`
  - Wire `generate_sql -> check_sql_safety -> validate_sql/classify_sql_failure`.
  - Wire repaired SQL as `correct_sql -> check_sql_safety` unless the correction loop has stopped.
- `app/agent/nodes/classify_sql_failure.py`
  - Recognize `sql_safety_error`.
- `tests/contracts/test_runtime_contracts.py`
  - Lock SQL safety state shape.
- `tests/agent/test_sql_correction_chain.py`
  - Add graph-level safety routing tests or adjust existing graph tests.

---

## Task 1: Add Dependency, Config, And State Contract

**Files:**
- Modify: `pyproject.toml`
- Modify: `app/conf/app_config.py`
- Modify: `conf/app_config.yaml`
- Modify: `app/agent/state.py`
- Modify: `tests/contracts/test_runtime_contracts.py`

- [ ] **Step 1: Add failing contract test**

Append to `tests/contracts/test_runtime_contracts.py`:

```python
def test_data_agent_state_has_sql_safety_fields():
    required_keys = {
        "sql_safety_result",
        "sql_safety_status",
        "sql_safety_violations",
        "sql_safety_warnings",
    }

    assert required_keys.issubset(set(DataAgentState.__annotations__.keys()))
```

- [ ] **Step 2: Run the failing contract test**

Run:

```bash
uv run pytest tests/contracts/test_runtime_contracts.py::test_data_agent_state_has_sql_safety_fields -q
```

Expected: fails because state fields do not exist.

- [ ] **Step 3: Add sqlglot dependency**

Run:

```bash
uv add sqlglot
```

Expected: `pyproject.toml` and `uv.lock` update.

- [ ] **Step 4: Add SQL safety config dataclass**

In `app/conf/app_config.py`, add:

```python
@dataclass
class SQLSafetyConfig:
    """AST-backed SQL safety policy configuration."""

    enabled: bool
    default_limit: int
    max_limit: int
    reject_comments: bool
    reject_select_star: bool
```

Add to `AppConfig`:

```python
    sql_safety: SQLSafetyConfig
```

- [ ] **Step 5: Add YAML defaults**

Append to `conf/app_config.yaml`:

```yaml
sql_safety:
  enabled: true
  default_limit: 200
  max_limit: 1000
  reject_comments: true
  reject_select_star: true
```

- [ ] **Step 6: Add state fields**

In `app/agent/state.py`, add:

```python
class SQLSafetyResultState(TypedDict):
    is_safe: bool
    normalized_sql: str
    violations: list[str]
    warnings: list[str]
    rewritten: bool
    safety_summary: str
```

Add to `DataAgentState`:

```python
    sql_safety_result: SQLSafetyResultState
    sql_safety_status: str
    sql_safety_violations: list[str]
    sql_safety_warnings: list[str]
```

- [ ] **Step 7: Run contract test**

Run:

```bash
uv run pytest tests/contracts/test_runtime_contracts.py::test_data_agent_state_has_sql_safety_fields -q
```

Expected: pass.

- [ ] **Step 8: Commit**

```bash
git add pyproject.toml uv.lock app/conf/app_config.py conf/app_config.yaml app/agent/state.py tests/contracts/test_runtime_contracts.py
git commit -m "feat: add sql safety config and state"
```

---

## Task 2: Implement AST Safety Policy

**Files:**
- Create: `app/agent/sql_safety_types.py`
- Create: `tests/agent/test_sql_safety.py`

- [ ] **Step 1: Write failing policy tests**

Create `tests/agent/test_sql_safety.py`:

```python
from app.agent.sql_safety_types import check_sql_safety


TABLE_INFOS = [
    {
        "name": "fact_order",
        "role": "fact",
        "description": "orders",
        "columns": [
            {"name": "order_id", "type": "string", "role": "dimension", "examples": [], "description": "", "alias": []},
            {"name": "product_id", "type": "string", "role": "join_key", "examples": [], "description": "", "alias": []},
            {"name": "order_amount", "type": "decimal", "role": "metric", "examples": [], "description": "", "alias": []},
        ],
    },
    {
        "name": "dim_product",
        "role": "dimension",
        "description": "products",
        "columns": [
            {"name": "product_id", "type": "string", "role": "join_key", "examples": [], "description": "", "alias": []},
            {"name": "product_name", "type": "string", "role": "dimension", "examples": [], "description": "", "alias": []},
        ],
    },
]


def _check(sql):
    return check_sql_safety(
        sql,
        table_infos=TABLE_INFOS,
        default_limit=200,
        max_limit=1000,
        reject_comments=True,
        reject_select_star=True,
    )


def test_safe_select_injects_limit():
    result = _check("select product_id, sum(order_amount) as sales from fact_order group by product_id")

    assert result.is_safe is True
    assert "LIMIT 200" in result.normalized_sql.upper()
    assert result.rewritten is True


def test_oversized_limit_is_clamped():
    result = _check("select product_id from fact_order limit 5000")

    assert result.is_safe is True
    assert "LIMIT 1000" in result.normalized_sql.upper()


def test_rejects_multiple_statements():
    result = _check("select product_id from fact_order; select product_name from dim_product")

    assert result.is_safe is False
    assert "multiple_statements" in result.violations


def test_rejects_dml():
    result = _check("delete from fact_order")

    assert result.is_safe is False
    assert "only_select_allowed" in result.violations


def test_rejects_comments():
    result = _check("select product_id from fact_order -- hide")

    assert result.is_safe is False
    assert "comments_not_allowed" in result.violations


def test_allows_comment_markers_inside_string_literals():
    result = _check("select product_id from fact_order where product_id = 'P--001'")

    assert result.is_safe is True


def test_rejects_select_star():
    result = _check("select * from fact_order")

    assert result.is_safe is False
    assert "select_star_not_allowed" in result.violations


def test_rejects_unknown_table():
    result = _check("select product_id from secret_table")

    assert result.is_safe is False
    assert "unknown_table:secret_table" in result.violations


def test_rejects_unknown_column():
    result = _check("select password from fact_order")

    assert result.is_safe is False
    assert "unknown_column:password" in result.violations


def test_allows_alias_qualified_columns():
    result = _check(
        "select p.product_name, sum(o.order_amount) as sales "
        "from fact_order o join dim_product p on o.product_id = p.product_id "
        "group by p.product_name"
    )

    assert result.is_safe is True
```

- [ ] **Step 2: Run tests and verify they fail**

Run:

```bash
uv run pytest tests/agent/test_sql_safety.py -q
```

Expected: import fails because `app.agent.sql_safety_types` does not exist.

- [ ] **Step 3: Implement safety policy**

Create `app/agent/sql_safety_types.py`:

```python
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import sqlglot
from sqlglot import exp


@dataclass
class SQLSafetyResult:
    is_safe: bool
    normalized_sql: str
    violations: list[str]
    warnings: list[str]
    rewritten: bool
    safety_summary: str


def _fail(sql: str, violations: list[str], warnings: list[str] | None = None) -> SQLSafetyResult:
    return SQLSafetyResult(
        is_safe=False,
        normalized_sql=sql,
        violations=violations,
        warnings=warnings or [],
        rewritten=False,
        safety_summary="safety_failed",
    )


def _allowed_schema(table_infos: list[dict[str, Any]]) -> dict[str, set[str]]:
    return {
        table["name"]: {column["name"] for column in table.get("columns", [])}
        for table in table_infos
    }


def _has_comment_markers_outside_literals(sql: str) -> bool:
    in_single = False
    in_double = False
    in_backtick = False
    i = 0
    while i < len(sql):
        char = sql[i]
        next_char = sql[i + 1] if i + 1 < len(sql) else ""

        if in_single:
            if char == "\\":
                i += 2
                continue
            if char == "'" and next_char == "'":
                i += 2
                continue
            if char == "'":
                in_single = False
            i += 1
            continue

        if in_double:
            if char == "\\":
                i += 2
                continue
            if char == '"' and next_char == '"':
                i += 2
                continue
            if char == '"':
                in_double = False
            i += 1
            continue

        if in_backtick:
            if char == "`":
                in_backtick = False
            i += 1
            continue

        if char == "'":
            in_single = True
        elif char == '"':
            in_double = True
        elif char == "`":
            in_backtick = True
        elif sql.startswith("--", i) or sql.startswith("/*", i) or sql.startswith("*/", i) or char == "#":
            return True
        i += 1

    return False


def _check_stars(expression: exp.Expression, reject_select_star: bool) -> list[str]:
    if not reject_select_star:
        return []
    if any(True for _ in expression.find_all(exp.Star)):
        return ["select_star_not_allowed"]
    return []


def _table_aliases(expression: exp.Expression) -> dict[str, str]:
    aliases: dict[str, str] = {}
    for table in expression.find_all(exp.Table):
        table_name = table.name
        alias = table.alias_or_name
        aliases[alias] = table_name
        aliases[table_name] = table_name
    return aliases


def _column_table(column: exp.Column, aliases: dict[str, str]) -> str | None:
    table = column.table
    if not table:
        return None
    return aliases.get(table, table)


def _validate_tables(expression: exp.Expression, schema: dict[str, set[str]]) -> list[str]:
    violations: list[str] = []
    for table in expression.find_all(exp.Table):
        if table.name not in schema:
            violations.append(f"unknown_table:{table.name}")
    return violations


def _validate_columns(expression: exp.Expression, schema: dict[str, set[str]]) -> list[str]:
    violations: list[str] = []
    aliases = _table_aliases(expression)
    all_column_owners: dict[str, list[str]] = {}
    for table_name, columns in schema.items():
        for column in columns:
            all_column_owners.setdefault(column, []).append(table_name)

    for column in expression.find_all(exp.Column):
        column_name = column.name
        table_name = _column_table(column, aliases)
        if table_name is not None:
            if table_name not in schema:
                violations.append(f"unknown_table:{table_name}")
            elif column_name not in schema[table_name]:
                violations.append(f"unknown_column:{table_name}.{column_name}")
            continue

        owners = all_column_owners.get(column_name, [])
        if len(owners) == 0:
            violations.append(f"unknown_column:{column_name}")
        elif len(owners) > 1:
            # Strict by design: require table qualification when more than one
            # whitelisted table contains the same column name.
            violations.append(f"ambiguous_column:{column_name}")

    return violations


def _ensure_limit(expression: exp.Expression, default_limit: int, max_limit: int) -> tuple[exp.Expression, bool, list[str]]:
    warnings: list[str] = []
    current_limit = expression.args.get("limit")
    if current_limit is None:
        expression.set("limit", exp.Limit(expression=exp.Literal.number(default_limit)))
        warnings.append("limit_injected")
        return expression, True, warnings

    limit_expr = current_limit.expression
    if isinstance(limit_expr, exp.Literal) and limit_expr.is_number:
        value = int(limit_expr.name)
        if value > max_limit:
            current_limit.set("expression", exp.Literal.number(max_limit))
            warnings.append("limit_clamped")
            return expression, True, warnings
    return expression, False, warnings


def check_sql_safety(
    sql: str,
    *,
    table_infos: list[dict[str, Any]],
    default_limit: int,
    max_limit: int,
    reject_comments: bool,
    reject_select_star: bool,
) -> SQLSafetyResult:
    stripped = sql.strip()
    if reject_comments and _has_comment_markers_outside_literals(stripped):
        return _fail(stripped, ["comments_not_allowed"])

    try:
        statements = sqlglot.parse(stripped, read="mysql")
    except Exception as exc:
        return _fail(stripped, [f"parse_error:{exc}"])

    statements = [statement for statement in statements if statement is not None]
    if len(statements) != 1:
        return _fail(stripped, ["multiple_statements"])

    expression = statements[0]
    if not isinstance(expression, (exp.Select, exp.With)):
        return _fail(stripped, ["only_select_allowed"])

    schema = _allowed_schema(table_infos)
    violations = []
    violations.extend(_validate_tables(expression, schema))
    violations.extend(_check_stars(expression, reject_select_star))
    violations.extend(_validate_columns(expression, schema))

    if violations:
        return _fail(stripped, sorted(set(violations)))

    expression, rewritten, warnings = _ensure_limit(expression, default_limit, max_limit)
    return SQLSafetyResult(
        is_safe=True,
        normalized_sql=expression.sql(dialect="mysql"),
        violations=[],
        warnings=warnings,
        rewritten=rewritten,
        safety_summary="single_select_with_allowed_schema",
    )
```

- [ ] **Step 4: Run safety tests**

Run:

```bash
uv run pytest tests/agent/test_sql_safety.py -q
```

Expected: pass.

- [ ] **Step 5: Commit**

```bash
git add app/agent/sql_safety_types.py tests/agent/test_sql_safety.py
git commit -m "feat: add ast sql safety policy"
```

---

## Task 3: Add Safety Check Node

**Files:**
- Create: `app/agent/nodes/check_sql_safety.py`
- Modify: `tests/agent/test_sql_safety.py`

- [ ] **Step 1: Write failing node tests**

Append to `tests/agent/test_sql_safety.py`:

```python
import asyncio

from app.agent.nodes.check_sql_safety import check_sql_safety as check_sql_safety_node


class _Runtime:
    def __init__(self):
        self.messages = []
        self.context = {}
        self.stream_writer = self.write

    def write(self, message):
        self.messages.append(message)


def test_check_sql_safety_node_updates_current_sql_on_success():
    result = asyncio.run(
        check_sql_safety_node(
            {
                "current_sql": "select product_id from fact_order",
                "table_infos": TABLE_INFOS,
            },
            _Runtime(),
        )
    )

    assert result["sql_safety_result"]["is_safe"] is True
    assert result["current_sql"].upper().endswith("LIMIT 200")


def test_check_sql_safety_node_writes_failure_state_without_raising():
    result = asyncio.run(
        check_sql_safety_node(
            {
                "current_sql": "drop table fact_order",
                "table_infos": TABLE_INFOS,
            },
            _Runtime(),
        )
    )

    assert result["sql_safety_result"]["is_safe"] is False
    assert result["sql_failure_class"] == "sql_safety_error"
    assert "only_select_allowed" in result["error"]
```

- [ ] **Step 2: Run node tests and verify they fail**

Run:

```bash
uv run pytest tests/agent/test_sql_safety.py::test_check_sql_safety_node_updates_current_sql_on_success tests/agent/test_sql_safety.py::test_check_sql_safety_node_writes_failure_state_without_raising -q
```

Expected: import fails because node does not exist.

- [ ] **Step 3: Implement node**

Create `app/agent/nodes/check_sql_safety.py`:

```python
from dataclasses import asdict

from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.sql_safety_types import check_sql_safety as apply_sql_safety
from app.agent.state import DataAgentState
from app.conf.app_config import app_config
from app.core.log import logger


async def check_sql_safety(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    writer = runtime.stream_writer
    step = "SQL安全检查"
    writer({"type": "progress", "step": step, "status": "running"})

    sql = state.get("current_sql") or state["sql"]
    if not app_config.sql_safety.enabled:
        writer({"type": "progress", "step": step, "status": "success"})
        return {
            "current_sql": sql,
            "sql_safety_status": "skipped",
            "sql_safety_result": {
                "is_safe": True,
                "normalized_sql": sql,
                "violations": [],
                "warnings": [],
                "rewritten": False,
                "safety_summary": "disabled",
            },
            "sql_safety_violations": [],
            "sql_safety_warnings": [],
        }

    result = apply_sql_safety(
        sql,
        table_infos=state.get("table_infos", []),
        default_limit=app_config.sql_safety.default_limit,
        max_limit=app_config.sql_safety.max_limit,
        reject_comments=app_config.sql_safety.reject_comments,
        reject_select_star=app_config.sql_safety.reject_select_star,
    )
    writer({"type": "progress", "step": step, "status": "success"})

    if result.is_safe:
        logger.info("sql safety check passed")
        return {
            "current_sql": result.normalized_sql,
            "sql_safety_status": "passed",
            "sql_safety_result": asdict(result),
            "sql_safety_violations": [],
            "sql_safety_warnings": result.warnings,
            "error": None,
            "sql_failure_detail": None,
        }

    detail = "; ".join(result.violations)
    logger.info(f"sql safety check failed: {detail}")
    return {
        "current_sql": sql,
        "sql_safety_status": "failed",
        "sql_safety_result": asdict(result),
        "sql_safety_violations": result.violations,
        "sql_safety_warnings": result.warnings,
        "error": detail,
        "sql_failure_class": "sql_safety_error",
        "sql_failure_detail": detail,
        "sql_validation_result": {
            "is_valid": False,
            "validation_errors": result.violations,
            "validation_warnings": result.warnings,
            "normalized_sql": sql,
            "validator_summary": "sql_safety_failed",
        },
    }
```

- [ ] **Step 4: Run node tests**

Run:

```bash
uv run pytest tests/agent/test_sql_safety.py -q
```

Expected: pass.

- [ ] **Step 5: Commit**

```bash
git add app/agent/nodes/check_sql_safety.py tests/agent/test_sql_safety.py
git commit -m "feat: add sql safety graph node"
```

---

## Task 4: Wire Safety Node Into Graph

**Files:**
- Modify: `app/agent/graph.py`
- Modify: `app/agent/nodes/classify_sql_failure.py`
- Modify: `tests/agent/test_sql_correction_chain.py`

- [ ] **Step 1: Add graph import smoke test**

Append to `tests/agent/test_sql_correction_chain.py`:

```python
def test_graph_imports_with_sql_safety_node():
    from app.agent.graph import graph

    assert graph is not None


def test_correct_sql_repair_routes_back_to_sql_safety():
    from app.agent.graph import _route_after_correct_sql

    assert _route_after_correct_sql({"sql_stopped_reason": None}) == "check_sql_safety"


def test_correct_sql_stop_still_routes_to_finalize():
    from app.agent.graph import _route_after_correct_sql

    assert _route_after_correct_sql({"sql_stopped_reason": "repeated_non_progress"}) == "finalize_sql_result"
```

- [ ] **Step 2: Update failure classifier test**

Append:

```python
from app.agent.nodes.classify_sql_failure import classify_sql_failure


def test_classify_sql_failure_keeps_sql_safety_error_retryable():
    state = {
        "sql_failure_class": "sql_safety_error",
        "sql_failure_detail": "only_select_allowed",
        "error": "only_select_allowed",
    }

    result = asyncio.run(classify_sql_failure(state, _Runtime()))

    assert result["sql_classifier_result"]["failure_class"] == "sql_safety_error"
    assert result["sql_classifier_result"]["retryable"] is True
```

- [ ] **Step 3: Modify graph wiring**

In `app/agent/graph.py`, import:

```python
from app.agent.nodes.check_sql_safety import check_sql_safety
```

Register:

```python
graph_builder.add_node("check_sql_safety", check_sql_safety)
```

Replace:

```python
graph_builder.add_edge("generate_sql", "validate_sql")
```

with:

```python
graph_builder.add_edge("generate_sql", "check_sql_safety")
graph_builder.add_conditional_edges(
    source="check_sql_safety",
    path=lambda state: "validate_sql"
    if state["sql_safety_result"]["is_safe"] is True
    else "classify_sql_failure",
    path_map={
        "validate_sql": "validate_sql",
        "classify_sql_failure": "classify_sql_failure",
    },
)
```

Also replace the existing repaired-SQL route:

```python
graph_builder.add_conditional_edges(
    source="correct_sql",
    path=lambda state: "finalize_sql_result"
    if state.get("sql_stopped_reason") is not None
    else "validate_sql",
    path_map={
        "finalize_sql_result": "finalize_sql_result",
        "validate_sql": "validate_sql",
    },
)
```

with a testable helper and route repaired SQL back through safety:

```python
def _route_after_correct_sql(state: DataAgentState) -> str:
    if state.get("sql_stopped_reason") is not None:
        return "finalize_sql_result"
    return "check_sql_safety"


graph_builder.add_conditional_edges(
    source="correct_sql",
    path=_route_after_correct_sql,
    path_map={
        "finalize_sql_result": "finalize_sql_result",
        "check_sql_safety": "check_sql_safety",
    },
)
```

This is mandatory: `check_sql_safety` is the fixed precondition before
`validate_sql` for every SQL candidate, including SQL produced by the repair
loop.

- [ ] **Step 4: Update classifier**

In `app/agent/nodes/classify_sql_failure.py`, ensure explicit safety errors are preserved:

```python
if state.get("sql_failure_class") == "sql_safety_error":
    classifier_result = SQLClassifierResult(
        failure_class="sql_safety_error",
        failure_message=state.get("sql_failure_detail") or state.get("error"),
        failure_location="sql_safety",
        retryable=True,
        classifier_summary="sql safety policy violation",
    )
```

Return this before generic classification. This short-circuit is required
because safety violations such as `only_select_allowed` or
`comments_not_allowed` are already policy-classified. If they fall through the
generic SQL error classifier, they can degrade into `unknown_error` and lose the
intended retry/finalization behavior.

- [ ] **Step 5: Run graph and classifier tests**

Run:

```bash
uv run pytest tests/agent/test_sql_safety.py tests/agent/test_sql_correction_chain.py::test_graph_imports_with_sql_safety_node tests/agent/test_sql_correction_chain.py::test_classify_sql_failure_keeps_sql_safety_error_retryable -q
uv run pytest tests/agent/test_sql_correction_chain.py::test_correct_sql_repair_routes_back_to_sql_safety tests/agent/test_sql_correction_chain.py::test_correct_sql_stop_still_routes_to_finalize -q
```

Expected: pass.

- [ ] **Step 6: Commit**

```bash
git add app/agent/graph.py app/agent/nodes/classify_sql_failure.py tests/agent/test_sql_correction_chain.py
git commit -m "feat: route sql through safety check"
```

---

## Task 5: Final Verification

**Files:**
- No required code changes.

- [ ] **Step 1: Run focused tests**

Run:

```bash
uv run pytest tests/agent/test_sql_safety.py tests/contracts/test_runtime_contracts.py::test_data_agent_state_has_sql_safety_fields -q
```

Expected: pass.

- [ ] **Step 2: Run SQL/retrieval regression tests**

Run:

```bash
uv run pytest tests/agent/test_sql_correction_chain.py tests/agent/test_retrieval_selection.py tests/agent/test_retrieval_selection_policy.py -q
```

Expected: pass.

- [ ] **Step 3: Compile changed modules**

Run:

```bash
uv run python -m py_compile app/agent/sql_safety_types.py app/agent/nodes/check_sql_safety.py app/agent/graph.py app/agent/nodes/classify_sql_failure.py app/conf/app_config.py
```

Expected: no output and exit code 0.

- [ ] **Step 4: Manual smoke**

Start backend if needed:

```bash
powershell -ExecutionPolicy Bypass -File scripts/start-dev.ps1 -BackendPort 8001 -FrontendPort 5174
```

Send a known query:

```powershell
Add-Type -AssemblyName System.Net.Http
$client = [System.Net.Http.HttpClient]::new()
$json = @{ query = '乐事薯片在华东的销售额是多少' } | ConvertTo-Json -Compress
$content = [System.Net.Http.StringContent]::new($json, [System.Text.Encoding]::UTF8, 'application/json')
$resp = $client.PostAsync('http://127.0.0.1:8001/api/query', $content).Result
$resp.StatusCode
$resp.Content.ReadAsStringAsync().Result
```

Expected: HTTP OK and a result event. Logs should show SQL safety check passed.

- [ ] **Step 5: Commit verification-only changes if any**

If no files changed during verification, do not create an empty commit.

---

## Implementation Notes

- `check_sql_safety` must not call the database.
- Policy failures should be state updates, not raised exceptions.
- Keep this phase deterministic. Do not call an LLM from safety policy.
- Prefer rejecting suspicious SQL over attempting clever normalization.
- `validate_sql` remains responsible for database syntax/execution feasibility.
- `check_sql_safety` is responsible for system policy.
- `check_sql_safety` should follow the existing node observability style:
  structured progress events through `runtime.stream_writer` plus concise
  `logger.info(...)` messages. No new observability subsystem is required in
  this phase.
- Unqualified columns that exist on more than one whitelisted table are rejected
  as `ambiguous_column:<name>` by design. This is stricter than SQL engines that
  can sometimes infer scope, but it keeps generated SQL explicit and auditable.
- LIMIT injection is intentionally simple in version 1. Aggregation queries may
  still receive a `LIMIT`; this is acceptable because it is harmless for common
  aggregate outputs and avoids a second class of special-case rewriting.
- `sqlglot.parse(...)` statement count is the only multi-statement source of
  truth. Do not add a separate semicolon-counting policy.
- Comment detection must ignore markers inside string literals and quoted
  identifiers before rejecting `--`, `#`, `/*`, or `*/`.
