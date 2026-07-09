from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState
from app.core.log import logger
from app.security import detect_security_intent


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
        # Short-circuit: contract errors are non-repairable by definition.
        if state.get("sql_failure_class") == "sql_output_contract_error":
            writer({"type": "progress", "step": step, "status": "success"})
            logger.info("sql failure classified as sql_output_contract_error (non-retryable)")
            return {
                "sql_failure_class": "sql_output_contract_error",
                "sql_classifier_result": {
                    "failure_class": "sql_output_contract_error",
                    "failure_message": state.get("sql_failure_detail"),
                    "failure_location": "normalize_sql_output",
                    "retryable": False,
                    "classifier_summary": "model_output_violated_sql_contract",
                },
            }

        # Short-circuit: safety errors are already policy-classified by check_sql_safety.
        # If they fall through the generic classifier they degrade into unknown_error.
        if state.get("sql_failure_class") == "sql_safety_error":
            message = state.get("sql_failure_detail") or state.get("error")
            # Check if the original query has destructive/injection intent.
            # If so, the correction loop cannot fix it — stop immediately.
            query = state.get("query", "")
            security = detect_security_intent(query)
            unsafe_intent = security.is_security_risk and security.risk_type in (
                "destructive_intent",
                "sql_injection",
            )
            retryable = not unsafe_intent
            writer({"type": "progress", "step": step, "status": "success"})
            logger.info(
                f"sql failure classified as sql_safety_error "
                f"retryable={retryable} unsafe_intent={unsafe_intent}"
            )
            return {
                "sql_failure_class": "sql_safety_error",
                "sql_classifier_result": {
                    "failure_class": "sql_safety_error",
                    "failure_message": message,
                    "failure_location": "sql_safety",
                    "retryable": retryable,
                    "classifier_summary": (
                        "unsafe_intent_not_recoverable"
                        if unsafe_intent
                        else "sql safety policy violation"
                    ),
                },
            }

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
