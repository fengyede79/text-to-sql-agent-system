import asyncio
import importlib
import inspect
import sys
from unittest.mock import patch

from app.agent.context import DataAgentContext
from app.runtime import QueryInputState, QueryRuntime


class FakeGraphRunner:
    def __init__(self, chunks):
        self.chunks = chunks
        self.calls = []

    async def astream(self, *, input, context, stream_mode):
        self.calls.append(
            {"input": input, "context": context, "stream_mode": stream_mode}
        )
        for chunk in self.chunks:
            yield chunk


def test_query_runtime_builds_state_and_context_and_streams_graph_chunks():
    meta_mysql_repository = object()
    embedding_client = object()
    dw_mysql_repository = object()
    column_qdrant_repository = object()
    metric_qdrant_repository = object()
    value_es_repository = object()
    fake_runner = FakeGraphRunner(
        chunks=[{"type": "progress", "message": "started"}, {"type": "done"}]
    )

    runtime = QueryRuntime(
        meta_mysql_repository=meta_mysql_repository,
        embedding_client=embedding_client,
        dw_mysql_repository=dw_mysql_repository,
        column_qdrant_repository=column_qdrant_repository,
        metric_qdrant_repository=metric_qdrant_repository,
        value_es_repository=value_es_repository,
        graph_runner=fake_runner,
    )

    async def collect():
        return [chunk async for chunk in runtime.stream("sales by region")]

    chunks = asyncio.run(collect())

    assert chunks == [{"type": "progress", "message": "started"}, {"type": "done"}]
    assert len(fake_runner.calls) == 1

    call = fake_runner.calls[0]
    assert call["input"] == QueryInputState(query="sales by region")
    assert call["context"] == {
        "column_qdrant_repository": column_qdrant_repository,
        "embedding_client": embedding_client,
        "metric_qdrant_repository": metric_qdrant_repository,
        "value_es_repository": value_es_repository,
        "meta_mysql_repository": meta_mysql_repository,
        "dw_mysql_repository": dw_mysql_repository,
    }
    assert call["stream_mode"] == "custom"


def test_query_runtime_delays_default_graph_runner_resolution_until_stream():
    sys.modules.pop("app.agent.graph", None)
    importlib.import_module("app.runtime.query_runtime")

    runtime = QueryRuntime(
        meta_mysql_repository=object(),
        embedding_client=object(),
        dw_mysql_repository=object(),
        column_qdrant_repository=object(),
        metric_qdrant_repository=object(),
        value_es_repository=object(),
    )

    assert "app.agent.graph" not in sys.modules

    fake_runner = FakeGraphRunner(chunks=[{"type": "done"}])

    async def collect():
        with patch.object(
            QueryRuntime, "_default_graph_runner", return_value=fake_runner
        ) as default_graph_runner:
            chunks = [chunk async for chunk in runtime.stream("sales by region")]
            default_graph_runner.assert_called_once_with()
            return chunks

    chunks = asyncio.run(collect())

    assert chunks == [{"type": "done"}]
    assert runtime.graph_runner is fake_runner


def test_query_runtime_and_context_use_embedding_client_protocol():
    assert DataAgentContext.__annotations__["embedding_client"].__forward_arg__ == (
        "EmbeddingClient"
    )
    assert (
        inspect.signature(QueryRuntime.__init__).parameters["embedding_client"].annotation
        == "EmbeddingClient"
    )
    assert inspect.signature(QueryRuntime.__init__).return_annotation == "None"
