"""Tests for SQL failure-aware correction chain."""

from app.agent.sql_correction_types import (
    SQLExecutionResult,
    SQLRepairAttempt,
    SQLValidationResult,
)


def test_sql_correction_types_capture_structured_chain_state():
    validation = SQLValidationResult(
        is_valid=False,
        validation_errors=["unknown column region"],
        validation_warnings=[],
        normalized_sql="select region from fact_order",
        validator_summary="identifier mismatch",
    )
    execution = SQLExecutionResult(
        status="failed",
        rows=[],
        error_message="Unknown column 'region'",
        error_code="1054",
        error_location="field list",
    )
    repair = SQLRepairAttempt(
        attempt=1,
        input_sql="select region from fact_order",
        failure_class="identifier_error",
        repair_strategy="replace_unknown_identifier",
        output_sql="select region_name from fact_order",
        execution_status="repaired",
    )

    assert validation.is_valid is False
    assert execution.status == "failed"
    assert repair.failure_class == "identifier_error"
