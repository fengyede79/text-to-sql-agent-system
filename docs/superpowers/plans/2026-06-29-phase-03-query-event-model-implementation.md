# Phase 03 Query Event Model Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Introduce one shared standard event envelope across `QueryRuntime`, `QueryService`, and `/api/query` without rewriting the existing graph nodes.

**Architecture:** Add a focused `app/events/` module that defines raw graph-chunk types, normalized event-envelope types, and builder/normalizer helpers. Then migrate `QueryRuntime` to normalize LangGraph `stream_writer` output into standard envelopes, keep `QueryService` as an SSE adapter only, and lock the new contracts with runtime, service, contract, and route tests.

**Tech Stack:** Python 3.14, TypedDict, uuid, datetime, pytest, FastAPI TestClient, SSE over `StreamingResponse`

---

## File Structure

### Create

- `app/events/__init__.py`
  - lazy export surface for the shared event definitions and builder helpers
- `app/events/query_events.py`
  - raw graph-chunk types, normalized event-envelope types, and event helper functions
- `tests/events/__init__.py`
  - marks the event test package
- `tests/events/test_query_events.py`
  - locks builder helper output and runtime normalization behavior

### Modify

- `app/runtime/query_runtime.py`
  - normalize loose graph chunks into standard event envelopes and append terminal `completed`
- `app/services/query_service.py`
  - keep SSE adaptation thin while consuming event envelopes and wrapping runtime exceptions as `error` envelopes
- `tests/runtime/test_query_runtime.py`
  - update runtime assertions from loose chunks to normalized envelopes, including terminal `completed`
- `tests/services/test_query_service.py`
  - update SSE assertions to validate envelope-based output and terminal events
- `tests/contracts/test_runtime_contracts.py`
  - move contract assertions from flat event dicts to envelope + payload structure
- `tests/api/test_query_route.py`
  - lock route happy-path output with envelope-based SSE messages
- `tests/api/test_query_route_errors.py`
  - lock route error-path output with envelope-based SSE messages

---

## Task 1: Create The Shared Event Module

**Files:**
- Create: `app/events/__init__.py`
- Create: `app/events/query_events.py`
- Create: `tests/events/__init__.py`
- Create: `tests/events/test_query_events.py`

- [ ] **Step 1: Write the failing event-module tests**

Create `tests/events/test_query_events.py` with:

```python
from app.events import (
    build_completed_event,
    build_error_event,
    build_progress_event,
    build_result_event,
    normalize_graph_chunk,
)


def test_build_progress_event_wraps_step_and_status_in_standard_envelope():
    event = build_progress_event(
        step="extract_keywords",
        status="running",
    )

    assert event["type"] == "progress"
    assert event["source"] == "query_runtime"
    assert "event_id" in event
    assert "timestamp" in event
    assert event["payload"] == {
        "step": "extract_keywords",
        "status": "running",
    }


def test_build_result_event_wraps_data_in_standard_envelope():
    event = build_result_event(data={"sql": "select 1"})

    assert event["type"] == "result"
    assert event["payload"] == {"data": {"sql": "select 1"}}


def test_build_error_event_wraps_message_in_standard_envelope():
    event = build_error_event(message="mid-stream boom")

    assert event["type"] == "error"
    assert event["payload"] == {"message": "mid-stream boom"}


def test_build_completed_event_uses_empty_payload():
    event = build_completed_event()

    assert event["type"] == "completed"
    assert event["payload"] == {}


def test_normalize_graph_chunk_wraps_raw_progress_chunk():
    event = normalize_graph_chunk(
        {
            "type": "progress",
            "step": "extract_keywords",
            "status": "running",
        }
    )

    assert event["type"] == "progress"
    assert event["payload"] == {
        "step": "extract_keywords",
        "status": "running",
    }


def test_normalize_graph_chunk_wraps_raw_result_chunk():
    event = normalize_graph_chunk(
        {
            "type": "result",
            "data": {"sql": "select 1"},
        }
    )

    assert event["type"] == "result"
    assert event["payload"] == {"data": {"sql": "select 1"}}
```

- [ ] **Step 2: Run the new event tests to verify they fail**

Run:

```bash
uv run pytest tests/events/test_query_events.py -q
```

Expected: FAIL with `ModuleNotFoundError: No module named 'app.events'`

- [ ] **Step 3: Implement the event types and builders**

Create `app/events/query_events.py` with:

```python
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal, TypedDict
from uuid import uuid4

EventType = Literal["progress", "result", "error", "completed"]
EventSource = Literal["query_runtime"]
ProgressStatus = Literal["running", "success", "error"]


class RawGraphProgressChunk(TypedDict):
    type: Literal["progress"]
    step: str
    status: ProgressStatus


class RawGraphResultChunk(TypedDict):
    type: Literal["result"]
    data: object


RawGraphChunk = RawGraphProgressChunk | RawGraphResultChunk


class ProgressPayload(TypedDict):
    step: str
    status: ProgressStatus


class ResultPayload(TypedDict):
    data: object


class ErrorPayload(TypedDict):
    message: str


class CompletedPayload(TypedDict):
    pass


EventPayload = ProgressPayload | ResultPayload | ErrorPayload | CompletedPayload


class EventEnvelope(TypedDict):
    event_id: str
    type: EventType
    source: EventSource
    timestamp: str
    payload: EventPayload


def _build_event(*, event_type: EventType, payload: EventPayload) -> EventEnvelope:
    return EventEnvelope(
        event_id=str(uuid4()),
        type=event_type,
        source="query_runtime",
        timestamp=datetime.now(timezone.utc).isoformat(),
        payload=payload,
    )


def build_progress_event(*, step: str, status: ProgressStatus) -> EventEnvelope:
    return _build_event(
        event_type="progress",
        payload=ProgressPayload(step=step, status=status),
    )


def build_result_event(*, data: object) -> EventEnvelope:
    return _build_event(
        event_type="result",
        payload=ResultPayload(data=data),
    )


def build_error_event(*, message: str) -> EventEnvelope:
    return _build_event(
        event_type="error",
        payload=ErrorPayload(message=message),
    )


def build_completed_event() -> EventEnvelope:
    return _build_event(
        event_type="completed",
        payload=CompletedPayload(),
    )


def normalize_graph_chunk(chunk: RawGraphChunk) -> EventEnvelope:
    if chunk["type"] == "progress":
        return build_progress_event(
            step=chunk["step"],
            status=chunk["status"],
        )
    return build_result_event(data=chunk["data"])
```

- [ ] **Step 4: Export the new event helpers with lazy imports**

Create `app/events/__init__.py` with:

```python
from __future__ import annotations

__all__ = [
    "CompletedPayload",
    "ErrorPayload",
    "EventEnvelope",
    "EventPayload",
    "EventSource",
    "EventType",
    "ProgressPayload",
    "ProgressStatus",
    "RawGraphChunk",
    "RawGraphProgressChunk",
    "RawGraphResultChunk",
    "ResultPayload",
    "build_completed_event",
    "build_error_event",
    "build_progress_event",
    "build_result_event",
    "normalize_graph_chunk",
]


def __getattr__(name: str):
    if name in set(__all__):
        from app.events.query_events import (
            CompletedPayload,
            ErrorPayload,
            EventEnvelope,
            EventPayload,
            EventSource,
            EventType,
            ProgressPayload,
            ProgressStatus,
            RawGraphChunk,
            RawGraphProgressChunk,
            RawGraphResultChunk,
            ResultPayload,
            build_completed_event,
            build_error_event,
            build_progress_event,
            build_result_event,
            normalize_graph_chunk,
        )

        exports = {
            "CompletedPayload": CompletedPayload,
            "ErrorPayload": ErrorPayload,
            "EventEnvelope": EventEnvelope,
            "EventPayload": EventPayload,
            "EventSource": EventSource,
            "EventType": EventType,
            "ProgressPayload": ProgressPayload,
            "ProgressStatus": ProgressStatus,
            "RawGraphChunk": RawGraphChunk,
            "RawGraphProgressChunk": RawGraphProgressChunk,
            "RawGraphResultChunk": RawGraphResultChunk,
            "ResultPayload": ResultPayload,
            "build_completed_event": build_completed_event,
            "build_error_event": build_error_event,
            "build_progress_event": build_progress_event,
            "build_result_event": build_result_event,
            "normalize_graph_chunk": normalize_graph_chunk,
        }
        return exports[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(__all__)
```

Create `tests/events/__init__.py` with:

```python
"""Tests for the shared query event module."""
```

- [ ] **Step 5: Run the event-module tests**

Run:

```bash
uv run pytest tests/events/test_query_events.py -q
```

Expected: PASS

- [ ] **Step 6: Commit the event module**

```bash
git add app/events/__init__.py app/events/query_events.py tests/events/__init__.py tests/events/test_query_events.py
git commit -m "feat: add shared query event builders"
```

---

## Task 2: Migrate QueryRuntime To Normalize Raw Graph Chunks

**Files:**
- Modify: `app/runtime/query_runtime.py`
- Modify: `tests/runtime/test_query_runtime.py`

- [ ] **Step 1: Write the failing runtime normalization tests**

Update `tests/runtime/test_query_runtime.py` so the happy-path fake runner yields raw graph chunks:

```python
fake_runner = FakeGraphRunner(
    chunks=[
        {
            "type": "progress",
            "step": "retrieve_columns",
            "status": "running",
        },
        {
            "type": "result",
            "data": {"sql": "select 1"},
        },
    ]
)
```

Replace the chunk assertions in `test_query_runtime_builds_state_and_context_and_streams_graph_chunks()` with:

```python
assert chunks[0]["type"] == "progress"
assert chunks[0]["payload"] == {
    "step": "retrieve_columns",
    "status": "running",
}
assert chunks[1]["type"] == "result"
assert chunks[1]["payload"] == {"data": {"sql": "select 1"}}
assert chunks[2]["type"] == "completed"
assert chunks[2]["payload"] == {}
```

- [ ] **Step 2: Add a failing terminal-success test**

Append this test to `tests/runtime/test_query_runtime.py`:

```python
def test_query_runtime_appends_completed_event_after_graph_stream_finishes():
    runtime = QueryRuntime(
        meta_mysql_repository=object(),
        embedding_client=object(),
        dw_mysql_repository=object(),
        column_qdrant_repository=object(),
        metric_qdrant_repository=object(),
        value_es_repository=object(),
        graph_runner=FakeGraphRunner(chunks=[]),
    )

    async def collect():
        return [chunk async for chunk in runtime.stream("sales by region")]

    chunks = asyncio.run(collect())

    assert len(chunks) == 1
    assert chunks[0]["type"] == "completed"
    assert chunks[0]["payload"] == {}
```

- [ ] **Step 3: Run the runtime tests to verify they fail**

Run:

```bash
uv run pytest tests/runtime/test_query_runtime.py -q
```

Expected: FAIL because `QueryRuntime.stream(...)` still forwards raw graph chunks and does not yet append `completed`

- [ ] **Step 4: Update QueryRuntime to normalize chunks and emit completed**

Modify `app/runtime/query_runtime.py`:

1. add imports:

```python
from app.events import EventEnvelope, RawGraphChunk, build_completed_event, normalize_graph_chunk
```

2. keep the graph-runner protocol raw:

```python
class GraphRunner(Protocol):
    async def astream(
        self, *, input: QueryInputState, context: DataAgentContext, stream_mode: str
    ) -> AsyncIterator[RawGraphChunk]: ...
```

3. change `stream(...)` to normalize every chunk:

```python
async def stream(self, query: str) -> AsyncIterator[EventEnvelope]:
    state = QueryInputState(query=query)
    context = DataAgentContext(
        column_qdrant_repository=self.column_qdrant_repository,
        embedding_client=self.embedding_client,
        metric_qdrant_repository=self.metric_qdrant_repository,
        value_es_repository=self.value_es_repository,
        meta_mysql_repository=self.meta_mysql_repository,
        dw_mysql_repository=self.dw_mysql_repository,
    )
    graph_runner = self.graph_runner
    if graph_runner is None:
        graph_runner = self._default_graph_runner()
        self.graph_runner = graph_runner

    async for chunk in graph_runner.astream(
        input=state, context=context, stream_mode="custom"
    ):
        yield normalize_graph_chunk(chunk)

    yield build_completed_event()
```

- [ ] **Step 5: Run the runtime test suite**

Run:

```bash
uv run pytest tests/runtime/test_query_runtime.py -q
```

Expected: PASS

- [ ] **Step 6: Commit the runtime migration**

```bash
git add app/runtime/query_runtime.py tests/runtime/test_query_runtime.py
git commit -m "feat: normalize graph chunks into query events"
```

---

## Task 3: Adapt QueryService To Serialize Event Envelopes

**Files:**
- Modify: `app/services/query_service.py`
- Modify: `tests/services/test_query_service.py`

- [ ] **Step 1: Write the failing service tests for envelope-based SSE**

Update `tests/services/test_query_service.py` imports:

```python
from app.events import build_result_event
```

Replace the happy-path runtime chunks in `test_query_service_streams_runtime_chunks_as_sse_messages()` with:

```python
runtime = FakeRuntime(
    chunks=[
        {
            "event_id": "evt-progress",
            "type": "progress",
            "source": "query_runtime",
            "timestamp": "2026-06-30T00:00:00+00:00",
            "payload": {
                "step": "retrieve_columns",
                "status": "running",
            },
        },
        {
            "event_id": "evt-result",
            "type": "result",
            "source": "query_runtime",
            "timestamp": "2026-06-30T00:00:01+00:00",
            "payload": {
                "data": {"sql": "select 1"},
            },
        },
        {
            "event_id": "evt-completed",
            "type": "completed",
            "source": "query_runtime",
            "timestamp": "2026-06-30T00:00:02+00:00",
            "payload": {},
        },
    ]
)
```

And replace the expected SSE assertions with:

```python
assert '"type": "progress"' in messages[0]
assert '"payload": {"step": "retrieve_columns", "status": "running"}' in messages[0]
assert '"type": "result"' in messages[1]
assert '"payload": {"data": {"sql": "select 1"}}' in messages[1]
assert '"type": "completed"' in messages[2]
```

- [ ] **Step 2: Add a failing runtime-error wrapping test**

Replace `test_query_service_wraps_runtime_exceptions_as_error_sse_message()` assertions with:

```python
assert len(messages) == 1
assert '"type": "error"' in messages[0]
assert '"payload": {"message": "boom"}' in messages[0]
assert '"source": "query_runtime"' in messages[0]
```

- [ ] **Step 3: Run the service suite to verify it fails**

Run:

```bash
uv run pytest tests/services/test_query_service.py -q
```

Expected: FAIL because `QueryService` still emits flat error dicts

- [ ] **Step 4: Update QueryService to serialize envelopes and wrap exceptions as error envelopes**

Modify `app/services/query_service.py` to:

```python
"""Thin application-layer adapter that emits SSE messages from QueryRuntime."""

from __future__ import annotations

import json

from app.events import build_error_event
from app.runtime import QueryRuntime


class QueryService:
    """Thin application-layer adapter over QueryRuntime."""

    def __init__(self, runtime: QueryRuntime) -> None:
        self.runtime = runtime

    async def query(self, query: str):
        """Stream SSE-formatted messages for one query execution."""

        try:
            async for event in self.runtime.stream(query):
                yield f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"
        except Exception as exc:
            error_event = build_error_event(message=str(exc))
            yield f"data: {json.dumps(error_event, ensure_ascii=False, default=str)}\n\n"
```

- [ ] **Step 5: Update the partial-stream and serialization tests**

In `tests/services/test_query_service.py`, update the partial-stream test assertions to:

```python
assert '"type": "progress"' in messages[0]
assert '"type": "error"' in messages[1]
assert '"payload": {"message": "mid-stream boom"}' in messages[1]
```

Update the serialization test input to wrap custom data in a result envelope:

```python
runtime = FakeRuntime(
    chunks=[
        build_result_event(
            data={
                "timestamp": datetime(2026, 6, 29, 12, 0, 0),
                "note": "华北区销售",
            }
        )
    ]
)
```

And assert:

```python
assert '"type": "result"' in messages[0]
assert '"payload": {"data": {"timestamp": "2026-06-29 12:00:00", "note": "华北区销售"}}' in messages[0]
```

- [ ] **Step 6: Run the service suite**

Run:

```bash
uv run pytest tests/services/test_query_service.py -q
```

Expected: PASS

- [ ] **Step 7: Commit the service adaptation**

```bash
git add app/services/query_service.py tests/services/test_query_service.py
git commit -m "feat: adapt query service to event envelopes"
```

---

## Task 4: Lock Contracts And Route Behavior Around The New Event Model

**Files:**
- Modify: `tests/contracts/test_runtime_contracts.py`
- Modify: `tests/api/test_query_route.py`
- Modify: `tests/api/test_query_route_errors.py`

- [ ] **Step 1: Update the contract tests to envelope + payload shape**

Modify `tests/contracts/test_runtime_contracts.py`:

1. import:

```python
from app.events import build_completed_event, build_progress_event, build_result_event
```

2. replace the progress contract test with:

```python
def test_sse_progress_event_uses_envelope_and_payload():
    progress_event = build_progress_event(
        step="retrieve_columns",
        status="running",
    )
    service = QueryService(runtime=_FakeRuntime(chunks=[progress_event]))

    async def collect():
        return [msg async for msg in service.query("test")]

    messages = asyncio.run(collect())

    payload_str = messages[0].removeprefix("data: ").removesuffix("\n\n")
    payload = json.loads(payload_str)

    assert set(payload.keys()) == {
        "event_id",
        "type",
        "source",
        "timestamp",
        "payload",
    }
    assert payload["type"] == "progress"
    assert payload["payload"] == {
        "step": "retrieve_columns",
        "status": "running",
    }
```

3. replace the result contract test with:

```python
def test_sse_result_event_uses_envelope_and_payload():
    result_event = build_result_event(data=[{"col1": "val1"}])
    service = QueryService(runtime=_FakeRuntime(chunks=[result_event]))

    async def collect():
        return [msg async for msg in service.query("test")]

    messages = asyncio.run(collect())

    payload_str = messages[0].removeprefix("data: ").removesuffix("\n\n")
    payload = json.loads(payload_str)

    assert payload["type"] == "result"
    assert payload["payload"] == {"data": [{"col1": "val1"}]}
```

4. append:

```python
def test_sse_completed_event_uses_envelope_and_empty_payload():
    completed_event = build_completed_event()
    service = QueryService(runtime=_FakeRuntime(chunks=[completed_event]))

    async def collect():
        return [msg async for msg in service.query("test")]

    messages = asyncio.run(collect())

    payload_str = messages[0].removeprefix("data: ").removesuffix("\n\n")
    payload = json.loads(payload_str)

    assert payload["type"] == "completed"
    assert payload["payload"] == {}
```

- [ ] **Step 2: Update the route happy-path test**

Modify `tests/api/test_query_route.py` fake service messages to:

```python
fake_service = FakeQueryService(
    messages=[
        'data: {"event_id": "evt-1", "type": "progress", "source": "query_runtime", "timestamp": "2026-06-30T00:00:00+00:00", "payload": {"step": "retrieve_columns", "status": "running"}}\n\n',
        'data: {"event_id": "evt-2", "type": "completed", "source": "query_runtime", "timestamp": "2026-06-30T00:00:01+00:00", "payload": {}}\n\n',
    ]
)
```

And update the expected response body to exactly those two messages concatenated.

- [ ] **Step 3: Update the route error tests**

Modify `tests/api/test_query_route_errors.py` so fake service messages use full envelopes.

Replace `_ErrorQueryService.query()` body with:

```python
error = {
    "event_id": "evt-error",
    "type": "error",
    "source": "query_runtime",
    "timestamp": "2026-06-30T00:00:00+00:00",
    "payload": {"message": self.error_message},
}
yield f"data: {json.dumps(error)}\n\n"
```

Replace `_PartialErrorQueryService.query()` body with:

```python
yield 'data: {"event_id": "evt-progress", "type": "progress", "source": "query_runtime", "timestamp": "2026-06-30T00:00:00+00:00", "payload": {"step": "retrieve_columns", "status": "running"}}\n\n'
error = {
    "event_id": "evt-error",
    "type": "error",
    "source": "query_runtime",
    "timestamp": "2026-06-30T00:00:01+00:00",
    "payload": {"message": "mid-stream failure"},
}
yield f"data: {json.dumps(error)}\n\n"
```

And strengthen the assertions to:

```python
assert '"type": "error"' in response.text
assert '"payload": {"message": "boom"}' in response.text
```

plus:

```python
assert '"type": "progress"' in data_lines[0]
assert '"payload": {"step": "retrieve_columns", "status": "running"}' in data_lines[0]
assert '"type": "error"' in data_lines[1]
```

- [ ] **Step 4: Run the contract and route suites**

Run:

```bash
uv run pytest tests/contracts/test_runtime_contracts.py tests/api/test_query_route.py tests/api/test_query_route_errors.py -q
```

Expected: PASS

- [ ] **Step 5: Run the full Phase 3 lightweight verification set**

Run:

```bash
uv run pytest tests/events/test_query_events.py tests/runtime/test_query_runtime.py tests/services/test_query_service.py tests/contracts/test_runtime_contracts.py tests/api/test_query_route.py tests/api/test_query_route_errors.py -q
```

Expected: PASS

- [ ] **Step 6: Commit the event-model contract layer**

```bash
git add tests/contracts/test_runtime_contracts.py tests/api/test_query_route.py tests/api/test_query_route_errors.py
git commit -m "test: lock query event envelope contracts"
```

---

## Self-Review Notes

- Spec coverage:
  - shared event envelope: Task 1
  - runtime normalizes raw graph chunks into semantic events: Task 2
  - service stays SSE adapter only: Task 3
  - route remains transport-only with new event model: Task 4
  - tests lock contracts and terminal semantics: Tasks 1-4
- Placeholder scan:
  - no `TODO`, `TBD`, or deferred implementation markers remain
- Type consistency:
  - all normalized event envelopes use the same keys: `event_id`, `type`, `source`, `timestamp`, `payload`
  - terminal success is always `completed`
  - terminal failure is always `error`
  - raw graph progress keeps `step` + `status`; normalized progress payload preserves that shape
