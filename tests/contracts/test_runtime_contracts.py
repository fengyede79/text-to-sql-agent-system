"""Explicit contract tests for runtime state, context, and SSE payload shapes.

These tests lock the structural assumptions that the rest of the codebase
depends on.  If any of them fail, a boundary contract has drifted and the
corresponding consumer code must be reviewed before the test is updated.
"""

import asyncio
import json
import typing

from app.agent.context import DataAgentContext, EmbeddingClient
from app.runtime import QueryInputState
from app.services.query_service import QueryService


# ---------------------------------------------------------------------------
# QueryInputState contract
# ---------------------------------------------------------------------------


def test_query_input_state_has_exactly_query_key():
    """QueryInputState must remain the minimal graph-entry state."""

    assert set(typing.get_type_hints(QueryInputState).keys()) == {"query"}


# ---------------------------------------------------------------------------
# DataAgentContext contract
# ---------------------------------------------------------------------------

_EXPECTED_CONTEXT_KEYS = {
    "column_qdrant_repository",
    "embedding_client",
    "metric_qdrant_repository",
    "value_es_repository",
    "meta_mysql_repository",
    "dw_mysql_repository",
}


def test_data_agent_context_has_exactly_the_expected_dependency_keys():
    """Renaming, removing, or silently adding a context key must fail."""

    assert set(DataAgentContext.__annotations__.keys()) == _EXPECTED_CONTEXT_KEYS


def test_embedding_client_annotation_is_protocol_based():
    """embedding_client must stay typed through the EmbeddingClient protocol."""

    annotation = DataAgentContext.__annotations__["embedding_client"]

    # The annotation is a forward-ref string under TYPE_CHECKING;
    # verify it references the EmbeddingClient protocol name.
    annotation_str = getattr(annotation, "__forward_arg__", None) or str(annotation)
    assert "EmbeddingClient" in annotation_str


# ---------------------------------------------------------------------------
# SSE payload contract
# ---------------------------------------------------------------------------


class _FakeRuntime:
    """Minimal runtime stand-in that yields predetermined chunks."""

    def __init__(self, chunks):
        self.chunks = chunks

    async def stream(self, query):
        for chunk in self.chunks:
            yield chunk


class _ErrorRuntime:
    """Minimal runtime stand-in that raises immediately."""

    def __init__(self, error: Exception):
        self.error = error

    async def stream(self, query):
        raise self.error
        yield  # unreachable – makes this an async generator


def test_sse_chunks_are_framed_as_data_lines():
    """Every SSE message must follow the ``data: ...\\n\\n`` framing."""

    service = QueryService(
        runtime=_FakeRuntime(chunks=[{"type": "progress", "message": "ok"}])
    )

    async def collect():
        return [msg async for msg in service.query("test")]

    messages = asyncio.run(collect())

    assert len(messages) == 1
    assert messages[0].startswith("data: ")
    assert messages[0].endswith("\n\n")


def test_sse_error_event_contains_type_and_message():
    """An error SSE event must include both ``type`` and ``message`` keys."""

    service = QueryService(runtime=_ErrorRuntime(error=ValueError("bad input")))

    async def collect():
        return [msg async for msg in service.query("test")]

    messages = asyncio.run(collect())

    assert len(messages) == 1

    payload_str = messages[0].removeprefix("data: ").removesuffix("\n\n")
    payload = json.loads(payload_str)

    assert payload["type"] == "error"
    assert payload["message"] == "bad input"


def test_sse_error_event_is_valid_json_with_expected_keys():
    """The error payload must be parseable JSON with exactly the locked keys."""

    service = QueryService(runtime=_ErrorRuntime(error=RuntimeError("boom")))

    async def collect():
        return [msg async for msg in service.query("test")]

    messages = asyncio.run(collect())

    payload_str = messages[0].removeprefix("data: ").removesuffix("\n\n")
    payload = json.loads(payload_str)

    assert set(payload.keys()) == {"type", "message"}


def test_sse_progress_event_contains_type_step_and_status():
    """A progress event must carry ``type``, ``step`` and ``status`` keys."""

    progress_event = {"type": "progress", "step": "抽取关键词", "status": "running"}
    service = QueryService(runtime=_FakeRuntime(chunks=[progress_event]))

    async def collect():
        return [msg async for msg in service.query("test")]

    messages = asyncio.run(collect())

    payload_str = messages[0].removeprefix("data: ").removesuffix("\n\n")
    payload = json.loads(payload_str)

    assert payload["type"] == "progress"
    assert isinstance(payload["step"], str)
    assert payload["status"] in {"running", "success", "error"}


def test_sse_result_event_contains_type_and_data():
    """A result event must carry ``type`` and ``data`` keys."""

    result_event = {"type": "result", "data": [{"col1": "val1"}]}
    service = QueryService(runtime=_FakeRuntime(chunks=[result_event]))

    async def collect():
        return [msg async for msg in service.query("test")]

    messages = asyncio.run(collect())

    payload_str = messages[0].removeprefix("data: ").removesuffix("\n\n")
    payload = json.loads(payload_str)

    assert payload["type"] == "result"
    assert "data" in payload
