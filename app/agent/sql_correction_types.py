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
]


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
