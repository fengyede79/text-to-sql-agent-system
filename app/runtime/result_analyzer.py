"""Deterministic query result analyzer: chart recommendation & natural-language summary.

Runs locally with zero extra LLM latency so every SQL execution automatically
produces a ChartSpec (kpi / bar / line / pie / table) and an executive summary.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any


_TIME_COLUMN_HINTS = (
    "date",
    "day",
    "month",
    "quarter",
    "year",
    "week",
    "dt",
    "time",
    "日期",
    "月份",
    "季度",
    "年份",
    "周",
)


def _to_number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float, Decimal)):
        return float(value)
    if isinstance(value, str):
        cleaned = value.strip().replace(",", "")
        if not cleaned:
            return None
        try:
            return float(cleaned)
        except ValueError:
            return None
    return None


def _is_numeric_column(rows: list[dict[str, Any]], col: str) -> bool:
    non_null = [row.get(col) for row in rows if row.get(col) is not None]
    if not non_null:
        return False
    return all(_to_number(v) is not None for v in non_null)


def _is_time_column(col: str) -> bool:
    lowered = col.lower()
    return any(hint in lowered for hint in _TIME_COLUMN_HINTS)


def _format_number(val: float) -> str:
    if abs(val - round(val)) < 1e-6:
        return f"{int(round(val)):,}"
    return f"{val:,.2f}"


def analyze_query_result(
    rows: list[dict[str, Any]],
    *,
    query: str = "",
    sql: str = "",
) -> dict[str, Any]:
    """Infer a ChartSpec and human-readable insight summary from SQL result rows."""

    if not rows:
        return {
            "summary": "查询已执行完成，当前条件下没有命中任何数据。",
            "chart": {
                "chart_type": "table",
                "title": query or "查询结果",
                "x_field": None,
                "y_fields": [],
            },
            "row_count": 0,
            "sql": sql,
        }

    columns = list(rows[0].keys())
    numeric_cols = [col for col in columns if _is_numeric_column(rows, col)]
    categorical_cols = [col for col in columns if col not in numeric_cols]

    # Single-row aggregate -> KPI card
    if len(rows) == 1 and numeric_cols:
        metrics_preview = "，".join(
            f"{col} 为 {_format_number(_to_number(rows[0][col]) or 0.0)}"
            for col in numeric_cols[:3]
        )
        return {
            "summary": f"查询完成：{metrics_preview}。",
            "chart": {
                "chart_type": "kpi",
                "title": query or "核心指标",
                "x_field": categorical_cols[0] if categorical_cols else None,
                "y_fields": numeric_cols[:4],
            },
            "row_count": 1,
            "sql": sql,
        }

    # Multi-row with at least 1 dimension and 1 metric
    if categorical_cols and numeric_cols:
        x_field = categorical_cols[0]
        primary_y = numeric_cols[0]

        # Decide chart type
        if _is_time_column(x_field):
            chart_type = "line"
        elif (
            len(rows) <= 6
            and len(numeric_cols) == 1
            and any(k in query for k in ("占比", "比例", "分布", "构成"))
        ):
            chart_type = "pie"
        elif len(rows) <= 25:
            chart_type = "bar"
        else:
            chart_type = "table"

        # Compute deterministic insight summary on primary metric
        scored = [
            (str(row.get(x_field, "-")), _to_number(row.get(primary_y)) or 0.0)
            for row in rows
        ]
        total = sum(val for _, val in scored)
        top_label, top_val = max(scored, key=lambda pair: pair[1])
        min_label, min_val = min(scored, key=lambda pair: pair[1])

        summary = (
            f"共返回 {len(rows)} 条记录（按 {x_field} 分组）。"
            f"「{primary_y}」合计 {_format_number(total)}，"
            f"最高为 {top_label}（{_format_number(top_val)}），"
            f"最低为 {min_label}（{_format_number(min_val)}）。"
        )
        return {
            "summary": summary,
            "chart": {
                "chart_type": chart_type,
                "title": query or f"按 {x_field} 统计 {primary_y}",
                "x_field": x_field,
                "y_fields": numeric_cols[:3],
            },
            "row_count": len(rows),
            "sql": sql,
        }

    return {
        "summary": f"查询完成，共返回 {len(rows)} 行数据。",
        "chart": {
            "chart_type": "table",
            "title": query or "查询结果",
            "x_field": columns[0] if columns else None,
            "y_fields": numeric_cols[:3],
        },
        "row_count": len(rows),
        "sql": sql,
    }
