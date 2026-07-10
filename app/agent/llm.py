"""
智能问数 Agent 使用的大模型实例

集中初始化一个带 fallback + 429 自动重试的 Chat Model，供节点或本地测试直接复用。

FallbackLLM 行为：
- 维护多个模型实例（主模型 + fallback_models）
- 403 / 额度耗尽 → 自动切换到下一个模型
- 429 / 限流   → 指数退避重试（默认 3 次）
- 其他错误     → 立即抛出
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, List, Optional

from pydantic import PrivateAttr
from langchain_core.callbacks import (
    AsyncCallbackManagerForLLMRun,
    CallbackManagerForLLMRun,
)
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage
from langchain_core.outputs import ChatResult
from langchain.chat_models import init_chat_model

from app.conf.app_config import app_config

logger = logging.getLogger(__name__)

# 429 重试配置
_MAX_429_RETRIES = 3
_429_BACKOFF_SECONDS = 2.0  # 指数退避基数


def _is_quota_exhausted(exc: BaseException) -> bool:
    """判断是否为额度耗尽 / 模型不可用错误（需切换模型）。"""
    msg = str(exc).lower()
    # DashScope / OpenAI 兼容接口常见特征
    return (
        "free quota has been exhausted" in msg
        or "allocationquota" in msg
        or "free_tier_only" in msg
        or "model not found" in msg
        or "model_does_not_exist" in msg
        or (hasattr(exc, "code") and exc.code in ("AllocationQuota.FreeTierOnly", "model_not_found"))
    )


def _is_rate_limited(exc: BaseException) -> bool:
    """判断是否为 429 限流错误（需重试）。"""
    msg = str(exc).lower()
    return (
        "429" in msg
        or "rate limit" in msg
        or "limit_requests" in msg
        or "too many requests" in msg
        or (hasattr(exc, "status_code") and getattr(exc, "status_code", None) == 429)
        or (hasattr(exc, "code") and exc.code == "limit_requests")
    )


class FallbackLLM(BaseChatModel):
    """带多模型 fallback 和 429 自动重试的 LangChain Chat Model。

    所有节点通过 ``from app.agent.llm import llm`` 使用，接口与原生
    ``BaseChatModel`` 完全一致，可无缝嵌入 LCEL 链。
    """

    # Pydantic v2 PrivateAttr — 不被 __init__ 重置
    _models: list[BaseChatModel] = PrivateAttr(default_factory=list)
    _current_index: int = PrivateAttr(default=0)
    _model_names: list[str] = PrivateAttr(default_factory=list)

    model_config = {"arbitrary_types_allowed": True}

    def __init__(
        self,
        models: list[BaseChatModel],
        model_names: list[str],
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self._models = list(models)
        self._current_index = 0
        self._model_names = list(model_names)

    # -- LangChain 必需属性 -------------------------------------------------

    @property
    def _llm_type(self) -> str:
        return "fallback_llm"

    @property
    def _identifying_params(self) -> dict[str, Any]:
        return {
            "models": self._model_names,
            "current_model": self._model_names[self._current_index],
        }

    # -- 内部委托方法 -------------------------------------------------------

    def _current_model(self) -> BaseChatModel:
        return self._models[self._current_index]

    def _advance_model(self) -> bool:
        """切换到下一个模型。返回是否还有可用模型。"""
        if self._current_index + 1 < len(self._models):
            self._current_index += 1
            logger.warning(
                "[FallbackLLM] 切换到备选模型: %s",
                self._model_names[self._current_index],
            )
            return True
        logger.error("[FallbackLLM] 所有模型均已耗尽，无可用 fallback")
        return False

    # -- 同步生成 -----------------------------------------------------------

    def _generate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        last_exc: Optional[BaseException] = None

        while True:
            for attempt in range(_MAX_429_RETRIES + 1):
                try:
                    return self._current_model()._generate(
                        messages, stop=stop, run_manager=run_manager, **kwargs
                    )
                except BaseException as exc:
                    last_exc = exc
                    if _is_quota_exhausted(exc):
                        if not self._advance_model():
                            raise
                        break
                    if _is_rate_limited(exc) and attempt < _MAX_429_RETRIES:
                        wait = _429_BACKOFF_SECONDS * (2 ** attempt)
                        logger.warning(
                            "[FallbackLLM] 429 限流，%.1fs 后重试 (%d/%d)",
                            wait, attempt + 1, _MAX_429_RETRIES,
                        )
                        time.sleep(wait)
                        continue
                    raise
            else:
                raise last_exc  # type: ignore[misc]

            # Quota exhausted: retry the next fallback model with a fresh 429 budget.
            continue

    # -- 异步生成 -----------------------------------------------------------

    async def _agenerate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[AsyncCallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        last_exc: Optional[BaseException] = None

        while True:
            for attempt in range(_MAX_429_RETRIES + 1):
                try:
                    return await self._current_model()._agenerate(
                        messages, stop=stop, run_manager=run_manager, **kwargs
                    )
                except BaseException as exc:
                    last_exc = exc
                    if _is_quota_exhausted(exc):
                        if not self._advance_model():
                            raise
                        break
                    if _is_rate_limited(exc) and attempt < _MAX_429_RETRIES:
                        wait = _429_BACKOFF_SECONDS * (2 ** attempt)
                        logger.warning(
                            "[FallbackLLM] 429 限流，%.1fs 后重试 (%d/%d)",
                            wait, attempt + 1, _MAX_429_RETRIES,
                        )
                        await asyncio.sleep(wait)
                        continue
                    raise
            else:
                raise last_exc  # type: ignore[misc]

            # Quota exhausted: retry the next fallback model with a fresh 429 budget.
            continue


# ---------------------------------------------------------------------------
# 初始化
# ---------------------------------------------------------------------------


def _build_models() -> tuple[list[BaseChatModel], list[str]]:
    """根据配置构建模型实例列表。"""
    common = dict(
        model_provider="openai",
        base_url=app_config.llm.base_url,
        api_key=app_config.llm.api_key,
        temperature=0,
    )
    names = [app_config.llm.model_name] + list(app_config.llm.fallback_models)
    models = [init_chat_model(model=name, **common) for name in names]
    return models, names


_models, _model_names = _build_models()

# 全局单例，所有节点通过 ``from app.agent.llm import llm`` 复用
llm = FallbackLLM(models=_models, model_names=_model_names)

logger.info(
    "[FallbackLLM] 已加载 %d 个模型: %s",
    len(_model_names),
    ", ".join(_model_names),
)


if __name__ == "__main__":
    # 本地快速验证 LLM 配置是否能正常调用
    print(llm.invoke("你好").content)
