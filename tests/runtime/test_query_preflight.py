import asyncio
from pathlib import Path

from app.conf.app_config import app_config
from app.runtime.query_preflight import RuleBasedQueryPreflightDecider


def test_app_config_exposes_preflight_model_settings():
    assert app_config.preflight.enable_semantic is True
    assert app_config.preflight.local_model_name == "preflight-qwen2.5:0.5b"
    assert app_config.preflight.local_base_url == "http://127.0.0.1:11434"
    assert app_config.preflight.fallback_model_name == "qwen-plus"
    assert app_config.preflight.confidence_threshold == 0.75


def test_rule_decider_handles_only_clear_hard_cases():
    decider = RuleBasedQueryPreflightDecider()

    assert asyncio.run(decider.decide("   "))["action"] == "ask_clarification"
    assert asyncio.run(decider.decide("你好"))["action"] == "direct_message"
    assert asyncio.run(decider.decide("看一下"))["action"] == "ask_clarification"
    assert asyncio.run(decider.decide("帮我写一首诗"))["action"] == "direct_message"

    default_decision = asyncio.run(decider.decide("最近感觉销售不太好，帮我看看哪里有问题"))
    assert default_decision["action"] == "run_query"
    assert default_decision["reason"] == "default_allow_semantic_check"


def test_preflight_prompt_requires_strict_json():
    prompt = Path("prompts/query_preflight_decision.prompt").read_text(encoding="utf-8")

    assert "Return strict JSON only" in prompt
    assert "run_query" in prompt
    assert "ask_clarification" in prompt
    assert "direct_message" in prompt
