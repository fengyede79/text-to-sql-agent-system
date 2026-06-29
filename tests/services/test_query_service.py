import asyncio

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
