"""
关键词抽取节点

负责从用户自然语言问题中识别检索线索与结构化 SemanticPlan 槽位信号
后续字段召回 字段取值召回和指标召回都会基于这些线索展开
"""

from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.semantic_keyword_provider import build_keywords_for_runtime
from app.agent.state import DataAgentState
from app.conf.app_config import app_config
from app.core.log import logger


async def extract_keywords(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """抽取用户问题中的关键词和结构化槽位信号，并通过流式输出反馈当前进度"""

    step = "抽取关键词"
    writer = runtime.stream_writer
    writer({"type": "progress", "step": step, "status": "running"})

    try:
        query = state["query"]
        provider = runtime.context.get("semantic_plan_provider") if runtime.context else None

        result = await build_keywords_for_runtime(
            query=query,
            config=app_config.semantic_plan_runtime,
            provider=provider,
        )

        keywords = result["keywords"]
        slot_signals = result.get("slot_signals") or {}

        writer({"type": "progress", "step": step, "status": "success"})
        logger.bind(
            layer="agent",
            action="extract_keywords",
            keywords_source=result["source"],
            semantic_keywords_used=result["semantic_keywords_used"],
            fallback_used=result["fallback_used"],
            reason=result["reason"],
        ).info(f"抽取关键词成功: {keywords}")

        return {
            "keywords": keywords,
            "keywords_source": result["source"],
            "semantic_keywords_used": result["semantic_keywords_used"],
            "semantic_keywords_status": result["status"],
            "semantic_keywords_reason": result["reason"],
            "semantic_plan": result.get("semantic_plan"),
            "semantic_slot_signals": slot_signals,
        }
    except Exception as e:
        logger.error(f"抽取关键词失败: {e}")
        writer({"type": "progress", "step": step, "status": "error"})
        raise
