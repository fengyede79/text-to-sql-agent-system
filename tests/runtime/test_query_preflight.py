import asyncio
import json
from dataclasses import dataclass
from pathlib import Path

from app.conf.app_config import app_config
from app.runtime.query_preflight import (
    RuleBasedQueryPreflightDecider,
    SemanticQueryPreflightDecider,
    _render_prompt,
    parse_preflight_decision,
)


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


@dataclass
class FakeLLMResponse:
    content: str


class FakeAsyncLLM:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    async def ainvoke(self, prompt: str):
        self.calls.append(prompt)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return FakeLLMResponse(content=response)


def _decision_json(**overrides):
    payload = {
        "action": "ask_clarification",
        "intent": "ambiguous_data_query",
        "confidence": 0.84,
        "message": "你想看哪个指标？",
        "clarification_questions": ["你想看哪个指标？"],
        "missing_slots": ["metric"],
        "normalized_query": "最近经营情况怎么样",
        "reason": "missing_metric",
    }
    payload.update(overrides)
    return json.dumps(payload, ensure_ascii=False)


def test_preflight_prompt_rendering_preserves_json_schema_braces():
    rendered = _render_prompt(
        'schema: {"action": "run_query"}\nUser query:\n{query}',
        query="最近经营情况怎么样",
    )

    assert '{"action": "run_query"}' in rendered
    assert "最近经营情况怎么样" in rendered


def test_parse_preflight_decision_accepts_json_fenced_model_output():
    decision = parse_preflight_decision(
        "```json\n" + _decision_json(action="run_query") + "\n```",
        original_query="最近经营情况怎么样",
    )

    assert decision["action"] == "run_query"
    assert decision["message"] is None


def test_semantic_decider_uses_small_model_when_confident():
    small_llm = FakeAsyncLLM([_decision_json(confidence=0.84)])
    fallback_llm = FakeAsyncLLM([_decision_json(confidence=0.9, action="run_query")])
    decider = SemanticQueryPreflightDecider(
        small_llm=small_llm,
        fallback_llm=fallback_llm,
        confidence_threshold=0.75,
    )

    decision = asyncio.run(decider.decide("最近经营情况怎么样"))

    assert decision["action"] == "ask_clarification"
    assert decision["confidence"] == 0.84
    assert len(small_llm.calls) == 1
    assert fallback_llm.calls == []


def test_semantic_decider_uses_fallback_model_for_low_confidence():
    small_llm = FakeAsyncLLM([_decision_json(confidence=0.51, reason="weak_guess")])
    fallback_llm = FakeAsyncLLM([_decision_json(confidence=0.88, action="run_query", reason="fallback_confident")])
    decider = SemanticQueryPreflightDecider(
        small_llm=small_llm,
        fallback_llm=fallback_llm,
        confidence_threshold=0.75,
    )

    decision = asyncio.run(decider.decide("最近经营情况怎么样"))

    assert decision["action"] == "run_query"
    assert decision["reason"] == "fallback_confident"
    assert len(small_llm.calls) == 1
    assert len(fallback_llm.calls) == 1


def test_semantic_decider_defaults_to_run_query_when_both_models_fail():
    small_llm = FakeAsyncLLM([ValueError("small unavailable")])
    fallback_llm = FakeAsyncLLM([ValueError("fallback unavailable")])
    decider = SemanticQueryPreflightDecider(
        small_llm=small_llm,
        fallback_llm=fallback_llm,
        confidence_threshold=0.75,
    )

    decision = asyncio.run(decider.decide("最近经营情况怎么样"))

    assert decision["action"] == "run_query"
    assert decision["reason"] == "semantic_preflight_failed_default_allow"
