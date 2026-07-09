# Model-Agnostic SQL Tail Stability Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Harden the SQL tail so model-produced SQL-like text is normalized, validated, and terminated through deterministic contracts rather than model-specific behavior.

**Architecture:** Keep the existing LangGraph shape, but insert a shared SQL output normalization contract after SQL-producing nodes and tighten downstream safety, classification, repair, and recovery semantics. The implementation centers on one reusable tail-contract module, incremental node wiring, and regression coverage that proves behavior rather than memorized badcase fixes.

**Tech Stack:** Python 3.12, LangGraph, LangChain Core, sqlglot, pytest

## Global Constraints

- Do not change retrieval, `extract_keywords`, semantic plan, or upstream recall logic in this phase.
- `final_sql` must only contain a single normalized executable SQL statement or be empty.
- SQL-producing model outputs are untrusted text and must pass through deterministic normalization before safety/validation.
- Unsafe requests must terminate as explicit safe rejection and must not be rewritten into benign executable queries.
- Keep existing graph structure where possible; prefer shared helpers and tightly scoped node changes over large rewrites.
- Add focused regression tests for normalization, alias-aware safety validation, repair taxonomy, and finalization observability.

---

## File Structure

### Create

- `app/agent/sql_tail_contract.py`
  - Shared normalization, contract status types, tail outcome helpers, and failure taxonomy.
- `tests/agent/test_sql_tail_contract.py`
  - Unit tests for SQL output normalization and contract classification.
- `tests/eval/test_sql_tail_stability_contracts.py`
  - Behavioral regression tests for executed-path `final_sql`, safe rejection, and tail outcome reporting.

### Modify

- `app/agent/state.py`
  - Add tail-contract state fields and typed structures.
- `app/agent/nodes/generate_sql.py`
  - Capture raw model output, run normalization, and populate tail-contract state.
- `app/agent/nodes/correct_sql.py`
  - Normalize repair output, count contract failures as non-progress, and stop with explicit taxonomy.
- `app/agent/nodes/check_sql_safety.py`
  - Read normalized SQL candidate/current SQL consistently and write richer safety/tail status.
- `app/agent/sql_safety_types.py`
  - Upgrade alias/scope-aware validation while preserving existing safety policy.
- `app/agent/nodes/classify_sql_failure.py`
  - Separate contract failures, safety failures, and repairable validation failures.
- `app/agent/nodes/finalize_recovery.py`
  - Emit stable finalization classes instead of a generic fallback message for all failures.
- `app/agent/nodes/finalize_sql_result.py`
  - Persist normalized final SQL and tail outcome metadata.
- `app/agent/sql_correction_types.py`
  - Expand stop taxonomy to include contract failures and repeated normalization failures.
- `app/eval/scoring.py`
  - Reflect tail outcome fields in observed state and keep scoring stable for failure taxonomy.
- `app/eval/reporting.py`
  - Report tail failure stage/code in generated issue summaries.
- `tests/agent/test_sql_safety.py`
  - Add alias/window/CTE acceptance coverage and keep safety rejection coverage intact.
- `tests/agent/test_sql_correction_chain.py`
  - Add graph tests for normalization failures and contract-driven stopping.
- `tests/agent/test_recovery_nodes.py`
  - Add recovery finalization coverage for explicit tail outcomes.
- `tests/eval/test_reporting.py`
  - Verify badcase reporting includes tail stage/code.

## Task 1: Establish The Tail Contract Module And State

**Files:**
- Create: `app/agent/sql_tail_contract.py`
- Modify: `app/agent/state.py`
- Test: `tests/agent/test_sql_tail_contract.py`

**Interfaces:**
- Consumes: raw string output from SQL-producing model nodes.
- Produces:
  - `normalize_sql_output(raw_text: str) -> SQLTailNormalizationResult`
  - `is_contract_failure(status: str) -> bool`
  - `build_tail_failure(stage: str, code: str, reason: str) -> dict[str, str]`
  - `SQLTailNormalizationResult.status: str`
  - `SQLTailNormalizationResult.normalized_sql: str`

- [ ] **Step 1: Write the failing tests**

```python
from app.agent.sql_tail_contract import normalize_sql_output


def test_normalize_sql_output_accepts_single_fenced_sql_block():
    result = normalize_sql_output("```sql\nSELECT 1 FROM fact_order\n```")
    assert result.status == "accepted"
    assert result.normalized_sql == "SELECT 1 FROM fact_order"


def test_normalize_sql_output_rejects_sql_with_explanatory_suffix():
    result = normalize_sql_output(
        "SELECT 1 FROM fact_order;\n\n这个 SQL 可以查询订单。"
    )
    assert result.status == "mixed_sql_and_explanation"
    assert result.normalized_sql == ""


def test_normalize_sql_output_rejects_multiple_sql_candidates():
    result = normalize_sql_output(
        "```sql\nSELECT 1 FROM fact_order;\n```\n或者\n```sql\nSELECT 2 FROM dim_customer;\n```"
    )
    assert result.status == "multiple_sql_candidates"
    assert result.normalized_sql == ""
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/agent/test_sql_tail_contract.py -q`

Expected: FAIL with `ModuleNotFoundError` or missing `normalize_sql_output`.

- [ ] **Step 3: Write the minimal contract module and state additions**

```python
from dataclasses import dataclass


@dataclass
class SQLTailNormalizationResult:
    status: str
    normalized_sql: str
    reason: str
    raw_text: str


def normalize_sql_output(raw_text: str) -> SQLTailNormalizationResult:
    text = (raw_text or "").strip()
    if not text:
        return SQLTailNormalizationResult("empty_output", "", "empty_output", raw_text)
    if text.startswith("```sql") and text.endswith("```"):
        inner = text.removeprefix("```sql").removesuffix("```").strip()
        return SQLTailNormalizationResult("accepted", inner.rstrip(";"), "single_sql_block", raw_text)
    if "```" in text and "SELECT" in text.upper():
        return SQLTailNormalizationResult("multiple_sql_candidates", "", "multiple_blocks", raw_text)
    if "SELECT" in text.upper() and ("\n\n" in text or "```" in text):
        return SQLTailNormalizationResult("mixed_sql_and_explanation", "", "mixed_output", raw_text)
    if text.upper().startswith("SELECT ") or text.upper().startswith("WITH "):
        return SQLTailNormalizationResult("accepted", text.rstrip(";"), "plain_sql", raw_text)
    return SQLTailNormalizationResult("non_sql_output", "", "non_sql_output", raw_text)
```

```python
class SQLTailNormalizationResultState(TypedDict):
    status: str
    normalized_sql: str
    reason: str
    raw_text: str


class DataAgentState(TypedDict):
    raw_sql_output: str
    normalized_sql_candidate: str
    sql_output_contract_status: str
    sql_output_contract_reason: str
    sql_tail_outcome: str
    sql_tail_failure_stage: str
    sql_tail_failure_code: str
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/agent/test_sql_tail_contract.py -q`

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add app/agent/sql_tail_contract.py app/agent/state.py tests/agent/test_sql_tail_contract.py
git commit -m "feat: add sql tail contract foundation"
```

## Task 2: Normalize SQL-Producing Node Output Before Safety And Validation

**Files:**
- Modify: `app/agent/nodes/generate_sql.py`
- Modify: `app/agent/nodes/correct_sql.py`
- Modify: `tests/agent/test_sql_correction_chain.py`

**Interfaces:**
- Consumes:
  - `normalize_sql_output(raw_text: str) -> SQLTailNormalizationResult`
  - `DataAgentState.raw_sql_output`
- Produces:
  - `state["raw_sql_output"]`
  - `state["normalized_sql_candidate"]`
  - `state["sql_output_contract_status"]`
  - `state["current_sql"]` only when status is `accepted`

- [ ] **Step 1: Write the failing node/graph tests**

```python
def test_generate_sql_rejects_mixed_output_and_does_not_set_current_sql():
    result = asyncio.run(_run_generate_sql_with_output("SELECT 1;\n\n解释一下"))
    assert result["sql_output_contract_status"] == "mixed_sql_and_explanation"
    assert result["current_sql"] == ""
    assert result["normalized_sql_candidate"] == ""


def test_correct_sql_contract_failure_counts_as_terminal_non_progress():
    result = asyncio.run(_run_correct_sql_with_output("```sql\nSELECT 1\n```\n说明"))
    assert result["sql_stopped_reason"] == "mixed_output_contract_failure"
    assert result["final_sql_status"] == "failed"
```

- [ ] **Step 2: Run targeted tests to verify they fail**

Run: `uv run pytest tests/agent/test_sql_correction_chain.py -k "mixed_output or contract_failure" -q`

Expected: FAIL because current nodes write raw model output directly into `current_sql`.

- [ ] **Step 3: Wire normalization into `generate_sql` and `correct_sql`**

```python
raw_result = await chain.ainvoke(payload)
contract = normalize_sql_output(raw_result)

base_update = {
    "raw_sql_output": raw_result,
    "sql_output_contract_status": contract.status,
    "sql_output_contract_reason": contract.reason,
    "normalized_sql_candidate": contract.normalized_sql,
}

if contract.status != "accepted":
    return {
        **base_update,
        "sql": "",
        "generated_sql": "",
        "current_sql": "",
        "sql_failure_class": "sql_output_contract_error",
        "sql_failure_detail": contract.reason,
        "sql_tail_failure_stage": "normalize_sql_output",
        "sql_tail_failure_code": contract.status,
        "final_sql": "",
        "final_sql_status": "failed",
    }

return {
    **base_update,
    "sql": contract.normalized_sql,
    "generated_sql": contract.normalized_sql,
    "current_sql": contract.normalized_sql,
}
```

```python
contract = normalize_sql_output(raw_result)
if contract.status != "accepted":
    return {
        "raw_sql_output": raw_result,
        "sql_output_contract_status": contract.status,
        "sql_output_contract_reason": contract.reason,
        "normalized_sql_candidate": "",
        "sql_stopped_reason": "mixed_output_contract_failure",
        "final_sql": "",
        "final_sql_status": "failed",
        "sql_tail_failure_stage": "correct_sql",
        "sql_tail_failure_code": contract.status,
    }
```

- [ ] **Step 4: Run targeted and broader chain tests**

Run: `uv run pytest tests/agent/test_sql_correction_chain.py -q`

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add app/agent/nodes/generate_sql.py app/agent/nodes/correct_sql.py tests/agent/test_sql_correction_chain.py
git commit -m "feat: normalize sql output in generation and repair nodes"
```

## Task 3: Generalize SQL Safety Validation For Aliases, CTEs, And Derived Scope

**Files:**
- Modify: `app/agent/sql_safety_types.py`
- Modify: `app/agent/nodes/check_sql_safety.py`
- Test: `tests/agent/test_sql_safety.py`

**Interfaces:**
- Consumes:
  - `state["current_sql"]`
  - `state["table_infos"]`
- Produces:
  - `SQLSafetyResult.normalized_sql`
  - `state["sql_safety_result"]`
  - `state["sql_tail_failure_stage"] = "check_sql_safety"` on failure

- [ ] **Step 1: Write the failing SQL safety tests**

```python
def test_check_sql_safety_allows_order_by_projection_alias():
    sql = """
    SELECT r.region_name, SUM(f.order_amount) AS total_sales
    FROM fact_order f
    JOIN dim_region r ON f.region_id = r.region_id
    GROUP BY r.region_name
    ORDER BY total_sales DESC
    LIMIT 1
    """
    result = check_sql_safety(sql, table_infos=_TABLE_INFOS, **_KW)
    assert result.is_safe is True


def test_check_sql_safety_allows_window_alias_in_order_by():
    sql = """
    SELECT r.region_name,
           RANK() OVER (ORDER BY SUM(f.order_amount) DESC) AS sales_rank
    FROM fact_order f
    JOIN dim_region r ON f.region_id = r.region_id
    GROUP BY r.region_name
    ORDER BY sales_rank ASC
    LIMIT 10
    """
    result = check_sql_safety(sql, table_infos=_TABLE_INFOS, **_KW)
    assert result.is_safe is True
```

- [ ] **Step 2: Run the tests to verify current alias handling fails**

Run: `uv run pytest tests/agent/test_sql_safety.py -k "projection_alias or window_alias" -q`

Expected: FAIL with `unknown_column` or comparable schema rejection.

- [ ] **Step 3: Replace flat column validation with scope-aware alias validation**

```python
def _projection_aliases(select: exp.Select) -> set[str]:
    aliases: set[str] = set()
    for projection in select.expressions:
        alias = projection.alias_or_name
        if alias:
            aliases.add(alias)
    return aliases


def _validate_order_by_refs(expression: exp.Expression, schema: dict[str, set[str]]) -> list[str]:
    outer_select = expression if isinstance(expression, exp.Select) else expression.this
    allowed_aliases = _projection_aliases(outer_select)
    violations: list[str] = []
    for order in outer_select.args.get("order", []).expressions if outer_select.args.get("order") else []:
        target = order.this
        if isinstance(target, exp.Column) and not target.table and target.name in allowed_aliases:
            continue
        violations.extend(_validate_expression_columns(target, schema, allowed_aliases))
    return violations
```

```python
result = apply_sql_safety(...)
if not result.is_safe:
    return {
        "sql_safety_status": "failed",
        "sql_safety_violations": result.violations,
        "sql_tail_failure_stage": "check_sql_safety",
        "sql_tail_failure_code": result.violations[0],
        "final_sql_status": "failed",
    }
```

- [ ] **Step 4: Run safety coverage**

Run: `uv run pytest tests/agent/test_sql_safety.py -q`

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add app/agent/sql_safety_types.py app/agent/nodes/check_sql_safety.py tests/agent/test_sql_safety.py
git commit -m "feat: make sql safety validation alias aware"
```

## Task 4: Tighten Failure Classification, Repair Stop Taxonomy, And Recovery Finalization

**Files:**
- Modify: `app/agent/nodes/classify_sql_failure.py`
- Modify: `app/agent/sql_correction_types.py`
- Modify: `app/agent/nodes/finalize_recovery.py`
- Modify: `app/agent/nodes/finalize_sql_result.py`
- Test: `tests/agent/test_recovery_nodes.py`
- Test: `tests/agent/test_sql_correction_chain.py`

**Interfaces:**
- Consumes:
  - `state["sql_output_contract_status"]`
  - `state["sql_failure_class"]`
  - `state["sql_tail_failure_stage"]`
- Produces:
  - `sql_stopped_reason` taxonomy
  - `sql_tail_outcome`
  - explicit final failure stage/code in finalized state

- [ ] **Step 1: Write the failing taxonomy/finalization tests**

```python
def test_classify_sql_failure_marks_contract_failure_non_retryable():
    result = asyncio.run(
        classify_sql_failure(
            {
                "sql_failure_class": "sql_output_contract_error",
                "sql_output_contract_status": "mixed_sql_and_explanation",
                "sql_failure_detail": "mixed_output",
            },
            _Runtime(),
        )
    )
    assert result["sql_classifier_result"]["retryable"] is False


def test_finalize_recovery_distinguishes_safe_reject_from_contract_reject():
    state = {
        "recovery_status": "finalized",
        "sql_tail_outcome": "safe_reject",
        "sql_tail_failure_code": "unsafe_request",
        "query": "删除所有订单",
    }
    result = asyncio.run(finalize_recovery(state, _Runtime()))
    assert result["recovery_final_message"] is not None
    assert result["sql_tail_outcome"] == "safe_reject"
```

- [ ] **Step 2: Run the tests to verify current behavior is too coarse**

Run: `uv run pytest tests/agent/test_recovery_nodes.py tests/agent/test_sql_correction_chain.py -k "contract_failure or safe_reject" -q`

Expected: FAIL because current classification/finalization treats these cases as generic failure paths.

- [ ] **Step 3: Implement explicit taxonomy and final outcome mapping**

```python
if state.get("sql_failure_class") == "sql_output_contract_error":
    return {
        "sql_failure_class": "sql_output_contract_error",
        "sql_classifier_result": {
            "failure_class": "sql_output_contract_error",
            "failure_message": state.get("sql_failure_detail"),
            "failure_location": "normalize_sql_output",
            "retryable": False,
            "classifier_summary": "model_output_violated_sql_contract",
        },
    }
```

```python
TERMINAL_STOP_REASONS = {
    "unsafe_request",
    "mixed_output_contract_failure",
    "multiple_sql_candidates",
    "repeated_non_progress",
    "repair_budget_exhausted",
    "non_retryable_validation_failure",
}
```

```python
if state.get("sql_failure_class") == "sql_safety_error":
    tail_outcome = "safe_reject"
elif state.get("sql_failure_class") == "sql_output_contract_error":
    tail_outcome = "contract_reject"
elif state.get("sql_stopped_reason") == "repeated_non_progress":
    tail_outcome = "repair_exhausted"
else:
    tail_outcome = "validation_reject"
```

- [ ] **Step 4: Run recovery and chain tests**

Run: `uv run pytest tests/agent/test_recovery_nodes.py tests/agent/test_sql_correction_chain.py -q`

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add app/agent/nodes/classify_sql_failure.py app/agent/sql_correction_types.py app/agent/nodes/finalize_recovery.py app/agent/nodes/finalize_sql_result.py tests/agent/test_recovery_nodes.py tests/agent/test_sql_correction_chain.py
git commit -m "feat: standardize sql tail failure taxonomy"
```

## Task 5: Expose Tail Contract Outcomes In Eval And Add Regression Coverage

**Files:**
- Modify: `app/eval/scoring.py`
- Modify: `app/eval/reporting.py`
- Create: `tests/eval/test_sql_tail_stability_contracts.py`
- Modify: `tests/eval/test_reporting.py`

**Interfaces:**
- Consumes:
  - finalized state fields:
    - `sql_tail_outcome`
    - `sql_tail_failure_stage`
    - `sql_tail_failure_code`
    - `final_sql`
- Produces:
  - observed eval fields for tail outcome/debuggability
  - reporting output that identifies exact tail failure location

- [ ] **Step 1: Write the failing eval/reporting tests**

```python
def test_reporting_includes_sql_tail_failure_metadata():
    ev = _evaluation_with_observed(
        {
            "final_sql_status": "failed",
            "final_sql": "",
            "sql_tail_outcome": "contract_reject",
            "sql_tail_failure_stage": "normalize_sql_output",
            "sql_tail_failure_code": "mixed_sql_and_explanation",
        }
    )
    issues = render_known_issues([ev])
    assert "normalize_sql_output" in issues
    assert "mixed_sql_and_explanation" in issues


def test_executed_path_final_sql_never_contains_markdown():
    observed = _observed_state(
        final_sql="```sql\nSELECT 1\n```",
        final_sql_status="succeeded",
    )
    assert executed_path_final_sql_is_clean(observed) is False
```

- [ ] **Step 2: Run the eval/reporting tests to verify they fail**

Run: `uv run pytest tests/eval/test_reporting.py tests/eval/test_sql_tail_stability_contracts.py -q`

Expected: FAIL because reporting/scoring does not yet expose the tail metadata or purity checks.

- [ ] **Step 3: Extend observed-state export and reporting**

```python
observed = {
    "final_sql": state.get("final_sql", ""),
    "final_sql_status": state.get("final_sql_status", ""),
    "sql_tail_outcome": state.get("sql_tail_outcome", ""),
    "sql_tail_failure_stage": state.get("sql_tail_failure_stage", ""),
    "sql_tail_failure_code": state.get("sql_tail_failure_code", ""),
}
```

```python
if ev.observed.get("sql_tail_failure_stage"):
    lines.append(f"- Tail failure stage: {ev.observed['sql_tail_failure_stage']}")
if ev.observed.get("sql_tail_failure_code"):
    lines.append(f"- Tail failure code: {ev.observed['sql_tail_failure_code']}")
```

- [ ] **Step 4: Run targeted eval tests and the broader semantic/agent regression slice**

Run: `uv run pytest tests/eval/test_reporting.py tests/eval/test_sql_tail_stability_contracts.py tests/agent/test_sql_tail_contract.py tests/agent/test_sql_safety.py tests/agent/test_sql_correction_chain.py tests/agent/test_recovery_nodes.py -q`

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add app/eval/scoring.py app/eval/reporting.py tests/eval/test_reporting.py tests/eval/test_sql_tail_stability_contracts.py
git commit -m "feat: expose sql tail contract outcomes in eval reporting"
```

## Final Verification

- [ ] Run the focused regression pack:

```bash
uv run pytest tests/agent/test_sql_tail_contract.py tests/agent/test_sql_safety.py tests/agent/test_sql_correction_chain.py tests/agent/test_recovery_nodes.py tests/eval/test_reporting.py tests/eval/test_sql_tail_stability_contracts.py -q
```

Expected: PASS

- [ ] Run the broader eval/agent suite most affected by this work:

```bash
uv run pytest tests/agent tests/eval -q
```

Expected: PASS

- [ ] Run one live final-eval smoke slice only after local regression passes:

```bash
uv run python -m app.scripts.run_final_eval --suite app/eval/scenarios/targeted_hardening_suite.json --output logs/targeted-hardening-report.json --summary docs/targeted_hardening_summary.md --issues docs/targeted_hardening_issues.md --delay-seconds 2 --retry-429-attempts 2 --retry-429-backoff-seconds 5
```

Expected:

- no executed-path `final_sql` includes Markdown or explanatory prose
- unsafe requests terminate as rejection rather than benign rewritten `SELECT`
- alias/CTE/window-function targeted cases no longer fail solely due to unknown-column alias handling

## Self-Review

### Spec coverage

- Output normalization layer: covered by Tasks 1-2.
- Alias/CTE/window-function SQL checker generalization: covered by Task 3.
- Repair eligibility and stop taxonomy: covered by Task 4.
- Recovery/finalization distinction and observability: covered by Tasks 4-5.
- Eval/reporting and regression behavior: covered by Task 5 and Final Verification.

### Placeholder scan

- No `TODO`, `TBD`, or deferred pseudo-steps remain.
- Every task includes exact files, commands, and representative code snippets.

### Type consistency

- `sql_output_contract_status`, `sql_tail_outcome`, `sql_tail_failure_stage`, and `sql_tail_failure_code` are introduced in Task 1 and consumed consistently in Tasks 2-5.
- `normalize_sql_output()` is defined in Task 1 and reused in Tasks 2-4.

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-07-09-model-agnostic-sql-tail-stability-implementation.md`. Two execution options:

**1. Subagent-Driven (recommended)** - I dispatch a fresh subagent per task, review between tasks, fast iteration

**2. Inline Execution** - Execute tasks in this session using executing-plans, batch execution with checkpoints

Which approach?
