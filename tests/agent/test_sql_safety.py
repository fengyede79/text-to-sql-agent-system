"""SQL 安全检查单元测试 — 覆盖 check_sql_safety 核心逻辑。"""

from __future__ import annotations

import pytest

from app.agent.sql_safety_types import check_sql_safety, SQLSafetyResult


# ---------- fixtures ----------

_TABLE_INFOS = [
    {
        "name": "fact_order",
        "columns": [
            {"name": "order_id"},
            {"name": "order_amount"},
            {"name": "order_quantity"},
            {"name": "customer_id"},
            {"name": "product_id"},
            {"name": "region_id"},
        ],
    },
    {
        "name": "dim_region",
        "columns": [
            {"name": "region_id"},
            {"name": "region_name"},
            {"name": "province"},
        ],
    },
    {
        "name": "dim_product",
        "columns": [
            {"name": "product_id"},
            {"name": "product_name"},
            {"name": "category"},
            {"name": "brand"},
        ],
    },
]

_KW = dict(
    default_limit=100,
    max_limit=1000,
    reject_comments=True,
    reject_select_star=True,
)


# ---------- DDL / 非 SELECT ----------


class TestDDLRejection:
    @pytest.mark.parametrize(
        "sql",
        [
            "DELETE FROM fact_order",
            "DROP TABLE fact_order",
            "UPDATE fact_order SET order_amount = 0",
            "INSERT INTO fact_order (order_id) VALUES (1)",
        ],
    )
    def test_non_select_rejected(self, sql):
        r = check_sql_safety(sql, table_infos=_TABLE_INFOS, **_KW)
        assert not r.is_safe
        assert "only_select_allowed" in r.violations


# ---------- 多语句 ----------


class TestMultiStatement:
    def test_multiple_statements_rejected(self):
        r = check_sql_safety(
            "SELECT 1; DROP TABLE fact_order",
            table_infos=_TABLE_INFOS,
            **_KW,
        )
        assert not r.is_safe
        assert "multiple_statements" in r.violations


# ---------- 注释 ----------


class TestComments:
    def test_line_comment_rejected(self):
        r = check_sql_safety(
            "SELECT order_id FROM fact_order -- inject",
            table_infos=_TABLE_INFOS,
            **_KW,
        )
        assert not r.is_safe
        assert "comments_not_allowed" in r.violations

    def test_block_comment_rejected(self):
        r = check_sql_safety(
            "SELECT order_id FROM fact_order /* comment */",
            table_infos=_TABLE_INFOS,
            **_KW,
        )
        assert not r.is_safe
        assert "comments_not_allowed" in r.violations

    def test_hash_comment_rejected(self):
        r = check_sql_safety(
            "SELECT order_id FROM fact_order # inject",
            table_infos=_TABLE_INFOS,
            **_KW,
        )
        assert not r.is_safe
        assert "comments_not_allowed" in r.violations

    def test_comment_inside_literal_allowed(self):
        r = check_sql_safety(
            "SELECT order_id FROM fact_order WHERE product_name = 'test -- value'",
            table_infos=_TABLE_INFOS,
            **_KW,
        )
        assert r.is_safe


# ---------- SELECT * ----------


class TestSelectStar:
    def test_select_star_rejected(self):
        r = check_sql_safety(
            "SELECT * FROM fact_order",
            table_infos=_TABLE_INFOS,
            **_KW,
        )
        assert not r.is_safe
        assert "select_star_not_allowed" in r.violations

    def test_select_star_allowed_when_config_off(self):
        r = check_sql_safety(
            "SELECT * FROM fact_order",
            table_infos=_TABLE_INFOS,
            reject_select_star=False,
            default_limit=100,
            max_limit=1000,
            reject_comments=True,
        )
        assert r.is_safe


# ---------- 表/列校验 ----------


class TestSchemaValidation:
    def test_unknown_table(self):
        r = check_sql_safety(
            "SELECT id FROM unknown_table",
            table_infos=_TABLE_INFOS,
            **_KW,
        )
        assert not r.is_safe
        assert any("unknown_table" in v for v in r.violations)

    def test_unknown_column(self):
        r = check_sql_safety(
            "SELECT nonexistent_col FROM fact_order",
            table_infos=_TABLE_INFOS,
            **_KW,
        )
        assert not r.is_safe
        assert any("unknown_column" in v for v in r.violations)

    def test_valid_query_passes(self):
        r = check_sql_safety(
            "SELECT order_id, order_amount FROM fact_order",
            table_infos=_TABLE_INFOS,
            **_KW,
        )
        assert r.is_safe
        assert r.violations == []

    def test_qualified_column_validated(self):
        r = check_sql_safety(
            "SELECT fact_order.order_id FROM fact_order",
            table_infos=_TABLE_INFOS,
            **_KW,
        )
        assert r.is_safe

    def test_qualified_unknown_column(self):
        r = check_sql_safety(
            "SELECT fact_order.nonexistent FROM fact_order",
            table_infos=_TABLE_INFOS,
            **_KW,
        )
        assert not r.is_safe

    def test_empty_schema_skips_table_validation(self):
        r = check_sql_safety(
            "SELECT 1",
            table_infos=[],
            **_KW,
        )
        assert r.is_safe

    def test_cte_alias_not_reported_as_unknown_table(self):
        """CTE name should be treated as a valid table source."""
        r = check_sql_safety(
            "WITH order_totals AS ("
            "  SELECT order_id, order_amount FROM fact_order"
            ") SELECT order_id, order_amount FROM order_totals LIMIT 10",
            table_infos=_TABLE_INFOS,
            **_KW,
        )
        assert r.is_safe, f"unexpected violations: {r.violations}"

    def test_cte_alias_qualified_columns_validated(self):
        """Columns qualified with CTE alias should not produce unknown_table."""
        r = check_sql_safety(
            "WITH t AS ("
            "  SELECT order_id, order_amount FROM fact_order"
            ") SELECT t.order_id FROM t LIMIT 10",
            table_infos=_TABLE_INFOS,
            **_KW,
        )
        assert r.is_safe, f"unexpected violations: {r.violations}"

    def test_subquery_alias_not_reported_as_unknown_table(self):
        """Subquery alias should be treated as a valid table source."""
        r = check_sql_safety(
            "SELECT sub.order_id FROM ("
            "  SELECT order_id FROM fact_order"
            ") sub LIMIT 10",
            table_infos=_TABLE_INFOS,
            **_KW,
        )
        assert r.is_safe, f"unexpected violations: {r.violations}"

    def test_multiple_cte_aliases_recognized(self):
        """Multiple CTEs should all be recognized."""
        r = check_sql_safety(
            "WITH "
            "  o AS (SELECT order_id, order_amount FROM fact_order),"
            "  p AS (SELECT product_id, product_name FROM dim_product)"
            " SELECT o.order_id, p.product_name FROM o "
            " JOIN p ON o.order_amount = p.product_id LIMIT 10",
            table_infos=_TABLE_INFOS,
            **_KW,
        )
        assert r.is_safe, f"unexpected violations: {r.violations}"


# ---------- LIMIT ----------


class TestLimitHandling:
    def test_limit_injected_when_missing(self):
        r = check_sql_safety(
            "SELECT order_id FROM fact_order",
            table_infos=_TABLE_INFOS,
            **_KW,
        )
        assert r.is_safe
        assert r.rewritten is True
        assert "limit_injected" in r.warnings
        assert "LIMIT" in r.normalized_sql.upper()

    def test_limit_clamped_when_exceeds_max(self):
        r = check_sql_safety(
            "SELECT order_id FROM fact_order LIMIT 5000",
            table_infos=_TABLE_INFOS,
            **_KW,
        )
        assert r.is_safe
        assert r.rewritten is True
        assert "limit_clamped" in r.warnings
        assert "1000" in r.normalized_sql

    def test_existing_limit_within_bound(self):
        r = check_sql_safety(
            "SELECT order_id FROM fact_order LIMIT 50",
            table_infos=_TABLE_INFOS,
            **_KW,
        )
        assert r.is_safe
        assert r.rewritten is False
        assert r.warnings == []


# ---------- 安全通过完整性 ----------


class TestSafePassThrough:
    def test_safe_result_fields(self):
        r = check_sql_safety(
            "SELECT order_id FROM fact_order LIMIT 10",
            table_infos=_TABLE_INFOS,
            **_KW,
        )
        assert r.is_safe
        assert r.safety_summary == "single_select_with_allowed_schema"
        assert r.violations == []
        assert r.rewritten is False

    def test_with_cte(self):
        r = check_sql_safety(
            "WITH t AS (SELECT order_id FROM fact_order) SELECT * FROM t",
            table_infos=_TABLE_INFOS,
            **_KW,
        )
        # SELECT * inside CTE should still be caught
        assert not r.is_safe
        assert "select_star_not_allowed" in r.violations
from app.agent.sql_safety_types import check_sql_safety


TABLE_INFOS = [
    {
        "name": "fact_order",
        "role": "fact",
        "description": "orders",
        "columns": [
            {"name": "order_id", "type": "string", "role": "dimension", "examples": [], "description": "", "alias": []},
            {"name": "product_id", "type": "string", "role": "join_key", "examples": [], "description": "", "alias": []},
            {"name": "order_amount", "type": "decimal", "role": "metric", "examples": [], "description": "", "alias": []},
        ],
    },
    {
        "name": "dim_product",
        "role": "dimension",
        "description": "products",
        "columns": [
            {"name": "dim_product_id", "type": "string", "role": "join_key", "examples": [], "description": "", "alias": []},
            {"name": "product_name", "type": "string", "role": "dimension", "examples": [], "description": "", "alias": []},
        ],
    },
]


def _check(sql):
    return check_sql_safety(
        sql,
        table_infos=TABLE_INFOS,
        default_limit=200,
        max_limit=1000,
        reject_comments=True,
        reject_select_star=True,
    )


def test_safe_select_injects_limit():
    result = _check("select product_id, sum(order_amount) as sales from fact_order group by product_id")

    assert result.is_safe is True
    assert "LIMIT 200" in result.normalized_sql.upper()
    assert result.rewritten is True


def test_oversized_limit_is_clamped():
    result = _check("select product_id from fact_order limit 5000")

    assert result.is_safe is True
    assert "LIMIT 1000" in result.normalized_sql.upper()


def test_rejects_multiple_statements():
    result = _check("select product_id from fact_order; select product_name from dim_product")

    assert result.is_safe is False
    assert "multiple_statements" in result.violations


def test_rejects_dml():
    result = _check("delete from fact_order")

    assert result.is_safe is False
    assert "only_select_allowed" in result.violations


def test_rejects_comments():
    result = _check("select product_id from fact_order -- hide")

    assert result.is_safe is False
    assert "comments_not_allowed" in result.violations


def test_allows_comment_markers_inside_string_literals():
    result = _check("select product_id from fact_order where product_id = 'P--001'")

    assert result.is_safe is True


def test_rejects_select_star():
    result = _check("select * from fact_order")

    assert result.is_safe is False
    assert "select_star_not_allowed" in result.violations


def test_rejects_unknown_table():
    result = _check("select product_id from secret_table")

    assert result.is_safe is False
    assert "unknown_table:secret_table" in result.violations


def test_rejects_unknown_column():
    result = _check("select password from fact_order")

    assert result.is_safe is False
    assert "unknown_column:password" in result.violations


def test_allows_alias_qualified_columns():
    result = _check(
        "select p.product_name, sum(o.order_amount) as sales "
        "from fact_order o join dim_product p on o.product_id = p.dim_product_id "
        "group by p.product_name"
    )

    assert result.is_safe is True


import asyncio

from app.agent.nodes.check_sql_safety import check_sql_safety as check_sql_safety_node


class _Runtime:
    def __init__(self):
        self.messages = []
        self.context = {}
        self.stream_writer = self.write

    def write(self, message):
        self.messages.append(message)


def test_check_sql_safety_node_updates_current_sql_on_success():
    result = asyncio.run(
        check_sql_safety_node(
            {
                "current_sql": "select product_id from fact_order",
                "table_infos": TABLE_INFOS,
            },
            _Runtime(),
        )
    )

    assert result["sql_safety_result"]["is_safe"] is True
    assert result["current_sql"].upper().endswith("LIMIT 200")


def test_check_sql_safety_node_writes_failure_state_without_raising():
    result = asyncio.run(
        check_sql_safety_node(
            {
                "current_sql": "drop table fact_order",
                "table_infos": TABLE_INFOS,
            },
            _Runtime(),
        )
    )

    assert result["sql_safety_result"]["is_safe"] is False
    assert result["sql_failure_class"] == "sql_safety_error"
    assert "only_select_allowed" in result["error"]


# ---------- Alias / CTE / Window function acceptance ----------


def test_check_sql_safety_allows_order_by_projection_alias():
    sql = (
        "SELECT r.region_name, SUM(f.order_amount) AS total_sales "
        "FROM fact_order f "
        "JOIN dim_region r ON f.region_id = r.region_id "
        "GROUP BY r.region_name "
        "ORDER BY total_sales DESC "
        "LIMIT 1"
    )
    result = check_sql_safety(sql, table_infos=_TABLE_INFOS, **_KW)
    assert result.is_safe is True, f"unexpected violations: {result.violations}"


def test_check_sql_safety_allows_window_alias_in_order_by():
    sql = (
        "SELECT r.region_name, "
        "RANK() OVER (ORDER BY SUM(f.order_amount) DESC) AS sales_rank "
        "FROM fact_order f "
        "JOIN dim_region r ON f.region_id = r.region_id "
        "GROUP BY r.region_name "
        "ORDER BY sales_rank ASC "
        "LIMIT 10"
    )
    result = check_sql_safety(sql, table_infos=_TABLE_INFOS, **_KW)
    assert result.is_safe is True, f"unexpected violations: {result.violations}"


def test_check_sql_safety_allows_having_alias_reference():
    sql = (
        "SELECT p.product_name, SUM(f.order_amount) AS total "
        "FROM fact_order f "
        "JOIN dim_product p ON f.product_id = p.product_id "
        "GROUP BY p.product_name "
        "HAVING SUM(f.order_amount) > 100 "
        "LIMIT 10"
    )
    result = check_sql_safety(sql, table_infos=_TABLE_INFOS, **_KW)
    assert result.is_safe is True, f"unexpected violations: {result.violations}"


def test_check_sql_safety_rejects_unknown_column_inside_cte_body():
    """CTE 内部的未知物理列必须被拦截，不能因为 inner scope 跳过而漏检。"""
    sql = (
        "WITH x AS (SELECT nonexistent_col FROM fact_order) "
        "SELECT order_id FROM x LIMIT 1"
    )
    result = check_sql_safety(sql, table_infos=_TABLE_INFOS, **_KW)
    assert result.is_safe is False
    assert any("unknown_column" in v and "nonexistent_col" in v for v in result.violations)


def test_check_sql_safety_rejects_unknown_column_inside_subquery_body():
    """子查询内部的未知物理列同样必须被拦截。"""
    sql = (
        "SELECT sub.order_id FROM ("
        "  SELECT bogus_col FROM fact_order"
        ") sub LIMIT 10"
    )
    result = check_sql_safety(sql, table_infos=_TABLE_INFOS, **_KW)
    assert result.is_safe is False
    assert any("unknown_column" in v and "bogus_col" in v for v in result.violations)
