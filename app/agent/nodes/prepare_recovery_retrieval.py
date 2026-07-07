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

    attempt = state.get("recovery_attempt_count", 0) + 1
    attempted_queries = list(state.get("attempted_retrieval_queries", []) or [])
    if not attempted_queries or attempted_queries[-1] != retrieval_query:
        attempted_queries.append(retrieval_query)

    history = list(state.get("recovery_history", []) or [])
    history.append(
        {
            "attempt": attempt,
            "action": "retry_retrieval",
            "reason": state.get("recovery_reason"),
            "diagnosis": state.get("recovery_diagnosis", {}),
            "retrieval_query": retrieval_query,
        }
    )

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
        "recovery_attempt_count": attempt,
        "recovery_status": "retrying_retrieval",
        "recovery_history": history,
        "attempted_retrieval_queries": attempted_queries,
    }
