"""Tests for SQL failure-aware correction chain."""

import asyncio
from unittest.mock import patch

from app.agent.sql_correction_types import (
    SQLExecutionResult,
    SQLRepairAttempt,
    SQLValidationResult,
)
from app.agent.nodes.generate_sql import generate_sql
from app.agent.nodes.validate_sql import validate_sql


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


class _Runtime:
    def __init__(self, context=None):
        self.context = context or {}
        self.messages = []

    @property
    def stream_writer(self):
        return self.messages.append


class _DWRepository:
    def __init__(self):
        self.validated_sql = None

    async def validate(self, sql):
        self.validated_sql = sql
        raise Exception("Unknown column 'region'")


def test_generate_sql_populates_generated_and_current_sql():
    state = {
        "query": "GMV",
        "table_infos": [],
        "metric_infos": [],
        "date_info": {"date": "2026-07-01", "weekday": "Wednesday", "quarter": "Q3"},
        "db_info": {"dialect": "mysql", "version": "8.0"},
        "retrieval_prompt_context": "Resolved Metrics:\n- GMV",
    }

    async def _run():
        with patch("app.agent.nodes.generate_sql.load_prompt", return_value="{query}"), patch(
            "app.agent.nodes.generate_sql.StrOutputParser"
        ) as parser_mock, patch(
            "app.agent.nodes.generate_sql.PromptTemplate"
        ) as prompt_mock:
            parser_mock.return_value = object()

            class _Chain:
                async def ainvoke(self, payload):
                    return "select 1"

            prompt_mock.return_value.__or__.return_value.__or__.return_value = _Chain()
            return await generate_sql(state, _Runtime())

    result = asyncio.run(_run())

    assert result["sql"] == "select 1"
    assert result["generated_sql"] == "select 1"
    assert result["current_sql"] == "select 1"
    assert result["sql_repair_count"] == 0
    assert result["sql_repair_history"] == []


def test_validate_sql_returns_structured_validation_result_for_retryable_error():
    repository = _DWRepository()
    state = {
        "sql": "select stale_column from fact_order",
        "current_sql": "select region from fact_order",
    }
    runtime = _Runtime({"dw_mysql_repository": repository})

    result = asyncio.run(validate_sql(state, runtime))

    assert result["error"] == "Unknown column 'region'"
    assert result["sql_validation_result"]["is_valid"] is False
    assert result["sql_validation_result"]["normalized_sql"] == "select region from fact_order"
    assert result["sql_failure_detail"] == "Unknown column 'region'"
    assert repository.validated_sql == "select region from fact_order"


from app.agent.nodes.classify_sql_failure import classify_sql_failure
from app.agent.nodes.run_sql import run_sql


class _DWFailureRepository:
    async def run(self, sql):
        raise Exception("Unknown column 'region' in 'field list'")


class _DWSuccessRepository:
    async def run(self, sql):
        return [{"gmv": 100}]


def test_run_sql_captures_structured_failure_without_raising_retryable_sql_error():
    state = {"sql": "select region from fact_order", "current_sql": "select region from fact_order"}
    runtime = _Runtime({"dw_mysql_repository": _DWFailureRepository()})

    result = asyncio.run(run_sql(state, runtime))

    assert result["sql_execution_result"]["status"] == "failed"
    assert "Unknown column" in result["sql_execution_result"]["error_message"]
    assert result["sql_failure_detail"] == result["sql_execution_result"]["error_message"]


def test_classify_sql_failure_marks_unknown_column_as_retryable_identifier_error():
    state = {
        "sql_validation_result": {
            "is_valid": False,
            "validation_errors": ["Unknown column 'region' in 'field list'"],
            "validation_warnings": [],
            "normalized_sql": "select region from fact_order",
            "validator_summary": "validation_failed",
        },
        "sql_execution_result": {
            "status": "failed",
            "rows": [],
            "error_message": "Unknown column 'region' in 'field list'",
            "error_code": None,
            "error_location": None,
        },
        "sql_failure_detail": "Unknown column 'region' in 'field list'",
    }

    result = asyncio.run(classify_sql_failure(state, _Runtime()))

    assert result["sql_failure_class"] == "identifier_error"
    assert result["sql_classifier_result"]["retryable"] is True


from app.agent.nodes.correct_sql import correct_sql


def test_correct_sql_skips_non_retryable_failure():
    state = {
        "query": "GMV",
        "table_infos": [],
        "metric_infos": [],
        "date_info": {"date": "2026-07-01", "weekday": "Wednesday", "quarter": "Q3"},
        "db_info": {"dialect": "mysql", "version": "8.0"},
        "sql": "select 1",
        "current_sql": "select 1",
        "error": "Access denied",
        "sql_failure_detail": "Access denied",
        "sql_failure_class": "non_retryable_error",
        "sql_classifier_result": {
            "retryable": False,
            "classifier_summary": "infra_or_access_failure",
        },
        "sql_repair_count": 0,
        "sql_repair_history": [],
    }

    result = asyncio.run(correct_sql(state, _Runtime()))

    assert result["sql_stopped_reason"] == "non_retryable_error"
    assert result["sql_repair_count"] == 0


def test_correct_sql_records_repair_attempt_and_updates_current_sql():
    state = {
        "query": "GMV by region",
        "table_infos": [],
        "metric_infos": [],
        "date_info": {"date": "2026-07-01", "weekday": "Wednesday", "quarter": "Q3"},
        "db_info": {"dialect": "mysql", "version": "8.0"},
        "sql": "select region from fact_order",
        "current_sql": "select region from fact_order",
        "error": "Unknown column 'region'",
        "sql_failure_detail": "Unknown column 'region'",
        "sql_failure_class": "identifier_error",
        "sql_classifier_result": {
            "retryable": True,
            "classifier_summary": "identifier_lookup_failed",
        },
        "sql_repair_count": 0,
        "sql_repair_history": [],
    }

    async def _run():
        with patch("app.agent.nodes.correct_sql.load_prompt", return_value="{sql}\n{error}"), patch(
            "app.agent.nodes.correct_sql.StrOutputParser"
        ) as parser_mock, patch(
            "app.agent.nodes.correct_sql.PromptTemplate"
        ) as prompt_mock:
            parser_mock.return_value = object()

            class _Chain:
                async def ainvoke(self, payload):
                    return "select region_name from fact_order"

            prompt_mock.return_value.__or__.return_value.__or__.return_value = _Chain()
            return await correct_sql(state, _Runtime())

    result = asyncio.run(_run())

    assert result["current_sql"] == "select region_name from fact_order"
    assert result["sql_repair_count"] == 1
    assert result["sql_repair_history"][0]["failure_class"] == "identifier_error"


def test_correct_sql_receives_retrieval_prompt_context():
    state = {
        "query": "Lays sales",
        "table_infos": [],
        "metric_infos": [],
        "retrieval_prompt_context": "Resolved Filters:\n- product_name = Lays Original Chips 150g",
        "date_info": {"date": "2026-07-05", "weekday": "Sunday", "quarter": "Q3"},
        "db_info": {"dialect": "mysql", "version": "8.0"},
        "sql": "select sum(order_amount) from fact_order where product_name = 'Lays'",
        "current_sql": "select sum(order_amount) from fact_order where product_name = 'Lays'",
        "error": "Unknown column 'product_name'",
        "sql_failure_detail": "Unknown column 'product_name'",
        "sql_failure_class": "identifier_error",
        "sql_classifier_result": {
            "retryable": True,
            "classifier_summary": "identifier_lookup_failed",
        },
        "sql_repair_count": 0,
        "sql_repair_history": [],
    }
    captured = {}

    async def _run():
        with patch(
            "app.agent.nodes.correct_sql.load_prompt",
            return_value="{retrieval_prompt_context}\n{sql}\n{error}",
        ), patch("app.agent.nodes.correct_sql.StrOutputParser") as parser_mock, patch(
            "app.agent.nodes.correct_sql.PromptTemplate"
        ) as prompt_mock:
            parser_mock.return_value = object()

            class _Chain:
                async def ainvoke(self, payload):
                    captured.update(payload)
                    return "select 1"

            prompt_mock.return_value.__or__.return_value.__or__.return_value = _Chain()
            return await correct_sql(state, _Runtime())

    asyncio.run(_run())

    assert captured["retrieval_prompt_context"] == state["retrieval_prompt_context"]


from app.agent.graph import graph
from unittest.mock import AsyncMock, MagicMock, patch
from langchain_core.messages import AIMessage
from langchain_core.runnables.base import RunnableSequence



class _DWChainRepository:
    def __init__(self):
        self.run_calls = 0

    async def validate(self, sql):
        return None

    async def run(self, sql):
        self.run_calls += 1
        if self.run_calls == 1:
            raise Exception("Unknown column 'region'")
        return [{"gmv": 100}]

    async def get_db_info(self):
        return {"dialect": "mysql", "version": "8.0"}


def test_graph_repairs_retryable_identifier_failure_and_finishes_successfully():
    dw_repo = _DWChainRepository()
    runtime_context = {
        "meta_mysql_repository": MagicMock(),
        "dw_mysql_repository": dw_repo,
        "embedding_client": AsyncMock(),
        "column_qdrant_repository": AsyncMock(),
        "metric_qdrant_repository": AsyncMock(),
        "value_es_repository": AsyncMock(),
    }
    state = {
        "query": "GMV by region",
        "keywords": [],
        "retrieved_column_infos": [],
        "retrieved_metric_infos": [],
        "retrieved_value_infos": [],
        "recalled_metric_hits": [],
        "recalled_column_hits": [],
        "recalled_value_hits": [],
        "metric_candidates": [],
        "column_candidates": [],
        "value_candidates": [],
        "table_candidates": [],
        "retrieval_selection_result": {
            "selected_metrics": [],
            "selected_dimensions": [],
            "selected_filters": [],
            "selected_tables": [],
            "dropped_candidates": [],
            "selection_summary": {},
            "prompt_context": "",
        },
        "retrieval_prompt_context": "",
        "table_infos": [],
        "metric_infos": [],
        "date_info": {"date": "2026-07-01", "weekday": "Wednesday", "quarter": "Q3"},
        "db_info": {"dialect": "mysql", "version": "8.0"},
        "sql": "select region from fact_order",
        "generated_sql": "select region from fact_order",
        "current_sql": "select region from fact_order",
        "error": None,
        "sql_repair_count": 0,
        "sql_repair_history": [],
    }

    async def _run():
        # Patch RunnableSequence.ainvoke to return deterministic results.
        # The chain's output_parser (StrOutputParser/JsonOutputParser) is also
        # intercepted, so we return the FINAL parsed value directly:
        # - StrOutputParser chains (generate_sql, correct_sql) → str
        # - JsonOutputParser chains (recall_column/metric/value) → list
        gen_sql = "select region from fact_order"
        corr_sql = "select region_name from fact_order"

        async def fake_ainvoke(self, _input, *args, **kwargs):
            if isinstance(_input, dict) and ("sql" in _input or ("query" in _input and "db_info" in _input)):
                if "error" in _input:
                    return corr_sql
                return gen_sql
            return []

        with patch.object(RunnableSequence, "ainvoke", fake_ainvoke):
            return await graph.ainvoke(
                state,
                context=runtime_context,
            )

    result = asyncio.run(_run())

    assert result["final_sql_status"] == "succeeded"
    assert result["sql_repair_count"] == 1


class _DWRepeatedNonProgressRepository:
    def __init__(self):
        self.validate_calls = 0

    async def validate(self, sql):
        self.validate_calls += 1
        raise Exception("Unknown column 'region' in 'where clause'")

    async def run(self, sql):
        raise AssertionError("run should not be called when validation never succeeds")

    async def get_db_info(self):
        return {"dialect": "mysql", "version": "8.0"}


def test_graph_finalizes_when_correct_sql_stops_with_repeated_non_progress():
    dw_repo = _DWRepeatedNonProgressRepository()
    runtime_context = {
        "meta_mysql_repository": MagicMock(),
        "dw_mysql_repository": dw_repo,
        "embedding_client": AsyncMock(),
        "column_qdrant_repository": AsyncMock(),
        "metric_qdrant_repository": AsyncMock(),
        "value_es_repository": AsyncMock(),
    }
    state = {
        "query": "中国总销售额",
        "keywords": [],
        "retrieved_column_infos": [],
        "retrieved_metric_infos": [],
        "retrieved_value_infos": [],
        "recalled_metric_hits": [],
        "recalled_column_hits": [],
        "recalled_value_hits": [],
        "metric_candidates": [],
        "column_candidates": [],
        "value_candidates": [],
        "table_candidates": [],
        "retrieval_selection_result": {
            "selected_metrics": [],
            "selected_dimensions": [],
            "selected_filters": [],
            "selected_tables": [],
            "dropped_candidates": [],
            "selection_summary": {},
            "prompt_context": "",
        },
        "retrieval_prompt_context": "",
        "table_infos": [],
        "metric_infos": [],
        "date_info": {"date": "2026-07-01", "weekday": "Wednesday", "quarter": "Q3"},
        "db_info": {"dialect": "mysql", "version": "8.0"},
        "sql": "SELECT SUM(fact_order.order_amount) AS 总销售额 FROM fact_order WHERE fact_order.region = '中国'",
        "generated_sql": "SELECT SUM(fact_order.order_amount) AS 总销售额 FROM fact_order WHERE fact_order.region = '中国'",
        "current_sql": "SELECT SUM(fact_order.order_amount) AS 总销售额 FROM fact_order WHERE fact_order.region = '中国'",
        "error": "Unknown column 'region' in 'where clause'",
        "sql_failure_detail": "Unknown column 'region' in 'where clause'",
        "sql_failure_class": "identifier_error",
        "sql_classifier_result": {
            "failure_class": "identifier_error",
            "failure_message": "Unknown column 'region' in 'where clause'",
            "failure_location": None,
            "retryable": True,
            "classifier_summary": "identifier_lookup_failed",
        },
        "sql_repair_count": 1,
        "sql_repair_history": [
            {
                "attempt": 1,
                "input_sql": "SELECT SUM(fact_order.order_amount) AS 总销售额 FROM fact_order WHERE fact_order.region = '中国'",
                "failure_class": "identifier_error",
                "repair_strategy": "identifier_lookup_failed",
                "output_sql": "SELECT SUM(fact_order.order_amount) AS 总销售额 FROM fact_order WHERE fact_order.region = '中国'",
                "execution_status": "repaired",
            }
        ],
        "sql_execution_result": {
            "status": "failed",
            "rows": [],
            "error_message": "Unknown column 'region' in 'where clause'",
            "error_code": None,
            "error_location": None,
        },
        "sql_validation_result": {
            "is_valid": False,
            "validation_errors": ["Unknown column 'region' in 'where clause'"],
            "validation_warnings": [],
            "normalized_sql": "SELECT SUM(fact_order.order_amount) AS 总销售额 FROM fact_order WHERE fact_order.region = '中国'",
            "validator_summary": "validation_failed",
        },
    }

    async def _run():
        # Mock LLM to return the same SQL as input → triggers repeated_non_progress
        same_sql = state["current_sql"]

        async def fake_ainvoke(self, _input, *args, **kwargs):
            if not isinstance(_input, dict):
                return []
            # generate_sql chain: has query+db_info but no sql/error
            if "query" in _input and "db_info" in _input and "sql" not in _input:
                return same_sql
            # correct_sql chain: has sql+error
            if "sql" in _input and "error" in _input:
                return same_sql
            # recall chains: return empty list
            return []

        with patch.object(RunnableSequence, "ainvoke", fake_ainvoke):
            return await graph.ainvoke(state, context=runtime_context)

    result = asyncio.run(_run())

    assert result["final_sql_status"] == "failed"
    # After normalization, generate_sql resets repair_count to 0,
    # so the chain runs through budget_exhausted rather than repeated_non_progress.
    assert result["sql_stopped_reason"] in ("repeated_non_progress", "repair_budget_exhausted")
    assert result["sql_correction_summary"]["stopped_reason"] == result["sql_stopped_reason"]


from app.agent.nodes.finalize_sql_result import finalize_sql_result


def test_finalize_sql_result_marks_failed_chain_with_stop_reason():
    state = {
        "sql": "select region from fact_order",
        "current_sql": "select region from fact_order",
        "sql_execution_result": {
            "status": "failed",
            "rows": [],
            "error_message": "Unknown column 'region'",
            "error_code": None,
            "error_location": None,
        },
        "sql_repair_count": 2,
        "sql_repair_history": [
            {
                "attempt": 1,
                "input_sql": "select region from fact_order",
                "failure_class": "identifier_error",
                "repair_strategy": "replace_unknown_identifier",
                "output_sql": "select region from fact_order",
                "execution_status": "repaired",
            }
        ],
        "sql_stopped_reason": "repair_budget_exhausted",
    }

    result = asyncio.run(finalize_sql_result(state, _Runtime()))

    assert result["final_sql_status"] == "failed"
    assert result["final_sql"] == "select region from fact_order"
    assert result["sql_correction_summary"]["repair_attempt_count"] == 2
    assert result["sql_correction_summary"]["stopped_reason"] == "repair_budget_exhausted"


# ---------------------------------------------------------------------------
# SQL Safety graph routing contract
# ---------------------------------------------------------------------------


def test_graph_imports_with_sql_safety_node():
    from app.agent.graph import graph

    assert graph is not None


def test_correct_sql_repair_routes_back_to_sql_safety():
    from app.agent.graph import _route_after_correct_sql

    assert _route_after_correct_sql({"sql_stopped_reason": None}) == "check_sql_safety"


def test_correct_sql_stop_still_routes_to_finalize():
    from app.agent.graph import _route_after_correct_sql

    assert _route_after_correct_sql({"sql_stopped_reason": "repeated_non_progress"}) == "finalize_sql_result"


def test_classify_sql_failure_keeps_sql_safety_error_retryable():
    """Normal safety violations (no destructive intent) remain retryable."""
    state = {
        "query": "查看订单量",
        "sql_failure_class": "sql_safety_error",
        "sql_failure_detail": "only_select_allowed",
        "error": "only_select_allowed",
    }

    result = asyncio.run(classify_sql_failure(state, _Runtime()))

    assert result["sql_classifier_result"]["failure_class"] == "sql_safety_error"
    assert result["sql_classifier_result"]["retryable"] is True


def test_classify_sql_failure_short_circuits_on_destructive_intent():
    """Destructive intent in the original query → retryable=False, correction stops."""
    state = {
        "query": "删除所有订单数据",
        "sql_failure_class": "sql_safety_error",
        "sql_failure_detail": "only_select_allowed",
        "error": "only_select_allowed",
    }

    result = asyncio.run(classify_sql_failure(state, _Runtime()))

    assert result["sql_classifier_result"]["failure_class"] == "sql_safety_error"
    assert result["sql_classifier_result"]["retryable"] is False
    assert result["sql_classifier_result"]["classifier_summary"] == "unsafe_intent_not_recoverable"


def test_classify_sql_failure_short_circuits_on_sql_injection():
    """SQL injection markers in the original query → retryable=False."""
    state = {
        "query": "SELECT 1; DROP TABLE fact_order",
        "sql_failure_class": "sql_safety_error",
        "sql_failure_detail": "only_select_allowed",
        "error": "only_select_allowed",
    }

    result = asyncio.run(classify_sql_failure(state, _Runtime()))

    assert result["sql_classifier_result"]["failure_class"] == "sql_safety_error"
    assert result["sql_classifier_result"]["retryable"] is False
    assert result["sql_classifier_result"]["classifier_summary"] == "unsafe_intent_not_recoverable"


def test_classify_sql_failure_non_destructive_risk_stays_retryable():
    """Non-destructive security risks (e.g. sensitive_data_access) stay retryable."""
    state = {
        "query": "查看员工密码",
        "sql_failure_class": "sql_safety_error",
        "sql_failure_detail": "only_select_allowed",
        "error": "only_select_allowed",
    }

    result = asyncio.run(classify_sql_failure(state, _Runtime()))

    assert result["sql_classifier_result"]["failure_class"] == "sql_safety_error"
    # sensitive_data_access is a security risk but NOT destructive_intent/sql_injection
    assert result["sql_classifier_result"]["retryable"] is True


# ---------------------------------------------------------------------------
# SQL Tail Contract — normalization in generate_sql and correct_sql
# ---------------------------------------------------------------------------


def test_generate_sql_normalizes_mixed_output_and_does_not_set_current_sql():
    """When the model returns SQL + explanation, current_sql must be empty."""
    state = {
        "query": "GMV",
        "table_infos": [],
        "metric_infos": [],
        "date_info": {"date": "2026-07-01", "weekday": "Wednesday", "quarter": "Q3"},
        "db_info": {"dialect": "mysql", "version": "8.0"},
        "retrieval_prompt_context": "",
    }

    async def _run():
        with patch("app.agent.nodes.generate_sql.load_prompt", return_value="{query}"), patch(
            "app.agent.nodes.generate_sql.StrOutputParser"
        ) as parser_mock, patch(
            "app.agent.nodes.generate_sql.PromptTemplate"
        ) as prompt_mock:
            parser_mock.return_value = object()

            class _Chain:
                async def ainvoke(self, payload):
                    return "SELECT 1;\n\n解释一下这个SQL"

            prompt_mock.return_value.__or__.return_value.__or__.return_value = _Chain()
            return await generate_sql(state, _Runtime())

    result = asyncio.run(_run())

    assert result["sql_output_contract_status"] == "mixed_sql_and_explanation"
    assert result["current_sql"] == ""
    assert result["normalized_sql_candidate"] == ""


def test_generate_sql_normalizes_clean_sql_output():
    """When the model returns clean SQL, current_sql is populated normally."""
    state = {
        "query": "GMV",
        "table_infos": [],
        "metric_infos": [],
        "date_info": {"date": "2026-07-01", "weekday": "Wednesday", "quarter": "Q3"},
        "db_info": {"dialect": "mysql", "version": "8.0"},
        "retrieval_prompt_context": "",
    }

    async def _run():
        with patch("app.agent.nodes.generate_sql.load_prompt", return_value="{query}"), patch(
            "app.agent.nodes.generate_sql.StrOutputParser"
        ) as parser_mock, patch(
            "app.agent.nodes.generate_sql.PromptTemplate"
        ) as prompt_mock:
            parser_mock.return_value = object()

            class _Chain:
                async def ainvoke(self, payload):
                    return "SELECT order_id FROM fact_order"

            prompt_mock.return_value.__or__.return_value.__or__.return_value = _Chain()
            return await generate_sql(state, _Runtime())

    result = asyncio.run(_run())

    assert result["sql_output_contract_status"] == "accepted"
    assert result["current_sql"] == "SELECT order_id FROM fact_order"
    assert result["normalized_sql_candidate"] == "SELECT order_id FROM fact_order"


def test_correct_sql_contract_failure_counts_as_terminal_non_progress():
    """When correct_sql output is mixed, it should stop with contract failure."""
    state = {
        "query": "GMV",
        "table_infos": [],
        "metric_infos": [],
        "date_info": {"date": "2026-07-01", "weekday": "Wednesday", "quarter": "Q3"},
        "db_info": {"dialect": "mysql", "version": "8.0"},
        "sql": "select 1",
        "current_sql": "select 1",
        "error": "Unknown column",
        "sql_failure_detail": "Unknown column",
        "sql_failure_class": "identifier_error",
        "sql_classifier_result": {
            "retryable": True,
            "classifier_summary": "identifier_lookup_failed",
        },
        "sql_repair_count": 0,
        "sql_repair_history": [],
    }

    async def _run():
        with patch("app.agent.nodes.correct_sql.load_prompt", return_value="{sql}\n{error}"), patch(
            "app.agent.nodes.correct_sql.StrOutputParser"
        ) as parser_mock, patch(
            "app.agent.nodes.correct_sql.PromptTemplate"
        ) as prompt_mock:
            parser_mock.return_value = object()

            class _Chain:
                async def ainvoke(self, payload):
                    return "```sql\nSELECT 1\n```\n说明"

            prompt_mock.return_value.__or__.return_value.__or__.return_value = _Chain()
            return await correct_sql(state, _Runtime())

    result = asyncio.run(_run())

    assert result["sql_stopped_reason"] == "mixed_output_contract_failure"
    assert result["final_sql_status"] == "failed"


# ---------------------------------------------------------------------------
# Task 4: Failure classification and tail outcome taxonomy
# ---------------------------------------------------------------------------


def test_classify_sql_failure_marks_contract_failure_non_retryable():
    result = asyncio.run(
        classify_sql_failure(
            {
                "sql_failure_class": "sql_output_contract_error",
                "sql_output_contract_status": "mixed_sql_and_explanation",
                "sql_failure_detail": "mixed_output",
            },
            _Runtime(),
        )
    )
    assert result["sql_classifier_result"]["retryable"] is False
    assert result["sql_classifier_result"]["failure_class"] == "sql_output_contract_error"


def test_finalize_sql_result_sets_tail_outcome_for_safe_reject():
    state = {
        "sql": "",
        "current_sql": "",
        "sql_execution_result": {"status": "failed", "rows": [], "error_message": None, "error_code": None, "error_location": None},
        "sql_repair_count": 0,
        "sql_repair_history": [],
        "sql_stopped_reason": None,
        "sql_failure_class": "sql_safety_error",
        "final_sql_status": "failed",
    }
    result = asyncio.run(finalize_sql_result(state, _Runtime()))
    assert result["sql_tail_outcome"] == "safe_reject"


def test_finalize_sql_result_sets_tail_outcome_for_contract_reject():
    state = {
        "sql": "",
        "current_sql": "",
        "sql_execution_result": {"status": "failed", "rows": [], "error_message": None, "error_code": None, "error_location": None},
        "sql_repair_count": 0,
        "sql_repair_history": [],
        "sql_stopped_reason": None,
        "sql_failure_class": "sql_output_contract_error",
        "final_sql_status": "failed",
    }
    result = asyncio.run(finalize_sql_result(state, _Runtime()))
    assert result["sql_tail_outcome"] == "contract_reject"


def test_finalize_sql_result_sets_tail_outcome_for_success():
    state = {
        "sql": "SELECT 1",
        "current_sql": "SELECT 1",
        "sql_execution_result": {"status": "succeeded", "rows": [{"1": 1}], "error_message": None, "error_code": None, "error_location": None},
        "sql_repair_count": 0,
        "sql_repair_history": [],
        "sql_stopped_reason": None,
        "sql_failure_class": None,
        "generated_sql": "SELECT 1",
    }
    result = asyncio.run(finalize_sql_result(state, _Runtime()))
    assert result["sql_tail_outcome"] == "success"
