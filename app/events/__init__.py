from __future__ import annotations

__all__ = [
    "CompletedPayload",
    "ErrorPayload",
    "EventEnvelope",
    "EventPayload",
    "EventSource",
    "EventType",
    "ProgressPayload",
    "ProgressStatus",
    "RawGraphChunk",
    "RawGraphProgressChunk",
    "RawGraphResultChunk",
    "ResultPayload",
    "build_completed_event",
    "build_error_event",
    "build_progress_event",
    "build_result_event",
    "normalize_graph_chunk",
]


def __getattr__(name: str):
    if name in set(__all__):
        from app.events.query_events import (
            CompletedPayload,
            ErrorPayload,
            EventEnvelope,
            EventPayload,
            EventSource,
            EventType,
            ProgressPayload,
            ProgressStatus,
            RawGraphChunk,
            RawGraphProgressChunk,
            RawGraphResultChunk,
            ResultPayload,
            build_completed_event,
            build_error_event,
            build_progress_event,
            build_result_event,
            normalize_graph_chunk,
        )

        exports = {
            "CompletedPayload": CompletedPayload,
            "ErrorPayload": ErrorPayload,
            "EventEnvelope": EventEnvelope,
            "EventPayload": EventPayload,
            "EventSource": EventSource,
            "EventType": EventType,
            "ProgressPayload": ProgressPayload,
            "ProgressStatus": ProgressStatus,
            "RawGraphChunk": RawGraphChunk,
            "RawGraphProgressChunk": RawGraphProgressChunk,
            "RawGraphResultChunk": RawGraphResultChunk,
            "ResultPayload": ResultPayload,
            "build_completed_event": build_completed_event,
            "build_error_event": build_error_event,
            "build_progress_event": build_progress_event,
            "build_result_event": build_result_event,
            "normalize_graph_chunk": normalize_graph_chunk,
        }
        return exports[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(__all__)
