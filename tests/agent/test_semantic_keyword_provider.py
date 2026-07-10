from __future__ import annotations

import asyncio

import pytest

from app.conf.app_config import SemanticPlanRuntimeConfig
from app.conf.app_config import app_config


VALID_PLAN_DICT = {
    "action": "run_query",
    "intent": "data_query",
    "normalized_query": "最近7天销售额",
    "metrics": ["销售额"],
    "dimensions": ["门店"],
    "filters": [],
    "time_range": {"text": "最近7天", "normalized": None, "grain": "day"},
    "comparison": {"type": "none", "direction": None, "limit": None, "text": ""},
    "missing_slots": [],
    "retrieval_queries": ["销售额", "门店"],
    "risk_flags": [],
    "confidence": 0.9,
    "reason": "fixture",
}


# --- Task 1: Config tests ---


def test_semantic_plan_runtime_defaults_to_legacy():
    assert app_config.semantic_plan_runtime.mode == "legacy"
    assert app_config.semantic_plan_runtime.confidence_threshold == 0.7
    assert app_config.semantic_plan_runtime.max_keywords == 12
    assert app_config.semantic_plan_runtime.fallback_to_legacy is True


# --- Task 2: Legacy keyword builder ---


def test_build_legacy_keywords_includes_original_query():
    from app.agent.semantic_keyword_provider import build_legacy_keywords

    query = "最近7天销售额"
    keywords = build_legacy_keywords(query)
    assert query in keywords
    assert len(keywords) >= 1


def test_build_legacy_keywords_returns_list_of_strings():
    from app.agent.semantic_keyword_provider import build_legacy_keywords

    keywords = build_legacy_keywords("统计各门店本月销售额")
    assert all(isinstance(k, str) for k in keywords)
    assert len(keywords) >= 1


# --- Task 3: Assist provider ---


def test_legacy_mode_returns_legacy_keywords():
    from app.agent.semantic_keyword_provider import build_keywords_for_runtime

    config = SemanticPlanRuntimeConfig(
        mode="legacy", confidence_threshold=0.7, max_keywords=12, fallback_to_legacy=True
    )

    async def run():
        return await build_keywords_for_runtime(query="最近7天销售额", config=config)

    result = asyncio.run(run())
    assert result["source"] == "legacy"
    assert result["fallback_used"] is False
    assert result["semantic_keywords_used"] is False
    assert len(result["keywords"]) >= 1


def test_assist_mode_uses_semantic_keywords_when_plan_valid():
    from app.agent.semantic_keyword_provider import build_keywords_for_runtime
    from app.semantic_plan.types import SemanticPlan

    config = SemanticPlanRuntimeConfig(
        mode="assist", confidence_threshold=0.7, max_keywords=12, fallback_to_legacy=True
    )
    plan = SemanticPlan.model_validate(VALID_PLAN_DICT)

    class FixtureProvider:
        async def get_plan(self, *, query: str) -> SemanticPlan:
            return plan

    async def run():
        return await build_keywords_for_runtime(
            query="最近7天销售额", config=config, provider=FixtureProvider()
        )

    result = asyncio.run(run())
    assert result["source"] == "semantic_plan"
    assert result["semantic_keywords_used"] is True
    assert result["fallback_used"] is False
    assert "销售额" in result["keywords"]


def test_assist_mode_falls_back_on_low_confidence():
    from app.agent.semantic_keyword_provider import build_keywords_for_runtime
    from app.semantic_plan.types import SemanticPlan

    config = SemanticPlanRuntimeConfig(
        mode="assist", confidence_threshold=0.95, max_keywords=12, fallback_to_legacy=True
    )
    low_conf = {**VALID_PLAN_DICT, "confidence": 0.5}
    plan = SemanticPlan.model_validate(low_conf)

    class FixtureProvider:
        async def get_plan(self, *, query: str) -> SemanticPlan:
            return plan

    async def run():
        return await build_keywords_for_runtime(
            query="最近7天销售额", config=config, provider=FixtureProvider()
        )

    result = asyncio.run(run())
    assert result["source"] == "semantic_plan_fallback_legacy"
    assert result["semantic_keywords_used"] is False
    assert result["fallback_used"] is True
    assert len(result["keywords"]) >= 1


def test_assist_mode_falls_back_on_provider_exception():
    from app.agent.semantic_keyword_provider import build_keywords_for_runtime

    config = SemanticPlanRuntimeConfig(
        mode="assist", confidence_threshold=0.7, max_keywords=12, fallback_to_legacy=True
    )

    class BrokenProvider:
        async def get_plan(self, *, query: str):
            raise RuntimeError("model unavailable")

    async def run():
        return await build_keywords_for_runtime(
            query="最近7天销售额", config=config, provider=BrokenProvider()
        )

    result = asyncio.run(run())
    assert result["source"] == "semantic_plan_fallback_legacy"
    assert result["semantic_keywords_used"] is False
    assert result["fallback_used"] is True
    assert len(result["keywords"]) >= 1


def test_assist_mode_without_provider_falls_back():
    from app.agent.semantic_keyword_provider import build_keywords_for_runtime

    config = SemanticPlanRuntimeConfig(
        mode="assist", confidence_threshold=0.7, max_keywords=12, fallback_to_legacy=True
    )

    async def run():
        return await build_keywords_for_runtime(query="最近7天销售额", config=config, provider=None)

    result = asyncio.run(run())
    assert result["source"] == "semantic_plan_fallback_legacy"
    assert result["fallback_used"] is True
    assert len(result["keywords"]) >= 1


# --- Task 5: Fixture provider smoke test ---


def test_fixture_provider_smoke_test_keywords_include_semantic_fields():
    from app.agent.semantic_keyword_provider import build_keywords_for_runtime
    from app.semantic_plan.types import SemanticPlan

    config = SemanticPlanRuntimeConfig(
        mode="assist", confidence_threshold=0.7, max_keywords=12, fallback_to_legacy=True
    )
    plan = SemanticPlan.model_validate(VALID_PLAN_DICT)

    class FixtureProvider:
        async def get_plan(self, *, query: str) -> SemanticPlan:
            return plan

    async def run():
        return await build_keywords_for_runtime(
            query="最近7天销售额", config=config, provider=FixtureProvider()
        )

    result = asyncio.run(run())
    assert result["semantic_keywords_used"] is True
    assert result["source"] == "semantic_plan"
    # retrieval_queries + metrics should appear
    assert "销售额" in result["keywords"]
    assert "门店" in result["keywords"]


# --- Provider injection tests ---


def test_disabled_provider_raises():
    from app.agent.semantic_keyword_provider import DisabledSemanticPlanProvider

    provider = DisabledSemanticPlanProvider()
    with pytest.raises(RuntimeError):
        asyncio.run(provider.get_plan(query="test"))


def test_disabled_provider_triggers_fallback():
    from app.agent.semantic_keyword_provider import (
        DisabledSemanticPlanProvider,
        build_keywords_for_runtime,
    )

    config = SemanticPlanRuntimeConfig(
        mode="assist", confidence_threshold=0.7, max_keywords=12, fallback_to_legacy=True
    )

    async def run():
        return await build_keywords_for_runtime(
            query="最近7天销售额",
            config=config,
            provider=DisabledSemanticPlanProvider(),
        )

    result = asyncio.run(run())
    assert result["source"] == "semantic_plan_fallback_legacy"
    assert result["fallback_used"] is True
    assert len(result["keywords"]) >= 1


def test_fixture_provider_returns_plan():
    from app.agent.semantic_keyword_provider import FixtureSemanticPlanProvider
    from app.semantic_plan.types import SemanticPlan

    plan = SemanticPlan.model_validate(VALID_PLAN_DICT)
    provider = FixtureSemanticPlanProvider(plan)

    result = asyncio.run(provider.get_plan(query="test"))
    assert result.action == "run_query"
    assert result.confidence == 0.9


def test_build_semantic_plan_provider_returns_disabled():
    from app.runtime.builders import build_semantic_plan_provider

    config = SemanticPlanRuntimeConfig(
        mode="legacy", confidence_threshold=0.7, max_keywords=12, fallback_to_legacy=True,
        provider_mode="disabled", base_model_path=None, adapter_path=None,
        max_new_tokens=256, device="auto",
    )
    provider = build_semantic_plan_provider(config)
    assert provider is None


def test_build_semantic_plan_provider_assist_also_disabled():
    from app.runtime.builders import build_semantic_plan_provider

    config = SemanticPlanRuntimeConfig(
        mode="assist", confidence_threshold=0.7, max_keywords=12, fallback_to_legacy=True,
        provider_mode="disabled", base_model_path=None, adapter_path=None,
        max_new_tokens=256, device="auto",
    )
    provider = build_semantic_plan_provider(config)
    assert provider is None
