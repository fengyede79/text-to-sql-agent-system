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
