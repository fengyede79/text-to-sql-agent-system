import pytest
from pydantic import ValidationError

from app.agent.recovery_types import (
    LargeRecoveryPlan,
    LocalRecoveryDiagnosis,
    RecoveryAction,
    RecoveryIssueType,
    RecoveryStatus,
    RecoveryTriggerReason,
    validate_large_recovery_plan,
)


def test_local_recovery_diagnosis_accepts_structured_observer_output():
    diagnosis = LocalRecoveryDiagnosis(
        status=RecoveryStatus.SUSPICIOUS,
        issue_type=RecoveryIssueType.EMPTY_RESULT,
        severity="medium",
        confidence=0.82,
        next_action=RecoveryAction.ESCALATE,
        reason="SQL succeeded but returned no rows.",
        repair_hint="Check whether retrieval missed a product value.",
    )

    assert diagnosis.next_action == RecoveryAction.ESCALATE
    assert diagnosis.confidence == 0.82


def test_large_recovery_retry_retrieval_requires_query():
    with pytest.raises(ValidationError):
        validate_large_recovery_plan(
            {
                "action": "retry_retrieval",
                "diagnosis": "The first pass missed the product.",
                "confidence": 0.88,
                "retrieval_query": "",
                "target_slots": {"metrics": [], "filters": [], "dimensions": [], "time_range": None, "region": None},
                "avoid": {"wrong_fields": [], "wrong_tables": [], "wrong_values": []},
                "sql": "",
                "user_message": "",
            }
        )


def test_large_recovery_plan_accepts_retry_retrieval_packet():
    plan = validate_large_recovery_plan(
        {
            "action": "retry_retrieval",
            "diagnosis": "The first pass missed the product value.",
            "confidence": 0.9,
            "retrieval_query": "Lays chips East China sales GMV product name region",
            "target_slots": {"metrics": ["GMV"], "filters": ["Lays chips", "East China"], "dimensions": [], "time_range": None, "region": "East China"},
            "avoid": {"wrong_fields": ["fact_order.product_name"], "wrong_tables": [], "wrong_values": []},
            "sql": "",
            "user_message": "",
        }
    )

    assert isinstance(plan, LargeRecoveryPlan)
    assert plan.action == RecoveryAction.RETRY_RETRIEVAL
    assert plan.retrieval_query.startswith("Lays")


from app.conf.app_config import app_config


def test_recovery_config_has_safe_defaults():
    assert app_config.recovery.enabled is True
    assert app_config.recovery.confidence_threshold == 0.75
    assert app_config.recovery.max_attempts == 1
    assert app_config.recovery.max_retrieval_attempts == 1
    assert app_config.recovery.max_sql_regeneration_attempts == 1
