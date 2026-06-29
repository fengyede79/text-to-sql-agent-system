import asyncio
from datetime import datetime
from unittest.mock import patch

from app.events import build_result_event
from app.services.query_service import QueryService


class FakeRuntime:
    def __init__(self, chunks=None, error=None):
        self.chunks = chunks or []
        self.error = error
        self.queries = []

    async def stream(self, query):
        self.queries.append(query)
        if self.error is not None:
            raise self.error
        for chunk in self.chunks:
            yield chunk


class PartialFailureRuntime:
    def __init__(self, chunks_before_error, error):
        self.chunks_before_error = chunks_before_error
        self.error = error
        self.queries = []

    async def stream(self, query):
        self.queries.append(query)
        for chunk in self.chunks_before_error:
            yield chunk
        raise self.error


def test_query_service_streams_runtime_chunks_as_sse_messages():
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
    service = QueryService(runtime=runtime)

    async def collect():
        return [message async for message in service.query("sales by region")]

    messages = asyncio.run(collect())

    assert '"type": "progress"' in messages[0]
    assert '"payload": {"step": "retrieve_columns", "status": "running"}' in messages[0]
    assert '"type": "result"' in messages[1]
    assert '"payload": {"data": {"sql": "select 1"}}' in messages[1]
    assert '"type": "completed"' in messages[2]
    assert runtime.queries == ["sales by region"]


def test_query_service_wraps_runtime_exceptions_as_error_sse_message():
    service = QueryService(runtime=FakeRuntime(error=RuntimeError("boom")))

    async def collect():
        return [message async for message in service.query("sales by region")]

    messages = asyncio.run(collect())

    assert len(messages) == 1
    assert '"type": "error"' in messages[0]
    assert '"payload": {"message": "boom"}' in messages[0]
    assert '"source": "query_runtime"' in messages[0]


def test_query_service_emits_error_after_partial_stream():
    runtime = PartialFailureRuntime(
        chunks_before_error=[
            {
                "event_id": "evt-p",
                "type": "progress",
                "source": "query_runtime",
                "timestamp": "2026-06-30T00:00:00+00:00",
                "payload": {"step": "test", "status": "running"},
            }
        ],
        error=RuntimeError("mid-stream boom"),
    )
    service = QueryService(runtime=runtime)

    async def collect():
        return [message async for message in service.query("sales by region")]

    messages = asyncio.run(collect())

    assert '"type": "progress"' in messages[0]
    assert '"type": "error"' in messages[1]
    assert '"payload": {"message": "mid-stream boom"}' in messages[1]


def test_query_service_serialization_handles_non_standard_values():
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
    service = QueryService(runtime=runtime)

    async def collect():
        return [message async for message in service.query("sales")]

    messages = asyncio.run(collect())

    assert '"type": "result"' in messages[0]
    assert '"payload": {"data": {"timestamp": "2026-06-29 12:00:00", "note": "华北区销售"}}' in messages[0]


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
    bind_payloads = [call.kwargs for call in logger_mock.bind.call_args_list]

    assert bind_payloads[0]["layer"] == "service"
    assert bind_payloads[0]["action"] == "query_service_started"
    assert bind_payloads[0]["query_text"] == "sales by region"
    assert bind_payloads[0]["status"] == "started"

    assert bind_payloads[1]["layer"] == "service"
    assert bind_payloads[1]["action"] == "query_service_event_forwarded"
    assert bind_payloads[1]["query_text"] == "sales by region"
    assert bind_payloads[1]["status"] == "ok"
    assert bind_payloads[1]["event_id"] == "evt-completed"
    assert bind_payloads[1]["event_type"] == "completed"
    assert bind_payloads[1]["event"]["type"] == "completed"

    assert bind_payloads[2]["layer"] == "service"
    assert bind_payloads[2]["action"] == "query_service_completed"
    assert bind_payloads[2]["query_text"] == "sales by region"
    assert bind_payloads[2]["status"] == "ok"
    assert bind_payloads[2]["terminal_state"] == "completed"
    assert "elapsed_ms" in bind_payloads[2]
