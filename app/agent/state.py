"""
智能问数 Agent 状态定义

State 是 LangGraph 各节点之间传递和更新的共享数据
本章在用户原始问题之外，新增关键词列表和三路召回结果
并把召回到的实体整理成后续提示词更容易消费的表信息和指标信息
SQL 生成闭环会继续写入候选 SQL 以及校验错误信息，用于控制校正或执行分支
"""

from typing import Any, TypedDict

from app.entities.column_info import ColumnInfo
from app.entities.metric_info import MetricInfo
from app.entities.value_info import ValueInfo


class MetricInfoState(TypedDict):
    """面向 SQL 生成提示词的指标信息"""

    name: str
    description: str
    # 指标依赖的字段 id，用来提示模型不要脱离业务口径随意计算
    relevant_columns: list[str]
    alias: list[str]


class ColumnInfoState(TypedDict):
    """表上下文中的字段信息"""

    name: str
    type: str
    role: str
    # 字段真实样例值，尤其用于辅助 where 条件里的枚举值选择
    examples: list
    description: str
    alias: list[str]


class TableInfoState(TypedDict):
    """SQL 生成阶段真正传给模型的表结构上下文"""

    name: str
    role: str
    description: str
    columns: list[ColumnInfoState]


class DateInfoState(TypedDict):
    """SQL 生成阶段使用的当前日期上下文"""

    date: str
    weekday: str
    quarter: str


class DBInfoState(TypedDict):
    """SQL 生成阶段使用的数据库环境信息"""

    dialect: str
    version: str


class RecallHitState(TypedDict):
    """召回命中的原始后端得分载体"""

    entity_id: str
    entity_name: str
    score: float
    payload: dict[str, Any]
    matched_keywords: list[str]
    match_count: int
    score_history: list[float]


class RetrievalCandidateState(TypedDict, total=False):
    """检索候选项的结构化表示"""

    candidate_type: str
    source_node: str
    entity_id: str | None
    entity_name: str
    table_name: str | None
    raw_score: float | None
    normalized_score: float | None
    selection_score: float | None
    match_signals: list[str]
    evidence: list[str]
    sql_hints: dict[str, Any]
    bound_column_name: str | None
    bound_metric_name: str | None
    dropped_reason: str | None


class RetrievalSelectionResultState(TypedDict):
    """检索选择结果的结构化表示"""

    selected_metrics: list[RetrievalCandidateState]
    selected_dimensions: list[RetrievalCandidateState]
    selected_filters: list[RetrievalCandidateState]
    selected_tables: list[RetrievalCandidateState]
    dropped_candidates: list[RetrievalCandidateState]
    selection_summary: dict[str, Any]
    prompt_context: str


class SQLValidationResultState(TypedDict):
    is_valid: bool
    validation_errors: list[str]
    validation_warnings: list[str]
    normalized_sql: str
    validator_summary: str


class SQLExecutionResultState(TypedDict):
    status: str
    rows: list[dict[str, Any]]
    error_message: str | None
    error_code: str | None
    error_location: str | None


class SQLRepairAttemptState(TypedDict):
    attempt: int
    input_sql: str
    failure_class: str | None
    repair_strategy: str
    output_sql: str
    execution_status: str


class SQLClassifierResultState(TypedDict):
    failure_class: str
    failure_message: str | None
    failure_location: str | None
    retryable: bool
    classifier_summary: str


class SQLTailNormalizationResultState(TypedDict):
    status: str
    normalized_sql: str
    reason: str
    raw_text: str


class SQLSafetyResultState(TypedDict):
    is_safe: bool
    normalized_sql: str
    violations: list[str]
    warnings: list[str]
    rewritten: bool
    safety_summary: str


class DataAgentState(TypedDict):
    """一次问数链路中的核心状态"""

    query: str  # 用户输入的查询
    keywords: list[str]  # 抽取的关键词
    keywords_source: str  # 关键词来源: legacy / semantic_plan / semantic_plan_fallback_legacy
    semantic_keywords_used: bool  # 是否使用了语义关键词
    semantic_keywords_status: str  # 语义关键词构建状态
    semantic_keywords_reason: str  # 诊断原因
    retrieved_column_infos: list[ColumnInfo]  # 检索到的字段信息
    retrieved_metric_infos: list[MetricInfo]  # 检索到的指标信息
    retrieved_value_infos: list[ValueInfo]  # 检索到的取值信息

    recalled_metric_hits: list[RecallHitState]  # 带后端得分的指标召回命中
    recalled_column_hits: list[RecallHitState]  # 带后端得分的字段召回命中
    recalled_value_hits: list[RecallHitState]  # 带后端得分的取值召回命中

    metric_candidates: list[RetrievalCandidateState]  # 指标候选项
    column_candidates: list[RetrievalCandidateState]  # 字段候选项
    value_candidates: list[RetrievalCandidateState]  # 取值候选项
    table_candidates: list[RetrievalCandidateState]  # 表候选项

    retrieval_selection_result: RetrievalSelectionResultState  # 检索选择结果
    retrieval_prompt_context: str  # 检索选择生成的提示词上下文

    table_infos: list[TableInfoState]  # 合并和补齐后的表结构上下文
    metric_infos: list[MetricInfoState]  # 合并后的指标上下文
    date_info: DateInfoState  # 当前日期 星期和季度信息
    db_info: DBInfoState  # 数据库方言和版本信息

    sql: str  # 生成或校正后的SQL
    generated_sql: str  # 首次生成的候选 SQL
    current_sql: str  # 当前正在校验/修复的 SQL
    sql_validation_result: SQLValidationResultState  # 结构化校验结果
    sql_execution_result: SQLExecutionResultState  # 结构化执行结果
    sql_classifier_result: SQLClassifierResultState  # 失败分类器结果
    sql_failure_class: str | None  # 当前失败类别
    sql_failure_detail: str | None  # 失败详情文本
    sql_repair_count: int  # 已修复次数
    sql_repair_history: list[SQLRepairAttemptState]  # 修复历史
    final_sql: str  # 最终 SQL
    final_sql_status: str  # 最终状态
    sql_stopped_reason: str | None  # 停止原因
    sql_correction_summary: dict[str, Any]  # 校正总结

    error: str  # 校验SQL时出现的错误信息（兼容旧字段）

    # SQL Safety Check 状态字段
    sql_safety_result: SQLSafetyResultState
    sql_safety_status: str
    sql_safety_violations: list[str]
    sql_safety_warnings: list[str]

    # Recovery Agent 状态字段
    active_query: str  # 二次召回时使用的检索查询
    recovery_triggered: bool
    recovery_reason: str | None
    recovery_attempt_count: int
    recovery_max_attempts: int
    recovery_status: str
    recovery_diagnosis: dict[str, Any]
    recovery_action: str | None
    recovery_plan: dict[str, Any]
    recovery_retrieval_query: str | None
    recovery_target_slots: dict[str, Any]
    recovery_avoid: dict[str, Any]
    recovery_history: list[dict[str, Any]]
    recovery_final_message: str | None
    recovery_source: str | None
    attempted_retrieval_queries: list[str]  # Recovery retrieval queries already attempted.

    # SQL Tail Contract 状态字段
    raw_sql_output: str
    normalized_sql_candidate: str
    sql_output_contract_status: str
    sql_output_contract_reason: str
    sql_tail_outcome: str
    sql_tail_failure_stage: str
    sql_tail_failure_code: str

    # SemanticPlan 结构化槽位信号（供下游按槽位直连召回）
    semantic_plan: dict[str, Any] | None
    semantic_slot_signals: dict[str, Any]

    # RBAC / RLS 与结果分析元数据
    rls_applied_predicates: list[str]
    result_analysis: dict[str, Any]
