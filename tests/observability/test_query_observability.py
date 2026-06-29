import json

from app.core.context import request_id_ctx_var
from app.core.log import inject_request_id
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


def test_inject_request_id_reads_current_request_context():
    token = request_id_ctx_var.set("req-123")
    try:
        record = {"extra": {}}
        inject_request_id(record)
    finally:
        request_id_ctx_var.reset(token)

    assert record["extra"]["request_id"] == "req-123"
