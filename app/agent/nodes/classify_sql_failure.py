from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState
from app.core.log import logger


def _classify(message: str | None) -> tuple[str, bool, str]:
    text = (message or "").lower()
    if "unknown column" in text or "unknown table" in text:
        return "identifier_error", True, "identifier_lookup_failed"
    if "syntax" in text or "parse" in text:
        return "syntax_error", True, "sql_parse_failed"
    if "function" in text:
        return "function_error", True, "function_resolution_failed"
    if "join" in text:
        return "join_error", True, "join_resolution_failed"
    if "permission" in text or "access denied" in text or "timeout" in text:
        return "non_retryable_error", False, "infra_or_access_failure"
    if not text:
        return "unknown_error", False, "missing_failure_detail"
    return "unknown_error", False, "unclassified_failure"


async def classify_sql_failure(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    writer = runtime.stream_writer
    step = "分类SQL失败"
    writer({"type": "progress", "step": step, "status": "running"})

    try:
        message = state.get("sql_failure_detail")
        failure_class, retryable, summary = _classify(message)
        writer({"type": "progress", "step": step, "status": "success"})
        logger.info(f"sql failure classified as {failure_class}")
        return {
            "sql_failure_class": failure_class,
            "sql_classifier_result": {
                "failure_class": failure_class,
                "failure_message": message,
                "failure_location": None,
                "retryable": retryable,
                "classifier_summary": summary,
            },
        }
    except Exception as exc:
        logger.error(f"{step} failed: {exc}")
        writer({"type": "progress", "step": step, "status": "error"})
        raise
