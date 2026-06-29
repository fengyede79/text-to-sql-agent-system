# Phase 04 Query Full-Chain Observability Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add full-chain structured observability for `/api/query -> QueryService -> QueryRuntime` using dual-output logs and stable summary records built on top of `EventEnvelope`.

**Architecture:** Keep the existing Loguru console logs, add a machine-friendly JSON sink, and introduce a focused `app/observability/` helper layer so route, service, and runtime can emit structured records without inventing their own shapes. Reuse the existing `request_id` as the full-chain correlation key and preserve raw `EventEnvelope` bodies in observability records where relevant.

**Tech Stack:** Python 3.14, Loguru, ContextVar request scope, FastAPI middleware, TypedDict event envelopes, pytest

---

## File Structure

### Create

- `app/observability/__init__.py`
  - small export surface for query-observability helpers
- `app/observability/query_observability.py`
  - structured record builders plus thin logging helpers for route/service/runtime
- `tests/observability/__init__.py`
  - marks the observability test package
- `tests/observability/test_query_observability.py`
  - locks structured-record generation and JSON-safe logging payloads

### Modify

- `app/core/log.py`
  - add a JSON sink and helper serialization behavior for structured records
- `app/api/routers/query_router.py`
  - add route lifecycle observability logs
- `app/services/query_service.py`
  - add service lifecycle and event-forwarding observability logs
- `app/runtime/query_runtime.py`
  - add runtime lifecycle and normalized-event observability logs
- `tests/api/test_query_route.py`
  - lock route-level observability calls for happy path
- `tests/api/test_query_route_errors.py`
  - lock route-level observability calls for failure path
- `tests/services/test_query_service.py`
  - lock service-layer observability calls around event forwarding and error handling
- `tests/runtime/test_query_runtime.py`
  - lock runtime-layer observability calls around event emission and terminal states

---

## Task 1: Add The Shared Observability Helper Module

**Files:**
- Create: `app/observability/__init__.py`
- Create: `app/observability/query_observability.py`
- Create: `tests/observability/__init__.py`
- Create: `tests/observability/test_query_observability.py`

- [ ] **Step 1: Write the failing observability helper tests**

Create `tests/observability/test_query_observability.py` with:

```python
from app.events import build_completed_event, build_progress_event
from app.observability import (
    build_query_event_record,
    build_query_lifecycle_record,
)


def test_build_query_lifecycle_record_contains_stable_summary_fields():
    record = build_query_lifecycle_record(
        layer="route",
        action="query_request_received",
        query_text="sales by region",
        status="started",
    )

    assert record["layer"] == "route"
    assert record["action"] == "query_request_received"
    assert record["query_text"] == "sales by region"
    assert record["status"] == "started"
    assert "timestamp" in record


def test_build_query_event_record_contains_summary_fields_and_raw_event():
    event = build_progress_event(step="extract_keywords", status="running")

    record = build_query_event_record(
        layer="runtime",
        action="query_runtime_event_emitted",
        query_text="sales by region",
        status="ok",
        event=event,
    )

    assert record["layer"] == "runtime"
    assert record["action"] == "query_runtime_event_emitted"
    assert record["event_id"] == event["event_id"]
    assert record["event_type"] == "progress"
    assert record["step"] == "extract_keywords"
    assert record["event"] == event


def test_build_query_event_record_extracts_terminal_state_for_completed_events():
    event = build_completed_event()

    record = build_query_event_record(
        layer="runtime",
        action="query_runtime_completed",
        query_text="sales by region",
        status="ok",
        event=event,
    )

    assert record["terminal_state"] == "completed"
```

- [ ] **Step 2: Run the observability tests to verify they fail**

Run:

```bash
uv run pytest tests/observability/test_query_observability.py -q
```

Expected: FAIL with `ModuleNotFoundError: No module named 'app.observability'`

- [ ] **Step 3: Implement the structured record builders**

Create `app/observability/query_observability.py` with:

```python
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal, TypedDict

from app.events import EventEnvelope

ObservabilityLayer = Literal["route", "service", "runtime"]
ObservabilityStatus = Literal["started", "ok", "error"]


class QueryLifecycleRecord(TypedDict, total=False):
    layer: ObservabilityLayer
    action: str
    timestamp: str
    query_text: str
    status: ObservabilityStatus
    elapsed_ms: float
    terminal_state: str
    error_message: str


class QueryEventRecord(QueryLifecycleRecord, total=False):
    event_id: str
    event_type: str
    step: str
    event: EventEnvelope


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def build_query_lifecycle_record(
    *,
    layer: ObservabilityLayer,
    action: str,
    query_text: str,
    status: ObservabilityStatus,
    elapsed_ms: float | None = None,
    terminal_state: str | None = None,
    error_message: str | None = None,
) -> QueryLifecycleRecord:
    record: QueryLifecycleRecord = {
        "layer": layer,
        "action": action,
        "timestamp": _utc_now(),
        "query_text": query_text,
        "status": status,
    }
    if elapsed_ms is not None:
        record["elapsed_ms"] = elapsed_ms
    if terminal_state is not None:
        record["terminal_state"] = terminal_state
    if error_message is not None:
        record["error_message"] = error_message
    return record


def build_query_event_record(
    *,
    layer: ObservabilityLayer,
    action: str,
    query_text: str,
    status: ObservabilityStatus,
    event: EventEnvelope,
    elapsed_ms: float | None = None,
) -> QueryEventRecord:
    record: QueryEventRecord = build_query_lifecycle_record(
        layer=layer,
        action=action,
        query_text=query_text,
        status=status,
        elapsed_ms=elapsed_ms,
        terminal_state=event["type"] if event["type"] in {"completed", "error"} else None,
    )
    record["event_id"] = event["event_id"]
    record["event_type"] = event["type"]
    if event["type"] == "progress":
        record["step"] = event["payload"]["step"]
    record["event"] = event
    return record
```

- [ ] **Step 4: Export the observability helpers**

Create `app/observability/__init__.py` with:

```python
from __future__ import annotations

from app.observability.query_observability import (
    QueryEventRecord,
    QueryLifecycleRecord,
    build_query_event_record,
    build_query_lifecycle_record,
)

__all__ = [
    "QueryEventRecord",
    "QueryLifecycleRecord",
    "build_query_event_record",
    "build_query_lifecycle_record",
]
```

Create `tests/observability/__init__.py` with:

```python
"""Tests for query observability helpers."""
```

- [ ] **Step 5: Run the observability helper tests**

Run:

```bash
uv run pytest tests/observability/test_query_observability.py -q
```

Expected: PASS

- [ ] **Step 6: Commit the helper module**

```bash
git add app/observability/__init__.py app/observability/query_observability.py tests/observability/__init__.py tests/observability/test_query_observability.py
git commit -m "feat: add query observability helpers"
```

---

## Task 2: Add Dual-Output Logging Support

**Files:**
- Modify: `app/core/log.py`
- Modify: `tests/observability/test_query_observability.py`

- [ ] **Step 1: Write the failing JSON-log serialization test**

Append this test to `tests/observability/test_query_observability.py`:

```python
import json


def test_query_event_record_is_json_serializable():
    event = build_progress_event(step="extract_keywords", status="running")
    record = build_query_event_record(
        layer="runtime",
        action="query_runtime_event_emitted",
        query_text="sales by region",
        status="ok",
        event=event,
    )

    payload = json.dumps(record, ensure_ascii=False, default=str)

    assert '"layer": "runtime"' in payload
    assert '"event_type": "progress"' in payload
    assert '"event": {' in payload
```

- [ ] **Step 2: Run the observability tests**

Run:

```bash
uv run pytest tests/observability/test_query_observability.py -q
```

Expected: PASS already, which confirms the record shape is JSON-safe before wiring the sink

- [ ] **Step 3: Add a JSON sink helper to the logging module**

Modify `app/core/log.py`:

1. add imports:

```python
import json
```

2. add a serializer sink function:

```python
def json_sink(message):
    record = message.record
    payload = {
        "timestamp": record["time"].isoformat(),
        "level": record["level"].name,
        "message": record["message"],
        "request_id": record["extra"].get("request_id"),
    }

    for key, value in record["extra"].items():
        if key != "request_id":
            payload[key] = value

    print(json.dumps(payload, ensure_ascii=False, default=str))
```

3. add a JSON sink alongside the console sink:

```python
if app_config.logging.console.enable:
    logger.add(
        sink=sys.stdout,
        level=app_config.logging.console.level,
        format=log_format,
    )
    logger.add(
        sink=json_sink,
        level=app_config.logging.console.level,
    )
```

Do not remove the current readable console sink.

- [ ] **Step 4: Run the helper tests again**

Run:

```bash
uv run pytest tests/observability/test_query_observability.py -q
```

Expected: PASS

- [ ] **Step 5: Commit the logging infrastructure**

```bash
git add app/core/log.py tests/observability/test_query_observability.py
git commit -m "feat: add dual-output query logging support"
```

---

## Task 3: Instrument Route And Service Lifecycle Logs

**Files:**
- Modify: `app/api/routers/query_router.py`
- Modify: `app/services/query_service.py`
- Modify: `tests/api/test_query_route.py`
- Modify: `tests/api/test_query_route_errors.py`
- Modify: `tests/services/test_query_service.py`

- [ ] **Step 1: Write the failing route observability tests**

In `tests/api/test_query_route.py`, add:

```python
from unittest.mock import patch
```

Append this test:

```python
def test_query_route_logs_request_lifecycle():
    fake_service = FakeQueryService(
        messages=[
            'data: {"event_id": "evt-1", "type": "completed", "source": "query_runtime", "timestamp": "2026-06-30T00:00:01+00:00", "payload": {}}\n\n',
        ]
    )
    app.dependency_overrides[get_query_service] = lambda: fake_service

    try:
        with patch("app.api.routers.query_router.logger") as logger_mock:
            client = TestClient(app)
            response = client.post("/api/query", json={"query": "sales by region"})
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert logger_mock.bind.called
```

- [ ] **Step 2: Write the failing service observability tests**

In `tests/services/test_query_service.py`, add:

```python
from unittest.mock import patch
```

Append this test:

```python
def test_query_service_logs_event_forwarding():
    runtime = FakeRuntime(
        chunks=[
            {
                "event_id": "evt-completed",
                "type": "completed",
                "source": "query_runtime",
                "timestamp": "2026-06-30T00:00:02+00:00",
                "payload": {},
            },
        ]
    )
    service = QueryService(runtime=runtime)

    async def collect():
        with patch("app.services.query_service.logger") as logger_mock:
            messages = [message async for message in service.query("sales by region")]
            return messages, logger_mock

    messages, logger_mock = asyncio.run(collect())

    assert len(messages) == 1
    assert logger_mock.bind.called
```

- [ ] **Step 3: Run the route and service suites to verify they fail**

Run:

```bash
uv run pytest tests/api/test_query_route.py tests/api/test_query_route_errors.py tests/services/test_query_service.py -q
```

Expected: FAIL because the route and service are not yet emitting structured observability logs

- [ ] **Step 4: Instrument the route layer**

Modify `app/api/routers/query_router.py`:

1. add imports:

```python
from time import perf_counter

from app.core.log import logger
from app.observability import build_query_lifecycle_record
```

2. wrap the route handler body:

```python
@query_router.post("/api/query")
async def query_handler(
    query: QuerySchema,
    query_service: Annotated[QueryService, Depends(get_query_service)],
):
    started = perf_counter()
    logger.bind(
        **build_query_lifecycle_record(
            layer="route",
            action="query_request_received",
            query_text=query.query,
            status="started",
        )
    ).info("query request received")

    try:
        stream = query_service.query(query.query)
        logger.bind(
            **build_query_lifecycle_record(
                layer="route",
                action="query_stream_started",
                query_text=query.query,
                status="ok",
            )
        ).info("query stream started")

        return StreamingResponse(stream, media_type="text/event-stream")
    except Exception as exc:
        elapsed_ms = (perf_counter() - started) * 1000
        logger.bind(
            **build_query_lifecycle_record(
                layer="route",
                action="query_request_failed",
                query_text=query.query,
                status="error",
                elapsed_ms=elapsed_ms,
                error_message=str(exc),
            )
        ).error("query request failed")
        raise
```

- [ ] **Step 5: Instrument the service layer**

Modify `app/services/query_service.py`:

1. add imports:

```python
from time import perf_counter

from app.core.log import logger
from app.observability import build_query_event_record, build_query_lifecycle_record
```

2. wrap the service flow:

```python
async def query(self, query: str):
    started = perf_counter()
    logger.bind(
        **build_query_lifecycle_record(
            layer="service",
            action="query_service_started",
            query_text=query,
            status="started",
        )
    ).info("query service started")

    try:
        async for event in self.runtime.stream(query):
            logger.bind(
                **build_query_event_record(
                    layer="service",
                    action="query_service_event_forwarded",
                    query_text=query,
                    status="ok",
                    event=event,
                )
            ).info("query service forwarded event")
            yield f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"

        elapsed_ms = (perf_counter() - started) * 1000
        logger.bind(
            **build_query_lifecycle_record(
                layer="service",
                action="query_service_completed",
                query_text=query,
                status="ok",
                elapsed_ms=elapsed_ms,
                terminal_state="completed",
            )
        ).info("query service completed")
    except Exception as exc:
        error_event = build_error_event(message=str(exc))
        elapsed_ms = (perf_counter() - started) * 1000
        logger.bind(
            **build_query_event_record(
                layer="service",
                action="query_service_failed",
                query_text=query,
                status="error",
                event=error_event,
                elapsed_ms=elapsed_ms,
            )
        ).error("query service failed")
        yield f"data: {json.dumps(error_event, ensure_ascii=False, default=str)}\n\n"
```

- [ ] **Step 6: Run the route and service suites**

Run:

```bash
uv run pytest tests/api/test_query_route.py tests/api/test_query_route_errors.py tests/services/test_query_service.py -q
```

Expected: PASS

- [ ] **Step 7: Commit the route and service instrumentation**

```bash
git add app/api/routers/query_router.py app/services/query_service.py tests/api/test_query_route.py tests/api/test_query_route_errors.py tests/services/test_query_service.py
git commit -m "feat: add route and service observability logs"
```

---

## Task 4: Instrument Runtime Lifecycle Logs And Lock Full-Chain Behavior

**Files:**
- Modify: `app/runtime/query_runtime.py`
- Modify: `tests/runtime/test_query_runtime.py`
- Modify: `tests/observability/test_query_observability.py`

- [ ] **Step 1: Write the failing runtime observability tests**

In `tests/runtime/test_query_runtime.py`, add:

```python
from unittest.mock import patch
```

Append this test:

```python
def test_query_runtime_logs_normalized_event_emission():
    runtime = QueryRuntime(
        meta_mysql_repository=object(),
        embedding_client=object(),
        dw_mysql_repository=object(),
        column_qdrant_repository=object(),
        metric_qdrant_repository=object(),
        value_es_repository=object(),
        graph_runner=FakeGraphRunner(
            chunks=[{"type": "progress", "step": "extract_keywords", "status": "running"}]
        ),
    )

    async def collect():
        with patch("app.runtime.query_runtime.logger") as logger_mock:
            chunks = [chunk async for chunk in runtime.stream("sales by region")]
            return chunks, logger_mock

    chunks, logger_mock = asyncio.run(collect())

    assert chunks[0]["type"] == "progress"
    assert logger_mock.bind.called
```

- [ ] **Step 2: Run the runtime suite to verify it fails**

Run:

```bash
uv run pytest tests/runtime/test_query_runtime.py -q
```

Expected: FAIL because runtime does not yet emit observability logs

- [ ] **Step 3: Instrument the runtime layer**

Modify `app/runtime/query_runtime.py`:

1. add imports:

```python
from time import perf_counter

from app.core.log import logger
from app.observability import build_query_event_record, build_query_lifecycle_record
```

2. wrap `stream(...)`:

```python
async def stream(self, query: str) -> AsyncIterator[EventEnvelope]:
    started = perf_counter()
    logger.bind(
        **build_query_lifecycle_record(
            layer="runtime",
            action="query_runtime_started",
            query_text=query,
            status="started",
        )
    ).info("query runtime started")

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

    try:
        async for chunk in graph_runner.astream(
            input=state, context=context, stream_mode="custom"
        ):
            event = normalize_graph_chunk(chunk)
            logger.bind(
                **build_query_event_record(
                    layer="runtime",
                    action="query_runtime_event_emitted",
                    query_text=query,
                    status="ok",
                    event=event,
                )
            ).info("query runtime emitted event")
            yield event

        completed_event = build_completed_event()
        logger.bind(
            **build_query_event_record(
                layer="runtime",
                action="query_runtime_completed",
                query_text=query,
                status="ok",
                event=completed_event,
                elapsed_ms=(perf_counter() - started) * 1000,
            )
        ).info("query runtime completed")
        yield completed_event
    except Exception as exc:
        elapsed_ms = (perf_counter() - started) * 1000
        logger.bind(
            **build_query_lifecycle_record(
                layer="runtime",
                action="query_runtime_failed",
                query_text=query,
                status="error",
                elapsed_ms=elapsed_ms,
                error_message=str(exc),
            )
        ).error("query runtime failed")
        raise
```

- [ ] **Step 4: Run the runtime suite**

Run:

```bash
uv run pytest tests/runtime/test_query_runtime.py -q
```

Expected: PASS

- [ ] **Step 5: Run the full Phase 4 lightweight verification set**

Run:

```bash
uv run pytest tests/observability/test_query_observability.py tests/runtime/test_query_runtime.py tests/services/test_query_service.py tests/api/test_query_route.py tests/api/test_query_route_errors.py -q
```

Expected: PASS

- [ ] **Step 6: Commit the runtime instrumentation**

```bash
git add app/runtime/query_runtime.py tests/runtime/test_query_runtime.py tests/observability/test_query_observability.py
git commit -m "feat: add runtime observability logs"
```

---

## Self-Review Notes

- Spec coverage:
  - dual-output logs: Task 2
  - route lifecycle observability: Task 3
  - service lifecycle and event forwarding observability: Task 3
  - runtime lifecycle and normalized-event observability: Task 4
  - summary fields plus raw `EventEnvelope`: Tasks 1, 3, 4
  - request_id-based chain correlation: inherited through current logger patching plus instrumentation tasks
- Placeholder scan:
  - no `TODO`, `TBD`, or deferred implementation markers remain
- Type consistency:
  - the same summary keys are reused across helper builders and layer instrumentation
  - `request_id` remains a logger-injected context field rather than a second observability helper parameter
  - terminal success is logged as `completed`; terminal failure is logged through `error`/failure actions
