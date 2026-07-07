from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.recovery_types import should_trigger_recovery
from app.agent.state import DataAgentState
from app.conf.app_config import app_config
from app.core.log import logger


async def check_recovery(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    writer = runtime.stream_writer
    step = "检查恢复策略"
    writer({"type": "progress", "step": step, "status": "running"})

    if not app_config.recovery.enabled:
        writer({"type": "progress", "step": step, "status": "success"})
        return {
            "recovery_triggered": False,
            "recovery_status": "not_triggered",
            "recovery_reason": None,
        }

    attempt_count = state.get("recovery_attempt_count", 0)
    max_attempts = state.get("recovery_max_attempts", app_config.recovery.max_attempts)
    if attempt_count >= max_attempts:
        writer({"type": "progress", "step": step, "status": "success"})
        return {
            "recovery_triggered": False,
            "recovery_status": "budget_exhausted",
            "recovery_reason": "recovery_budget_exhausted",
            "recovery_final_message": (
                f"Recovery budget exhausted after {attempt_count} attempt(s)."
            ),
            "recovery_attempt_count": attempt_count,
            "recovery_max_attempts": max_attempts,
        }

    reason = should_trigger_recovery(state)
    if reason is None:
        writer({"type": "progress", "step": step, "status": "success"})
        return {
            "recovery_triggered": False,
            "recovery_status": "not_triggered",
            "recovery_reason": None,
        }

    logger.info(f"recovery triggered: {reason}")
    writer({"type": "progress", "step": step, "status": "success"})
    return {
        "recovery_triggered": True,
        "recovery_status": "triggered",
        "recovery_reason": reason.value,
        "recovery_attempt_count": state.get("recovery_attempt_count", 0),
        "recovery_max_attempts": app_config.recovery.max_attempts,
    }
