from __future__ import annotations

from dataclasses import asdict

from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.retrieval_selection_types import (
    RetrievalCandidate,
    RetrievalSelectionPolicy,
    RetrievalSelectionResult,
)
from app.agent.state import ColumnInfoState, DataAgentState, MetricInfoState, TableInfoState
from app.core.log import logger
from app.entities.column_info import ColumnInfo
from app.entities.metric_info import MetricInfo
from app.entities.table_info import TableInfo
from app.entities.value_info import ValueInfo


def _normalize_score(raw_score: float | None) -> float:
    if raw_score is None:
        return 0.5
    return max(0.0, min(1.0, raw_score))


def _match_count(candidate: RetrievalCandidate) -> int:
    return int(candidate.sql_hints.get("match_count", 0) or 0)


def _has_metric_support(candidate: RetrievalCandidate) -> bool:
    supported = candidate.sql_hints.get("supported_column_ids", [])
    return bool(supported)


def _has_missing_metadata(candidate: RetrievalCandidate) -> bool:
    if candidate.candidate_type == "value":
        return candidate.bound_column_name is None or candidate.sql_hints.get("table_id") is None
    if candidate.candidate_type == "column":
        return candidate.sql_hints.get("table_id") is None
    return False


def _selection_score(candidate: RetrievalCandidate, policy: RetrievalSelectionPolicy) -> float:
    normalized = _normalize_score(candidate.raw_score)
    score = normalized * policy.type_weights[candidate.candidate_type]
    score += min(_match_count(candidate), 3) * policy.match_count_bonus
    if candidate.candidate_type == "value" and candidate.bound_column_name is not None:
        score += policy.bound_value_bonus
    if candidate.candidate_type == "metric" and _has_metric_support(candidate):
        score += policy.metric_support_bonus
    if _has_missing_metadata(candidate):
        score -= policy.metadata_missing_penalty
    if candidate.candidate_type == "value" and candidate.bound_column_name is None:
        score -= policy.unbound_value_penalty
    return score


def _metric_candidates(
    metric_infos: list[MetricInfo],
    recalled_metric_hits: dict[str, dict],
    columns_by_id: dict[str, ColumnInfo],
) -> list[RetrievalCandidate]:
    candidates: list[RetrievalCandidate] = []
    for metric in metric_infos:
        supported_column_ids = [
            column_id
            for column_id in metric.relevant_columns
            if column_id in columns_by_id
        ]
        hit = recalled_metric_hits.get(metric.id, {})
        candidates.append(
            RetrievalCandidate(
                candidate_type="metric",
                source_node="recall_metric",
                entity_id=metric.id,
                entity_name=metric.name,
                table_name=None,
                raw_score=hit.get("score"),
                match_signals=["metric_recall_hit", "backend_score_available"],
                evidence=[metric.description],
                sql_hints={
                    "relevant_columns": metric.relevant_columns,
                    "alias": metric.alias,
                    "supported_column_ids": supported_column_ids,
                    "match_count": hit.get("match_count", 0),
                    "matched_keywords": hit.get("matched_keywords", []),
                },
            )
        )
    return candidates


def _column_candidates(
    column_infos: list[ColumnInfo], recalled_column_hits: dict[str, dict]
) -> list[RetrievalCandidate]:
    candidates: list[RetrievalCandidate] = []
    for column in column_infos:
        hit = recalled_column_hits.get(column.id, {})
        candidates.append(
            RetrievalCandidate(
                candidate_type="column",
                source_node="recall_column",
                entity_id=column.id,
                entity_name=column.name,
                table_name=column.name,
                raw_score=hit.get("score"),
                match_signals=["column_recall_hit", "backend_score_available"],
                evidence=[column.description],
                sql_hints={
                    "role": column.role,
                    "examples": column.examples,
                    "alias": column.alias,
                    "table_id": column.table_id,
                    "match_count": hit.get("match_count", 0),
                    "matched_keywords": hit.get("matched_keywords", []),
                },
            )
        )
    return candidates


def _value_candidates(
    value_infos: list[ValueInfo],
    columns_by_id: dict[str, ColumnInfo],
    recalled_value_hits: dict[str, dict],
) -> list[RetrievalCandidate]:
    candidates: list[RetrievalCandidate] = []
    for value in value_infos:
        bound_column = columns_by_id.get(value.column_id)
        hit = recalled_value_hits.get(value.id, {})
        candidates.append(
            RetrievalCandidate(
                candidate_type="value",
                source_node="recall_value",
                entity_id=value.id,
                entity_name=value.value,
                table_name=bound_column.name if bound_column else None,
                raw_score=hit.get("score"),
                match_signals=["value_recall_hit", "backend_score_available"],
                evidence=[value.value],
                sql_hints={
                    "column_id": value.column_id,
                    "table_id": bound_column.table_id if bound_column else None,
                    "match_count": hit.get("match_count", 0),
                    "matched_keywords": hit.get("matched_keywords", []),
                },
                bound_column_name=bound_column.name if bound_column else None,
            )
        )
    return candidates


async def _backfill_metric_columns(
    metric_infos: list[MetricInfo],
    columns_by_id: dict[str, ColumnInfo],
    meta_mysql_repository,
) -> tuple[dict[str, ColumnInfo], int]:
    missing_columns_count = 0
    for metric in metric_infos:
        for column_id in metric.relevant_columns:
            if column_id not in columns_by_id:
                column_info = await meta_mysql_repository.get_column_info_by_id(column_id)
                if column_info is not None:
                    columns_by_id[column_id] = column_info
                else:
                    missing_columns_count += 1
    return columns_by_id, missing_columns_count


async def _merge_value_examples(
    value_infos: list[ValueInfo],
    columns_by_id: dict[str, ColumnInfo],
    meta_mysql_repository,
) -> tuple[dict[str, ColumnInfo], int]:
    missing_columns_count = 0
    for value_info in value_infos:
        column_id = value_info.column_id
        if column_id not in columns_by_id:
            column_info = await meta_mysql_repository.get_column_info_by_id(column_id)
            if column_info is not None:
                columns_by_id[column_id] = column_info
            else:
                missing_columns_count += 1
        column_info = columns_by_id.get(column_id)
        if column_info is None:
            continue
        if value_info.value not in column_info.examples:
            column_info.examples.append(value_info.value)
    return columns_by_id, missing_columns_count


async def _backfill_key_columns(
    columns_by_id: dict[str, ColumnInfo],
    meta_mysql_repository,
) -> dict[str, ColumnInfo]:
    table_ids = {column.table_id for column in columns_by_id.values()}
    for table_id in table_ids:
        key_columns = await meta_mysql_repository.get_key_columns_by_table_id(table_id)
        for key_column in key_columns:
            if key_column.id not in columns_by_id:
                columns_by_id[key_column.id] = key_column
    return columns_by_id


def _apply_policy(candidates: list[RetrievalCandidate], policy: RetrievalSelectionPolicy) -> list[RetrievalCandidate]:
    for candidate in candidates:
        candidate.normalized_score = _normalize_score(candidate.raw_score)
        candidate.selection_score = _selection_score(candidate, policy)
        if candidate.candidate_type == "value" and candidate.bound_column_name is None:
            candidate.dropped_reason = "unbound_value"
    return sorted(candidates, key=lambda item: item.selection_score or 0.0, reverse=True)


def _build_prompt_context(result: RetrievalSelectionResult) -> str:
    def _lines(title: str, values: list[str]) -> str:
        body = values or ["none"]
        return "\n".join([f"{title}:"] + [f"- {value}" for value in body])

    return "\n\n".join(
        [
            _lines("Resolved Metrics", [item.entity_name for item in result.selected_metrics]),
            _lines("Resolved Dimensions", [item.entity_name for item in result.selected_dimensions]),
            _lines(
                "Resolved Filters",
                [
                    f"{item.bound_column_name} = {item.entity_name}" if item.bound_column_name else item.entity_name
                    for item in result.selected_filters
                ],
            ),
            _lines("Relevant Tables", [item.entity_name for item in result.selected_tables]),
            _lines("Notes", []),
        ]
    )


async def retrieval_selection(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    writer = runtime.stream_writer
    step = "召回结果选择"
    writer({"type": "progress", "step": step, "status": "running"})

    try:
        meta_mysql_repository = runtime.context["meta_mysql_repository"]
        policy = RetrievalSelectionPolicy()
        retrieved_columns: list[ColumnInfo] = state["retrieved_column_infos"]
        retrieved_metrics: list[MetricInfo] = state["retrieved_metric_infos"]
        retrieved_values: list[ValueInfo] = state["retrieved_value_infos"]
        recalled_metric_hits = {
            hit["entity_id"]: hit for hit in state.get("recalled_metric_hits", [])
        }
        recalled_column_hits = {
            hit["entity_id"]: hit for hit in state.get("recalled_column_hits", [])
        }
        recalled_value_hits = {
            hit["entity_id"]: hit for hit in state.get("recalled_value_hits", [])
        }

        columns_by_id = {column.id: column for column in retrieved_columns}
        columns_by_id, missing_cols_1 = await _backfill_metric_columns(
            retrieved_metrics,
            columns_by_id,
            meta_mysql_repository,
        )
        columns_by_id, missing_cols_2 = await _merge_value_examples(
            retrieved_values,
            columns_by_id,
            meta_mysql_repository,
        )
        missing_columns_count = missing_cols_1 + missing_cols_2
        columns_by_id = await _backfill_key_columns(
            columns_by_id,
            meta_mysql_repository,
        )
        retrieved_columns = list(columns_by_id.values())

        metric_candidates = _apply_policy(
            _metric_candidates(retrieved_metrics, recalled_metric_hits, columns_by_id),
            policy,
        )
        column_candidates = _apply_policy(
            _column_candidates(retrieved_columns, recalled_column_hits),
            policy,
        )
        value_candidates = _apply_policy(
            _value_candidates(retrieved_values, columns_by_id, recalled_value_hits),
            policy,
        )

        selected_metrics = metric_candidates[: policy.max_metrics]
        selected_dimensions = column_candidates[: policy.max_dimensions]
        selected_filters = [
            candidate
            for candidate in value_candidates
            if candidate.dropped_reason is None
        ][: policy.max_filters]

        _table_score: dict[str, float] = {}
        for column in selected_dimensions:
            tid = column.sql_hints.get("table_id")
            if tid is not None:
                _table_score[tid] = max(_table_score.get(tid, 0.0), column.selection_score or 0.0)
        selected_table_ids = sorted(_table_score, key=lambda tid: _table_score[tid], reverse=True)
        selected_tables: list[RetrievalCandidate] = []
        table_infos: list[TableInfoState] = []
        missing_tables_count = 0
        for table_id in selected_table_ids:
            table: TableInfo | None = await meta_mysql_repository.get_table_info_by_id(table_id)
            if table is None:
                missing_tables_count += 1
                logger.warning(f"skip missing table metadata during retrieval selection: {table_id}")
                continue
            columns = [
                ColumnInfoState(
                    name=column.name,
                    type=column.type,
                    role=column.role,
                    examples=column.examples,
                    description=column.description,
                    alias=column.alias,
                )
                for column in retrieved_columns
                if column.table_id == table_id
            ]
            table_infos.append(
                TableInfoState(
                    name=table.name,
                    role=table.role,
                    description=table.description,
                    columns=columns,
                )
            )
            selected_tables.append(
                RetrievalCandidate(
                    candidate_type="table",
                    source_node="retrieval_selection",
                    entity_id=table_id,
                    entity_name=table.name,
                    table_name=table.name,
                    raw_score=None,
                    normalized_score=1.0,
                    selection_score=policy.type_weights["table"],
                )
            )

        metric_infos = [
            MetricInfoState(
                name=metric.name,
                description=metric.description,
                relevant_columns=metric.relevant_columns,
                alias=metric.alias,
            )
            for metric in retrieved_metrics
        ]

        result = RetrievalSelectionResult(
            selected_metrics=selected_metrics,
            selected_dimensions=selected_dimensions,
            selected_filters=selected_filters,
            selected_tables=selected_tables,
            dropped_candidates=[item for item in value_candidates if item.dropped_reason is not None],
            selection_summary={
                "metric_candidates": len(metric_candidates),
                "column_candidates": len(column_candidates),
                "value_candidates": len(value_candidates),
                "score_strategy": "backend_scores_plus_type_weights",
                "selected_total": len(selected_metrics) + len(selected_dimensions) + len(selected_filters),
                "selection_mode": "score_enhanced" if any(
                    candidate.raw_score is not None
                    for candidate in metric_candidates + column_candidates + value_candidates
                ) else "rule_only_fallback",
                "missing_tables_count": missing_tables_count,
                "missing_columns_count": missing_columns_count,
            },
            prompt_context="",
        )
        result.prompt_context = _build_prompt_context(result)

        writer({"type": "progress", "step": step, "status": "success"})
        logger.info("retrieval selection completed")
        return {
            "metric_candidates": [asdict(item) for item in metric_candidates],
            "column_candidates": [asdict(item) for item in column_candidates],
            "value_candidates": [asdict(item) for item in value_candidates],
            "table_candidates": [asdict(item) for item in selected_tables],
            "retrieval_selection_result": {
                "selected_metrics": [asdict(item) for item in result.selected_metrics],
                "selected_dimensions": [asdict(item) for item in result.selected_dimensions],
                "selected_filters": [asdict(item) for item in result.selected_filters],
                "selected_tables": [asdict(item) for item in result.selected_tables],
                "dropped_candidates": [asdict(item) for item in result.dropped_candidates],
                "selection_summary": result.selection_summary,
                "prompt_context": result.prompt_context,
            },
            "retrieval_prompt_context": result.prompt_context,
            "table_infos": table_infos,
            "metric_infos": metric_infos,
        }
    except Exception as exc:
        logger.error(f"{step} failed: {exc}")
        writer({"type": "progress", "step": step, "status": "error"})
        raise
