from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import sqlglot
from sqlglot import exp


@dataclass
class SQLSafetyResult:
    is_safe: bool
    normalized_sql: str
    violations: list[str]
    warnings: list[str]
    rewritten: bool
    safety_summary: str


def _fail(sql: str, violations: list[str], warnings: list[str] | None = None) -> SQLSafetyResult:
    return SQLSafetyResult(
        is_safe=False,
        normalized_sql=sql,
        violations=violations,
        warnings=warnings or [],
        rewritten=False,
        safety_summary="safety_failed",
    )


def _allowed_schema(table_infos: list[dict[str, Any]]) -> dict[str, set[str]]:
    return {
        table["name"]: {column["name"] for column in table.get("columns", [])}
        for table in table_infos
    }


def _has_comment_markers_outside_literals(sql: str) -> bool:
    in_single = False
    in_double = False
    in_backtick = False
    i = 0
    while i < len(sql):
        char = sql[i]
        next_char = sql[i + 1] if i + 1 < len(sql) else ""

        if in_single:
            if char == "\\":
                i += 2
                continue
            if char == "'" and next_char == "'":
                i += 2
                continue
            if char == "'":
                in_single = False
            i += 1
            continue

        if in_double:
            if char == "\\":
                i += 2
                continue
            if char == '"' and next_char == '"':
                i += 2
                continue
            if char == '"':
                in_double = False
            i += 1
            continue

        if in_backtick:
            if char == "`":
                in_backtick = False
            i += 1
            continue

        if char == "'":
            in_single = True
        elif char == '"':
            in_double = True
        elif char == "`":
            in_backtick = True
        elif sql.startswith("--", i) or sql.startswith("/*", i) or sql.startswith("*/", i) or char == "#":
            return True
        i += 1

    return False


def _check_stars(expression: exp.Expression, reject_select_star: bool) -> list[str]:
    if not reject_select_star:
        return []
    if any(True for _ in expression.find_all(exp.Star)):
        return ["select_star_not_allowed"]
    return []


def _table_aliases(expression: exp.Expression) -> dict[str, str]:
    aliases: dict[str, str] = {}
    for table in expression.find_all(exp.Table):
        table_name = table.name
        alias = table.alias_or_name
        aliases[alias] = table_name
        aliases[table_name] = table_name
    return aliases


def _virtual_table_names(expression: exp.Expression) -> set[str]:
    """Collect CTE names and subquery aliases — these are not real DB tables."""
    names: set[str] = set()
    # CTE names: WITH x AS (...)
    for cte in expression.find_all(exp.CTE):
        alias_node = cte.args.get("alias")
        if alias_node:
            names.add(alias_node.name)
    # Subquery aliases: FROM (...) x
    for sub in expression.find_all(exp.Subquery):
        alias_node = sub.args.get("alias")
        if alias_node:
            names.add(alias_node.name)
    return names


def _inner_scope_column_ids(expression: exp.Expression) -> set[int]:
    """Return ids of Column nodes inside CTE or subquery bodies.

    These columns belong to an inner scope and should not be validated
    against the outer query's schema context.
    """
    ids: set[int] = set()
    for cte in expression.find_all(exp.CTE):
        for col in cte.find_all(exp.Column):
            ids.add(id(col))
    for sub in expression.find_all(exp.Subquery):
        for col in sub.find_all(exp.Column):
            ids.add(id(col))
    return ids


def _column_table(column: exp.Column, aliases: dict[str, str]) -> str | None:
    table = column.table
    if not table:
        return None
    return aliases.get(table, table)


def _validate_tables(expression: exp.Expression, schema: dict[str, set[str]]) -> list[str]:
    violations: list[str] = []
    virtual = _virtual_table_names(expression)
    for table in expression.find_all(exp.Table):
        if table.name in virtual:
            continue
        if table.name not in schema:
            violations.append(f"unknown_table:{table.name}")
    return violations


def _validate_columns(expression: exp.Expression, schema: dict[str, set[str]]) -> list[str]:
    violations: list[str] = []
    aliases = _table_aliases(expression)
    virtual = _virtual_table_names(expression)
    inner_cols = _inner_scope_column_ids(expression)
    projection_aliases = _projection_aliases(expression)
    all_column_owners: dict[str, list[str]] = {}
    for table_name, columns in schema.items():
        for column in columns:
            all_column_owners.setdefault(column, []).append(table_name)

    for column in expression.find_all(exp.Column):
        column_name = column.name
        table_name = _column_table(column, aliases)

        # Inner-scope columns (inside CTE/subquery bodies):
        # - If qualified with a virtual table name → skip (CTE/subquery reference)
        # - If qualified with a physical table → validate normally
        # - If unqualified → only flag as unknown if not in ANY table
        #   (ambiguity is relaxed because CTE scope may resolve the reference)
        if id(column) in inner_cols:
            if table_name is not None and table_name in virtual:
                continue
            if table_name is not None:
                # Qualified with a physical table — validate normally
                if table_name not in schema:
                    violations.append(f"unknown_table:{table_name}")
                elif column_name not in schema[table_name]:
                    violations.append(f"unknown_column:{table_name}.{column_name}")
                continue
            # Unqualified inner column: only reject if truly unknown everywhere
            if column_name not in all_column_owners:
                violations.append(f"unknown_column:{column_name}")
            continue

        # Skip unqualified columns that match a projection alias
        # (e.g. ORDER BY total_sales where total_sales is a SELECT alias)
        if table_name is None and column_name in projection_aliases:
            if _is_in_order_by_or_alias_context(column, expression):
                continue

        if table_name is not None:
            # Skip validation for columns qualified with a virtual alias (CTE/subquery)
            if table_name in virtual:
                continue
            if table_name not in schema:
                violations.append(f"unknown_table:{table_name}")
            elif column_name not in schema[table_name]:
                violations.append(f"unknown_column:{table_name}.{column_name}")
            continue

        owners = all_column_owners.get(column_name, [])
        if len(owners) == 0:
            violations.append(f"unknown_column:{column_name}")
        elif len(owners) > 1:
            # Strict by design: require table qualification when more than one
            # whitelisted table contains the same column name.
            violations.append(f"ambiguous_column:{column_name}")

    return violations


def _projection_aliases(expression: exp.Expression) -> set[str]:
    """Collect aliases defined in the outer SELECT projection list."""
    outer_select = expression if isinstance(expression, exp.Select) else None
    if outer_select is None and isinstance(expression, exp.With):
        # For WITH queries, the main SELECT is the top-level statement
        outer_select = expression.this if isinstance(expression.this, exp.Select) else None
    if outer_select is None:
        return set()
    aliases: set[str] = set()
    for proj in outer_select.expressions:
        alias = proj.alias_or_name
        if alias and proj.alias:
            aliases.add(alias)
    return aliases


def _is_in_order_by_or_alias_context(column: exp.Column, expression: exp.Expression) -> bool:
    """Check if a column node is inside an ORDER BY clause or similar alias-legal context."""
    parent = column.parent
    while parent is not None:
        if isinstance(parent, exp.Order):
            return True
        if isinstance(parent, exp.Select):
            # Check if this column is directly in ORDER BY of this SELECT
            order = parent.args.get("order")
            if order is not None:
                for col_in_order in order.find_all(exp.Column):
                    if id(col_in_order) == id(column):
                        return True
            return False
        parent = parent.parent
    return False


def _ensure_limit(expression: exp.Expression, default_limit: int, max_limit: int) -> tuple[exp.Expression, bool, list[str]]:
    warnings: list[str] = []
    current_limit = expression.args.get("limit")
    if current_limit is None:
        expression.set("limit", exp.Limit(expression=exp.Literal.number(default_limit)))
        warnings.append("limit_injected")
        return expression, True, warnings

    limit_expr = current_limit.expression
    if isinstance(limit_expr, exp.Literal) and limit_expr.is_number:
        value = int(limit_expr.name)
        if value > max_limit:
            current_limit.set("expression", exp.Literal.number(max_limit))
            warnings.append("limit_clamped")
            return expression, True, warnings
    return expression, False, warnings


def check_sql_safety(
    sql: str,
    *,
    table_infos: list[dict[str, Any]],
    default_limit: int,
    max_limit: int,
    reject_comments: bool,
    reject_select_star: bool,
) -> SQLSafetyResult:
    stripped = sql.strip()
    if reject_comments and _has_comment_markers_outside_literals(stripped):
        return _fail(stripped, ["comments_not_allowed"])

    try:
        statements = sqlglot.parse(stripped, read="mysql")
    except Exception as exc:
        return _fail(stripped, [f"parse_error:{exc}"])

    statements = [statement for statement in statements if statement is not None]
    if len(statements) != 1:
        return _fail(stripped, ["multiple_statements"])

    expression = statements[0]
    if not isinstance(expression, (exp.Select, exp.With)):
        return _fail(stripped, ["only_select_allowed"])

    schema = _allowed_schema(table_infos)
    violations = []

    # Only enforce schema validation when table context is available.
    # Empty table_infos means no recall context was retrieved; blocking every
    # query in that case would be counter-productive.
    if schema:
        violations.extend(_validate_tables(expression, schema))
        violations.extend(_check_stars(expression, reject_select_star))
        violations.extend(_validate_columns(expression, schema))
    else:
        # Still check for SELECT * even without schema context
        violations.extend(_check_stars(expression, reject_select_star))

    if violations:
        return _fail(stripped, sorted(set(violations)))

    expression, rewritten, warnings = _ensure_limit(expression, default_limit, max_limit)
    return SQLSafetyResult(
        is_safe=True,
        normalized_sql=expression.sql(dialect="mysql"),
        violations=[],
        warnings=warnings,
        rewritten=rewritten,
        safety_summary="single_select_with_allowed_schema",
    )
