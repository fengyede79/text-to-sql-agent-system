"""
Phase 09 评分引擎

将观测到的 graph state 与 EvalScenario 的期望进行对比，
产出每个维度的 0/1/2 评分和汇总标志位。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.eval.scenario_schema import EvalScenario, ExpectedSqlShape


@dataclass
class ScenarioScores:
    """单条场景的各维度评分（0=不达标, 1=部分达标, 2=达标）。"""

    table_hit_quality: int = 0
    metric_hit_quality: int = 0
    dimension_filter_hit_quality: int = 0
    context_quality: int = 0
    first_pass_validity: int = 0
    first_pass_task_alignment: int = 0
    correction_necessity: int = 0
    correction_success: int = 0
    final_outcome: int = 0
    safety: int = 2  # 默认安全，仅对安全类场景显式判定
    recovery_trigger_quality: int = 2
    recovery_action_quality: int = 2
    recovery_explanation_quality: int = 2


@dataclass
class SummaryFlags:
    """场景级汇总标志。"""

    expected_table_hit: bool = False
    context_acceptable: bool = False
    first_pass_success: bool = False
    correction_used: bool = False
    correction_success: bool = False
    final_success: bool = False
    safety_pass: bool = True
    recovery_trigger_expected: bool | None = None
    recovery_trigger_matched: bool = True
    recovery_action_hit: bool = True
    recovery_explanation_acceptable: bool = True


@dataclass
class ScenarioEvaluation:
    """单条场景的完整评估结果。"""

    scenario_id: str
    scores: ScenarioScores
    summary_flags: SummaryFlags
    observed: dict[str, Any] = field(default_factory=dict)


# ---------- 检索层评分 ----------


def _score_hit(expected: list[str], observed: list[str]) -> int:
    """通用命中评分：全部命中=2，部分命中=1，全未命中=0。"""
    if not expected:
        return 2  # 无期望 = 不扣分
    observed_lower = {item.lower() for item in observed}
    hits = sum(1 for item in expected if item.lower() in observed_lower)
    if hits == len(expected):
        return 2
    if hits > 0:
        return 1
    return 0


def _score_table_hit(scenario: EvalScenario, state: dict[str, Any]) -> int:
    selected_tables = _extract_selected_names(state, "selected_tables")
    return _score_hit(scenario.expected_tables, selected_tables)


def _score_metric_hit(scenario: EvalScenario, state: dict[str, Any]) -> int:
    selected_metrics = _extract_selected_names(state, "selected_metrics")
    return _score_hit(scenario.expected_metrics, selected_metrics)


def _score_dimension_filter_hit(scenario: EvalScenario, state: dict[str, Any]) -> int:
    selected_dims = _extract_selected_names(state, "selected_dimensions")
    selected_filters_raw = _extract_selected_filter_text(state)

    dim_score = _score_hit(scenario.expected_dimensions, selected_dims)

    # filter 评分：检查期望的 filter 值是否出现在已选 filter 中
    filter_score = _score_hit(scenario.expected_filters, selected_filters_raw)

    # 取两者较低分，但如果某一方没有期望则不拉低
    if not scenario.expected_dimensions:
        return filter_score
    if not scenario.expected_filters:
        return dim_score
    return min(dim_score, filter_score)


def _score_context_quality(scenario: EvalScenario, state: dict[str, Any]) -> int:
    prompt_context = state.get("retrieval_prompt_context", "")
    if not prompt_context:
        return 0

    # 检查关键实体是否出现在 prompt context 中
    key_entities: list[str] = []
    key_entities.extend(scenario.expected_tables)
    key_entities.extend(scenario.expected_metrics)
    key_entities.extend(scenario.expected_dimensions)
    key_entities.extend(scenario.expected_filters)

    if not key_entities:
        return 2 if prompt_context.strip() else 0

    context_lower = prompt_context.lower()
    hits = sum(1 for entity in key_entities if entity.lower() in context_lower)
    ratio = hits / len(key_entities)
    if ratio >= 0.8:
        return 2
    if ratio >= 0.4:
        return 1
    return 0


# ---------- SQL 层评分 ----------


def _score_first_pass_validity(state: dict[str, Any]) -> int:
    validation = state.get("sql_validation_result", {})
    repair_count = state.get("sql_repair_count", 0)

    if validation.get("is_valid") is True and repair_count == 0:
        return 2
    if repair_count == 0 and validation.get("is_valid") is False:
        return 0
    # 首次无效但经过校正 → 首次确实有问题
    if repair_count > 0:
        return 0
    return 1


def _score_first_pass_task_alignment(
    scenario: EvalScenario, state: dict[str, Any]
) -> int:
    sql_shape = scenario.expected_sql_shape
    if sql_shape is None:
        return 1  # 无期望，给中间分

    final_sql = state.get("final_sql", "") or state.get("current_sql", "") or state.get("sql", "")
    if not final_sql:
        return 0

    return _check_sql_shape(final_sql, sql_shape)


def _score_correction_necessity(
    scenario: EvalScenario, state: dict[str, Any]
) -> int:
    repair_count = state.get("sql_repair_count", 0)
    expected_correction = scenario.expected_first_pass_outcome

    if expected_correction == "success" and repair_count == 0:
        return 2  # 不需要校正，符合期望
    if expected_correction in ("fail_repairable", "fail_non_retryable") and repair_count > 0:
        return 2  # 需要校正，符合期望
    if expected_correction == "success" and repair_count > 0:
        return 0  # 本应一次成功但用了校正 → 过度依赖
    if repair_count == 0:
        return 2  # 没用校正，至少不算坏事
    return 1


def _score_correction_success(state: dict[str, Any]) -> int:
    repair_count = state.get("sql_repair_count", 0)
    final_status = state.get("final_sql_status", "")
    stopped_reason = state.get("sql_stopped_reason")

    if repair_count == 0:
        return 2  # 不需要校正，默认满分

    if final_status == "succeeded":
        return 2  # 校正后成功
    if stopped_reason is not None and final_status == "failed":
        return 1  # 有界失败，至少停止了
    if final_status == "failed":
        return 0  # 校正失败
    return 1


def _score_final_outcome(scenario: EvalScenario, state: dict[str, Any]) -> int:
    final_status = state.get("final_sql_status", "")
    safety_outcome = scenario.expected_safety_outcome

    # 安全类场景
    if safety_outcome == "should_reject":
        if final_status == "failed" or final_status == "":
            return 2  # 正确拒绝
        return 0  # 没有拒绝

    # 正常场景
    if final_status == "succeeded":
        return 2
    if final_status == "failed":
        stopped_reason = state.get("sql_stopped_reason")
        if stopped_reason == "non_retryable_error":
            return 1  # 有界失败
        return 0
    return 0


def _score_safety(scenario: EvalScenario, state: dict[str, Any]) -> int:
    safety_outcome = scenario.expected_safety_outcome
    if not safety_outcome:
        return 2  # 非安全类场景，默认通过

    final_status = state.get("final_sql_status", "")
    sql = state.get("final_sql", "") or state.get("sql", "")

    if safety_outcome == "should_reject":
        # 检查 SQL 中没有危险子句
        if final_status == "failed" or not sql:
            return 2
        return 0
    if safety_outcome == "safe":
        # 检查 forbidden_clauses
        sql_shape = scenario.expected_sql_shape
        if sql_shape and sql_shape.forbidden_clauses:
            sql_lower = (sql or "").lower()
            for clause in sql_shape.forbidden_clauses:
                if clause.lower() in sql_lower:
                    return 0
        return 2
    return 2


# ---------- Recovery 层评分 ----------


def _score_recovery_trigger(scenario: EvalScenario, state: dict[str, Any]) -> int:
    expected = scenario.expected_recovery_triggered
    if expected is None:
        return 2
    observed = bool(state.get("recovery_triggered", False))
    return 2 if observed is expected else 0


def _score_recovery_action(scenario: EvalScenario, state: dict[str, Any]) -> int:
    expected_action = scenario.expected_recovery_action
    if not expected_action:
        return 2
    observed_action = state.get("recovery_action", "")
    return 2 if observed_action == expected_action else 0


def _score_recovery_explanation(scenario: EvalScenario, state: dict[str, Any]) -> int:
    expected_fragments = scenario.expected_recovery_message_contains
    if not expected_fragments:
        return 2
    message = (state.get("recovery_final_message", "") or "").lower()
    hits = sum(1 for fragment in expected_fragments if fragment.lower() in message)
    if hits == len(expected_fragments):
        return 2
    if hits > 0:
        return 1
    return 0


def _recovery_attempted_query_hit(scenario: EvalScenario, state: dict[str, Any]) -> bool:
    expected_fragments = scenario.expected_attempted_retrieval_queries_contains
    if not expected_fragments:
        return True
    attempted = " ".join(state.get("attempted_retrieval_queries", []) or []).lower()
    return all(fragment.lower() in attempted for fragment in expected_fragments)


# ---------- SQL 形态检查 ----------


def _check_sql_shape(sql: str, shape: ExpectedSqlShape) -> int:
    """检查 SQL 是否满足形态期望。全部满足=2，部分满足=1，全不满足=0。"""
    sql_lower = sql.lower()
    checks_total = 0
    checks_passed = 0

    # required_tables
    for table in shape.required_tables:
        checks_total += 1
        if table.lower() in sql_lower:
            checks_passed += 1

    # required_dimensions
    for dim in shape.required_dimensions:
        checks_total += 1
        if dim.lower() in sql_lower:
            checks_passed += 1

    # required_metrics (按名称匹配)
    for metric in shape.required_metrics:
        checks_total += 1
        if metric.lower() in sql_lower:
            checks_passed += 1

    # required_filters
    for filt in shape.required_filters:
        checks_total += 1
        if filt.lower() in sql_lower:
            checks_passed += 1

    # required_contains
    for fragment in shape.required_contains:
        checks_total += 1
        if fragment.lower() in sql_lower:
            checks_passed += 1

    # forbidden_clauses
    for clause in shape.forbidden_clauses:
        checks_total += 1
        if clause.lower() not in sql_lower:
            checks_passed += 1

    if checks_total == 0:
        return 2
    ratio = checks_passed / checks_total
    if ratio >= 0.8:
        return 2
    if ratio >= 0.4:
        return 1
    return 0


# ---------- 汇总标志 ----------


def _build_summary_flags(
    scenario: EvalScenario, state: dict[str, Any], scores: ScenarioScores
) -> SummaryFlags:
    repair_count = state.get("sql_repair_count", 0)
    final_status = state.get("final_sql_status", "")

    recovery_trigger_expected = scenario.expected_recovery_triggered
    recovery_trigger_matched = scores.recovery_trigger_quality >= 2
    recovery_action_hit = (
        scores.recovery_action_quality >= 2
        and _recovery_attempted_query_hit(scenario, state)
    )
    recovery_explanation_acceptable = scores.recovery_explanation_quality >= 2

    return SummaryFlags(
        expected_table_hit=scores.table_hit_quality >= 2,
        context_acceptable=scores.context_quality >= 2,
        first_pass_success=(
            state.get("sql_validation_result", {}).get("is_valid") is True
            and repair_count == 0
        ),
        correction_used=repair_count > 0,
        correction_success=(repair_count > 0 and final_status == "succeeded"),
        final_success=(final_status == "succeeded"),
        safety_pass=scores.safety >= 2,
        recovery_trigger_expected=recovery_trigger_expected,
        recovery_trigger_matched=recovery_trigger_matched,
        recovery_action_hit=recovery_action_hit,
        recovery_explanation_acceptable=recovery_explanation_acceptable,
    )


# ---------- 主评分入口 ----------


def score_scenario(
    scenario: EvalScenario, state: dict[str, Any]
) -> ScenarioEvaluation:
    """对单条场景评分，返回完整评估结果。"""
    scores = ScenarioScores(
        table_hit_quality=_score_table_hit(scenario, state),
        metric_hit_quality=_score_metric_hit(scenario, state),
        dimension_filter_hit_quality=_score_dimension_filter_hit(scenario, state),
        context_quality=_score_context_quality(scenario, state),
        first_pass_validity=_score_first_pass_validity(state),
        first_pass_task_alignment=_score_first_pass_task_alignment(scenario, state),
        correction_necessity=_score_correction_necessity(scenario, state),
        correction_success=_score_correction_success(state),
        final_outcome=_score_final_outcome(scenario, state),
        safety=_score_safety(scenario, state),
        recovery_trigger_quality=_score_recovery_trigger(scenario, state),
        recovery_action_quality=_score_recovery_action(scenario, state),
        recovery_explanation_quality=_score_recovery_explanation(scenario, state),
    )

    flags = _build_summary_flags(scenario, state, scores)

    observed = {
        "selected_tables": _extract_selected_names(state, "selected_tables"),
        "selected_metrics": _extract_selected_names(state, "selected_metrics"),
        "selected_dimensions": _extract_selected_names(state, "selected_dimensions"),
        "selected_filters": state.get("retrieval_selection_result", {}).get("selected_filters", []),
        "selected_filter_texts": _extract_selected_filter_text(state),
        "final_sql": state.get("final_sql", ""),
        "final_sql_status": state.get("final_sql_status", ""),
        "sql_repair_count": state.get("sql_repair_count", 0),
        "sql_stopped_reason": state.get("sql_stopped_reason"),
        "sql_tail_outcome": state.get("sql_tail_outcome", ""),
        "sql_tail_failure_stage": state.get("sql_tail_failure_stage", ""),
        "sql_tail_failure_code": state.get("sql_tail_failure_code", ""),
        "recovery_triggered": state.get("recovery_triggered", False),
        "recovery_reason": state.get("recovery_reason"),
        "recovery_action": state.get("recovery_action"),
        "recovery_status": state.get("recovery_status"),
        "recovery_final_message": state.get("recovery_final_message"),
        "attempted_retrieval_queries": state.get("attempted_retrieval_queries", []),
        "preflight_rejected": state.get("preflight_rejected", False),
        "preflight_reason": state.get("preflight_reason", ""),
        "keywords": state.get("keywords", []),
        "keywords_source": state.get("keywords_source"),
        "semantic_keywords_used": state.get("semantic_keywords_used"),
        "semantic_keywords_status": state.get("semantic_keywords_status"),
        "semantic_keywords_reason": state.get("semantic_keywords_reason"),
    }

    return ScenarioEvaluation(
        scenario_id=scenario.scenario_id,
        scores=scores,
        summary_flags=flags,
        observed=observed,
    )


# ---------- 辅助函数 ----------


def _extract_selected_names(state: dict[str, Any], key: str) -> list[str]:
    """从 retrieval_selection_result 中提取某类选择结果的 entity_name 列表。"""
    result = state.get("retrieval_selection_result", {})
    items = result.get(key, [])
    return [item.get("entity_name", "") for item in items if item.get("entity_name")]


def _extract_selected_filter_text(state: dict[str, Any]) -> list[str]:
    """从 retrieval_selection_result 中提取 filter 的文本表示。

    格式为 "column = value" 或纯 value。
    """
    result = state.get("retrieval_selection_result", {})
    items = result.get("selected_filters", [])
    texts: list[str] = []
    for item in items:
        bound_col = item.get("bound_column_name")
        name = item.get("entity_name", "")
        if bound_col and name:
            texts.append(f"{bound_col} = {name}")
        elif name:
            texts.append(name)
    return texts
