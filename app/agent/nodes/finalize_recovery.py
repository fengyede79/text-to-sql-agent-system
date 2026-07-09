from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState
from app.core.log import logger


async def finalize_recovery(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    writer = runtime.stream_writer
    step = "终结恢复结果"
    writer({"type": "progress", "step": step, "status": "running"})

    plan = state.get("recovery_plan", {}) or {}
    user_message = plan.get("user_message", "") or ""

    if not user_message:
        action = state.get("recovery_action", "")
        reason = state.get("recovery_reason", "")
        if action == "explain_no_data":
            user_message = "No data found for the current query. Please check your filters or time range."
        elif action == "ask_clarification":
            user_message = "Your query is ambiguous. Please clarify what you are looking for."
        else:
            user_message = "No data available after recovery attempt."

    history = state.get("recovery_history", []) or []
    current_action = state.get("recovery_action", "")
    current_attempt = state.get("recovery_attempt_count", 0)
    if not history or history[-1].get("attempt") != current_attempt or history[-1].get("action") != current_action:
        history.append(
            {
                "attempt": current_attempt,
                "action": current_action,
                "reason": state.get("recovery_reason", ""),
                "status": state.get("recovery_status", ""),
            }
        )

    attempted_queries = list(state.get("attempted_retrieval_queries", []) or [])

    logger.info(f"recovery finalized: action={state.get('recovery_action')}, message={user_message[:50]}")
    writer({"type": "progress", "step": step, "status": "success"})

    # Preserve existing tail outcome if already set (e.g. safe_reject)
    tail_outcome = state.get("sql_tail_outcome", "")
    if not tail_outcome:
        tail_outcome = "recovery_exhausted"

    return {
        "recovery_status": "finalized",
        "recovery_final_message": user_message,
        "recovery_history": history,
        "attempted_retrieval_queries": attempted_queries,
        "error": "",
        "sql_tail_outcome": tail_outcome,
    }
