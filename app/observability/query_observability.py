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
