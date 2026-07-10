# Semantic Plan V1.1 Runtime Shadow Observer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Wire Semantic Plan V1.1 into the live query runtime as a disabled-by-default shadow observer that records JSONL evidence without changing retrieval, SQL generation, graph routing, safety, or user-visible responses.

**Architecture:** Add a small observer interface around the existing `app.semantic_plan.shadow` runner. Inject it into `QueryRuntime` through builders/dependencies, call it fail-soft after preflight, and keep the default implementation disabled.

**Tech Stack:** Python, pytest, Pydantic config dataclasses, existing `QueryRuntime`, existing `app.semantic_plan.shadow` modules, JSONL files.

## Global Constraints

- Do not replace `extract_keywords`.
- Do not change SQL generation prompts.
- Do not change query graph routing.
- Do not change safety policy.
- Do not send shadow output to users.
- Do not use SemanticPlan output for production decisions.
- Default config must keep runtime shadow disabled.
- All observer exceptions must be contained and must not fail `QueryRuntime.stream()`.
- Large model artifacts must remain local and must not be committed.

---

## File Structure

### Create

- `app/semantic_plan/shadow/runtime_observer.py`
  - Runtime observer protocol and disabled/file-backed implementations.
- `tests/semantic_plan/test_shadow_runtime_observer.py`
  - Unit tests for disabled, fixture, file logging, and exception containment.

### Modify

- `app/conf/app_config.py`
  - Add `SemanticPlanShadowConfig`.
- `conf/app_config.yaml`
  - Add disabled default config block.
- `app/runtime/query_runtime.py`
  - Accept optional `shadow_observer`; call it fail-soft after preflight.
- `app/runtime/builders.py`
  - Build and pass default disabled observer.
- `app/api/dependencies.py`
  - No behavior change expected; verify builder signature still matches.
- `tests/runtime/test_query_runtime.py`
  - Add regression tests proving observer cannot affect main runtime.
- `tests/runtime/test_builders.py`
  - Update builder test if constructor signature assertions change.

---

## Task 1: Add Shadow Config Contract

**Files:**
- Modify: `app/conf/app_config.py`
- Modify: `conf/app_config.yaml`
- Test: existing config import tests or `uv run pytest tests/runtime/test_builders.py -q`

**Interfaces:**
- Produces: `SemanticPlanShadowConfig`
- Consumed later by: runtime observer builder

- [ ] **Step 1: Write failing test**

Add a test that imports `app_config` and asserts:

```python
assert app_config.semantic_plan_shadow.enabled is False
assert app_config.semantic_plan_shadow.run_name == "semantic-plan-sft-v1-1"
assert app_config.semantic_plan_shadow.mode == "disabled"
```

- [ ] **Step 2: Run test and verify failure**

Run:

```powershell
uv run pytest tests/runtime/test_builders.py -q
```

Expected: failure because `semantic_plan_shadow` is not yet defined.

- [ ] **Step 3: Implement config dataclass**

Add to `app/conf/app_config.py`:

```python
@dataclass
class SemanticPlanShadowConfig:
    enabled: bool = False
    run_name: str = "semantic-plan-sft-v1-1"
    output_dir: str = "training/semantic_plan/artifacts/shadow/runtime"
    mode: str = "disabled"
    timeout_ms: int = 3000
```

Add field to root config:

```python
semantic_plan_shadow: SemanticPlanShadowConfig
```

- [ ] **Step 4: Add YAML defaults**

Add to `conf/app_config.yaml`:

```yaml
semantic_plan_shadow:
  enabled: false
  run_name: semantic-plan-sft-v1-1
  output_dir: training/semantic_plan/artifacts/shadow/runtime
  mode: disabled
  timeout_ms: 3000
```

- [ ] **Step 5: Verify**

Run:

```powershell
uv run pytest tests/runtime/test_builders.py -q
```

Expected: pass.

---

## Task 2: Add Runtime Observer Unit

**Files:**
- Create: `app/semantic_plan/shadow/runtime_observer.py`
- Test: `tests/semantic_plan/test_shadow_runtime_observer.py`

**Interfaces:**
- Produces:
  - `RuntimeShadowMetadata`
  - `ShadowRuntimeObserver`
  - `DisabledShadowRuntimeObserver`
  - `FileShadowRuntimeObserver`

- [ ] **Step 1: Write failing tests**

Create tests for:

```python
async def test_disabled_runtime_observer_writes_nothing(tmp_path): ...
async def test_file_runtime_observer_writes_shadow_record(tmp_path): ...
async def test_file_runtime_observer_contains_runner_exception(tmp_path): ...
```

Expected behavior:

- disabled observer creates no file.
- file observer appends one JSONL record.
- runner exception is captured in `observer_error`.

- [ ] **Step 2: Run tests and verify failure**

Run:

```powershell
uv run pytest tests/semantic_plan/test_shadow_runtime_observer.py -q
```

Expected: import failure.

- [ ] **Step 3: Implement observer**

Implementation rules:

```python
class DisabledShadowRuntimeObserver:
    async def observe(self, *, query_id: str, query: str, metadata: dict) -> None:
        return None
```

`FileShadowRuntimeObserver` must:

1. call `SemanticPlanShadowRunner.run(query_id=query_id, input_text=query)`;
2. wrap the result with preflight metadata;
3. append JSONL under `output_dir / run_name / runtime_shadow_<date>.jsonl`;
4. catch all exceptions and write a record with `observer_error`;
5. never raise.

- [ ] **Step 4: Verify**

Run:

```powershell
uv run pytest tests/semantic_plan/test_shadow_runtime_observer.py tests/semantic_plan/test_shadow_runner.py -q
```

Expected: pass.

- [ ] **Step 5: Commit**

```powershell
git add app/semantic_plan/shadow/runtime_observer.py tests/semantic_plan/test_shadow_runtime_observer.py
git commit -m "feat: add semantic plan runtime shadow observer"
```

---

## Task 3: Inject Observer Into QueryRuntime Without Behavior Change

**Files:**
- Modify: `app/runtime/query_runtime.py`
- Test: `tests/runtime/test_query_runtime.py`

**Interfaces:**
- Consumes: `ShadowRuntimeObserver`
- Produces: optional `shadow_observer` constructor dependency

- [ ] **Step 1: Write failing tests**

Add tests proving:

```python
def test_query_runtime_calls_shadow_observer_after_preflight_for_run_query(): ...
def test_query_runtime_shadow_observer_exception_does_not_fail_stream(): ...
def test_query_runtime_calls_shadow_observer_for_preflight_direct_message_without_graph(): ...
```

Assertions:

- graph call count remains unchanged.
- stream events remain unchanged.
- observer call receives query and preflight metadata.
- observer exception does not raise to caller.

- [ ] **Step 2: Run tests and verify failure**

Run:

```powershell
uv run pytest tests/runtime/test_query_runtime.py -q
```

Expected: failure because `QueryRuntime` does not accept or call observer yet.

- [ ] **Step 3: Modify constructor**

Add optional constructor arg:

```python
shadow_observer: ShadowRuntimeObserver | None = None
```

Store:

```python
self.shadow_observer = shadow_observer
```

- [ ] **Step 4: Call observer after preflight**

After preflight logging, call:

```python
await self._observe_shadow(query=query, preflight_decision=preflight_decision)
```

Helper must catch all exceptions:

```python
async def _observe_shadow(self, *, query: str, preflight_decision: dict) -> None:
    if self.shadow_observer is None:
        return
    try:
        await self.shadow_observer.observe(
            query_id=self._build_shadow_query_id(query),
            query=query,
            metadata={
                "preflight_action": preflight_decision["action"],
                "preflight_intent": preflight_decision["intent"],
                "preflight_confidence": preflight_decision["confidence"],
                "preflight_reason": preflight_decision["reason"],
            },
        )
    except Exception as exc:
        logger.bind(
            layer="runtime",
            action="semantic_plan_shadow_observer_failed",
            query_text=query,
            status="error",
            error_message=str(exc),
        ).warning("semantic plan shadow observer failed")
```

The query id can initially be deterministic enough for logs:

```python
f"runtime-{int(perf_counter() * 1000000)}"
```

- [ ] **Step 5: Verify**

Run:

```powershell
uv run pytest tests/runtime/test_query_runtime.py -q
```

Expected: pass.

---

## Task 4: Wire Builder With Disabled Default

**Files:**
- Modify: `app/runtime/builders.py`
- Modify: `tests/runtime/test_builders.py`

**Interfaces:**
- Produces: default disabled observer wiring

- [ ] **Step 1: Write failing builder test**

Assert that `build_query_runtime(...)` returns a runtime with a disabled observer or `None` according to the final implementation choice.

Recommended default:

```python
assert runtime.shadow_observer is not None
assert type(runtime.shadow_observer).__name__ == "DisabledShadowRuntimeObserver"
```

- [ ] **Step 2: Implement builder**

In `build_query_runtime`, import and pass:

```python
from app.semantic_plan.shadow.runtime_observer import DisabledShadowRuntimeObserver
```

Then:

```python
shadow_observer=DisabledShadowRuntimeObserver()
```

- [ ] **Step 3: Verify**

Run:

```powershell
uv run pytest tests/runtime/test_builders.py tests/runtime/test_query_runtime.py -q
```

Expected: pass.

---

## Task 5: Add Enabled Fixture Wiring For Local Validation

**Files:**
- Modify: `app/runtime/builders.py`
- Test: `tests/runtime/test_builders.py`

**Interfaces:**
- Consumes: `app_config.semantic_plan_shadow`
- Produces: mode-based observer construction

- [ ] **Step 1: Add tests**

Test these modes:

```text
enabled=false -> DisabledShadowRuntimeObserver
enabled=true, mode=fixture -> FileShadowRuntimeObserver with FixtureShadowBackend
enabled=true, mode=disabled -> DisabledShadowRuntimeObserver
enabled=true, mode=model -> RuntimeError or DisabledShadowRuntimeObserver until model backend is approved
```

Do not load PyTorch in this task.

- [ ] **Step 2: Implement private builder helper**

Add:

```python
def build_semantic_plan_shadow_observer(config) -> ShadowRuntimeObserver:
    ...
```

`fixture` mode may use a minimal valid SemanticPlan fixture so runtime wiring can be tested without GPU.

- [ ] **Step 3: Verify**

Run:

```powershell
uv run pytest tests/runtime/test_builders.py tests/semantic_plan/test_shadow_runtime_observer.py -q
```

Expected: pass.

---

## Task 6: Full Verification

**Files:**
- No new files expected.

- [ ] **Step 1: Run focused tests**

```powershell
uv run pytest tests/semantic_plan/test_shadow_types.py tests/semantic_plan/test_shadow_runner.py tests/semantic_plan/test_shadow_logging.py tests/semantic_plan/test_shadow_replay.py tests/semantic_plan/test_shadow_runtime_observer.py -q
```

Expected: all pass.

- [ ] **Step 2: Run runtime tests**

```powershell
uv run pytest tests/runtime/test_query_runtime.py tests/runtime/test_builders.py tests/services/test_query_service.py tests/api/test_query_route.py -q
```

Expected: all pass.

- [ ] **Step 3: Run full test suite**

```powershell
uv run pytest -q
```

Expected: all pass.

- [ ] **Step 4: Commit implementation**

```powershell
git add app/conf/app_config.py conf/app_config.yaml app/semantic_plan/shadow/runtime_observer.py app/runtime/query_runtime.py app/runtime/builders.py tests/semantic_plan/test_shadow_runtime_observer.py tests/runtime/test_query_runtime.py tests/runtime/test_builders.py
git commit -m "feat: wire semantic plan runtime shadow observer"
```

Do not stage training artifacts, model archives, adapters, or generated shadow logs.

---

## Acceptance Criteria

1. With default config, runtime behavior is unchanged.
2. Shadow observer can be enabled in fixture mode and writes JSONL records.
3. Observer failures never fail the query stream.
4. Main graph execution count is unchanged for `run_query`.
5. Clarification/direct-message preflight paths still skip graph and complete.
6. Full pytest passes.
7. No cloud artifacts or generated logs are committed.

## Execution Gate

This plan is not approved for implementation by being written.

Implementation requires a separate explicit approval to execute this plan.
