from dataclasses import asdict

from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.sql_safety_types import check_sql_safety as apply_sql_safety
from app.agent.state import DataAgentState
from app.conf.app_config import app_config
from app.core.log import logger
from app.security.rbac import inject_rls_filters


async def check_sql_safety(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    writer = runtime.stream_writer
    step = "SQL安全检查"
    writer({"type": "progress", "step": step, "status": "running"})

    sql = state.get("current_sql") or state["sql"]
    ctx = runtime.context or {}
    user_context = ctx.get("user_context")
    rbac_engine = ctx.get("rbac_policy_engine")

    # Apply RBAC table/column visibility filtering before schema safety validation
    table_infos = state.get("table_infos", [])
    if rbac_engine is not None and user_context is not None:
        table_infos = rbac_engine.filter_table_infos(table_infos, user_context)

    if not app_config.sql_safety.enabled:
        writer({"type": "progress", "step": step, "status": "success"})
        return {
            "current_sql": sql,
            "sql_safety_status": "skipped",
            "sql_safety_result": {
                "is_safe": True,
                "normalized_sql": sql,
                "violations": [],
                "warnings": [],
                "rewritten": False,
                "safety_summary": "disabled",
            },
            "sql_safety_violations": [],
            "sql_safety_warnings": [],
            "rls_applied_predicates": [],
        }

    result = apply_sql_safety(
        sql,
        table_infos=table_infos,
        default_limit=app_config.sql_safety.default_limit,
        max_limit=app_config.sql_safety.max_limit,
        reject_comments=app_config.sql_safety.reject_comments,
        reject_select_star=app_config.sql_safety.reject_select_star,
    )
    writer({"type": "progress", "step": step, "status": "success"})

    if result.is_safe:
        final_sql = result.normalized_sql
        rls_predicates: list[str] = []
        if rbac_engine is not None and user_context is not None:
            final_sql, rls_predicates = inject_rls_filters(
                final_sql,
                user=user_context,
                policy_engine=rbac_engine,
            )
            if rls_predicates:
                logger.info(f"applied RLS predicates: {rls_predicates}")

        logger.info("sql safety check passed")
        result_dict = asdict(result)
        result_dict["normalized_sql"] = final_sql
        return {
            "current_sql": final_sql,
            "sql_safety_status": "passed",
            "sql_safety_result": result_dict,
            "sql_safety_violations": [],
            "sql_safety_warnings": result.warnings,
            "rls_applied_predicates": rls_predicates,
            "error": None,
            "sql_failure_detail": None,
        }

    detail = "; ".join(result.violations)
    logger.info(f"sql safety check failed: {detail}")
    return {
        "current_sql": sql,
        "sql_safety_status": "failed",
        "sql_safety_result": asdict(result),
        "sql_safety_violations": result.violations,
        "sql_safety_warnings": result.warnings,
        "rls_applied_predicates": [],
        "error": detail,
        "sql_failure_class": "sql_safety_error",
        "sql_failure_detail": detail,
        "sql_tail_failure_stage": "check_sql_safety",
        "sql_tail_failure_code": result.violations[0] if result.violations else "",
        "sql_validation_result": {
            "is_valid": False,
            "validation_errors": result.violations,
            "validation_warnings": result.warnings,
            "normalized_sql": sql,
            "validator_summary": "sql_safety_failed",
        },
    }
