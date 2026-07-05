from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class RecoveryStatus(StrEnum):
    OK = "ok"
    SUSPICIOUS = "suspicious"
    FAILED = "failed"


class RecoveryIssueType(StrEnum):
    NONE = "none"
    EMPTY_RESULT = "empty_result"
    TOO_FEW_ROWS = "too_few_rows"
    BAD_COLUMN = "bad_column"
    MISSING_JOIN = "missing_join"
    WRONG_SORT = "wrong_sort"
    SQL_ERROR = "sql_error"
    RETRIEVAL_MISS = "retrieval_miss"
    UNCLEAR_INTENT = "unclear_intent"
    NO_DATA = "no_data"
    UNKNOWN = "unknown"


class RecoveryAction(StrEnum):
    ACCEPT = "accept"
    ACCEPT_RESULT = "accept_result"
    REGENERATE_SQL = "regenerate_sql"
    RETRY_RETRIEVAL = "retry_retrieval"
    ASK_USER = "ask_user"
    ASK_CLARIFICATION = "ask_clarification"
    EXPLAIN_NO_DATA = "explain_no_data"
    ESCALATE = "escalate"
    STOP = "stop"


class RecoveryTriggerReason(StrEnum):
    SQL_VALIDATION_FAILED = "sql_validation_failed"
    SQL_EXECUTION_FAILED = "sql_execution_failed"
    SQL_REPAIR_FAILED = "sql_repair_failed"
    EMPTY_RESULT = "empty_result"
    TOO_FEW_ROWS = "too_few_rows"
    UNFRIENDLY_COLUMNS = "unfriendly_columns"
    RETRIEVAL_CONTEXT_CONFLICT = "retrieval_context_conflict"
    MISSING_EXPECTED_DIMENSION = "missing_expected_dimension"
    MISSING_EXPECTED_FILTER = "missing_expected_filter"
    LOW_RETRIEVAL_CONFIDENCE = "low_retrieval_confidence"
    REPEATED_NON_PROGRESS = "repeated_non_progress"
    UNKNOWN_SUSPICIOUS_RESULT = "unknown_suspicious_result"


class TargetSlots(BaseModel):
    metrics: list[str] = Field(default_factory=list)
    filters: list[str] = Field(default_factory=list)
    dimensions: list[str] = Field(default_factory=list)
    time_range: str | None = None
    region: str | None = None


class RecoveryAvoidHints(BaseModel):
    wrong_fields: list[str] = Field(default_factory=list)
    wrong_tables: list[str] = Field(default_factory=list)
    wrong_values: list[str] = Field(default_factory=list)


class LocalRecoveryDiagnosis(BaseModel):
    status: RecoveryStatus
    issue_type: RecoveryIssueType
    severity: Literal["low", "medium", "high"]
    confidence: float = Field(ge=0, le=1)
    next_action: RecoveryAction
    reason: str = ""
    repair_hint: str = ""


class LargeRecoveryPlan(BaseModel):
    action: RecoveryAction
    diagnosis: str
    confidence: float = Field(ge=0, le=1)
    retrieval_query: str = ""
    target_slots: TargetSlots = Field(default_factory=TargetSlots)
    avoid: RecoveryAvoidHints = Field(default_factory=RecoveryAvoidHints)
    sql: str = ""
    user_message: str = ""

    @model_validator(mode="after")
    def validate_action_payload(self):
        if self.action == RecoveryAction.RETRY_RETRIEVAL and not self.retrieval_query.strip():
            raise ValueError("retry_retrieval requires retrieval_query")
        if self.action in {RecoveryAction.ASK_CLARIFICATION, RecoveryAction.ASK_USER} and not self.user_message.strip():
            raise ValueError("ask clarification requires user_message")
        if self.action == RecoveryAction.EXPLAIN_NO_DATA and not self.user_message.strip():
            raise ValueError("explain_no_data requires user_message")
        return self


def validate_local_recovery_diagnosis(payload: dict[str, Any]) -> LocalRecoveryDiagnosis:
    return LocalRecoveryDiagnosis.model_validate(payload)


def validate_large_recovery_plan(payload: dict[str, Any]) -> LargeRecoveryPlan:
    return LargeRecoveryPlan.model_validate(payload)


def should_trigger_recovery(state: dict[str, Any]) -> RecoveryTriggerReason | None:
    if state.get("sql_stopped_reason") == "repeated_non_progress":
        return RecoveryTriggerReason.REPEATED_NON_PROGRESS
    if state.get("final_sql_status") == "failed":
        execution = state.get("sql_execution_result", {})
        if execution.get("status") == "failed":
            return RecoveryTriggerReason.SQL_EXECUTION_FAILED
        return RecoveryTriggerReason.SQL_REPAIR_FAILED

    execution = state.get("sql_execution_result", {})
    if execution.get("status") == "succeeded" and execution.get("rows") == []:
        return RecoveryTriggerReason.EMPTY_RESULT

    return None
