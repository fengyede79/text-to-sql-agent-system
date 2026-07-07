from __future__ import annotations

import hashlib

from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState
from app.core.log import logger


def _sql_hash(sql: str) -> str:
    return hashlib.sha256(sql.encode("utf-8")).hexdigest() if sql else ""


async def prepare_recovery_regeneration(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    writer = runtime.stream_writer
    step = "准备重新生成SQL"
    writer({"type": "progress", "step": step, "status": "running"})

    current_sql = state.get("current_sql") or state.get("sql", "")
    attempt = state.get("recovery_attempt_count", 0) + 1
    history = list(state.get("recovery_history", []) or [])
    history.append(
        {
            "attempt": attempt,
            "action": "regenerate_sql",
            "reason": state.get("recovery_reason"),
            "diagnosis": state.get("recovery_diagnosis", {}),
            "avoid": state.get("recovery_avoid", {}),
            "input_sql_hash": _sql_hash(current_sql),
        }
    )

    logger.info(f"recovery regeneration prepared: attempt={attempt}")
    writer({"type": "progress", "step": step, "status": "success"})

    return {
        "recovery_attempt_count": attempt,
        "recovery_status": "regenerating_sql",
        "recovery_history": history,
        "sql_stopped_reason": None,
        "sql_failure_detail": None,
        "error": "",
        "table_infos": state.get("table_infos", []),
        "metric_infos": state.get("metric_infos", []),
        "retrieval_prompt_context": state.get("retrieval_prompt_context", ""),
    }
