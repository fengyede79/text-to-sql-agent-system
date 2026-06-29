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
