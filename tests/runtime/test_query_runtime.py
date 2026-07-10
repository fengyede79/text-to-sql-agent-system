import asyncio
import importlib
import inspect
import json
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


class RaisingGraphRunner:
    def __init__(self, error: Exception):
        self.error = error

    async def astream(self, *, input, context, stream_mode):
        raise self.error
        yield  # unreachable – makes this an async generator


def _run_query_preflight():
    return FakePreflightDecider(
        {
            "action": "run_query",
            "intent": "data_query",
            "confidence": 0.6,
            "message": None,
            "clarification_questions": [],
            "missing_slots": [],
            "normalized_query": "sales by region",
            "reason": "default_allow",
        }
    )


def test_query_runtime_builds_state_and_context_and_streams_graph_chunks():
    meta_mysql_repository = object()
    embedding_client = object()
    dw_mysql_repository = object()
    column_qdrant_repository = object()
    metric_qdrant_repository = object()
    value_es_repository = object()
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

    runtime = QueryRuntime(
        meta_mysql_repository=meta_mysql_repository,
        embedding_client=embedding_client,
        dw_mysql_repository=dw_mysql_repository,
        column_qdrant_repository=column_qdrant_repository,
        metric_qdrant_repository=metric_qdrant_repository,
        value_es_repository=value_es_repository,
        graph_runner=fake_runner,
        preflight_decider=_run_query_preflight(),
    )

    async def collect():
        return [chunk async for chunk in runtime.stream("sales by region")]

    chunks = asyncio.run(collect())

    assert chunks[0]["type"] == "progress"
    assert chunks[0]["payload"] == {
        "step": "retrieve_columns",
        "status": "running",
    }
    assert chunks[1]["type"] == "result"
    assert chunks[1]["payload"] == {"data": {"sql": "select 1"}}
    assert chunks[2]["type"] == "completed"
    assert chunks[2]["payload"] == {}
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
        "semantic_plan_provider": None,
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
        preflight_decider=_run_query_preflight(),
    )

    assert "app.agent.graph" not in sys.modules

    fake_runner = FakeGraphRunner(
        chunks=[{"type": "progress", "step": "test", "status": "running"}]
    )

    async def collect():
        with patch.object(
            QueryRuntime, "_default_graph_runner", return_value=fake_runner
        ) as default_graph_runner:
            chunks = [chunk async for chunk in runtime.stream("sales by region")]
            default_graph_runner.assert_called_once_with()
            return chunks

    chunks = asyncio.run(collect())

    assert chunks[0]["type"] == "progress"
    assert runtime.graph_runner is fake_runner


def test_query_runtime_propagates_graph_runner_exceptions():
    error = RuntimeError("graph runner exploded")
    raising_runner = RaisingGraphRunner(error=error)

    runtime = QueryRuntime(
        meta_mysql_repository=object(),
        embedding_client=object(),
        dw_mysql_repository=object(),
        column_qdrant_repository=object(),
        metric_qdrant_repository=object(),
        value_es_repository=object(),
        graph_runner=raising_runner,
        preflight_decider=_run_query_preflight(),
    )

    async def collect():
        return [chunk async for chunk in runtime.stream("sales by region")]

    raised = None
    try:
        asyncio.run(collect())
    except RuntimeError as exc:
        raised = exc

    assert raised is error


def test_query_runtime_caches_default_graph_runner_after_first_stream():
    runtime = QueryRuntime(
        meta_mysql_repository=object(),
        embedding_client=object(),
        dw_mysql_repository=object(),
        column_qdrant_repository=object(),
        metric_qdrant_repository=object(),
        value_es_repository=object(),
        preflight_decider=_run_query_preflight(),
    )

    fake_runner = FakeGraphRunner(
        chunks=[{"type": "progress", "step": "test", "status": "running"}]
    )

    async def run_twice():
        with patch.object(
            QueryRuntime, "_default_graph_runner", return_value=fake_runner
        ) as default_graph_runner:
            _ = [chunk async for chunk in runtime.stream("first call")]
            _ = [chunk async for chunk in runtime.stream("second call")]
            return default_graph_runner

    mock = asyncio.run(run_twice())

    mock.assert_called_once_with()
    assert runtime.graph_runner is fake_runner


def test_query_runtime_appends_completed_event_after_graph_stream_finishes():
    runtime = QueryRuntime(
        meta_mysql_repository=object(),
        embedding_client=object(),
        dw_mysql_repository=object(),
        column_qdrant_repository=object(),
        metric_qdrant_repository=object(),
        value_es_repository=object(),
        graph_runner=FakeGraphRunner(chunks=[]),
        preflight_decider=_run_query_preflight(),
    )

    async def collect():
        return [chunk async for chunk in runtime.stream("sales by region")]

    chunks = asyncio.run(collect())

    assert len(chunks) == 1
    assert chunks[0]["type"] == "completed"
    assert chunks[0]["payload"] == {}


def test_query_runtime_and_context_use_embedding_client_protocol():
    assert DataAgentContext.__annotations__["embedding_client"].__forward_arg__ == (
        "EmbeddingClient"
    )
    assert (
        inspect.signature(QueryRuntime.__init__).parameters["embedding_client"].annotation
        == "EmbeddingClient"
    )
    assert inspect.signature(QueryRuntime.__init__).return_annotation == "None"


def test_query_runtime_logs_normalized_event_emission(capfd):
    preflight_decider = FakePreflightDecider(
        {
            "action": "run_query",
            "intent": "data_query",
            "confidence": 0.6,
            "message": None,
            "clarification_questions": [],
            "missing_slots": [],
            "normalized_query": "sales by region",
            "reason": "default_allow",
        }
    )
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
        preflight_decider=preflight_decider,
    )

    async def collect():
        return [chunk async for chunk in runtime.stream("sales by region")]

    chunks = asyncio.run(collect())

    assert chunks[0]["type"] == "progress"

    # Parse JSON log lines from stdout (loguru JSON sink outputs one JSON per log call)
    captured = capfd.readouterr()
    json_lines = [
        json.loads(line)
        for line in captured.out.strip().splitlines()
        if line.strip().startswith("{")
    ]

    # Filter to lifecycle / event records emitted by query_runtime
    runtime_logs = [
        rec for rec in json_lines if rec.get("layer") == "runtime"
    ]

    assert len(runtime_logs) >= 4

    assert runtime_logs[0]["action"] == "query_runtime_started"
    assert runtime_logs[0]["query_text"] == "sales by region"
    assert runtime_logs[0]["status"] == "started"

    assert runtime_logs[1]["action"] == "query_preflight_decision"
    assert runtime_logs[1]["query_text"] == "sales by region"
    assert runtime_logs[1]["status"] == "ok"
    assert runtime_logs[1]["preflight_action"] == "run_query"

    assert runtime_logs[2]["action"] == "query_runtime_event_emitted"
    assert runtime_logs[2]["query_text"] == "sales by region"
    assert runtime_logs[2]["status"] == "ok"
    assert runtime_logs[2]["event_type"] == "progress"
    assert runtime_logs[2]["step"] == "extract_keywords"

    assert runtime_logs[3]["action"] == "query_runtime_completed"
    assert runtime_logs[3]["query_text"] == "sales by region"
    assert runtime_logs[3]["status"] == "ok"
    assert runtime_logs[3]["event_type"] == "completed"
    assert runtime_logs[3]["terminal_state"] == "completed"
    assert "elapsed_ms" in runtime_logs[3]


def test_query_runtime_uses_graph_with_retrieval_selection_node():
    from app.agent.graph import graph_builder

    assert "retrieval_selection" in graph_builder.nodes
    assert "merge_retrieved_info" not in graph_builder.nodes


class FakePreflightDecider:
    def __init__(self, decision):
        self.decision = decision
        self.calls = []

    async def decide(self, query: str):
        self.calls.append(query)
        return self.decision


def test_query_runtime_preflight_run_query_preserves_graph_execution():
    fake_runner = FakeGraphRunner(
        chunks=[{"type": "progress", "step": "extract_keywords", "status": "running"}]
    )
    preflight_decider = FakePreflightDecider(
        {
            "action": "run_query",
            "intent": "data_query",
            "confidence": 0.6,
            "message": None,
            "clarification_questions": [],
            "missing_slots": [],
            "normalized_query": "sales by region",
            "reason": "default_allow",
        }
    )
    runtime = QueryRuntime(
        meta_mysql_repository=object(),
        embedding_client=object(),
        dw_mysql_repository=object(),
        column_qdrant_repository=object(),
        metric_qdrant_repository=object(),
        value_es_repository=object(),
        graph_runner=fake_runner,
        preflight_decider=preflight_decider,
    )

    async def collect():
        return [chunk async for chunk in runtime.stream("sales by region")]

    chunks = asyncio.run(collect())

    assert preflight_decider.calls == ["sales by region"]
    assert len(fake_runner.calls) == 1
    assert chunks[0]["type"] == "progress"
    assert chunks[-1]["type"] == "completed"


def test_query_runtime_preflight_clarification_skips_graph_and_completes():
    fake_runner = FakeGraphRunner(
        chunks=[{"type": "progress", "step": "should_not_run", "status": "running"}]
    )
    preflight_decider = FakePreflightDecider(
        {
            "action": "ask_clarification",
            "intent": "ambiguous_data_query",
            "confidence": 0.9,
            "message": "你想看哪个指标？",
            "clarification_questions": ["你想看哪个指标？"],
            "missing_slots": ["metric"],
            "normalized_query": "最近经营情况怎么样",
            "reason": "missing_metric",
        }
    )
    runtime = QueryRuntime(
        meta_mysql_repository=object(),
        embedding_client=object(),
        dw_mysql_repository=object(),
        column_qdrant_repository=object(),
        metric_qdrant_repository=object(),
        value_es_repository=object(),
        graph_runner=fake_runner,
        preflight_decider=preflight_decider,
    )

    async def collect():
        return [chunk async for chunk in runtime.stream("最近经营情况怎么样")]

    chunks = asyncio.run(collect())

    assert fake_runner.calls == []
    assert [chunk["type"] for chunk in chunks] == ["result", "completed"]
    assert chunks[0]["payload"]["data"] == {
        "kind": "clarification",
        "message": "你想看哪个指标？",
        "questions": ["你想看哪个指标？"],
        "missing_slots": ["metric"],
        "reason": "missing_metric",
    }


def test_query_runtime_preflight_direct_message_skips_graph_and_completes():
    fake_runner = FakeGraphRunner(
        chunks=[{"type": "progress", "step": "should_not_run", "status": "running"}]
    )
    preflight_decider = FakePreflightDecider(
        {
            "action": "direct_message",
            "intent": "chitchat",
            "confidence": 0.95,
            "message": "我主要可以帮你做经营数据查询。",
            "clarification_questions": [],
            "missing_slots": [],
            "normalized_query": "你好",
            "reason": "chitchat",
        }
    )
    runtime = QueryRuntime(
        meta_mysql_repository=object(),
        embedding_client=object(),
        dw_mysql_repository=object(),
        column_qdrant_repository=object(),
        metric_qdrant_repository=object(),
        value_es_repository=object(),
        graph_runner=fake_runner,
        preflight_decider=preflight_decider,
    )

    async def collect():
        return [chunk async for chunk in runtime.stream("你好")]

    chunks = asyncio.run(collect())

    assert fake_runner.calls == []
    assert [chunk["type"] for chunk in chunks] == ["result", "completed"]
    assert chunks[0]["payload"]["data"] == {
        "kind": "message",
        "message": "我主要可以帮你做经营数据查询。",
        "reason": "chitchat",
    }


class RecordingShadowObserver:
    def __init__(self):
        self.calls = []

    async def observe(self, *, query_id, query, metadata):
        self.calls.append({"query_id": query_id, "query": query, "metadata": metadata})


class RaisingShadowObserver:
    async def observe(self, *, query_id, query, metadata):
        raise RuntimeError("shadow observer exploded")


def test_query_runtime_calls_shadow_observer_after_preflight_for_run_query():
    observer = RecordingShadowObserver()
    fake_runner = FakeGraphRunner(
        chunks=[{"type": "progress", "step": "test", "status": "running"}]
    )
    runtime = QueryRuntime(
        meta_mysql_repository=object(),
        embedding_client=object(),
        dw_mysql_repository=object(),
        column_qdrant_repository=object(),
        metric_qdrant_repository=object(),
        value_es_repository=object(),
        graph_runner=fake_runner,
        preflight_decider=_run_query_preflight(),
        shadow_observer=observer,
    )

    async def collect():
        return [chunk async for chunk in runtime.stream("sales by region")]

    chunks = asyncio.run(collect())

    assert len(observer.calls) == 1
    assert observer.calls[0]["query"] == "sales by region"
    assert observer.calls[0]["metadata"]["preflight_action"] == "run_query"
    assert len(fake_runner.calls) == 1
    assert chunks[-1]["type"] == "completed"


def test_query_runtime_shadow_observer_exception_does_not_fail_stream():
    observer = RaisingShadowObserver()
    fake_runner = FakeGraphRunner(
        chunks=[{"type": "progress", "step": "test", "status": "running"}]
    )
    runtime = QueryRuntime(
        meta_mysql_repository=object(),
        embedding_client=object(),
        dw_mysql_repository=object(),
        column_qdrant_repository=object(),
        metric_qdrant_repository=object(),
        value_es_repository=object(),
        graph_runner=fake_runner,
        preflight_decider=_run_query_preflight(),
        shadow_observer=observer,
    )

    async def collect():
        return [chunk async for chunk in runtime.stream("sales by region")]

    chunks = asyncio.run(collect())

    assert len(fake_runner.calls) == 1
    assert chunks[-1]["type"] == "completed"


def test_query_runtime_calls_shadow_observer_for_preflight_direct_message_without_graph():
    observer = RecordingShadowObserver()
    fake_runner = FakeGraphRunner(
        chunks=[{"type": "progress", "step": "should_not_run", "status": "running"}]
    )
    preflight_decider = FakePreflightDecider(
        {
            "action": "direct_message",
            "intent": "chitchat",
            "confidence": 0.95,
            "message": "我主要可以帮你做经营数据查询。",
            "clarification_questions": [],
            "missing_slots": [],
            "normalized_query": "你好",
            "reason": "chitchat",
        }
    )
    runtime = QueryRuntime(
        meta_mysql_repository=object(),
        embedding_client=object(),
        dw_mysql_repository=object(),
        column_qdrant_repository=object(),
        metric_qdrant_repository=object(),
        value_es_repository=object(),
        graph_runner=fake_runner,
        preflight_decider=preflight_decider,
        shadow_observer=observer,
    )

    async def collect():
        return [chunk async for chunk in runtime.stream("你好")]

    chunks = asyncio.run(collect())

    assert len(observer.calls) == 1
    assert observer.calls[0]["metadata"]["preflight_action"] == "direct_message"
    assert fake_runner.calls == []
    assert [chunk["type"] for chunk in chunks] == ["result", "completed"]
