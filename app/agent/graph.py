"""
Data agent graph definition.

This module wires the query workflow into a compiled LangGraph graph. The flow
starts by extracting keywords from the user's question, performs several recall
steps in parallel, merges and filters the retrieved information, enriches the
context used for SQL generation, then validates, corrects if needed, and runs
the final SQL.
"""

from langgraph.constants import END, START
from langgraph.graph import StateGraph

from app.agent.context import DataAgentContext
from app.agent.nodes.add_extra_context import add_extra_context
from app.agent.nodes.check_recovery import check_recovery
from app.agent.nodes.check_sql_safety import check_sql_safety
from app.agent.nodes.classify_sql_failure import classify_sql_failure
from app.agent.nodes.correct_sql import correct_sql
from app.agent.nodes.diagnose_recovery import diagnose_recovery
from app.agent.nodes.extract_keywords import extract_keywords
from app.agent.nodes.filter_metric import filter_metric
from app.agent.nodes.filter_table import filter_table
from app.agent.nodes.finalize_recovery import finalize_recovery
from app.agent.nodes.finalize_sql_result import finalize_sql_result
from app.agent.nodes.generate_sql import generate_sql
from app.agent.nodes.prepare_recovery_retrieval import prepare_recovery_retrieval
from app.agent.nodes.prepare_recovery_regeneration import prepare_recovery_regeneration
from app.agent.nodes.retrieval_selection import retrieval_selection
from app.agent.nodes.recall_column import recall_column
from app.agent.nodes.recall_metric import recall_metric
from app.agent.nodes.recall_value import recall_value
from app.agent.nodes.run_sql import run_sql
from app.agent.nodes.validate_sql import validate_sql
from app.agent.state import DataAgentState
from app.core.log import logger

# Declare the state shape and runtime context shared by the graph.
graph_builder = StateGraph(state_schema=DataAgentState, context_schema=DataAgentContext)

# Register each node used by the query workflow.
graph_builder.add_node("extract_keywords", extract_keywords)
graph_builder.add_node("recall_column", recall_column)
graph_builder.add_node("recall_value", recall_value)
graph_builder.add_node("recall_metric", recall_metric)
graph_builder.add_node("retrieval_selection", retrieval_selection)
graph_builder.add_node("filter_metric", filter_metric)
graph_builder.add_node("filter_table", filter_table)
graph_builder.add_node("add_extra_context", add_extra_context)
graph_builder.add_node("generate_sql", generate_sql)
graph_builder.add_node("validate_sql", validate_sql)
graph_builder.add_node("classify_sql_failure", classify_sql_failure)
graph_builder.add_node("correct_sql", correct_sql)
graph_builder.add_node("run_sql", run_sql)
graph_builder.add_node("finalize_sql_result", finalize_sql_result)
graph_builder.add_node("check_sql_safety", check_sql_safety)
graph_builder.add_node("check_recovery", check_recovery)
graph_builder.add_node("diagnose_recovery", diagnose_recovery)
graph_builder.add_node("prepare_recovery_retrieval", prepare_recovery_retrieval)
graph_builder.add_node("prepare_recovery_regeneration", prepare_recovery_regeneration)
graph_builder.add_node("finalize_recovery", finalize_recovery)

# Start by extracting search terms from the incoming question.
graph_builder.add_edge(START, "extract_keywords")

# Run the three recall branches in parallel after keyword extraction.
graph_builder.add_edge("extract_keywords", "recall_column")
graph_builder.add_edge("extract_keywords", "recall_value")
graph_builder.add_edge("extract_keywords", "recall_metric")

# Merge the recall results once all parallel branches complete.
graph_builder.add_edge("recall_column", "retrieval_selection")
graph_builder.add_edge("recall_value", "retrieval_selection")
graph_builder.add_edge("recall_metric", "retrieval_selection")

# Split the merged results into table filtering and metric filtering.
graph_builder.add_edge("retrieval_selection", "filter_table")
graph_builder.add_edge("retrieval_selection", "filter_metric")

# Rejoin the filtered outputs before SQL generation and validation.
graph_builder.add_edge("filter_table", "add_extra_context")
graph_builder.add_edge("filter_metric", "add_extra_context")
graph_builder.add_edge("add_extra_context", "generate_sql")
graph_builder.add_edge("generate_sql", "check_sql_safety")
graph_builder.add_conditional_edges(
    source="check_sql_safety",
    path=lambda state: "validate_sql"
    if state["sql_safety_result"]["is_safe"] is True
    else "classify_sql_failure",
    path_map={
        "validate_sql": "validate_sql",
        "classify_sql_failure": "classify_sql_failure",
    },
)

# SQL failure-aware correction chain:
# validate_sql -> run_sql (if valid) or classify_sql_failure (if invalid)
graph_builder.add_conditional_edges(
    source="validate_sql",
    path=lambda state: "classify_sql_failure"
    if state["sql_validation_result"]["is_valid"] is False
    else "run_sql",
    path_map={
        "classify_sql_failure": "classify_sql_failure",
        "run_sql": "run_sql",
    },
)
# run_sql -> finalize (if succeeded) or classify (if failed)
graph_builder.add_conditional_edges(
    source="run_sql",
    path=lambda state: "classify_sql_failure"
    if state["sql_execution_result"]["status"] == "failed"
    else "finalize_sql_result",
    path_map={
        "classify_sql_failure": "classify_sql_failure",
        "finalize_sql_result": "finalize_sql_result",
    },
)
# classify -> correct_sql (if retryable) or finalize (if not)
graph_builder.add_conditional_edges(
    source="classify_sql_failure",
    path=lambda state: "correct_sql"
    if state["sql_classifier_result"]["retryable"] is True
    else "finalize_sql_result",
    path_map={
        "correct_sql": "correct_sql",
        "finalize_sql_result": "finalize_sql_result",
    },
)
# correct_sql -> finalize (if repair loop decided to stop) or validate_sql (if a new SQL was produced)
# correct_sql -> check_sql_safety (if new SQL produced) or finalize (if stopped)
def _route_after_correct_sql(state: DataAgentState) -> str:
    if state.get("sql_stopped_reason") is not None:
        return "finalize_sql_result"
    return "check_sql_safety"


graph_builder.add_conditional_edges(
    source="correct_sql",
    path=_route_after_correct_sql,
    path_map={
        "finalize_sql_result": "finalize_sql_result",
        "check_sql_safety": "check_sql_safety",
    },
)
graph_builder.add_edge("finalize_sql_result", "check_recovery")


def _recovery_budget_exhausted(state: DataAgentState) -> bool:
    return state.get("recovery_attempt_count", 0) >= state.get("recovery_max_attempts", 1)


def _route_after_recovery_diagnosis(state: DataAgentState) -> str:
    if _recovery_budget_exhausted(state):
        logger.info(
            "recovery route: budget exhausted "
            f"attempts={state.get('recovery_attempt_count', 0)} "
            f"max={state.get('recovery_max_attempts', 1)}"
        )
        return "finalize_recovery"

    action = state.get("recovery_action", "")
    if action == "retry_retrieval":
        logger.info("recovery route: retry_retrieval")
        return "prepare_recovery_retrieval"
    if action == "regenerate_sql":
        logger.info("recovery route: regenerate_sql")
        return "prepare_recovery_regeneration"
    logger.info(f"recovery route: finalize action={action}")
    return "finalize_recovery"


graph_builder.add_conditional_edges(
    source="check_recovery",
    path=lambda state: "diagnose_recovery" if state.get("recovery_triggered") else END,
    path_map={
        "diagnose_recovery": "diagnose_recovery",
        END: END,
    },
)
graph_builder.add_conditional_edges(
    source="diagnose_recovery",
    path=_route_after_recovery_diagnosis,
    path_map={
        "prepare_recovery_retrieval": "prepare_recovery_retrieval",
        "prepare_recovery_regeneration": "prepare_recovery_regeneration",
        "finalize_recovery": "finalize_recovery",
    },
)
graph_builder.add_edge("prepare_recovery_retrieval", "extract_keywords")
graph_builder.add_edge("prepare_recovery_regeneration", "generate_sql")
graph_builder.add_edge("finalize_recovery", END)

# Compile the graph once so the runtime can reuse it as the execution entrypoint.
graph = graph_builder.compile()
