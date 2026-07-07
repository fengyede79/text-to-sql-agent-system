from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal, Protocol, TypedDict

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from app.security import detect_security_intent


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


class PreflightDecisionModel(BaseModel):
    action: Literal["run_query", "ask_clarification", "direct_message"]
    intent: Literal["data_query", "ambiguous_data_query", "guidance", "unsupported", "chitchat"]
    confidence: float = Field(ge=0.0, le=1.0)
    message: str | None
    clarification_questions: list[str] = Field(default_factory=list)
    missing_slots: list[str] = Field(default_factory=list)
    normalized_query: str
    reason: str

    @field_validator("clarification_questions", "missing_slots", mode="before")
    @classmethod
    def _coerce_missing_lists(cls, value):
        if value is None:
            return []
        return value

    @model_validator(mode="after")
    def _validate_action_intent(self):
        allowed = {
            "run_query": {"data_query"},
            "ask_clarification": {"data_query", "ambiguous_data_query"},
            "direct_message": {"chitchat", "guidance", "unsupported"},
        }
        if self.intent not in allowed[self.action]:
            raise ValueError("action and intent are inconsistent")
        if self.action == "run_query":
            self.message = None
            self.clarification_questions = []
            self.missing_slots = []
        if self.action == "ask_clarification" and not (
            self.message or self.clarification_questions or self.missing_slots
        ):
            raise ValueError("clarification response has no useful content")
        return self

    def to_decision(self) -> QueryPreflightDecision:
        return QueryPreflightDecision(
            action=self.action,
            intent=self.intent,
            confidence=self.confidence,
            message=self.message,
            clarification_questions=self.clarification_questions,
            missing_slots=self.missing_slots,
            normalized_query=self.normalized_query,
            reason=self.reason,
        )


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
    _IDENTITY_MARKERS = {
        "你是谁",
        "你是谁？",
        "你是什么",
        "你是干什么的",
        "介绍一下你自己",
        "who are you",
    }
    _CAPABILITY_MARKERS = {
        "你能做什么",
        "你可以做什么",
        "你会做什么",
        "你有什么功能",
        "what can you do",
    }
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

        # Security intent check — before any other routing
        security = detect_security_intent(normalized_query)
        if security.is_security_risk:
            return QueryPreflightDecision(
                action="direct_message",
                intent="unsupported",
                confidence=0.99,
                message="该请求涉及高风险或非只读数据操作。我只能处理安全的只读经营数据查询。",
                clarification_questions=[],
                missing_slots=[],
                normalized_query=normalized_query,
                reason="security_intent_rejected",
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

        if any(marker in lowered for marker in self._IDENTITY_MARKERS):
            return QueryPreflightDecision(
                action="direct_message",
                intent="chitchat",
                confidence=0.98,
                message="我是一个经营数据查询助手，可以帮你把业务问题转成 SQL 查询并返回结果。",
                clarification_questions=[],
                missing_slots=[],
                normalized_query=normalized_query,
                reason="identity_query",
            )

        if any(marker in lowered for marker in self._CAPABILITY_MARKERS):
            return QueryPreflightDecision(
                action="direct_message",
                intent="guidance",
                confidence=0.98,
                message="我可以帮你查询经营数据，比如销售额、订单量、门店表现、地区趋势、同比环比等问题。",
                clarification_questions=[],
                missing_slots=[],
                normalized_query=normalized_query,
                reason="capability_query",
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


def _extract_content(response: Any) -> str:
    content = getattr(response, "content", response)
    return str(content)


def _load_preflight_prompt() -> str:
    project_root = Path(__file__).parents[2]
    return (project_root / "prompts" / "query_preflight_decision.prompt").read_text(
        encoding="utf-8"
    )


def _render_prompt(prompt_template: str, *, query: str) -> str:
    return prompt_template.replace("{query}", query)


def _strip_json_fences(raw_content: str) -> str:
    content = raw_content.strip()
    if content.startswith("```json"):
        content = content.removeprefix("```json").strip()
    elif content.startswith("```"):
        content = content.removeprefix("```").strip()
    if content.endswith("```"):
        content = content.removesuffix("```").strip()
    return content


def parse_preflight_decision(raw_content: str, *, original_query: str) -> QueryPreflightDecision:
    try:
        payload = json.loads(_strip_json_fences(raw_content))
        if not payload.get("normalized_query"):
            payload["normalized_query"] = original_query
        if not payload.get("reason"):
            payload["reason"] = "semantic_decision"
        return PreflightDecisionModel.model_validate(payload).to_decision()
    except (json.JSONDecodeError, ValidationError, ValueError, TypeError) as exc:
        raise ValueError(f"preflight validation failed: {exc}") from exc


class SemanticQueryPreflightDecider:
    """Semantic router that uses a small model first and a larger model only as fallback."""

    def __init__(self, *, small_llm: Any, fallback_llm: Any, confidence_threshold: float) -> None:
        self.small_llm = small_llm
        self.fallback_llm = fallback_llm
        self.confidence_threshold = confidence_threshold
        self.prompt_template = _load_preflight_prompt()

    async def decide(self, query: str) -> QueryPreflightDecision:
        small_decision = await self._try_model(self.small_llm, query=query)
        if small_decision is not None:
            reliable, _reason = is_reliable_semantic_decision(
                small_decision,
                original_query=query,
                confidence_threshold=self.confidence_threshold,
            )
            if reliable:
                return small_decision

        fallback_decision = await self._try_model(self.fallback_llm, query=query)
        if fallback_decision is not None:
            return fallback_decision

        normalized_query = " ".join(query.strip().split())
        return build_run_query_decision(
            normalized_query=normalized_query,
            reason="semantic_preflight_failed_default_allow",
        )

    async def _try_model(self, model: Any, *, query: str) -> QueryPreflightDecision | None:
        try:
            prompt = _render_prompt(self.prompt_template, query=query)
            response = await model.ainvoke(prompt)
            return parse_preflight_decision(_extract_content(response), original_query=query)
        except Exception:
            return None


POSITIVE_DATA_QUERY_SIGNALS = {
    "查",
    "看",
    "统计",
    "分析",
    "销售额",
    "销售",
    "订单",
    "门店",
    "客户",
    "商品",
    "地区",
    "同比",
    "环比",
    "趋势",
    "最近",
    "上个月",
    "多少",
    "排名",
}

NEGATIVE_NON_QUERY_SIGNALS = {
    "你是谁",
    "你能做什么",
    "你可以做什么",
    "介绍一下你自己",
    "你好",
    "谢谢",
    "写一首诗",
    "讲个笑话",
    "天气",
    "新闻",
    "who are you",
    "what can you do",
}


def has_positive_data_signal(query: str) -> bool:
    lowered = query.lower()
    return any(marker in lowered for marker in POSITIVE_DATA_QUERY_SIGNALS)


def has_negative_non_query_signal(query: str) -> bool:
    lowered = query.lower()
    return any(marker in lowered for marker in NEGATIVE_NON_QUERY_SIGNALS)


def is_reliable_semantic_decision(
    decision: QueryPreflightDecision,
    *,
    original_query: str,
    confidence_threshold: float,
) -> tuple[bool, str]:
    if decision["confidence"] < confidence_threshold:
        return False, "fallback_low_confidence"

    positive_signal = has_positive_data_signal(original_query)
    negative_signal = has_negative_non_query_signal(original_query)

    if decision["action"] == "run_query" and negative_signal and not positive_signal:
        return False, "fallback_signal_conflict"

    if decision["action"] == "direct_message" and positive_signal and not negative_signal:
        return False, "fallback_signal_conflict"

    if decision["action"] == "ask_clarification" and not (
        decision["message"] or decision["clarification_questions"] or decision["missing_slots"]
    ):
        return False, "fallback_clarification_quality"

    return True, "semantic_decision"


class OllamaPreflightModel:
    """Tiny local model wrapper backed by Ollama's local HTTP API."""

    def __init__(self, *, model_name: str, base_url: str) -> None:
        self.model_name = model_name
        self.base_url = base_url.rstrip("/")

    async def ainvoke(self, prompt: str):
        import httpx

        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(
                f"{self.base_url}/api/generate",
                json={
                    "model": self.model_name,
                    "prompt": prompt,
                    "stream": False,
                    "options": {
                        "temperature": 0,
                        "num_predict": 256,
                        "num_ctx": 2048,
                    },
                },
            )
            response.raise_for_status()
            payload = response.json()
            return payload.get("response", "")


class HybridQueryPreflightDecider:
    """Runs rules first, then semantic routing only when rules default-allow."""

    def __init__(
        self,
        *,
        rule_decider: QueryPreflightDecider,
        semantic_decider: QueryPreflightDecider | None,
    ) -> None:
        self.rule_decider = rule_decider
        self.semantic_decider = semantic_decider

    async def decide(self, query: str) -> QueryPreflightDecision:
        rule_decision = await self.rule_decider.decide(query)
        if rule_decision["reason"] != "default_allow_semantic_check":
            return rule_decision
        if self.semantic_decider is None:
            return rule_decision
        return await self.semantic_decider.decide(query)


def _build_fallback_chat_model(model_name: str):
    from langchain.chat_models import init_chat_model

    from app.conf.app_config import app_config

    return init_chat_model(
        model=model_name,
        model_provider="openai",
        base_url=app_config.llm.base_url,
        api_key=app_config.llm.api_key,
        temperature=0,
    )


def build_default_preflight_decider() -> QueryPreflightDecider:
    from app.conf.app_config import app_config

    rule_decider = RuleBasedQueryPreflightDecider()
    if not app_config.preflight.enable_semantic:
        return HybridQueryPreflightDecider(
            rule_decider=rule_decider,
            semantic_decider=None,
        )

    semantic_decider = SemanticQueryPreflightDecider(
        small_llm=OllamaPreflightModel(
            model_name=app_config.preflight.local_model_name,
            base_url=app_config.preflight.local_base_url,
        ),
        fallback_llm=_build_fallback_chat_model(app_config.preflight.fallback_model_name),
        confidence_threshold=app_config.preflight.confidence_threshold,
    )
    return HybridQueryPreflightDecider(
        rule_decider=rule_decider,
        semantic_decider=semantic_decider,
    )
