"""SQL Tail Contract 单元测试 — 覆盖 normalize_sql_output 和合约分类。"""

from app.agent.sql_tail_contract import (
    normalize_sql_output,
    is_contract_failure,
    build_tail_failure,
)


# ---------- normalize_sql_output ----------


def test_normalize_sql_output_accepts_single_fenced_sql_block():
    result = normalize_sql_output("```sql\nSELECT 1 FROM fact_order\n```")
    assert result.status == "accepted"
    assert result.normalized_sql == "SELECT 1 FROM fact_order"


def test_normalize_sql_output_rejects_sql_with_explanatory_suffix():
    result = normalize_sql_output(
        "SELECT 1 FROM fact_order;\n\n这个 SQL 可以查询订单。"
    )
    assert result.status == "mixed_sql_and_explanation"
    assert result.normalized_sql == ""


def test_normalize_sql_output_rejects_multiple_sql_candidates():
    result = normalize_sql_output(
        "```sql\nSELECT 1 FROM fact_order;\n```\n或者\n```sql\nSELECT 2 FROM dim_customer;\n```"
    )
    assert result.status == "multiple_sql_candidates"
    assert result.normalized_sql == ""


def test_normalize_sql_output_accepts_plain_sql():
    result = normalize_sql_output("SELECT order_id FROM fact_order")
    assert result.status == "accepted"
    assert result.normalized_sql == "SELECT order_id FROM fact_order"


def test_normalize_sql_output_strips_trailing_semicolon():
    result = normalize_sql_output("SELECT order_id FROM fact_order;")
    assert result.status == "accepted"
    assert result.normalized_sql == "SELECT order_id FROM fact_order"


def test_normalize_sql_output_rejects_empty_input():
    result = normalize_sql_output("")
    assert result.status == "empty_output"
    assert result.normalized_sql == ""


def test_normalize_sql_output_rejects_none_input():
    result = normalize_sql_output(None)
    assert result.status == "empty_output"
    assert result.normalized_sql == ""


def test_normalize_sql_output_rejects_non_sql_text():
    result = normalize_sql_output("这个问题需要查询数据库才能回答。")
    assert result.status == "non_sql_output"
    assert result.normalized_sql == ""


def test_normalize_sql_output_accepts_with_cte():
    result = normalize_sql_output("WITH t AS (SELECT 1) SELECT * FROM t")
    assert result.status == "accepted"
    assert result.normalized_sql == "WITH t AS (SELECT 1) SELECT * FROM t"


def test_normalize_sql_output_rejects_fenced_block_with_trailing_prose():
    result = normalize_sql_output("```sql\nSELECT 1\n```\n上面的 SQL 查询了数据。")
    assert result.status == "mixed_sql_and_explanation"
    assert result.normalized_sql == ""


def test_normalize_sql_output_accepts_multiline_formatted_sql():
    """多行排版（含空行）的纯 SQL 应该被接受，不能误判为混合输出。"""
    sql = (
        "SELECT\n"
        "  region_name,\n"
        "\n"
        "  SUM(order_amount) AS total_sales\n"
        "FROM fact_order\n"
        "GROUP BY region_name"
    )
    result = normalize_sql_output(sql)
    assert result.status == "accepted"
    assert "region_name" in result.normalized_sql
    assert "SUM(order_amount)" in result.normalized_sql


def test_normalize_sql_output_rejects_sql_with_chinese_suffix():
    """SQL 后跟中文解释（无 fence）应该被拒绝。"""
    result = normalize_sql_output(
        "SELECT 1 FROM fact_order;\n\n这个 SQL 可以查询订单。"
    )
    assert result.status == "mixed_sql_and_explanation"
    assert result.normalized_sql == ""


def test_normalize_sql_output_rejects_sql_with_english_suffix_after_semicolon():
    """SQL 后跟英文解释（分号分隔）也必须被拒绝 — fail-closed。"""
    result = normalize_sql_output(
        "SELECT order_id FROM fact_order; this returns order ids"
    )
    assert result.status == "mixed_sql_and_explanation"
    assert result.normalized_sql == ""


# ---------- is_contract_failure ----------


def test_is_contract_failure_returns_true_for_non_accepted():
    assert is_contract_failure("empty_output") is True
    assert is_contract_failure("non_sql_output") is True
    assert is_contract_failure("mixed_sql_and_explanation") is True
    assert is_contract_failure("multiple_sql_candidates") is True


def test_is_contract_failure_returns_false_for_accepted():
    assert is_contract_failure("accepted") is False


# ---------- build_tail_failure ----------


def test_build_tail_failure_returns_structured_dict():
    result = build_tail_failure("normalize_sql_output", "mixed_sql_and_explanation", "mixed_output")
    assert result["sql_tail_failure_stage"] == "normalize_sql_output"
    assert result["sql_tail_failure_code"] == "mixed_sql_and_explanation"
    assert result["sql_tail_failure_reason"] == "mixed_output"
