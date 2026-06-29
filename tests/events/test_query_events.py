from app.events import (
    build_completed_event,
    build_error_event,
    build_progress_event,
    build_result_event,
    normalize_graph_chunk,
)


def test_build_progress_event_wraps_step_and_status_in_standard_envelope():
    event = build_progress_event(
        step="extract_keywords",
        status="running",
    )

    assert event["type"] == "progress"
    assert event["source"] == "query_runtime"
    assert "event_id" in event
    assert "timestamp" in event
    assert event["payload"] == {
        "step": "extract_keywords",
        "status": "running",
    }


def test_build_result_event_wraps_data_in_standard_envelope():
    event = build_result_event(data={"sql": "select 1"})

    assert event["type"] == "result"
    assert event["payload"] == {"data": {"sql": "select 1"}}


def test_build_error_event_wraps_message_in_standard_envelope():
    event = build_error_event(message="mid-stream boom")

    assert event["type"] == "error"
    assert event["payload"] == {"message": "mid-stream boom"}


def test_build_completed_event_uses_empty_payload():
    event = build_completed_event()

    assert event["type"] == "completed"
    assert event["payload"] == {}


def test_normalize_graph_chunk_wraps_raw_progress_chunk():
    event = normalize_graph_chunk(
        {
            "type": "progress",
            "step": "extract_keywords",
            "status": "running",
        }
    )

    assert event["type"] == "progress"
    assert event["payload"] == {
        "step": "extract_keywords",
        "status": "running",
    }


def test_normalize_graph_chunk_wraps_raw_result_chunk():
    event = normalize_graph_chunk(
        {
            "type": "result",
            "data": {"sql": "select 1"},
        }
    )

    assert event["type"] == "result"
    assert event["payload"] == {"data": {"sql": "select 1"}}
