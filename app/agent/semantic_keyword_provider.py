"""Semantic keyword provider — mode-aware keyword & structured slot extraction.

legacy mode  → jieba TF-IDF (original extract_keywords logic)
assist mode  → SemanticPlan provider + build_semantic_keywords + structured slot signals,
               with automatic fallback to legacy
"""

from __future__ import annotations

from typing import Any, Protocol, TypedDict

import jieba.analyse

from app.conf.app_config import SemanticPlanRuntimeConfig
from app.core.log import logger
from app.semantic_plan.keyword_builder import build_semantic_keywords
from app.semantic_plan.types import SemanticPlan


# ---------------------------------------------------------------------------
# Result contract
# ---------------------------------------------------------------------------


class SemanticSlotSignals(TypedDict, total=False):
    """Structured retrieval hints preserved from SemanticPlan for slot-aware recall."""

    metric_queries: list[str]
    dimension_queries: list[str]
    filter_values: list[str]
    time_hints: list[str]
    risk_flags: list[str]


class SemanticKeywordProviderResult(TypedDict, total=False):
    status: str
    keywords: list[str]
    source: str
    fallback_used: bool
    semantic_keywords_used: bool
    reason: str
    semantic_plan: dict[str, Any] | None
    slot_signals: SemanticSlotSignals


# ---------------------------------------------------------------------------
# Provider protocol
# ---------------------------------------------------------------------------


class SemanticPlanProvider(Protocol):
    async def get_plan(self, *, query: str) -> SemanticPlan: ...


# ---------------------------------------------------------------------------
# Concrete providers
# ---------------------------------------------------------------------------


class DisabledSemanticPlanProvider:
    """Default provider that always raises, triggering legacy fallback."""

    async def get_plan(self, *, query: str) -> SemanticPlan:
        raise RuntimeError("semantic plan provider is disabled")


class FixtureSemanticPlanProvider:
    """Test-only provider returning a fixed SemanticPlan."""

    def __init__(self, plan: SemanticPlan) -> None:
        self._plan = plan

    async def get_plan(self, *, query: str) -> SemanticPlan:
        return self._plan


# ---------------------------------------------------------------------------
# Slot signal extraction
# ---------------------------------------------------------------------------


def extract_slot_signals(plan: SemanticPlan) -> SemanticSlotSignals:
    """Extract slot-specific retrieval terms directly from a validated SemanticPlan."""

    def _dedupe(items: list[str]) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for item in items:
            text = str(item).strip()
            if text and text not in seen:
                seen.add(text)
                out.append(text)
        return out

    metric_queries = _dedupe(list(plan.metrics))
    dimension_queries = _dedupe(list(plan.dimensions))
    filter_values = _dedupe([flt.text for flt in plan.filters if flt.text])
    time_hints: list[str] = []
    if plan.time_range is not None:
        if plan.time_range.text:
            time_hints.append(plan.time_range.text)
        if plan.time_range.normalized:
            time_hints.append(plan.time_range.normalized)
    time_hints = _dedupe(time_hints)

    return SemanticSlotSignals(
        metric_queries=metric_queries,
        dimension_queries=dimension_queries,
        filter_values=filter_values,
        time_hints=time_hints,
        risk_flags=_dedupe(list(plan.risk_flags)),
    )


def _empty_slot_signals() -> SemanticSlotSignals:
    return SemanticSlotSignals(
        metric_queries=[],
        dimension_queries=[],
        filter_values=[],
        time_hints=[],
        risk_flags=[],
    )


# ---------------------------------------------------------------------------
# Legacy keyword extraction (moved from extract_keywords node)
# ---------------------------------------------------------------------------

_ALLOW_POS = (
    "n",   # 名词: 商品、订单、销售额
    "nr",  # 人名: 张三、李四
    "ns",  # 地名: 华北、北京、上海
    "nt",  # 机构团体名: 门店、品牌、渠道
    "nz",  # 其他专有名词: SKU、GMV、AOV
    "v",   # 动词: 统计、对比、查询
    "vn",  # 名动词: 销售、成交、退款
    "a",   # 形容词: 新增、有效、活跃
    "an",  # 名形词: 可用、有效、异常
    "eng", # 英文: GMV、SKU、ROI
    "i",   # 成语或习用语
    "l",   # 常用固定短语
)


def build_legacy_keywords(query: str) -> list[str]:
    """Extract keywords using jieba TF-IDF (original logic)."""
    keywords = jieba.analyse.extract_tags(query, allowPOS=_ALLOW_POS)
    # Keep original query as fallback retrieval entry
    keywords = list(set(keywords + [query]))
    return keywords


# ---------------------------------------------------------------------------
# Mode-aware runtime dispatcher
# ---------------------------------------------------------------------------


def _legacy_result(query: str) -> SemanticKeywordProviderResult:
    keywords = build_legacy_keywords(query)
    return SemanticKeywordProviderResult(
        status="legacy",
        keywords=keywords,
        source="legacy",
        fallback_used=False,
        semantic_keywords_used=False,
        reason="legacy_mode",
        semantic_plan=None,
        slot_signals=_empty_slot_signals(),
    )


def _fallback_result(query: str, reason: str) -> SemanticKeywordProviderResult:
    keywords = build_legacy_keywords(query)
    return SemanticKeywordProviderResult(
        status="fallback",
        keywords=keywords,
        source="semantic_plan_fallback_legacy",
        fallback_used=True,
        semantic_keywords_used=False,
        reason=reason,
        semantic_plan=None,
        slot_signals=_empty_slot_signals(),
    )


async def build_keywords_for_runtime(
    *,
    query: str,
    config: SemanticPlanRuntimeConfig,
    provider: Any | None = None,
) -> SemanticKeywordProviderResult:
    """Mode-aware keyword & slot-signal builder called from extract_keywords node."""

    # --- legacy mode ---
    if config.mode == "legacy":
        return _legacy_result(query)

    # --- assist mode ---
    if config.mode == "assist":
        if provider is None:
            logger.bind(layer="agent", action="semantic_keyword_provider").warning(
                "assist mode but no provider supplied, falling back to legacy"
            )
            return _fallback_result(query, "no_provider")

        try:
            plan = await provider.get_plan(query=query)
        except Exception as exc:
            logger.bind(layer="agent", action="semantic_keyword_provider", error=str(exc)).warning(
                "semantic plan provider failed, falling back to legacy"
            )
            return _fallback_result(query, f"provider_exception: {exc}")

        semantic_result = build_semantic_keywords(
            plan,
            confidence_threshold=config.confidence_threshold,
            max_keywords=config.max_keywords,
        )

        if semantic_result.semantic_keywords_used:
            return SemanticKeywordProviderResult(
                status=semantic_result.status,
                keywords=semantic_result.semantic_keywords,
                source="semantic_plan",
                fallback_used=False,
                semantic_keywords_used=True,
                reason=semantic_result.reason,
                semantic_plan=plan.model_dump() if hasattr(plan, "model_dump") else None,
                slot_signals=extract_slot_signals(plan),
            )

        # Semantic plan produced no usable keywords → fallback
        return _fallback_result(query, semantic_result.reason)

    # --- unknown mode → legacy ---
    logger.bind(layer="agent", action="semantic_keyword_provider", mode=config.mode).warning(
        "unknown semantic_plan_runtime mode, falling back to legacy"
    )
    return _legacy_result(query)
