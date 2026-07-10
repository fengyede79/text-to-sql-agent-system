"""Tests for SemanticPlan real model provider config and factory."""

from __future__ import annotations

import pytest

from app.conf.app_config import app_config


# ---------------------------------------------------------------------------
# Task 1: Config defaults
# ---------------------------------------------------------------------------


def test_semantic_plan_runtime_provider_defaults_are_safe():
    cfg = app_config.semantic_plan_runtime
    assert cfg.mode == "legacy"
    assert cfg.provider_mode == "disabled"
    assert cfg.base_model_path is None
    assert cfg.adapter_path is None
    assert cfg.max_new_tokens == 256
    assert cfg.device == "auto"


# ---------------------------------------------------------------------------
# Task 2: Provider factory
# ---------------------------------------------------------------------------


def _cfg(**overrides):
    from app.conf.app_config import SemanticPlanRuntimeConfig

    base = dict(
        mode="legacy",
        confidence_threshold=0.7,
        max_keywords=12,
        fallback_to_legacy=True,
        provider_mode="disabled",
        base_model_path=None,
        adapter_path=None,
        max_new_tokens=256,
        device="auto",
    )
    base.update(overrides)
    return SemanticPlanRuntimeConfig(**base)


def test_build_provider_disabled_returns_none():
    from app.semantic_plan.model_provider import build_semantic_plan_provider

    assert build_semantic_plan_provider(_cfg()) is None


def test_build_provider_fixture_returns_provider():
    from app.semantic_plan.model_provider import build_semantic_plan_provider

    provider = build_semantic_plan_provider(_cfg(provider_mode="fixture"))
    assert provider is not None


def test_build_provider_model_requires_paths():
    from app.semantic_plan.model_provider import build_semantic_plan_provider

    with pytest.raises(ValueError, match="base_model_path and adapter_path are required"):
        build_semantic_plan_provider(_cfg(provider_mode="model"))


def test_build_provider_model_constructs_hf_provider(tmp_path):
    from app.semantic_plan.model_provider import (
        HFLoRASemanticPlanProvider,
        build_semantic_plan_provider,
    )

    provider = build_semantic_plan_provider(
        _cfg(
            provider_mode="model",
            base_model_path=str(tmp_path / "base"),
            adapter_path=str(tmp_path / "adapter"),
        )
    )
    assert isinstance(provider, HFLoRASemanticPlanProvider)


# ---------------------------------------------------------------------------
# Task 4: HFLoRA provider lightweight tests (no GPU)
# ---------------------------------------------------------------------------


def test_hf_lora_provider_stores_paths(tmp_path):
    from app.semantic_plan.model_provider import HFLoRASemanticPlanProvider

    provider = HFLoRASemanticPlanProvider(
        base_model_path=str(tmp_path / "base"),
        adapter_path=str(tmp_path / "adapter"),
        max_new_tokens=128,
        device="cpu",
    )
    assert provider.base_model_path == str(tmp_path / "base")
    assert provider.adapter_path == str(tmp_path / "adapter")
    assert provider.max_new_tokens == 128
    assert provider.device == "cpu"


def test_hf_lora_provider_uses_training_chat_template():
    from app.semantic_plan.model_provider import HFLoRASemanticPlanProvider

    prompt = HFLoRASemanticPlanProvider._build_prompt("统计各地区的销售总额")

    assert prompt.startswith("<|im_start|>system\n")
    assert "你是一个电商数据分析助手。根据用户的自然语言问题，输出一个结构化的 SemanticPlan JSON 对象。" in prompt
    assert "<|im_end|>\n<|im_start|>user\n统计各地区的销售总额<|im_end|>" in prompt
    assert prompt.endswith("<|im_start|>assistant\n")
    assert "JSON:" not in prompt


def test_fixture_provider_returns_valid_semantic_plan():
    import asyncio

    from app.semantic_plan.model_provider import FixtureSemanticPlanProvider
    from app.semantic_plan.types import SemanticPlan

    provider = FixtureSemanticPlanProvider()

    plan = asyncio.run(provider.get_plan(query="test"))
    assert isinstance(plan, SemanticPlan)
    assert plan.action == "run_query"
    assert plan.confidence > 0
