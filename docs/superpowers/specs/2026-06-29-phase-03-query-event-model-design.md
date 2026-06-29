# Phase 03 Query Event Model Design

## Goal

Define the first stable event model for the query pipeline after the Phase 1 boundary refactor and Phase 2 guardrail work.

This phase introduces one shared event protocol across:

- `QueryRuntime`
- `QueryService`
- `/api/query`

The purpose of this phase is to make query execution outputs structurally stable before we add monitoring, replay, and evaluation concerns.

## Context

Phase 1 separated execution responsibilities:

- `QueryRuntime` now owns query execution assembly
- `QueryService` is a thin SSE adapter
- `/api/query` exposes the streaming entry path

Phase 2 then protected those boundaries with:

- runtime and service boundary tests
- explicit state/context/SSE contracts
- cleaner real-dependency smoke-test responsibilities

At this point, the codebase has stable execution boundaries, but it still does not have a stable event language. Graph nodes still emit loosely shaped dictionaries through LangGraph's `stream_writer`, and `QueryRuntime` currently forwards those chunks upward without normalization. That makes later work harder because:

- consumers cannot rely on one durable event shape
- service and route behavior are stable, but event semantics are not yet formalized
- monitoring and evaluation work would otherwise attach to ad hoc payloads

## Problem Statement

We need one event model that answers:

- what shape every query event must follow
- which base event types exist today
- which layer owns event meaning versus transport formatting

Without this phase, future work around observability and evaluation would likely reintroduce coupling by smuggling extra fields directly into runtime chunks or SSE payloads.

## Non-Goals

This phase will not:

- redesign runtime boundaries again
- add monitoring fields such as trace IDs, latency summaries, or metrics tags
- add evaluation-specific payloads yet
- redesign the query workflow itself
- introduce a heavy event bus or queueing system
- force a new frontend consumer architecture

## Design Summary

Adopt a standard event-envelope model shared across the entire query stream path.

Every event will have:

- a stable outer envelope
- one explicit event `type`
- one `payload` object for type-specific data

This gives us one common protocol now while still leaving room for later monitoring and evaluation extensions.

## Chosen Approach

We considered three shapes:

1. thin envelope
2. standard envelope
3. strong governance envelope

The chosen approach is **standard envelope**.

Why:

- thinner than a fully governed observability schema
- more future-proof than a `type + payload` only shape
- keeps later monitoring and evaluation work additive rather than disruptive

## Event Envelope

All events emitted by the query path should share this outer structure:

```json
{
  "event_id": "uuid-or-stable-id",
  "type": "progress | result | error | completed",
  "source": "query_runtime",
  "timestamp": "2026-06-29T12:34:56Z",
  "payload": {}
}
```

### Field Semantics

#### `event_id`

- uniquely identifies one emitted event
- supports future debugging, deduplication, and replay tooling

#### `type`

- declares the semantic event category
- is the primary consumer dispatch field

#### `source`

- identifies where the event came from
- for Phase 3, this can stay simple and start with runtime-originated values such as `query_runtime`
- later phases may extend this to more detailed producer identities

#### `timestamp`

- records event emission time in a stable machine-readable format
- supports ordering, inspection, and later observability work

#### `payload`

- holds all event-specific data
- prevents top-level field sprawl
- lets future event types evolve without reshaping the whole protocol

## Base Event Types

Phase 3 should introduce four baseline event types only:

- `progress`
- `result`
- `error`
- `completed`

This is intentionally small. The goal is to stabilize the protocol shape first, not to model every possible intermediate state yet.

### `progress`

Purpose: report that the query pipeline is actively advancing through a meaningful step.

Example:

```json
{
  "event_id": "...",
  "type": "progress",
  "source": "query_runtime",
  "timestamp": "...",
  "payload": {
    "step": "retrieve_columns",
    "status": "running",
    "message": "retrieving candidate columns"
  }
}
```

Required payload fields:

- `step`
- `status`

Optional payload fields:

- `message`

Why:

- `step` gives consumers a stable programmatic checkpoint
- `status` preserves the current node-level lifecycle (`running`, `success`, `error`)
- optional `message` leaves room for richer human-readable feedback without forcing a graph-wide node rewrite in this phase

### `result`

Purpose: carry meaningful business output produced by the query pipeline.

Example:

```json
{
  "event_id": "...",
  "type": "result",
  "source": "query_runtime",
  "timestamp": "...",
  "payload": {
    "data": {}
  }
}
```

Required payload fields:

- `data`

Why:

- Phase 3 should not over-specialize result structure yet
- the protocol only needs to guarantee where result content lives
- later phases can refine the internal shape of `data` without changing the outer event model

### `error`

Purpose: explicitly indicate that the stream is ending in failure.

Example:

```json
{
  "event_id": "...",
  "type": "error",
  "source": "query_runtime",
  "timestamp": "...",
  "payload": {
    "message": "mid-stream boom"
  }
}
```

Required payload fields:

- `message`

Why:

- current consumers need a stable human-readable failure description
- this keeps the error contract light until we are ready to introduce formal classifications or codes

### `completed`

Purpose: explicitly indicate successful end-of-stream.

Example:

```json
{
  "event_id": "...",
  "type": "completed",
  "source": "query_runtime",
  "timestamp": "...",
  "payload": {}
}
```

Required payload fields:

- none

Why:

- cleanly separates successful completion from abrupt stream exhaustion
- gives downstream consumers a stable terminal success signal
- makes later state machines and monitoring easier to reason about

## Responsibility Boundaries

### `QueryRuntime`

`QueryRuntime` becomes the source of event semantics.

It should:

- normalize raw graph chunks into standard event-envelope objects
- decide when `progress`, `result`, `error`, and `completed` are produced
- keep event meaning close to the execution flow

It should not:

- know about SSE formatting
- know about HTTP transport concerns
- emit preformatted event strings

This phase explicitly assigns `loose dict -> EventEnvelope` conversion to `QueryRuntime`.

That choice is deliberate:

- graph nodes are already emitting useful raw chunk semantics today
- moving normalization into runtime keeps Phase 3 focused on protocol unification
- it avoids a broad node-by-node rewrite before the event contract is proven stable

Graph nodes therefore remain unchanged in this phase. They continue to emit raw progress and result chunks, while `QueryRuntime` becomes the normalization boundary.

### `QueryService`

`QueryService` remains the transport adapter.

It should:

- accept standard event objects from `QueryRuntime`
- serialize them into JSON
- wrap them as SSE frames using `data: ...\n\n`

It should not:

- invent new event semantics
- reshape payload meaning
- become the source of business-state transitions

### `/api/query`

The route remains the HTTP streaming entry point.

It should:

- expose the streaming response
- preserve SSE transport behavior
- delegate event production to lower layers

It should not:

- construct query events
- reinterpret runtime event meaning
- become a second event schema layer

## Data Flow

The intended Phase 3 event path is:

```text
QueryRuntime
  -> emits standard event envelopes
QueryService
  -> serializes each envelope to JSON
  -> wraps each JSON payload as SSE
/api/query
  -> returns the SSE stream to the client
```

This preserves the Phase 1 and Phase 2 layering:

- runtime owns meaning
- service owns transport adaptation
- route owns exposure

## Code Shape Recommendation

The event model should live in its own focused module rather than being embedded ad hoc across runtime, service, and route files.

Recommended location:

- `app/events/`
  - preferred if the team expects event usage to expand beyond runtime internals
- or `app/runtime/events.py`
  - acceptable if the team wants the initial scope to stay tightly local

Recommendation: start with `app/events/` because the event model is expected to become shared infrastructure for later monitoring and evaluation work.

## Type Strategy

Use:

- `TypedDict` definitions for envelopes and payloads
- small helper/builder functions for consistent construction

Do not start with:

- complex class hierarchies
- rich domain objects with behavior
- a heavy event framework

Why `TypedDict` is the right fit now:

- the existing stream path already works with dictionary-like structures
- the event model is primarily a protocol contract, not a behavior-rich object model
- it minimizes migration cost from the current runtime chunks
- it keeps serialization straightforward

## Suggested Event Definitions

The initial event module should define structures equivalent to:

- `RawGraphProgressChunk`
- `RawGraphResultChunk`
- `EventEnvelope`
- `ProgressPayload`
- `ResultPayload`
- `ErrorPayload`
- `CompletedPayload`

And builder helpers such as:

- `build_progress_event(...)`
- `build_result_event(...)`
- `build_error_event(...)`
- `build_completed_event(...)`
- `normalize_graph_chunk(...)`

These helpers should centralize:

- `event_id` generation
- `timestamp` generation
- envelope assembly
- basic field consistency
- raw graph-chunk normalization

## Migration Direction

Phase 3 should migrate the query path in this order:

1. introduce shared event types and builder helpers
2. update `QueryRuntime` to normalize raw graph chunks into standard event envelopes
3. update `QueryService` to serialize those envelopes without redefining them
4. preserve `/api/query` route behavior while consuming the new standardized stream
5. update tests to lock the new event shapes and terminal semantics

This keeps the protocol change localized and preserves the existing layering discipline.

## Error Handling Expectations

Under the new event model:

- normal progress may emit zero or more `progress` events
- business output emits one or more `result` events as needed
- successful runs must end with `completed`
- failed runs must emit `error` instead of `completed`

The system should not produce both terminal events for the same query path.

This gives downstream consumers one unambiguous stream-ending contract.

## Testing Expectations

Phase 3 implementation should add or update tests so we can prove:

- all runtime-emitted events match the standard envelope
- `progress`, `result`, `error`, and `completed` payloads follow their contract
- `QueryService` only adapts event objects into SSE frames
- `/api/query` still exposes SSE behavior while carrying the new event model
- terminal success and terminal failure are distinguishable and stable

## Risks And Trade-Offs

### Risk: over-designing too early

If we add too many governance fields now, we will freeze assumptions about monitoring and evaluation before those systems exist.

Mitigation:

- keep the envelope stable
- keep payloads minimal
- defer advanced metadata until a later phase

### Risk: under-specifying results

If `result.payload.data` is too loose forever, consumers may build conflicting assumptions.

Mitigation:

- keep it intentionally loose only for the first event-model phase
- refine result payload subtypes in a later, narrower iteration if needed

### Risk: service-layer semantic creep

If `QueryService` starts modifying or inventing event meaning, we lose the separation gained in Phase 1.

Mitigation:

- explicitly treat `QueryService` as a transport adapter only
- enforce this with Phase 3 tests

## What “Done” Looks Like For This Phase

Phase 3 event-model foundation is complete when:

- the query stream uses one shared standard event envelope
- the four base event types are explicit and stable
- runtime owns event semantics
- service owns SSE adaptation only
- route behavior remains transport-only
- the codebase has tests locking the new event contracts

At that point, later monitoring and evaluation work can extend the event model rather than redesign it.

## Open Decisions Resolved

- Phase 3 starts with event protocol unification only.
- The event model covers the full `QueryRuntime -> QueryService -> /api/query` path.
- The chosen shape is a standard envelope, not a minimal or heavy governance envelope.
- Base event types are limited to `progress`, `result`, `error`, and `completed`.
- Initial implementation should use `TypedDict` plus builder helpers.
