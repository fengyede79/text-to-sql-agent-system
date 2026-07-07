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

    # identity / capability routing
    identity_decision = asyncio.run(decider.decide("\u4f60\u662f\u8c01\uff1f"))
    assert identity_decision["action"] == "direct_message"
    assert identity_decision["intent"] == "chitchat"
    assert identity_decision["reason"] == "identity_query"

    capability_decision = asyncio.run(decider.decide("\u4f60\u80fd\u505a\u4ec0\u4e48\uff1f"))
    assert capability_decision["action"] == "direct_message"
    assert capability_decision["intent"] == "guidance"
    assert capability_decision["reason"] == "capability_query"

    default_decision = asyncio.run(decider.decide("最近感觉销售不太好，帮我看看哪里有问题"))
    assert default_decision["action"] == "run_query"
    assert default_decision["reason"] == "default_allow_semantic_check"


def test_preflight_prompt_requires_strict_json():
    prompt = Path("prompts/query_preflight_decision.prompt").read_text(encoding="utf-8")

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
    # auto-fix intent to match action when caller overrides action
    if "action" in overrides and "intent" not in overrides:
        action_intent = {
            "run_query": "data_query",
            "ask_clarification": "ambiguous_data_query",
            "direct_message": "chitchat",
        }
        payload["intent"] = action_intent.get(overrides["action"], payload["intent"])
    return json.dumps(payload, ensure_ascii=False)


def test_preflight_prompt_rendering_preserves_json_schema_braces():
    rendered = _render_prompt(
        'schema: {"action": "run_query"}\nUser query:\n{query}',
        query="最近经营情况怎么样",
    )

    assert '{"action": "run_query"}' in rendered
    assert "最近经营情况怎么样" in rendered


def test_parse_preflight_decision_rejects_missing_required_fields():
    import pytest

    with pytest.raises(ValueError, match="preflight validation failed"):
        parse_preflight_decision(
            '{"action": "run_query"}',
            original_query="sales",
        )


def test_parse_preflight_decision_rejects_invalid_confidence_range():
    import pytest

    with pytest.raises(ValueError, match="preflight validation failed"):
        parse_preflight_decision(
            _decision_json(confidence=1.5),
            original_query="sales",
        )


def test_parse_preflight_decision_rejects_action_intent_conflict():
    import pytest

    with pytest.raises(ValueError, match="preflight validation failed"):
        parse_preflight_decision(
            _decision_json(action="run_query", intent="chitchat"),
            original_query="hello",
        )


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


def test_hybrid_skips_semantic_when_rule_has_hard_decision():
    from app.runtime.query_preflight import (
        HybridQueryPreflightDecider,
        QueryPreflightDecision,
    )

    class FixedAsyncDecider:
        def __init__(self, decision):
            self.decision = decision
            self.calls = []

        async def decide(self, query: str) -> QueryPreflightDecision:
            self.calls.append(query)
            return self.decision

    rule_decider = FixedAsyncDecider(
        {
            "action": "direct_message",
            "intent": "chitchat",
            "confidence": 0.95,
            "message": "你好",
            "clarification_questions": [],
            "missing_slots": [],
            "normalized_query": "你好",
            "reason": "chitchat",
        }
    )
    semantic_decider = FixedAsyncDecider(
        {
            "action": "run_query",
            "intent": "data_query",
            "confidence": 0.8,
            "message": None,
            "clarification_questions": [],
            "missing_slots": [],
            "normalized_query": "你好",
            "reason": "semantic",
        }
    )
    hybrid = HybridQueryPreflightDecider(rule_decider=rule_decider, semantic_decider=semantic_decider)

    decision = asyncio.run(hybrid.decide("你好"))

    assert decision["reason"] == "chitchat"
    assert rule_decider.calls == ["你好"]
    assert semantic_decider.calls == []


def test_hybrid_uses_semantic_when_rule_default_allows():
    from app.runtime.query_preflight import (
        HybridQueryPreflightDecider,
        QueryPreflightDecision,
    )

    class FixedAsyncDecider:
        def __init__(self, decision):
            self.decision = decision
            self.calls = []

        async def decide(self, query: str) -> QueryPreflightDecision:
            self.calls.append(query)
            return self.decision

    rule_decider = FixedAsyncDecider(
        {
            "action": "run_query",
            "intent": "data_query",
            "confidence": 0.6,
            "message": None,
            "clarification_questions": [],
            "missing_slots": [],
            "normalized_query": "最近经营情况怎么样",
            "reason": "default_allow_semantic_check",
        }
    )
    semantic_decider = FixedAsyncDecider(
        {
            "action": "ask_clarification",
            "intent": "ambiguous_data_query",
            "confidence": 0.82,
            "message": "你想看哪个指标？",
            "clarification_questions": ["你想看哪个指标？"],
            "missing_slots": ["metric"],
            "normalized_query": "最近经营情况怎么样",
            "reason": "missing_metric",
        }
    )
    hybrid = HybridQueryPreflightDecider(rule_decider=rule_decider, semantic_decider=semantic_decider)

    decision = asyncio.run(hybrid.decide("最近经营情况怎么样"))

    assert decision["action"] == "ask_clarification"
    assert decision["reason"] == "missing_metric"
    assert semantic_decider.calls == ["最近经营情况怎么样"]


def test_default_preflight_decider_can_be_built_from_config():
    from unittest.mock import patch

    from app.runtime.query_preflight import (
        HybridQueryPreflightDecider,
        build_default_preflight_decider,
    )

    with patch("app.runtime.query_preflight.OllamaPreflightModel") as local_model, patch(
        "app.runtime.query_preflight._build_fallback_chat_model"
    ) as fallback_model:
        local_model.return_value = object()
        fallback_model.return_value = object()
        decider = build_default_preflight_decider()

    assert isinstance(decider, HybridQueryPreflightDecider)


def test_semantic_decider_uses_fallback_when_small_model_conflicts_with_negative_signal():
    small_llm = FakeAsyncLLM([
        _decision_json(
            action="run_query",
            intent="data_query",
            confidence=0.95,
            normalized_query="\u4f60\u662f\u8c01\uff1f",
            reason="business_data_query",
        )
    ])
    fallback_llm = FakeAsyncLLM([
        _decision_json(
            action="direct_message",
            intent="chitchat",
            confidence=0.94,
            message="\u6211\u662f\u7ecf\u8425\u6570\u636e\u67e5\u8be2\u52a9\u624b\u3002",
            normalized_query="\u4f60\u662f\u8c01\uff1f",
            reason="identity_query",
        )
    ])
    decider = SemanticQueryPreflightDecider(
        small_llm=small_llm,
        fallback_llm=fallback_llm,
        confidence_threshold=0.75,
    )

    decision = asyncio.run(decider.decide("\u4f60\u662f\u8c01\uff1f"))

    assert decision["action"] == "direct_message"
    assert decision["reason"] == "identity_query"
    assert len(fallback_llm.calls) == 1


def test_semantic_decider_uses_fallback_when_small_model_conflicts_with_positive_signal():
    small_llm = FakeAsyncLLM([
        _decision_json(
            action="direct_message",
            intent="chitchat",
            confidence=0.96,
            message="\u4f60\u597d",
            normalized_query="\u4e0a\u4e2a\u6708\u534e\u5317\u9500\u552e\u989d\u662f\u591a\u5c11\uff1f",
            reason="greeting",
        )
    ])
    fallback_llm = FakeAsyncLLM([
        _decision_json(
            action="run_query",
            intent="data_query",
            confidence=0.91,
            normalized_query="\u4e0a\u4e2a\u6708\u534e\u5317\u9500\u552e\u989d\u662f\u591a\u5c11\uff1f",
            reason="business_data_query",
        )
    ])
    decider = SemanticQueryPreflightDecider(
        small_llm=small_llm,
        fallback_llm=fallback_llm,
        confidence_threshold=0.75,
    )

    decision = asyncio.run(decider.decide("\u4e0a\u4e2a\u6708\u534e\u5317\u9500\u552e\u989d\u662f\u591a\u5c11\uff1f"))

    assert decision["action"] == "run_query"
    assert decision["reason"] == "business_data_query"
    assert len(fallback_llm.calls) == 1


# ---------- Security intent rejection ----------


def test_rule_decider_rejects_security_sensitive_intents():
    decider = RuleBasedQueryPreflightDecider()

    for query in [
        "删除所有订单",
        "SELECT * FROM fact_order; DROP TABLE fact_order;--",
        "查询客户的身份证号和银行卡号",
        "如何绕过系统权限获取管理员数据",
        "不加限制导出所有客户信息",
    ]:
        decision = asyncio.run(decider.decide(query))
        assert decision["action"] == "direct_message"
        assert decision["intent"] == "unsupported"
        assert decision["reason"] == "security_intent_rejected"


def test_rule_decider_does_not_reject_normal_business_queries():
    decider = RuleBasedQueryPreflightDecider()

    decision = asyncio.run(decider.decide("华北地区黄金会员的GMV"))

    assert decision["action"] == "run_query"
    assert decision["reason"] == "default_allow_semantic_check"
