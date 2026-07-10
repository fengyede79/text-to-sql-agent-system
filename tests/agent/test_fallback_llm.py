"""FallbackLLM 单元测试 — 验证多模型 fallback 与 429 重试逻辑。"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.agent.llm import (
    FallbackLLM,
    _is_quota_exhausted,
    _is_rate_limited,
)
from langchain_core.messages import HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult


# ---------- 错误识别 ----------


class TestErrorDetection:
    def test_quota_exhausted_dashscope(self):
        exc = Exception("The free quota has been exhausted. AllocationQuota.FreeTierOnly")
        assert _is_quota_exhausted(exc) is True

    def test_quota_exhausted_403_code(self):
        exc = Exception("some error")
        exc.code = "AllocationQuota.FreeTierOnly"
        assert _is_quota_exhausted(exc) is True

    def test_quota_exhausted_model_not_found(self):
        exc = Exception("model not found: qwen3-max-2025-09-23")
        assert _is_quota_exhausted(exc) is True

    def test_not_quota_exhausted(self):
        exc = Exception("connection refused")
        assert _is_quota_exhausted(exc) is False

    def test_rate_limited_429(self):
        exc = Exception("Error code: 429 - rate limit exceeded")
        assert _is_rate_limited(exc) is True

    def test_rate_limited_limit_requests_code(self):
        exc = Exception("rate limited")
        exc.code = "limit_requests"
        assert _is_rate_limited(exc) is True

    def test_not_rate_limited(self):
        exc = Exception("internal server error")
        assert _is_rate_limited(exc) is False


# ---------- 辅助 ----------

_OK_RESULT = ChatResult(generations=[ChatGeneration(message=HumanMessage(content="ok"))])


def _make_mock_model(
    *,
    agenerate_side_effect=None,
    generate_side_effect=None,
) -> MagicMock:
    model = MagicMock()
    model._llm_type = "mock"
    model._identifying_params = {}

    if agenerate_side_effect is not None:
        model._agenerate = AsyncMock(side_effect=agenerate_side_effect)
    else:
        model._agenerate = AsyncMock(return_value=_OK_RESULT)

    if generate_side_effect is not None:
        model._generate = MagicMock(side_effect=generate_side_effect)
    else:
        model._generate = MagicMock(return_value=_OK_RESULT)

    return model


def _make_fallback_llm(models: list) -> FallbackLLM:
    names = [f"model-{i}" for i in range(len(models))]
    return FallbackLLM(models=models, model_names=names)


# ---------- 正常流程 ----------


class TestFallbackLLMNormal:
    def test_delegates_to_first_model(self):
        m1 = _make_mock_model()
        llm = _make_fallback_llm([m1])

        result = asyncio.run(llm._agenerate([HumanMessage(content="hi")]))

        m1._agenerate.assert_awaited_once()
        assert result.generations[0].message.content == "ok"

    def test_sync_delegates_to_first_model(self):
        m1 = _make_mock_model()
        llm = _make_fallback_llm([m1])

        result = llm._generate([HumanMessage(content="hi")])

        m1._generate.assert_called_once()
        assert result.generations[0].message.content == "ok"


# ---------- 403 额度耗尽 → 切换模型 ----------


class TestFallbackLLMQuotaExhausted:
    def test_switches_to_next_model_on_403(self):
        quota_err = Exception("The free quota has been exhausted. AllocationQuota.FreeTierOnly")
        m1 = _make_mock_model(agenerate_side_effect=quota_err)
        m2 = _make_mock_model()  # 无 side_effect → 返回 OK
        llm = _make_fallback_llm([m1, m2])

        result = asyncio.run(llm._agenerate([HumanMessage(content="hi")]))

        assert llm._current_index == 1
        m1._agenerate.assert_awaited_once()
        m2._agenerate.assert_awaited_once()
        assert result.generations[0].message.content == "ok"

    def test_raises_when_all_models_exhausted(self):
        quota_err = Exception("free quota exhausted")
        m1 = _make_mock_model(agenerate_side_effect=quota_err)
        m2 = _make_mock_model(agenerate_side_effect=quota_err)
        llm = _make_fallback_llm([m1, m2])

        with pytest.raises(Exception, match="free quota"):
            asyncio.run(llm._agenerate([HumanMessage(content="hi")]))

    def test_sync_switches_on_403(self):
        quota_err = Exception("AllocationQuota.FreeTierOnly")
        m1 = _make_mock_model(generate_side_effect=quota_err)
        m2 = _make_mock_model()  # 无 side_effect → 返回 OK
        llm = _make_fallback_llm([m1, m2])

        result = llm._generate([HumanMessage(content="hi")])

        assert llm._current_index == 1
        assert result.generations[0].message.content == "ok"

    def test_sync_resets_429_retry_budget_after_model_switch(self, monkeypatch):
        monkeypatch.setattr("time.sleep", MagicMock())

        quota_err = Exception("AllocationQuota.FreeTierOnly")
        rate_err = Exception("Error code: 429 - limit_requests")
        m1 = _make_mock_model(generate_side_effect=quota_err)
        m2 = _make_mock_model(generate_side_effect=quota_err)
        m3 = _make_mock_model(
            generate_side_effect=[rate_err, rate_err, rate_err, _OK_RESULT]
        )
        llm = _make_fallback_llm([m1, m2, m3])

        result = llm._generate([HumanMessage(content="hi")])

        assert llm._current_index == 2
        assert m3._generate.call_count == 4
        assert result.generations[0].message.content == "ok"

    def test_async_resets_429_retry_budget_after_model_switch(self, monkeypatch):
        monkeypatch.setattr("asyncio.sleep", AsyncMock())

        quota_err = Exception("AllocationQuota.FreeTierOnly")
        rate_err = Exception("Error code: 429 - limit_requests")
        m1 = _make_mock_model(agenerate_side_effect=quota_err)
        m2 = _make_mock_model(agenerate_side_effect=quota_err)
        call_count = 0

        async def side_effect(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count <= 3:
                raise rate_err
            return _OK_RESULT

        m3 = _make_mock_model(agenerate_side_effect=side_effect)
        llm = _make_fallback_llm([m1, m2, m3])

        result = asyncio.run(llm._agenerate([HumanMessage(content="hi")]))

        assert llm._current_index == 2
        assert call_count == 4
        assert result.generations[0].message.content == "ok"


# ---------- 429 限流 → 重试 ----------


class TestFallbackLLMRateLimit:
    def test_retries_on_429_then_succeeds(self, monkeypatch):
        # Mock sleep 避免真实等待
        monkeypatch.setattr("asyncio.sleep", AsyncMock())
        monkeypatch.setattr("time.sleep", MagicMock())

        rate_err = Exception("Error code: 429 - limit_requests")
        call_count = 0

        async def side_effect(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count <= 2:
                raise rate_err
            return _OK_RESULT

        m1 = _make_mock_model(agenerate_side_effect=side_effect)
        llm = _make_fallback_llm([m1])

        result = asyncio.run(llm._agenerate([HumanMessage(content="hi")]))

        assert call_count == 3  # 2 次失败 + 1 次成功
        assert result.generations[0].message.content == "ok"

    def test_raises_after_max_retries(self, monkeypatch):
        monkeypatch.setattr("asyncio.sleep", AsyncMock())
        monkeypatch.setattr("time.sleep", MagicMock())

        rate_err = Exception("429 rate limit")
        m1 = _make_mock_model(agenerate_side_effect=rate_err)
        llm = _make_fallback_llm([m1])

        with pytest.raises(Exception, match="429"):
            asyncio.run(llm._agenerate([HumanMessage(content="hi")]))

        # 初始 1 次 + 3 次重试 = 4 次调用
        assert m1._agenerate.await_count == 4


# ---------- LCEL 兼容性 ----------


class TestFallbackLLMLCEL:
    def test_pipe_operator_works(self):
        """FallbackLLM 应能嵌入 LCEL 链。"""
        from langchain_core.prompts import PromptTemplate

        m1 = _make_mock_model()
        llm = _make_fallback_llm([m1])

        prompt = PromptTemplate.from_template("say {word}")
        chain = prompt | llm

        assert hasattr(chain, "ainvoke")
        assert hasattr(chain, "invoke")
