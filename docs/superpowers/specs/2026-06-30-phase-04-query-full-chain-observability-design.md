# Phase 04 Query Full-Chain Observability Design

## Goal

Add the fourth-stage observability layer on top of the existing query architecture.

This phase should make the full `/api/query -> QueryService -> QueryRuntime` path observable through structured logs, while preserving the boundary work completed in the first three phases.

The purpose of this phase is to give the project a stable detection and inspection layer before deeper second-development optimization begins.

## Context

The first three phases already established the core foundation:

- Phase 1 separated execution boundaries
- Phase 2 locked those boundaries with test guardrails
- Phase 3 unified the query output language through `EventEnvelope`

The codebase now has:

- a stable runtime boundary
- a stable transport boundary
- a stable event model

What it still lacks is a stable observability layer.

Today, the project already has partial logging infrastructure:

- `main.py` creates a per-request `request_id`
- `app/core/log.py` injects `request_id` into every log line
- many graph nodes emit free-form business logs
- Phase 3 already gives us normalized runtime events

But this is not yet full-chain observability, because:

- route, service, and runtime are not recorded as one coherent chain
- event logs are not yet systematically summarized
- event logs are not yet emitted in machine-friendly JSON form
- logs are readable locally, but not yet shaped for later analysis, filtering, or replay support

## Problem Statement

We need a query observability layer that answers:

- when one query request entered the system
- what happened across route, service, and runtime
- which runtime events were emitted
- whether the query completed or failed
- how the chain can be inspected by both humans and machines

Without this phase, later optimization work will still suffer from low visibility:

- we will not be able to inspect the full lifecycle of one query cleanly
- event-model work will remain disconnected from logs
- monitoring and evaluation phases will have no stable observation substrate to build on

## Non-Goals

This phase will not:

- redesign the event model again
- redesign runtime/service/route responsibilities
- introduce a metrics backend yet
- introduce automated replay or evaluation pipelines yet
- add distributed tracing infrastructure such as OpenTelemetry
- replace all existing business logs in graph nodes
- build a log ingestion platform

This phase is about structured observability at the application boundary, not full telemetry maturity.

## Design Summary

Add a full-chain structured observability layer built on top of the existing `EventEnvelope`.

This layer should:

- observe the full `/api/query -> QueryService -> QueryRuntime` chain
- reuse `request_id` as the chain-level correlation key
- emit both readable console logs and machine-friendly JSON logs
- record both summary fields and the raw `EventEnvelope`

This gives us one observability foundation that supports:

- local debugging
- structured filtering
- later monitoring
- later replay/evaluation integration

## Why This Phase Comes Now

This is the correct fourth step because it strictly follows the previous three:

1. first separate the execution boundaries
2. then protect those boundaries
3. then unify the event language
4. then make that language observable across the full chain

If we had tried to add full-chain structured observability before Phase 3, we would have logged unstable payloads and inconsistent event shapes.

Now that the event envelope is stable, we can safely use it as the center of the observability model.

## Full-Chain Scope

Phase 4 observability should cover these three layers:

- `/api/query`
- `QueryService`
- `QueryRuntime`

### `/api/query`

The route layer should emit lifecycle logs for:

- request received
- streaming response started
- request finished
- request failed before streaming completes

This gives us the outer HTTP frame for every query execution.

### `QueryService`

The service layer should emit transport-adapter lifecycle logs for:

- service query start
- each SSE event being forwarded
- service query completion
- service query failure handling

This gives us visibility into the adaptation boundary without moving business semantics out of runtime.

### `QueryRuntime`

The runtime layer should emit semantic execution logs for:

- runtime query start
- each normalized event produced
- runtime query completion
- runtime query failure

This gives us the deepest chain visibility while still preserving the runtime/service/route separation.

## Correlation Strategy

### Request-Level Correlation

Use the existing `request_id` as the primary full-chain correlation key.

Why:

- it already exists in middleware
- it already flows through the logging layer
- it naturally represents one HTTP query request

For this phase, `request_id` is the chain identifier.

### Event-Level Correlation

Use `event_id` inside each `EventEnvelope` as the event-level identifier.

This creates a two-level correlation model:

- `request_id` identifies the full query chain
- `event_id` identifies one event inside that chain

That is enough for the first observability phase.

### No New Trace System Yet

Do not introduce a separate `trace_id` abstraction in this phase.

Why:

- it would overlap with the already existing `request_id`
- this project does not yet need cross-process tracing
- we should avoid inventing a larger tracing model before it is actually needed

If a later phase introduces distributed tracing, it can map onto or extend this structure.

## Output Strategy

Phase 4 should use dual-output logging.

### Human-Readable Console Logs

Keep the existing readable console logging behavior for local development.

This remains valuable because:

- developers can scan it quickly
- it is already integrated into current workflows
- it keeps the local debugging experience lightweight

### JSON Structured Logs

Add a second machine-friendly JSON log output.

This output should be:

- consistent
- line-oriented
- easy to ingest later by log processors or grep-style tooling

This gives the project a structured observability path without sacrificing the developer-friendly console logs.

## Log Record Model

Each structured observability record should contain two layers:

1. summary fields
2. raw event data when applicable

### Summary Fields

Every observability record should contain a stable minimum field set such as:

- `request_id`
- `layer`
- `action`
- `query_text` or sanitized query input
- `timestamp`
- `status`

Depending on the record type, it may also include:

- `event_id`
- `event_type`
- `step`
- `elapsed_ms`
- `terminal_state`
- `error_message`

These are the fields humans and downstream systems will primarily filter on.

### Raw Event Layer

When the record is about one normalized runtime event or one forwarded SSE event, the log should also preserve:

- `event`: `{...full EventEnvelope...}`

This is important because summary fields are optimized for inspection, while the raw event body preserves fidelity for later analysis.

## Layer Responsibilities

### Route Observability Responsibilities

The route layer should log:

- query request accepted
- request metadata such as request path and request_id
- streaming response start
- terminal request outcome

It should not:

- reinterpret runtime event meaning
- duplicate full runtime event logs
- become the source of semantic event summaries

### Service Observability Responsibilities

The service layer should log:

- service query entry
- each event forwarded to SSE
- service completion
- service-level exception wrapping

It should not:

- redefine event structure
- introduce business-stage semantics
- hide the original event content

### Runtime Observability Responsibilities

The runtime layer should log:

- runtime query entry
- each normalized event
- terminal completion
- terminal failure

It should not:

- know about HTTP response details
- know about SSE framing
- depend on route-layer concerns

## Record Categories

Phase 4 should distinguish a small number of observability record categories.

### Request Lifecycle Records

Examples:

- `query_request_received`
- `query_stream_started`
- `query_request_finished`
- `query_request_failed`

These belong mainly to the route layer.

### Service Lifecycle Records

Examples:

- `query_service_started`
- `query_service_event_forwarded`
- `query_service_completed`
- `query_service_failed`

These belong mainly to the service layer.

### Runtime Lifecycle Records

Examples:

- `query_runtime_started`
- `query_runtime_event_emitted`
- `query_runtime_completed`
- `query_runtime_failed`

These belong mainly to the runtime layer.

This gives the logs a stable action vocabulary without overcomplicating the model.

## Timing Model

Phase 4 should include lightweight duration capture.

At minimum:

- route should know total request elapsed time
- service should know query-service elapsed time
- runtime should know runtime elapsed time

Event-level timing should stay simple for now:

- rely on event `timestamp`
- do not yet introduce a full per-node timing framework

This keeps the first observability phase focused and low-risk.

## Relationship To Existing Node Logs

Existing graph-node logs should remain in place for now.

Why:

- they still contain useful business debugging context
- removing or rewriting them now would broaden Phase 4 unnecessarily

But they should no longer be the only source of query visibility.

After Phase 4:

- node logs remain supporting detail
- full-chain structured observability becomes the primary chain-level inspection layer

## Logging Backend Direction

The project already uses Loguru and request-id injection.

Phase 4 should build on that rather than replacing it.

Recommended direction:

- keep the current human-readable sink
- add a structured JSON sink
- add helper functions or a focused observability module to standardize record construction

This avoids spreading ad hoc `logger.bind(...)` and `logger.info(...)` shapes across layers.

## Code Shape Recommendation

Introduce a small observability module, for example:

- `app/observability/`

It should contain focused helpers for:

- structured query-chain logging
- per-layer record creation
- shared summary field assembly

Recommended initial shape:

- one module for structured query-log helpers
- one or more helper functions for route/service/runtime records

This keeps observability logic out of business files as much as possible.

## Suggested Structured Fields

The first version should standardize fields equivalent to:

- `request_id`
- `layer`
- `action`
- `timestamp`
- `query_text`
- `status`
- `elapsed_ms`
- `event_id`
- `event_type`
- `step`
- `terminal_state`
- `error_message`
- `event`

Not every record needs every field.

The important rule is:

- fields must be stable by meaning
- absent fields should be omitted intentionally, not drift in unpredictably

## Query Text Handling

Phase 4 should log the user query text at the chain level.

Why:

- it is the natural top-level debugging key for this application
- it helps correlate user intent with runtime behavior

However, the field should be treated as application debug data rather than permanently assumed safe for every downstream environment.

This phase does not introduce a redaction policy yet, but the design should leave room for one later.

## Failure Model

Observability should clearly distinguish:

- runtime semantic failure
- service adaptation failure
- route/request failure

It should also clearly distinguish:

- `completed`
- `error`

This is critical because one of the main values of this phase is to answer:

> Where did this query fail?

without having to infer it from scattered free-form logs.

## Migration Direction

Phase 4 should be implemented in this order:

1. add structured observability helpers and JSON sink support
2. instrument route lifecycle logs
3. instrument service lifecycle logs
4. instrument runtime lifecycle logs around normalized events
5. add tests that lock the new observability behavior

This order works because:

- logging infrastructure must exist first
- route/service/runtime can then adopt it incrementally
- tests can lock the final behavior after the chain is fully wired

## Testing Expectations

Phase 4 implementation should prove:

- request_id remains attached through the full chain
- route logs query lifecycle boundaries
- service logs event forwarding boundaries
- runtime logs normalized event emission boundaries
- structured records contain the expected summary fields
- JSON output preserves machine-readable structure
- raw `EventEnvelope` data is retained where required

The tests do not need to validate an external logging platform.
They only need to validate the application's structured record generation and chain consistency.

## Risks And Trade-Offs

### Risk: duplicate logging noise

Logging route, service, and runtime together can create too much volume if every layer logs the same thing without role separation.

Mitigation:

- give each layer distinct responsibilities
- keep summary fields stable
- avoid re-logging full semantic meaning at every layer

### Risk: event duplication confusion

If both summary fields and raw event bodies are logged poorly, logs may feel repetitive.

Mitigation:

- use summary fields for filtering
- keep raw events only where they add real replay/inspection value

### Risk: observability logic leaking into business code

If every file hand-builds its own structured log records, the observability layer will become inconsistent very quickly.

Mitigation:

- centralize structured record construction
- keep route/service/runtime instrumentation thin

### Risk: overcommitting to one future telemetry system

If this phase bakes in assumptions about metrics platforms or tracing vendors, later evolution becomes harder.

Mitigation:

- keep the first layer application-centric
- use stable generic fields
- defer vendor-specific telemetry choices

## What “Done” Looks Like For This Phase

Phase 4 is complete when:

- the full query chain is observable across route, service, and runtime
- every query is correlated by `request_id`
- normalized runtime events are logged with both summary fields and raw event bodies
- console output remains readable for local development
- JSON structured logs exist for machine consumption
- the codebase has tests locking the new observability behavior

At that point, the project will have a real detection layer rather than only ad hoc logs.

That is the correct foundation for the next wave of deeper second-development optimization.

## Open Decisions Resolved

- This phase is the fourth formal stage after boundaries, guardrails, and event-model unification.
- The scope is full-chain observability, not runtime-only logging.
- The chain is `/api/query -> QueryService -> QueryRuntime`.
- Correlation uses existing `request_id` plus per-event `event_id`.
- Output uses dual logging: readable console logs plus JSON structured logs.
- Structured logs keep both summary fields and raw `EventEnvelope` bodies where applicable.
