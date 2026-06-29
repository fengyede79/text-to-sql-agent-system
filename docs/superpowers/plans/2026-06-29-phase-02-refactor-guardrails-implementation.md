# Phase 02 Refactor Guardrails Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:subagent-driven-development` (recommended) or `superpowers:executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add the missing second-stage guardrails for the Phase 1 runtime refactor without repeating test coverage that already landed during Phase 1.

**Important correction:** the original Phase 2 draft assumed many runtime/service/route checks were still missing. After reviewing the current codebase, that is no longer true. This updated plan focuses only on the real gaps:

- a few missing boundary-path tests
- explicit contract tests instead of only implicit coverage
- HTTP error regression coverage
- cleanup of the real-dependency smoke-test layer

**Architecture:** keep the layered verification model from the design doc, but treat Phase 1 tests as the baseline rather than re-implementing them. Phase 2 now becomes a targeted reinforcement pass:

1. fill the remaining unit gaps
2. make contracts explicit
3. clean the smoke layer so it reads as an intentional operational check

**Tech Stack:** Python 3.14, pytest, FastAPI TestClient, LangGraph, SQLAlchemy async sessions, Qdrant, Elasticsearch, PowerShell/uv

---

## Existing Coverage We Keep

These checks are already present and should be preserved, not rebuilt:

- `QueryRuntime` builds `QueryInputState`
- `QueryRuntime` builds `DataAgentContext`
- injected fake graph runner bypasses real graph loading
- default graph runner resolves lazily
- `EmbeddingClient` stays protocol-based
- builder imports stay lightweight
- `app.runtime` lazy export behavior exists
- `build_query_runtime(...)` assembles a runtime
- `build_query_service(...)` wraps a runtime
- `/api/query` happy-path SSE route works through dependency override
- immediate runtime failure becomes SSE `error` output

Phase 2 work should extend this baseline only where the current tests still leave room for drift.

---

## File Structure

### Create

- `tests/contracts/__init__.py`
  - marks the explicit contract-test package
- `tests/contracts/test_runtime_contracts.py`
  - locks the minimal runtime state contract, context key contract, and SSE payload contract
- `tests/api/test_query_route_errors.py`
  - locks `/api/query` error-path SSE behavior

### Modify

- `tests/runtime/test_query_runtime.py`
  - add the remaining runtime boundary tests that are still missing
- `tests/services/test_query_service.py`
  - add partial-stream failure coverage and serialization guardrails
- `tests/README.md`
  - rewrite the test-layer guide so unit, contract, HTTP, and smoke layers are clearly separated
- `tests/connectivity/test_embedding_service.py`
  - add a clear smoke-test docstring and prerequisite statement
- `tests/connectivity/test_es_service.py`
  - add a clear smoke-test docstring and prerequisite statement
- `tests/connectivity/test_qdrant_service.py`
  - add a clear smoke-test docstring and prerequisite statement
- `tests/repository/test_es_search.py`
  - add a clear smoke-test docstring and prerequisite statement
- `tests/repository/test_qdrant_search.py`
  - add a clear smoke-test docstring and prerequisite statement
- `tests/integration/test_embedding_retrieval.py`
  - add a clear smoke-test docstring and prerequisite statement
- `tests/integration/test_complete_recall_column.py`
  - add a clear smoke-test docstring and prerequisite statement

---

## Task 1: Fill The Remaining Boundary-Test Gaps

**Files:**
- Modify: `tests/runtime/test_query_runtime.py`
- Modify: `tests/services/test_query_service.py`

### Target

Do not rewrite existing happy-path coverage. Only add tests for behavior that can still drift today without failing CI.

- [ ] **Step 1: Add a runtime test for graph-runner exception propagation**

Extend `tests/runtime/test_query_runtime.py` with a fake graph runner whose `astream(...)` raises `RuntimeError("graph runner exploded")`.

Assert that:

- `QueryRuntime.stream(...)` does not swallow the exception
- the exact exception still reaches the caller

- [ ] **Step 2: Add a runtime test for cached default graph-runner reuse**

Extend `tests/runtime/test_query_runtime.py` with a test that:

- creates one `QueryRuntime` with no injected `graph_runner`
- patches `_default_graph_runner()` to return a fake runner
- calls `runtime.stream(...)` twice
- proves `_default_graph_runner()` is invoked exactly once
- proves the resolved runner is stored on `runtime.graph_runner`

This test closes the drift window between “lazy resolution exists” and “lazy resolution is cached”.

- [ ] **Step 3: Run the runtime boundary suite**

Run:

```bash
uv run pytest tests/runtime/test_query_runtime.py -q
```

Expected: PASS

- [ ] **Step 4: Add a service test for partial-stream failure**

Extend `tests/services/test_query_service.py` with a fake runtime that:

- yields one normal chunk
- then raises `RuntimeError("mid-stream boom")`

Assert that `QueryService.query(...)` emits:

- the already-produced SSE chunk first
- then a final SSE `error` event

This is the most important missing `QueryService` guardrail because it protects the “stream already started” failure path.

- [ ] **Step 5: Add a service test for serialization fallback stability**

Extend `tests/services/test_query_service.py` with a fake runtime that yields:

- a payload containing at least one non-JSON-native value
- a payload containing non-ASCII text

Assert that the emitted SSE line still reflects current behavior:

- uses `default=str`
- uses `ensure_ascii=False`
- remains framed as `data: ...\n\n`

- [ ] **Step 6: Run the service boundary suite**

Run:

```bash
uv run pytest tests/services/test_query_service.py -q
```

Expected: PASS

- [ ] **Step 7: Run the full boundary layer**

Run:

```bash
uv run pytest tests/runtime/test_query_runtime.py tests/services/test_query_service.py -q
```

Expected: PASS

- [ ] **Step 8: Commit the boundary-gap coverage**

```bash
git add tests/runtime/test_query_runtime.py tests/services/test_query_service.py
git commit -m "test: fill phase 2 boundary coverage gaps"
```

---

## Task 2: Make Contracts Explicit And Add HTTP Error Regressions

**Files:**
- Create: `tests/contracts/__init__.py`
- Create: `tests/contracts/test_runtime_contracts.py`
- Create: `tests/api/test_query_route_errors.py`

### Target

Phase 1 already gives us implicit safety through runtime and route tests. Phase 2 should add explicit contract tests so structural drift fails loudly and locally.

- [ ] **Step 1: Create the contract-test package**

Create `tests/contracts/__init__.py` with a short module docstring:

```python
"""Contract tests for runtime and API boundaries."""
```

- [ ] **Step 2: Add explicit `QueryInputState` contract coverage**

Create `tests/contracts/test_runtime_contracts.py` and add a test that locks:

- `QueryInputState` remains the graph-entry state
- its key set is exactly `{"query"}`

Do not assert fragile internal details beyond what the architecture actually cares about.

- [ ] **Step 3: Add explicit `DataAgentContext` key-contract coverage**

In the same file, add a test that locks the exact context key set:

- `column_qdrant_repository`
- `embedding_client`
- `metric_qdrant_repository`
- `value_es_repository`
- `meta_mysql_repository`
- `dw_mysql_repository`

This test should fail loudly if any dependency key is renamed, removed, or silently expanded.

- [ ] **Step 4: Add explicit protocol-contract coverage**

Add a test that proves `embedding_client` is still typed through the `EmbeddingClient` protocol boundary rather than a concrete implementation type.

This can inspect the annotation shape directly; it does not need to instantiate real infrastructure.

- [ ] **Step 5: Add explicit SSE contract coverage**

In `tests/contracts/test_runtime_contracts.py`, add lightweight tests that lock the minimal event contract for:

- `progress`
- `result`
- `error`

At minimum, assert:

- SSE payloads are framed as `data: ...\n\n`
- `error` events include both `type` and `message`
- current parsing assumptions remain valid for consumers

Use `QueryService` with fake runtimes for these checks so the tests stay fast and local.

- [ ] **Step 6: Add `/api/query` HTTP error regression coverage**

Create `tests/api/test_query_route_errors.py` with route-level tests that:

- override `get_query_service`
- return an SSE error payload from the fake service
- assert status code remains `200`
- assert `content-type` starts with `text/event-stream`
- assert the body stays correctly framed as SSE

If the route layer later changes in a way that breaks streaming semantics, this suite should catch it immediately.

- [ ] **Step 7: Run contract and HTTP error suites**

Run:

```bash
uv run pytest tests/contracts/test_runtime_contracts.py tests/api/test_query_route_errors.py -q
```

Expected: PASS

- [ ] **Step 8: Run the full public-boundary suite**

Run:

```bash
uv run pytest tests/contracts/test_runtime_contracts.py tests/api/test_query_route.py tests/api/test_query_route_errors.py -q
```

Expected: PASS

- [ ] **Step 9: Commit the explicit contracts**

```bash
git add tests/contracts/__init__.py tests/contracts/test_runtime_contracts.py tests/api/test_query_route_errors.py
git commit -m "test: add explicit runtime and route contracts"
```

---

## Task 3: Clean And Re-Scope The Real-Dependency Smoke Layer

**Files:**
- Modify: `tests/README.md`
- Modify: `tests/connectivity/test_embedding_service.py`
- Modify: `tests/connectivity/test_es_service.py`
- Modify: `tests/connectivity/test_qdrant_service.py`
- Modify: `tests/repository/test_es_search.py`
- Modify: `tests/repository/test_qdrant_search.py`
- Modify: `tests/integration/test_embedding_retrieval.py`
- Modify: `tests/integration/test_complete_recall_column.py`

### Target

These files are currently closer to manual verification scripts than first-class automated tests. In Phase 2 we are not turning them into a heavy regression suite; we are making their role explicit and reducing confusion.

- [ ] **Step 1: Rewrite `tests/README.md` around the four-layer model**

Update the test guide so it clearly explains:

- boundary unit tests
- contract tests
- HTTP regression tests
- real-dependency smoke tests

The README should also explain:

- which suites are expected in normal local refactor work
- which suites require live services or built indexes
- the commands currently used to run each layer

- [ ] **Step 2: Inspect the current smoke files before editing**

Read the existing headers and introductory comments in:

- `tests/connectivity/`
- `tests/repository/`
- `tests/integration/`

Use that scan to replace unclear or garbled commentary with deliberate smoke-test descriptions.

- [ ] **Step 3: Add explicit smoke-test docstrings to each module**

At the top of each smoke-test file, add a short docstring that states:

- what the file is checking
- which external prerequisites must be ready
- why it belongs to `connectivity`, `repository`, or `integration`

Keep the implementation behavior unchanged unless a small readability cleanup is required.

- [ ] **Step 4: Preserve script-style execution where appropriate**

Do not force-pytest-convert this layer during Phase 2 unless a file is already close to that shape.

For this phase, success means:

- readers understand these are smoke checks
- prerequisites are visible
- the layer no longer masquerades as the main regression mechanism

- [ ] **Step 5: Run a lightweight syntax pass over the smoke layer**

Run:

```bash
uv run python -m compileall tests/connectivity tests/repository tests/integration
```

Expected: PASS

- [ ] **Step 6: Run one representative smoke command per layer**

Run:

```bash
uv run python -m tests.connectivity.test_qdrant_service
uv run python -m tests.repository.test_qdrant_search
uv run python -m tests.integration.test_embedding_retrieval
```

Expected:

- if local services and indexes are ready, commands should succeed
- if they fail, record the failure as an environment prerequisite issue unless code clearly regressed

- [ ] **Step 7: Run the complete Phase 2 verification set**

Run:

```bash
uv run pytest tests/runtime/test_query_runtime.py tests/services/test_query_service.py tests/contracts/test_runtime_contracts.py tests/api/test_query_route.py tests/api/test_query_route_errors.py -q
uv run python -m compileall tests/connectivity tests/repository tests/integration
```

Expected:

- unit, contract, and HTTP suites PASS
- smoke files compile cleanly
- any live-service failures are attributable to environment readiness

- [ ] **Step 8: Commit the smoke-layer cleanup**

```bash
git add tests/README.md tests/connectivity/test_embedding_service.py tests/connectivity/test_es_service.py tests/connectivity/test_qdrant_service.py tests/repository/test_es_search.py tests/repository/test_qdrant_search.py tests/integration/test_embedding_retrieval.py tests/integration/test_complete_recall_column.py
git commit -m "test: clarify smoke layer responsibilities"
```

---

## Self-Review Notes

- This updated plan intentionally removes duplicated work from the original Phase 2 draft.
- Task 1 now focuses only on missing runtime/service boundary paths.
- Task 2 turns implicit assumptions into explicit contracts.
- Task 3 clarifies the smoke layer without prematurely over-engineering it.
- The goal of this phase is still safety, not product behavior change.
