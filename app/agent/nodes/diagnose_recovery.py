from langchain.chat_models import init_chat_model
from langchain_core.prompts import PromptTemplate
from langgraph.runtime import Runtime

from app.agent.recovery_types import (
    RecoveryAction,
    RecoveryStatus,
    validate_large_recovery_plan,
    validate_local_recovery_diagnosis,
)
from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState
from app.conf.app_config import app_config
from app.core.log import logger
from app.prompt.prompt_loader import load_prompt

_LOCAL_OBSERVER_PROMPT = "recovery_local_observer.prompt"
_LARGE_PLANNER_PROMPT = "recovery.large_fallback_planner.prompt"


def _build_local_observer_chain():
    model = init_chat_model(
        model=app_config.recovery.local_model_name,
        model_provider="openai",
        base_url=app_config.recovery.local_base_url,
        api_key="ollama",
        temperature=0,
    )
    prompt = PromptTemplate.from_template(load_prompt(_LOCAL_OBSERVER_PROMPT))
    return prompt | model


def _build_large_planner_chain():
    model = init_chat_model(
        model=app_config.recovery.fallback_model_name,
        model_provider="openai",
        base_url=app_config.llm.base_url,
        api_key=app_config.llm.api_key,
        temperature=0,
    )
    prompt = PromptTemplate.from_template(load_prompt(_LARGE_PLANNER_PROMPT))
    return prompt | model


def _extract_execution_rows(state: dict) -> str:
    execution = state.get("sql_execution_result", {}) or {}
    rows = execution.get("rows", [])
    if not rows:
        return "[]"
    return str(rows[:5])


def _build_observer_payload(state: dict) -> dict:
    return {
        "query": state.get("query", ""),
        "retrieval_context": state.get("retrieval_prompt_context", "") or "",
        "current_sql": state.get("current_sql", "") or state.get("sql", "") or "",
        "sql_status": state.get("final_sql_status", "") or "",
        "execution_rows": _extract_execution_rows(state),
    }


def _build_planner_payload(state: dict, local_diagnosis: dict | None) -> dict:
    return {
        "query": state.get("query", ""),
        "recovery_reason": state.get("recovery_reason", "") or "",
        "retrieval_context": state.get("retrieval_prompt_context", "") or "",
        "current_sql": state.get("current_sql", "") or state.get("sql", "") or "",
        "sql_status": state.get("final_sql_status", "") or "",
        "execution_rows": _extract_execution_rows(state),
        "local_diagnosis": str(local_diagnosis or {}),
    }


async def _run_local_observer(state: dict) -> dict | None:
    if not app_config.recovery.local_observer_enabled:
        return None
    chain = _build_local_observer_chain()
    try:
        result = await chain.ainvoke(_build_observer_payload(state))
        if not isinstance(result, dict):
            return None
        return validate_local_recovery_diagnosis(result).model_dump()
    except Exception as e:
        logger.warning(f"local recovery observer failed: {e}")
        return None


async def _run_large_planner(state: dict, local_diagnosis: dict | None) -> dict | None:
    if not app_config.recovery.large_fallback_enabled:
        return None
    chain = _build_large_planner_chain()
    try:
        result = await chain.ainvoke(_build_planner_payload(state, local_diagnosis))
        if not isinstance(result, dict):
            return None
        return validate_large_recovery_plan(result).model_dump()
    except Exception as e:
        logger.warning(f"large recovery planner failed: {e}")
        return None


async def diagnose_recovery(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    writer = runtime.stream_writer
    step = "诊断恢复策略"
    writer({"type": "progress", "step": step, "status": "running"})

    local_diagnosis = await _run_local_observer(state)
    large_plan = await _run_large_planner(state, local_diagnosis)

    if large_plan is not None:
        action = large_plan.get("action", RecoveryAction.STOP.value)
        writer({"type": "progress", "step": step, "status": "success"})
        return {
            "recovery_status": RecoveryStatus.SUSPICIOUS.value,
            "recovery_action": action,
            "recovery_plan": large_plan,
            "recovery_source": "large_fallback",
            "recovery_diagnosis": local_diagnosis or {},
            "recovery_retrieval_query": large_plan.get("retrieval_query"),
            "recovery_target_slots": large_plan.get("target_slots", {}),
            "recovery_avoid": large_plan.get("avoid", {}),
            "recovery_attempt_count": state.get("recovery_attempt_count", 0) + 1,
        }

    if local_diagnosis is not None:
        action = local_diagnosis.get("next_action", RecoveryAction.STOP.value)
        writer({"type": "progress", "step": step, "status": "success"})
        return {
            "recovery_status": local_diagnosis.get("status", RecoveryStatus.SUSPICIOUS.value),
            "recovery_action": action,
            "recovery_source": "local_observer",
            "recovery_diagnosis": local_diagnosis,
            "recovery_attempt_count": state.get("recovery_attempt_count", 0) + 1,
        }

    writer({"type": "progress", "step": step, "status": "success"})
    return {
        "recovery_status": RecoveryStatus.FAILED.value,
        "recovery_action": RecoveryAction.STOP.value,
        "recovery_source": "none",
        "recovery_attempt_count": state.get("recovery_attempt_count", 0) + 1,
    }
