from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


SQLFailureClass = Literal[
    "syntax_error",
    "identifier_error",
    "function_error",
    "join_error",
    "empty_result_or_suspicious_result",
    "unknown_error",
    "non_retryable_error",
    "sql_output_contract_error",
]


TERMINAL_STOP_REASONS = {
    "unsafe_request",
    "mixed_output_contract_failure",
    "multiple_sql_candidates",
    "repeated_non_progress",
    "repair_budget_exhausted",
    "non_retryable_validation_failure",
    "non_retryable_error",
    "unknown_error",
}


@dataclass
class SQLValidationResult:
    is_valid: bool
    validation_errors: list[str] = field(default_factory=list)
    validation_warnings: list[str] = field(default_factory=list)
    normalized_sql: str = ""
    validator_summary: str = ""


@dataclass
class SQLExecutionResult:
    status: Literal["succeeded", "failed"] = "failed"
    rows: list[dict] = field(default_factory=list)
    error_message: str | None = None
    error_code: str | None = None
    error_location: str | None = None


@dataclass
class SQLRepairAttempt:
    attempt: int
    input_sql: str
    failure_class: SQLFailureClass | None
    repair_strategy: str
    output_sql: str
    execution_status: str


def should_stop_repair(
    failure_class: str | None,
    retryable: bool,
    repair_count: int,
    repair_history: list[dict],
    current_sql: str,
) -> str | None:
    if not retryable:
        return "non_retryable_error"
    if repair_count >= 2:
        return "repair_budget_exhausted"
    if repair_history:
        last = repair_history[-1]
        if last.get("failure_class") == failure_class and last.get("output_sql") == current_sql:
            return "repeated_non_progress"
    if failure_class == "unknown_error":
        return "unknown_error"
    return None
