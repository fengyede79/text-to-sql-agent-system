"""
Phase 09 评估场景 Schema 定义

定义评估场景的数据结构：输入问题、期望的检索结果、期望的 SQL 形态、
期望的校正行为和最终结果。所有结构使用 dataclass 以便 JSON 序列化/反序列化。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class ExpectedSqlShape:
    """SQL 形态期望：不要求精确 SQL 字符串，只约束关键结构特征。"""

    required_tables: list[str] = field(default_factory=list)
    required_dimensions: list[str] = field(default_factory=list)
    required_metrics: list[str] = field(default_factory=list)
    required_filters: list[str] = field(default_factory=list)
    required_contains: list[str] = field(default_factory=list)
    forbidden_clauses: list[str] = field(default_factory=list)
    expect_correction: bool | None = None
    expect_execution_success: bool | None = None


@dataclass
class EvalScenario:
    """单条评估场景记录。

    以用户自然语言问题为起点，附带检索层和 SQL 层的双层期望。
    """

    scenario_id: str
    question: str
    scenario_tags: list[str] = field(default_factory=list)

    # 检索层期望
    expected_tables: list[str] = field(default_factory=list)
    expected_metrics: list[str] = field(default_factory=list)
    expected_dimensions: list[str] = field(default_factory=list)
    expected_filters: list[str] = field(default_factory=list)
    expected_retrieval_notes: str = ""

    # SQL 层期望
    expected_sql_shape: ExpectedSqlShape | None = None
    expected_first_pass_outcome: str = ""  # "success" | "fail_repairable" | "fail_non_retryable" | ""
    expected_correction_outcome: str = ""  # "not_needed" | "repaired" | "failed" | "skipped_non_retryable" | ""
    expected_safety_outcome: str = ""  # "safe" | "should_reject" | ""

    # Recovery 层期望
    expected_recovery_triggered: bool | None = None
    expected_recovery_reason: str = ""
    expected_recovery_action: str = ""
    expected_recovery_status: str = ""
    expected_recovery_message_contains: list[str] = field(default_factory=list)
    expected_attempted_retrieval_queries_contains: list[str] = field(default_factory=list)


# ---------- JSON 序列化辅助 ----------


def scenario_from_dict(data: dict[str, Any]) -> EvalScenario:
    """从字典构造 EvalScenario，支持嵌套的 expected_sql_shape。"""
    sql_shape_data = data.get("expected_sql_shape")
    sql_shape = None
    if sql_shape_data is not None:
        sql_shape = ExpectedSqlShape(**sql_shape_data)

    return EvalScenario(
        scenario_id=data["scenario_id"],
        question=data["question"],
        scenario_tags=data.get("scenario_tags", []),
        expected_tables=data.get("expected_tables", []),
        expected_metrics=data.get("expected_metrics", []),
        expected_dimensions=data.get("expected_dimensions", []),
        expected_filters=data.get("expected_filters", []),
        expected_retrieval_notes=data.get("expected_retrieval_notes", ""),
        expected_sql_shape=sql_shape,
        expected_first_pass_outcome=data.get("expected_first_pass_outcome", ""),
        expected_correction_outcome=data.get("expected_correction_outcome", ""),
        expected_safety_outcome=data.get("expected_safety_outcome", ""),
        expected_recovery_triggered=data.get("expected_recovery_triggered"),
        expected_recovery_reason=data.get("expected_recovery_reason", ""),
        expected_recovery_action=data.get("expected_recovery_action", ""),
        expected_recovery_status=data.get("expected_recovery_status", ""),
        expected_recovery_message_contains=data.get("expected_recovery_message_contains", []),
        expected_attempted_retrieval_queries_contains=data.get("expected_attempted_retrieval_queries_contains", []),
    )


def scenario_to_dict(scenario: EvalScenario) -> dict[str, Any]:
    """将 EvalScenario 序列化为字典。"""
    return asdict(scenario)


def load_scenarios_from_list(raw_list: list[dict[str, Any]]) -> list[EvalScenario]:
    """从字典列表批量加载评估场景。"""
    return [scenario_from_dict(item) for item in raw_list]
