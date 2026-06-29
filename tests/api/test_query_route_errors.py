"""HTTP-level regression tests for /api/query error-path SSE behaviour.

These tests verify that the route layer correctly surfaces runtime and
service failures as SSE error events rather than silent structural
regressions.
"""

from collections.abc import AsyncIterator
import json

from fastapi.testclient import TestClient

from app.api.dependencies import get_query_service
from main import app


class _ErrorQueryService:
    """Fake QueryService that yields an SSE error payload."""

    def __init__(self, error_message: str = "something went wrong") -> None:
        self.error_message = error_message
        self.queries: list[str] = []

    async def query(self, query: str) -> AsyncIterator[str]:
        self.queries.append(query)
        error = {
            "event_id": "evt-error",
            "type": "error",
            "source": "query_runtime",
            "timestamp": "2026-06-30T00:00:00+00:00",
            "payload": {"message": self.error_message},
        }
        yield f"data: {json.dumps(error)}\n\n"


class _PartialErrorQueryService:
    """Fake QueryService that yields one chunk then an error."""

    def __init__(self) -> None:
        self.queries: list[str] = []

    async def query(self, query: str) -> AsyncIterator[str]:
        self.queries.append(query)
        yield 'data: {"event_id": "evt-progress", "type": "progress", "source": "query_runtime", "timestamp": "2026-06-30T00:00:00+00:00", "payload": {"step": "retrieve_columns", "status": "running"}}\n\n'
        error = {
            "event_id": "evt-error",
            "type": "error",
            "source": "query_runtime",
            "timestamp": "2026-06-30T00:00:01+00:00",
            "payload": {"message": "mid-stream failure"},
        }
        yield f"data: {json.dumps(error)}\n\n"


def test_query_route_returns_sse_error_on_service_failure():
    fake_service = _ErrorQueryService(error_message="boom")
    app.dependency_overrides[get_query_service] = lambda: fake_service

    try:
        client = TestClient(app)
        response = client.post("/api/query", json={"query": "test question"})
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert "data: " in response.text
    assert '"type": "error"' in response.text
    assert '"payload": {"message": "boom"}' in response.text


def test_query_route_streams_partial_chunks_then_error():
    fake_service = _PartialErrorQueryService()
    app.dependency_overrides[get_query_service] = lambda: fake_service

    try:
        client = TestClient(app)
        response = client.post("/api/query", json={"query": "test question"})
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")

    lines = response.text.split("\n\n")
    data_lines = [line for line in lines if line.startswith("data: ")]
    assert len(data_lines) == 2
    assert '"type": "progress"' in data_lines[0]
    assert '"payload": {"step": "retrieve_columns", "status": "running"}' in data_lines[0]
    assert '"type": "error"' in data_lines[1]
