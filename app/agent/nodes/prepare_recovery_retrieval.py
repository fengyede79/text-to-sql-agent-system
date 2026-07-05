from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState
from app.core.log import logger


async def prepare_recovery_retrieval(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    writer = runtime.stream_writer
    step = "准备重召回"
    writer({"type": "progress", "step": step, "status": "running"})

    plan = state.get("recovery_plan", {}) or {}
    retrieval_query = plan.get("retrieval_query", "") or state.get("query", "")

    keywords = retrieval_query.split()

    logger.info(f"recovery re-retrieval: active_query={retrieval_query!r}, keywords={keywords}")
    writer({"type": "progress", "step": step, "status": "success"})

    return {
        "active_query": retrieval_query,
        "keywords": keywords,
        "retrieved_column_infos": [],
        "retrieved_metric_infos": [],
        "retrieved_value_infos": [],
        "column_candidates": [],
        "metric_candidates": [],
        "value_candidates": [],
        "table_candidates": [],
    }
