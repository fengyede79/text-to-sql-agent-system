# Query Preflight Decision Layer Design

## Goal

Add a small preflight decision layer before the existing query workflow.

The goal is to make the system behave more like an agent at the entry point without disturbing the stable Text2SQL graph.
Before running the current LangGraph workflow, the runtime should decide whether the user input should:

- enter the existing query workflow
- receive a clarification prompt
- receive a direct guidance message

This phase should be intentionally conservative.
When the preflight layer is uncertain, it should prefer passing the query through to the existing workflow.

## Context

The current backend already has a stable execution boundary:

```text
/api/query -> QueryService.query() -> QueryRuntime.stream() -> LangGraph graph
```

The graph then runs the existing chain:

```text
extract_keywords
-> recall_column / recall_value / recall_metric
-> retrieval_selection
-> filter_table / filter_metric
-> add_extra_context
-> generate_sql
-> validate_sql
-> run_sql or SQL correction chain
-> finalize_sql_result
```

This is a workflow with strong structure and observability.
However, it currently assumes that most user inputs should enter the workflow.

That means a vague, conversational, unsupported, or incomplete request may still trigger the full retrieval and SQL chain.
The next improvement is to add a small semantic gate before graph execution.

## Problem Statement

The system needs a front-door decision point that can answer:

- is this a data-query request that should run through the existing graph
- is this likely a data-query request, but missing enough information that the user should be asked to clarify first
- is this a non-query message that should receive a polite direct response instead of running the graph

Without this layer:

- vague requests may produce low-quality SQL attempts
- casual messages may unnecessarily enter the data workflow
- unsupported requests may fail late instead of being redirected early
- the system feels like a fixed workflow executor rather than an agent that chooses the next action

The first version should solve this at the runtime boundary with minimal behavioral risk.

## Core Design Decision

Add a preflight decision layer inside `QueryRuntime.stream()` before the graph runner is resolved or called.

This is the right boundary because:

- the API route stays thin
- `QueryService` remains a streaming adapter
- the existing LangGraph graph remains unchanged
- non-graph responses can reuse the existing event protocol
- tests can verify whether the graph runner was called or skipped

The first version should not add new graph nodes.
It should not reroute the current LangGraph topology.
It should not change the existing SSE event envelope.

## Non-Goals

This phase will not:

- redesign the existing LangGraph workflow
- add a new graph node before `extract_keywords`
- add multi-turn memory
- build a full intent taxonomy
- introduce chart generation or visualization actions
- add a production LLM classifier
- change the frontend event protocol
- change `/api/query` request or response transport
- block uncertain queries aggressively

The goal is a gentle preflight layer, not a full conversational orchestration system.

## Design Summary

Introduce a small decider interface and one rule-based implementation.

The runtime flow becomes:

```text
QueryRuntime.stream(query)
-> preflight_decider.decide(query)
-> if action == "run_query": run existing graph unchanged
-> if action == "ask_clarification": emit result event, then completed event
-> if action == "direct_message": emit result event, then completed event
```

The first implementation should be conservative and deterministic.
It should only intercept obvious cases.

## Proposed Module

Create:

```text
app/runtime/query_preflight.py
```

This module should contain:

- `QueryPreflightAction`
- `QueryPreflightIntent`
- `QueryPreflightDecision`
- `QueryPreflightDecider`
- `RuleBasedQueryPreflightDecider`

The type shape should be small and explicit.

Representative structure:

```python
QueryPreflightAction = Literal["run_query", "ask_clarification", "direct_message"]
QueryPreflightIntent = Literal[
    "data_query",
    "ambiguous_data_query",
    "guidance",
    "unsupported",
    "chitchat",
]


class QueryPreflightDecision(TypedDict):
    action: QueryPreflightAction
    intent: QueryPreflightIntent
    confidence: float
    message: str | None
    clarification_questions: list[str]
    normalized_query: str
    reason: str
```

The runtime only needs to depend on the interface behavior, not on the specific rule implementation.

## Runtime Integration

`QueryRuntime.__init__` should accept an optional `preflight_decider`.

If none is provided, the runtime should create a default `RuleBasedQueryPreflightDecider`.

This keeps tests and future implementations simple:

- tests can inject a fake decider
- future phases can inject an LLM-backed decider
- current construction helpers only need a small, backward-compatible default

The runtime should evaluate preflight before resolving the default graph runner.
This matters because clarification and direct-message branches should not import or initialize the graph unnecessarily.

## Actions

### `run_query`

This action means the input should enter the existing graph unchanged except for basic normalization if the implementation later chooses to use it.

First version behavior:

- call the current graph runner exactly as today
- emit graph events exactly as today
- append the existing completed event exactly as today

### `ask_clarification`

This action means the user likely wants data analysis, but the request is too underspecified to responsibly run the SQL workflow.

The runtime should:

- skip graph execution
- emit one `result` event with a clarification payload
- emit one `completed` event

Representative payload:

```json
{
  "kind": "clarification",
  "message": "Please provide the metric, time range, and analysis dimension so I can answer more accurately.",
  "questions": [
    "Which metric do you want to analyze?",
    "What time range should I use?",
    "Which dimension should the result be grouped by?"
  ],
  "reason": "query_too_short_or_underspecified"
}
```

### `direct_message`

This action means the input should receive a polite message instead of entering the data workflow.

The runtime should:

- skip graph execution
- emit one `result` event with a message payload
- emit one `completed` event

Representative payload:

```json
{
  "kind": "message",
  "message": "I can mainly help with business data queries. For example: show sales by store for the last 7 days.",
  "reason": "non_data_query"
}
```

## First-Version Rule Policy

The first rule-based decider should intercept only obvious cases.

Recommended rules:

- empty or whitespace-only input -> `ask_clarification`
- common greeting, thanks, or farewell -> `direct_message`
- very short vague requests such as "take a look", "analyze it", or "check it" -> `ask_clarification`
- clearly out-of-domain non-data requests -> `direct_message`
- everything else -> `run_query`

The policy should intentionally bias toward `run_query`.
The preflight layer should not become a brittle blocker for normal business questions.

## Event Protocol

No new event type is required.

The existing protocol already supports:

- `result`
- `completed`
- `error`
- `progress`

Preflight branches should use `result` plus `completed`.
This avoids frontend protocol churn and keeps the change localized to the runtime and tests.

The preflight payload should include a `kind` field so the frontend can later render clarification and direct messages differently if desired.

## Observability

The runtime should log preflight decisions with the existing lifecycle or event record style.

At minimum, logs should include:

- layer: `runtime`
- action: `query_preflight_decision`
- query text
- selected preflight action
- intent
- confidence
- reason

This keeps early exits visible in the same runtime layer that owns graph execution.

## Testing Strategy

Add focused tests around runtime behavior and the decider policy.

Runtime tests should verify:

- `run_query` calls the graph runner and preserves existing streaming behavior
- `ask_clarification` does not call the graph runner
- `direct_message` does not call the graph runner
- preflight early exits still emit `completed`
- default graph runner resolution is delayed when preflight skips graph execution
- existing tests continue to pass with the default decider

Decider tests should verify:

- empty input returns clarification
- greeting input returns direct message
- vague short input returns clarification
- a normal business question returns `run_query`
- unsupported non-data text returns direct message where rules clearly identify it

The first version should avoid over-testing natural-language nuance.
The rules are intentionally simple and should remain easy to revise.

## Risks And Trade-Offs

### Risk: False Negative Preflight Blocking

The preflight layer could accidentally stop a valid query.

Mitigation:

- use conservative rules
- route uncertain inputs to `run_query`
- keep the first rule set small

### Risk: Too Much Semantic Ambition Too Early

Trying to solve full intent classification immediately would make the entry layer another unstable black box.

Mitigation:

- start with a deterministic rule decider
- keep the interface ready for future LLM-backed classification
- do not change the graph while proving the boundary

### Risk: Frontend Rendering Ambiguity

The frontend currently receives `result` events from graph output.
Clarification and direct-message payloads may need separate rendering later.

Mitigation:

- include `kind` in the payload
- do not change the event envelope
- let the first backend phase remain protocol-compatible

### Risk: Split Responsibility Between Runtime And Graph

Some future clarification behavior might belong inside an agent graph rather than before it.

Mitigation:

- keep this phase limited to obvious front-door decisions
- preserve the graph for true data-query execution
- revisit deeper routing only after the preflight behavior proves useful

## What "Done" Looks Like

- `QueryRuntime` can run a preflight decision before graph execution
- the existing graph remains unchanged
- obvious vague or conversational inputs can return polite non-graph responses
- normal business questions still enter the graph as before
- early-exit branches emit standard events
- tests prove graph execution is skipped only for selected preflight actions
- the implementation remains ready for a future LLM-backed decider without requiring it now

## Recommended Next Step

After this design is accepted, write an implementation plan for the small backend change.

The implementation should focus on:

- adding the preflight module
- injecting the decider into `QueryRuntime`
- adding early-exit event emission in `QueryRuntime.stream()`
- adding focused unit tests

This should be treated as a small runtime boundary improvement, not a rewrite of the agent workflow.
