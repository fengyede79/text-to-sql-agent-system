"""Tests for Semantic Plan remote provider config, HTTP provider, and server."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from app.conf.app_config import SemanticPlanRuntimeConfig, app_config


# ---------------------------------------------------------------------------
# Task 1: Config defaults
# ---------------------------------------------------------------------------


def test_semantic_plan_runtime_remote_defaults_are_safe():
    cfg = app_config.semantic_plan_runtime
    assert cfg.provider_mode == "disabled"
    assert cfg.remote_url is None
    assert cfg.remote_timeout_seconds == 20


# ---------------------------------------------------------------------------
# Task 2: Remote HTTP provider
# ---------------------------------------------------------------------------


def _cfg(**overrides):
    base = dict(
        mode="assist",
        confidence_threshold=0.7,
        max_keywords=12,
        fallback_to_legacy=True,
        provider_mode="remote",
        base_model_path=None,
        adapter_path=None,
        remote_url="http://semantic-plan.test/semantic-plan",
        remote_timeout_seconds=20,
        max_new_tokens=256,
        device="auto",
    )
    base.update(overrides)
    return SemanticPlanRuntimeConfig(**base)


def _valid_plan():
    return {
        "action": "run_query",
        "intent": "data_query",
        "normalized_query": "fixture",
        "metrics": ["销售额"],
        "dimensions": [],
        "filters": [],
        "time_range": {"text": "", "normalized": None, "grain": None},
        "comparison": {"type": "none", "direction": None, "limit": None, "text": ""},
        "missing_slots": [],
        "retrieval_queries": ["销售额"],
        "risk_flags": [],
        "confidence": 0.9,
        "reason": "remote_fixture",
    }


async def _remote_provider_returns_semantic_plan():
    from app.semantic_plan.model_provider import RemoteSemanticPlanProvider

    async def handler(request: httpx.Request) -> httpx.Response:
        assert json.loads(request.content.decode("utf-8")) == {"query": "查销售额"}
        return httpx.Response(200, json={"plan": _valid_plan()})

    transport = httpx.MockTransport(handler)
    provider = RemoteSemanticPlanProvider(
        remote_url="http://semantic-plan.test/semantic-plan",
        timeout_seconds=20,
        transport=transport,
    )

    plan = await provider.get_plan(query="查销售额")

    assert plan.metrics == ["销售额"]
    assert plan.confidence == 0.9


def test_remote_provider_returns_semantic_plan():
    asyncio.run(_remote_provider_returns_semantic_plan())


async def _remote_provider_raises_on_non_200():
    from app.semantic_plan.model_provider import RemoteSemanticPlanProvider

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "boom"})

    provider = RemoteSemanticPlanProvider(
        remote_url="http://semantic-plan.test/semantic-plan",
        timeout_seconds=20,
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(RuntimeError, match="remote semantic plan request failed"):
        await provider.get_plan(query="查销售额")


def test_remote_provider_raises_on_non_200():
    asyncio.run(_remote_provider_raises_on_non_200())


def test_build_provider_remote_requires_url():
    from app.semantic_plan.model_provider import build_semantic_plan_provider

    with pytest.raises(ValueError, match="remote_url is required"):
        build_semantic_plan_provider(_cfg(remote_url=None))


def test_build_provider_remote_constructs_provider():
    from app.semantic_plan.model_provider import (
        RemoteSemanticPlanProvider,
        build_semantic_plan_provider,
    )

    provider = build_semantic_plan_provider(_cfg())
    assert isinstance(provider, RemoteSemanticPlanProvider)


# ---------------------------------------------------------------------------
# Task 3: Remote server
# ---------------------------------------------------------------------------


def test_remote_server_health_endpoint():
    from fastapi.testclient import TestClient

    from app.semantic_plan.remote_server import create_app

    app = create_app(provider=None)
    client = TestClient(app)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_remote_server_semantic_plan_endpoint():
    from fastapi.testclient import TestClient

    from app.semantic_plan.remote_server import create_app

    class Provider:
        async def get_plan(self, *, query: str):
            from app.semantic_plan.types import SemanticPlan

            return SemanticPlan.model_validate(_valid_plan())

    app = create_app(provider=Provider())
    client = TestClient(app)

    response = client.post("/semantic-plan", json={"query": "查销售额"})

    assert response.status_code == 200
    assert response.json()["plan"]["metrics"] == ["销售额"]


# ---------------------------------------------------------------------------
# Task 3: Structured contract rejection
# ---------------------------------------------------------------------------


def test_remote_server_returns_structured_contract_rejection():
    from fastapi.testclient import TestClient

    from app.semantic_plan.remote_server import create_app

    class Provider:
        async def get_plan(self, *, query: str):
            raise ValueError("semantic_plan_contract_rejected: missing_action")

    app = create_app(provider=Provider())
    client = TestClient(app)

    response = client.post("/semantic-plan", json={"query": "查销售额"})

    assert response.status_code == 200
    payload = response.json()
    assert payload["usable"] is False
    assert payload["plan"] is None
    assert payload["error"]["type"] == "contract_rejected"
    assert payload["error"]["reason"] == "missing_action"


# ---------------------------------------------------------------------------
# Task 4: Remote provider handles unusable payload
# ---------------------------------------------------------------------------


async def _remote_provider_raises_on_unusable_payload():
    from app.semantic_plan.model_provider import RemoteSemanticPlanProvider

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "plan": None,
                "usable": False,
                "error": {"type": "contract_rejected", "reason": "missing_action"},
            },
        )

    provider = RemoteSemanticPlanProvider(
        remote_url="http://semantic-plan.test/semantic-plan",
        timeout_seconds=20,
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(RuntimeError, match="remote semantic plan unusable: contract_rejected: missing_action"):
        await provider.get_plan(query="查销售额")


def test_remote_provider_raises_on_unusable_payload():
    asyncio.run(_remote_provider_raises_on_unusable_payload())
