import asyncio
from datetime import datetime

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
        chunks=[{"type": "progress", "message": "started"}, {"type": "done"}]
    )
    service = QueryService(runtime=runtime)

    async def collect():
        return [message async for message in service.query("sales by region")]

    messages = asyncio.run(collect())

    assert messages == [
        'data: {"type": "progress", "message": "started"}\n\n',
        'data: {"type": "done"}\n\n',
    ]
    assert runtime.queries == ["sales by region"]


def test_query_service_wraps_runtime_exceptions_as_error_sse_message():
    service = QueryService(runtime=FakeRuntime(error=RuntimeError("boom")))

    async def collect():
        return [message async for message in service.query("sales by region")]

    messages = asyncio.run(collect())

    assert messages == ['data: {"type": "error", "message": "boom"}\n\n']


def test_query_service_emits_error_after_partial_stream():
    runtime = PartialFailureRuntime(
        chunks_before_error=[{"type": "progress", "message": "started"}],
        error=RuntimeError("mid-stream boom"),
    )
    service = QueryService(runtime=runtime)

    async def collect():
        return [message async for message in service.query("sales by region")]

    messages = asyncio.run(collect())

    assert messages[0] == 'data: {"type": "progress", "message": "started"}\n\n'
    assert messages[1] == 'data: {"type": "error", "message": "mid-stream boom"}\n\n'
    assert len(messages) == 2


def test_query_service_serialization_handles_non_standard_values():
    runtime = FakeRuntime(
        chunks=[
            {"timestamp": datetime(2026, 6, 29, 12, 0, 0), "note": "华北区销售"},
        ]
    )
    service = QueryService(runtime=runtime)

    async def collect():
        return [message async for message in service.query("sales")]

    messages = asyncio.run(collect())

    assert len(messages) == 1
    assert messages[0].startswith("data: ")
    assert messages[0].endswith("\n\n")
    assert "2026-06-29 12:00:00" in messages[0]
    assert "华北区销售" in messages[0]
