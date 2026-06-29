# Phase 01 Query Runtime Refactor Design

## Goal

Refactor the query execution entry path so the project keeps its current external behavior while gaining a cleaner internal runtime boundary.

The first-stage outcome should:

- keep the existing `POST /api/query` API behavior intact
- keep the current LangGraph query flow intact
- move query runtime assembly out of FastAPI dependency wiring and out of `QueryService`
- introduce a dedicated `QueryRuntime` as the execution boundary for one query run
- make later work on tests, monitoring, and evaluation easier without requiring those features in this stage

## Context

The current query path is functionally correct, but its assembly responsibilities are split across multiple layers:

- [app/api/lifespan.py](/E:/agent/my%20agent/app/api/lifespan.py:1) initializes and closes client managers
- [app/api/dependencies.py](/E:/agent/my%20agent/app/api/dependencies.py:1) builds sessions, repositories, clients, and `QueryService`
- [app/services/query_service.py](/E:/agent/my%20agent/app/services/query_service.py:1) constructs `DataAgentState`, `DataAgentContext`, and directly runs `graph.astream(...)`
- [app/agent/graph.py](/E:/agent/my%20agent/app/agent/graph.py:1) defines the graph but also contains direct runtime-oriented imports and a local debug entrypoint

This creates three concrete problems for the next phase of project evolution:

1. FastAPI dependency wiring knows too much about the query domain's concrete parts.
2. `QueryService` is both an application service and a runtime assembler.
3. The query flow is difficult to reuse from non-HTTP entrypoints such as tests, scripts, evaluation runners, or future background jobs.

## Non-Goals

This refactor will not:

- redesign the LangGraph node sequence
- change repository implementations
- change MySQL, Elasticsearch, or Qdrant schemas
- introduce a full IoC container
- redesign the SSE protocol yet
- add broad monitoring, tracing, or evaluation features yet

## Recommended Approach

Use a mixed evolution approach:

- keep FastAPI `Depends`
- reduce `Depends` to high-level object provision
- introduce a dedicated `QueryRuntime`
- centralize query runtime assembly in a small runtime-builder layer

This preserves compatibility while still creating a real architectural boundary.

## Before and After

### Current shape

```text
FastAPI Router
  -> Depends
    -> sessions
    -> clients
    -> repositories
  -> QueryService
    -> DataAgentState
    -> DataAgentContext
    -> graph.astream(...)
```

### Target shape

```text
FastAPI Router
  -> Depends
    -> QueryService
      -> QueryRuntime
        -> DataAgentState factory
        -> DataAgentContext factory
        -> graph runner

lifespan
  -> init/close managers

runtime builder
  -> repositories
  -> clients
  -> QueryRuntime
```

## Core Design

### 1. `QueryRuntime` becomes the query execution boundary

`QueryRuntime` should own the concrete dependencies required for one query execution flow:

- `MetaMySQLRepository`
- `DWMySQLRepository`
- `ColumnQdrantRepository`
- `MetricQdrantRepository`
- `ValueESRepository`
- `EmbeddingClientManager`

Its responsibilities should be:

- create the initial `DataAgentState`
- build `DataAgentContext`
- execute the compiled graph
- expose a stable internal execution API, such as `stream(query: str)`

`QueryRuntime` should not know about FastAPI request objects or `StreamingResponse`.

### 2. `QueryService` stays, but becomes thin and intentional

`QueryService` should remain the application-facing query use-case service.

Its responsibilities should be:

- accept the application input (`query: str`)
- call `QueryRuntime`
- adapt runtime output into the current API-facing stream format

This keeps an application-layer seam in place for later responsibilities such as:

- query-level policies
- audit hooks
- session behavior
- retries or fallbacks
- post-processing

### 3. FastAPI `Depends` remains, but only for high-level provision

FastAPI `Depends` is not the problem by itself. The current issue is that `Depends` exposes too many low-level query parts directly into the request path.

After the refactor:

- low-level repository providers may still exist internally
- the route-level dependency chain should resolve a `QueryService`, not a bag of concrete query parts
- query runtime assembly should move behind dedicated builder functions

This keeps HTTP integration simple while unbinding the query use case from HTTP-specific wiring.

### 4. Graph definition is separated from runtime concerns

[app/agent/graph.py](/E:/agent/my%20agent/app/agent/graph.py:1) should become a pure graph-definition module.

This means:

- keep node and edge definitions there
- keep graph compilation there
- remove local debug-execution scaffolding from that module
- avoid letting the graph module own runtime assembly knowledge

The goal is that `graph.py` answers only one question: "What is the query workflow?"

## Suggested Module Changes

### Keep

- [app/api/lifespan.py](/E:/agent/my%20agent/app/api/lifespan.py:1)
- [app/api/routers/query_router.py](/E:/agent/my%20agent/app/api/routers/query_router.py:1)
- [app/services/query_service.py](/E:/agent/my%20agent/app/services/query_service.py:1)
- existing repository modules
- existing client-manager modules
- existing graph nodes and state/context models

### Add

- `app/runtime/__init__.py`
- `app/runtime/query_runtime.py`
  - owns query execution assembly and graph execution
- `app/runtime/builders.py`
  - creates repositories and `QueryRuntime` from already initialized managers and sessions

### Update

- [app/api/dependencies.py](/E:/agent/my%20agent/app/api/dependencies.py:1)
  - shift from direct low-level query assembly toward `QueryRuntime` and `QueryService` provision
- [app/services/query_service.py](/E:/agent/my%20agent/app/services/query_service.py:1)
  - remove direct construction of `DataAgentContext`
  - remove direct graph execution
  - depend on `QueryRuntime`
- [app/agent/graph.py](/E:/agent/my%20agent/app/agent/graph.py:1)
  - remove runtime-oriented debug logic

## Runtime Assembly Rules

The assembly path after refactor should work like this:

1. `lifespan` initializes client managers once at app startup.
2. dependency functions open request-scoped database sessions.
3. runtime builder functions create repositories from those sessions and from initialized shared clients.
4. runtime builder functions create one `QueryRuntime`.
5. dependency wiring creates one `QueryService` from `QueryRuntime`.
6. the route calls `QueryService.query(...)`.

This preserves current resource lifecycles while moving query-specific assembly into one explicit place.

## Error Handling

This stage should preserve the current external error shape for streaming responses.

Internally:

- `QueryRuntime` should be the layer that catches graph-execution exceptions if they are query-execution concerns
- `QueryService` should remain responsible for converting those failures into the current SSE-compatible outward form

This keeps the API stable while creating a better seam for future structured event handling.

## Testing Strategy For This Stage

This design does not require broad new tests before refactoring begins, but the implementation should leave clean seams for the next stage.

At minimum, the refactor should make it easier to add:

- `QueryRuntime` unit tests with fake repositories/clients
- `QueryService` tests with a fake runtime
- one HTTP-level regression test for `/api/query`

The implementation should avoid introducing new tight coupling that would block those tests later.

## Migration Plan

### Step 1. Introduce runtime layer

Add `app/runtime/query_runtime.py` and move state/context creation plus graph execution there.

### Step 2. Introduce runtime builders

Add builder helpers that assemble repositories and the runtime from existing managers and sessions.

### Step 3. Thin `QueryService`

Refactor `QueryService` so it depends on `QueryRuntime` instead of individual repositories and clients.

### Step 4. Simplify FastAPI dependencies

Refactor `app/api/dependencies.py` so route-facing provisioning resolves `QueryService` through the runtime-builder path.

### Step 5. Clean graph module

Remove local runtime/debug execution logic from `app/agent/graph.py`.

### Step 6. Verify compatibility

Confirm that:

- `/api/query` still streams correctly
- current frontend usage still works
- startup and shutdown behavior still work

## Verification

Implementation verification for this stage should prove:

1. backend imports still succeed
2. `QueryService` no longer assembles `DataAgentContext` directly
3. `QueryRuntime` is the only layer that prepares graph execution context
4. FastAPI route behavior for `/api/query` remains unchanged from the client point of view
5. graph definition remains usable without HTTP wiring

## Open Decisions Resolved

- Keep FastAPI `Depends`, but reduce it to high-level provisioning.
- Introduce `QueryRuntime` as the first explicit runtime boundary.
- Keep `QueryService` as the application-layer use-case entry.
- Do not adopt a full dependency-injection container in this stage.
- Do not redesign events, monitoring, or evaluation in this stage.
