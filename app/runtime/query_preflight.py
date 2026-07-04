from __future__ import annotations

from typing import Any, Literal, Protocol, TypedDict


QueryPreflightAction = Literal["run_query", "ask_clarification", "direct_message"]
QueryPreflightIntent = Literal[
    "data_query",
    "ambiguous_data_query",
    "guidance",
    "unsupported",
    "chitchat",
]


class QueryPreflightDecision(TypedDict):
    action: QueryPreflightAction
    intent: QueryPreflightIntent
    confidence: float
    message: str | None
    clarification_questions: list[str]
    missing_slots: list[str]
    normalized_query: str
    reason: str


class QueryPreflightDecider(Protocol):
    async def decide(self, query: str) -> QueryPreflightDecision: ...


def build_run_query_decision(*, normalized_query: str, reason: str) -> QueryPreflightDecision:
    return QueryPreflightDecision(
        action="run_query",
        intent="data_query",
        confidence=0.6,
        message=None,
        clarification_questions=[],
        missing_slots=[],
        normalized_query=normalized_query,
        reason=reason,
    )


class RuleBasedQueryPreflightDecider:
    """Cheap hard-case filter before semantic routing."""

    _GREETINGS = {"hi", "hello", "hey", "你好", "您好", "谢谢", "谢了", "thanks", "thank you", "再见"}
    _VAGUE_QUERIES = {"看一下", "查一下", "分析一下", "帮我看看", "看看", "查查"}
    _NON_DATA_MARKERS = {"写一首诗", "讲个笑话", "写代码", "生成图片", "天气", "新闻", "poem", "joke", "weather"}

    async def decide(self, query: str) -> QueryPreflightDecision:
        normalized_query = " ".join(query.strip().split())
        lowered = normalized_query.lower()

        if not normalized_query:
            return QueryPreflightDecision(
                action="ask_clarification",
                intent="ambiguous_data_query",
                confidence=1.0,
                message="可以的。请先输入你想查询的经营数据问题。",
                clarification_questions=["你想看哪个指标或业务问题？"],
                missing_slots=["query"],
                normalized_query=normalized_query,
                reason="empty_query",
            )

        if lowered in self._GREETINGS:
            return QueryPreflightDecision(
                action="direct_message",
                intent="chitchat",
                confidence=0.95,
                message="你好，我可以帮你做经营数据查询。你可以问：最近7天各门店销售额是多少？",
                clarification_questions=[],
                missing_slots=[],
                normalized_query=normalized_query,
                reason="chitchat",
            )

        if lowered in self._VAGUE_QUERIES:
            return QueryPreflightDecision(
                action="ask_clarification",
                intent="ambiguous_data_query",
                confidence=0.9,
                message="可以的。为了查得更准一点，请补充你想看的指标、时间范围和分析维度。",
                clarification_questions=["想看哪个指标？", "时间范围是什么？", "需要按哪个维度查看？"],
                missing_slots=["metric", "time_range", "dimension"],
                normalized_query=normalized_query,
                reason="query_too_short_or_underspecified",
            )

        if any(marker in lowered for marker in self._NON_DATA_MARKERS):
            return QueryPreflightDecision(
                action="direct_message",
                intent="unsupported",
                confidence=0.85,
                message="我主要可以帮你做经营数据查询。你可以问：最近7天各门店销售额是多少？",
                clarification_questions=[],
                missing_slots=[],
                normalized_query=normalized_query,
                reason="non_data_query",
            )

        return build_run_query_decision(
            normalized_query=normalized_query,
            reason="default_allow_semantic_check",
        )
