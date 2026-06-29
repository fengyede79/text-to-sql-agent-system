# Phase 02 Refactor Guardrails Design

## Goal

Add the second-stage guardrails needed to protect the new boundaries introduced in the Query Runtime refactor.

This stage should make the refactored architecture easier to change safely by adding:

- lightweight boundary unit tests
- explicit contract and HTTP regression tests
- a clearer, smaller set of real-dependency smoke tests

The purpose of this phase is not to add new product behavior. Its purpose is to create a stable verification baseline for the later event-model, monitoring, and evaluation work.

## Context

Phase 1 completed the runtime and dependency-assembly refactor:

- `QueryRuntime` now owns query execution assembly
- `QueryService` is a thin SSE adapter over the runtime
- FastAPI dependencies now assemble `QueryRuntime` first and `QueryService` second
- `graph.py` is now a pure graph-definition module

Those boundaries are now cleaner, but they are still vulnerable to future drift unless we lock them with focused tests.

This phase should answer one question:

> How do we prove that the new boundaries remain stable while the project continues evolving?

## Non-Goals

This phase will not:

- redesign the runtime boundary again
- redesign the event schema yet
- build the full monitoring or evaluation layer
- expand real infrastructure tests into a heavy full-stack regression suite
- change the query workflow itself

## Recommended Approach

Use a mixed-guardrail strategy:

- use lightweight tests for unit and contract coverage
- use a small number of HTTP-level regressions for the public path
- keep real-dependency verification as smoke tests, not as the main regression mechanism

This preserves fast feedback while still keeping one foot in real infrastructure.

## Phase Structure

Phase 2 should be implemented as three tasks, in this order:

1. boundary unit tests
2. contract and HTTP regression tests
3. real-dependency smoke-test cleanup

The order matters:

- first lock internal boundaries
- then lock internal and external interfaces
- then clean up the real-environment smoke layer

## Task 1: Boundary Unit Tests

### Purpose

Protect the new internal boundaries introduced in Phase 1 so future refactors do not silently re-couple runtime, service, builder, and graph responsibilities.

### Scope

- `QueryRuntime`
- `QueryService`
- runtime builders
- runtime package exports

### Required coverage

#### `QueryRuntime`

Tests should verify:

- the incoming query is converted into `QueryInputState`
- `DataAgentContext` is assembled correctly
- an injected fake graph runner prevents real graph import/use
- the default graph runner is resolved lazily
- the lazily resolved graph runner is cached for reuse
- graph-runner exceptions propagate upward from the runtime boundary

#### `QueryService`

Tests should verify:

- runtime chunks are emitted as SSE lines
- immediate runtime failures become SSE error events
- failures that happen after one or more yielded chunks still produce the final error SSE event
- SSE serialization behavior remains stable with `ensure_ascii=False` and `default=str`

#### Runtime builders

Tests should verify:

- `build_query_runtime(...)` only assembles dependencies
- `build_query_service(...)` only wraps the runtime
- builder imports remain lightweight
- `app.runtime` exports remain lazy and do not drag in heavy imports too early

### Outcome

By the end of this task, the new architecture should have fast, local, Docker-free unit tests around every important Phase 1 boundary.

## Task 2: Contract And HTTP Regression Tests

### Purpose

Protect both the internal interface contracts and the public `/api/query` behavior so future structural changes cannot silently drift them.

### Scope

- `QueryInputState`
- `DataAgentContext`
- SSE response contract
- `/api/query`

### Required coverage

#### State contract

Tests should verify:

- `QueryInputState` remains the minimal graph-entry state
- no future change silently turns it back into a fake “full” `DataAgentState`

#### Context contract

Tests should verify:

- `DataAgentContext` still exposes the current graph-node dependency keys
- `embedding_client` remains protocol-based, not concrete-class-based
- key-name drift fails loudly

#### SSE contract

Tests should verify the minimal response contract for:

- `progress`
- `result`
- `error`

At minimum, these tests should lock:

- `text/event-stream`
- `data: ...\n\n` framing
- `error` payload includes `type` and `message`

#### HTTP regression

Tests should verify:

- `/api/query` accepts the expected request body
- the real `get_query_service` override path still works
- the route still returns SSE responses
- runtime/service failures are surfaced as SSE error events rather than silent structural regressions

### Outcome

By the end of this task, both the main internal contracts and the main API-facing path should have minimal, trustworthy regression coverage.

## Task 3: Real-Dependency Smoke-Test Cleanup

### Purpose

Convert the current collection of connectivity, repository, and integration tests into a clearer real-environment smoke-test layer.

This layer should answer:

> Is the real infrastructure still basically alive?

It should not become the primary regression mechanism.

### Scope

- `tests/connectivity/`
- `tests/repository/`
- `tests/integration/`
- related documentation for how and when to run them

### Required changes

#### Clarify test responsibilities

The three groups should have distinct roles:

- `connectivity/`
  - only checks service reachability
- `repository/`
  - only checks repository-level querying behavior
- `integration/`
  - only checks a small number of valuable multi-component flows

#### Clarify prerequisites

Each test group should clearly indicate whether it requires:

- Docker services
- built metadata indexes
- embedding service
- LLM API key

#### Reduce ambiguity

Tests in this layer should read as intentional smoke tests, not as one-off verification scripts.

#### Keep this layer small

Only a few real-environment flows should be retained as high-value smoke checks, such as:

- embedding connectivity
- Qdrant retrieval
- Elasticsearch retrieval
- one small retrieval integration path

### Outcome

By the end of this task, real-environment verification should be more understandable and easier to run selectively, without dominating day-to-day refactor feedback.

## What “Done” Looks Like For Phase 2

Phase 2 is complete when:

- the new boundaries from Phase 1 have dedicated unit coverage
- the key internal contracts are explicitly protected
- `/api/query` has minimal route-level regression protection
- real-dependency smoke tests are smaller, clearer, and better scoped

At that point, the codebase will have a much safer baseline for Phase 3 event-model work.

## Why This Phase Comes Before Event Model Work

Phase 3 will introduce changes around events, observability, and evaluation.

Without Phase 2, those changes would be hard to judge because failures could come from:

- broken runtime boundaries
- drifting contracts
- route-level regressions
- environment noise

Phase 2 reduces that ambiguity by giving us a layered verification baseline:

- unit failures mean a boundary broke
- contract failures mean an interface drifted
- HTTP failures mean the public entry path regressed
- smoke failures mean real infrastructure is unhealthy

## Open Decisions Resolved

- Phase 2 will prioritize internal correctness first, then public regressions, then real-environment cleanup.
- Unit and contract tests will be lightweight wherever possible.
- Real-dependency checks will remain smoke tests, not the main regression layer.
- This phase will not yet redesign the event model or add full monitoring infrastructure.
