from collections.abc import AsyncIterator
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.api.dependencies import get_query_service
from main import app


class FakeQueryService:
    def __init__(self, messages: list[str]) -> None:
        self.messages = messages
        self.queries: list[str] = []

    async def query(self, query: str) -> AsyncIterator[str]:
        self.queries.append(query)
        for message in self.messages:
            yield message


def test_query_route_streams_sse_messages_from_query_service():
    fake_service = FakeQueryService(
        messages=[
            'data: {"event_id": "evt-1", "type": "progress", "source": "query_runtime", "timestamp": "2026-06-30T00:00:00+00:00", "payload": {"step": "retrieve_columns", "status": "running"}}\n\n',
            'data: {"event_id": "evt-2", "type": "completed", "source": "query_runtime", "timestamp": "2026-06-30T00:00:01+00:00", "payload": {}}\n\n',
        ]
    )
    app.dependency_overrides[get_query_service] = lambda: fake_service

    try:
        client = TestClient(app)
        response = client.post("/api/query", json={"query": "sales by region"})
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.text == (
        'data: {"event_id": "evt-1", "type": "progress", "source": "query_runtime", "timestamp": "2026-06-30T00:00:00+00:00", "payload": {"step": "retrieve_columns", "status": "running"}}\n\n'
        'data: {"event_id": "evt-2", "type": "completed", "source": "query_runtime", "timestamp": "2026-06-30T00:00:01+00:00", "payload": {}}\n\n'
    )
    assert fake_service.queries == ["sales by region"]


def test_query_route_logs_request_lifecycle():
    fake_service = FakeQueryService(
        messages=[
            'data: {"event_id": "evt-1", "type": "completed", "source": "query_runtime", "timestamp": "2026-06-30T00:00:01+00:00", "payload": {}}\n\n',
        ]
    )
    app.dependency_overrides[get_query_service] = lambda: fake_service

    try:
        with patch("app.api.routers.query_router.logger") as logger_mock:
            client = TestClient(app)
            response = client.post("/api/query", json={"query": "sales by region"})
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert logger_mock.bind.called
