"""Explicit contract tests for runtime state, context, and SSE payload shapes.

These tests lock the structural assumptions that the rest of the codebase
depends on.  If any of them fail, a boundary contract has drifted and the
corresponding consumer code must be reviewed before the test is updated.
"""

import asyncio
import json
import typing

from app.agent.context import DataAgentContext, EmbeddingClient
from app.events import (
    build_completed_event,
    build_error_event,
    build_progress_event,
    build_result_event,
)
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
    "semantic_plan_provider",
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
    assert payload["payload"]["message"] == "bad input"


def test_sse_error_event_is_valid_json_with_expected_keys():
    """The error payload must be parseable JSON with the locked envelope keys."""

    service = QueryService(runtime=_ErrorRuntime(error=RuntimeError("boom")))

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


def test_sse_progress_event_uses_envelope_and_payload():
    """A progress SSE event must be a full envelope with progress payload."""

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


def test_sse_result_event_uses_envelope_and_payload():
    """A result SSE event must be a full envelope with result payload."""

    result_event = build_result_event(data=[{"col1": "val1"}])
    service = QueryService(runtime=_FakeRuntime(chunks=[result_event]))

    async def collect():
        return [msg async for msg in service.query("test")]

    messages = asyncio.run(collect())

    payload_str = messages[0].removeprefix("data: ").removesuffix("\n\n")
    payload = json.loads(payload_str)

    assert payload["type"] == "result"
    assert payload["payload"] == {"data": [{"col1": "val1"}]}


def test_sse_completed_event_uses_envelope_and_empty_payload():
    """A completed SSE event must be a full envelope with empty payload."""

    completed_event = build_completed_event()
    service = QueryService(runtime=_FakeRuntime(chunks=[completed_event]))

    async def collect():
        return [msg async for msg in service.query("test")]

    messages = asyncio.run(collect())

    payload_str = messages[0].removeprefix("data: ").removesuffix("\n\n")
    payload = json.loads(payload_str)

    assert payload["type"] == "completed"
    assert payload["payload"] == {}


# ---------------------------------------------------------------------------
# DataAgentState retrieval-selection contract
# ---------------------------------------------------------------------------

from app.agent.state import DataAgentState


def test_data_agent_state_includes_retrieval_selection_fields():
    expected_keys = {
        "query",
        "keywords",
        "retrieved_column_infos",
        "retrieved_metric_infos",
        "retrieved_value_infos",
        "recalled_metric_hits",
        "recalled_column_hits",
        "recalled_value_hits",
        "metric_candidates",
        "column_candidates",
        "value_candidates",
        "table_candidates",
        "retrieval_selection_result",
        "retrieval_prompt_context",
        "table_infos",
        "metric_infos",
        "date_info",
        "db_info",
        "sql",
        "error",
    }

    assert expected_keys.issubset(set(DataAgentState.__annotations__.keys()))


# ---------------------------------------------------------------------------
# RecallHitState contract
# ---------------------------------------------------------------------------

from app.agent.state import RecallHitState


def test_recall_hit_state_has_score_and_keyword_summary_fields():
    assert set(RecallHitState.__annotations__.keys()) == {
        "entity_id",
        "entity_name",
        "score",
        "payload",
        "matched_keywords",
        "match_count",
        "score_history",
    }


# ---------------------------------------------------------------------------
# DataAgentState SQL-correction contract
# ---------------------------------------------------------------------------


def test_data_agent_state_has_sql_correction_fields():
    required_keys = {
        "sql",
        "generated_sql",
        "current_sql",
        "sql_validation_result",
        "sql_execution_result",
        "sql_classifier_result",
        "sql_failure_class",
        "sql_failure_detail",
        "sql_repair_count",
        "sql_repair_history",
        "final_sql",
        "final_sql_status",
        "sql_stopped_reason",
        "sql_correction_summary",
        "error",
    }

    assert required_keys.issubset(set(DataAgentState.__annotations__.keys()))


# ---------------------------------------------------------------------------
# DataAgentState SQL safety contract
# ---------------------------------------------------------------------------


def test_data_agent_state_has_sql_safety_fields():
    required_keys = {
        "sql_safety_result",
        "sql_safety_status",
        "sql_safety_violations",
        "sql_safety_warnings",
    }

    assert required_keys.issubset(set(DataAgentState.__annotations__.keys()))

# ---------------------------------------------------------------------------
# DataAgentState recovery contract
# ---------------------------------------------------------------------------


def test_data_agent_state_has_recovery_fields():
    required_keys = {
        "active_query",
        "recovery_triggered",
        "recovery_reason",
        "recovery_attempt_count",
        "recovery_max_attempts",
        "recovery_status",
        "recovery_diagnosis",
        "recovery_action",
        "recovery_plan",
        "recovery_retrieval_query",
        "recovery_target_slots",
        "recovery_avoid",
        "recovery_history",
        "recovery_final_message",
        "recovery_source",
    }

    assert required_keys.issubset(set(DataAgentState.__annotations__.keys()))


# ---------------------------------------------------------------------------
# DataAgentState attempted retrieval queries contract
# ---------------------------------------------------------------------------


def test_data_agent_state_has_attempted_retrieval_queries():
    assert "attempted_retrieval_queries" in DataAgentState.__annotations__
