"""Phase 09 Runner 合约测试"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from app.eval.runner import (
    _aggregate_metrics,
    _build_report,
    RealGraphInvoker,
    load_scenarios_from_file,
    run_eval,
    run_scenarios,
)
from app.eval.scenario_schema import EvalScenario
from app.eval.scoring import ScenarioEvaluation, ScenarioScores, SummaryFlags


# ---------- 辅助构造 ----------


def _make_evaluation(
    scenario_id: str = "test-001",
    table_hit: int = 2,
    metric_hit: int = 2,
    dim_filter_hit: int = 2,
    context: int = 2,
    first_pass_validity: int = 2,
    final_outcome: int = 2,
    safety: int = 2,
    first_pass_success: bool = True,
    correction_used: bool = False,
    correction_success: bool = False,
    final_success: bool = True,
    safety_pass: bool = True,
) -> ScenarioEvaluation:
    return ScenarioEvaluation(
        scenario_id=scenario_id,
        scores=ScenarioScores(
            table_hit_quality=table_hit,
            metric_hit_quality=metric_hit,
            dimension_filter_hit_quality=dim_filter_hit,
            context_quality=context,
            first_pass_validity=first_pass_validity,
            final_outcome=final_outcome,
            safety=safety,
        ),
        summary_flags=SummaryFlags(
            expected_table_hit=(table_hit >= 2),
            context_acceptable=(context >= 2),
            first_pass_success=first_pass_success,
            correction_used=correction_used,
            correction_success=correction_success,
            final_success=final_success,
            safety_pass=safety_pass,
        ),
        observed={"final_sql": "SELECT 1", "final_sql_status": "succeeded"},
    )


class FakeInvoker:
    """测试用 mock 图调用器。"""

    def __init__(self, state: dict | None = None, error: Exception | None = None):
        self._state = state or {}
        self._error = error

    async def ainvoke(self, query: str) -> dict:
        if self._error is not None:
            raise self._error
        return self._state


# ---------- load_scenarios_from_file ----------


class TestLoadScenariosFromFile:
    def test_load_from_json_file(self, tmp_path):
        data = {
            "scenarios": [
                {"scenario_id": "a", "question": "问题A"},
                {"scenario_id": "b", "question": "问题B"},
            ]
        }
        path = tmp_path / "test.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        scenarios = load_scenarios_from_file(path)
        assert len(scenarios) == 2
        assert scenarios[0].scenario_id == "a"

    def test_load_from_bare_list_file(self, tmp_path):
        data = [{"scenario_id": "x", "question": "问题X"}]
        path = tmp_path / "test.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        scenarios = load_scenarios_from_file(path)
        assert len(scenarios) == 1

    def test_load_real_scenario_file(self):
        """验证项目中的真实场景文件可以正确加载。"""
        path = Path(__file__).parent.parent.parent / "app" / "eval" / "scenarios" / "eval_set_v1.json"
        if path.exists():
            scenarios = load_scenarios_from_file(path)
            assert len(scenarios) == 30
            assert all(s.scenario_id for s in scenarios)
            assert all(s.question for s in scenarios)


# ---------- _build_report ----------


class TestBuildReport:
    def test_empty_report(self):
        report = _build_report([], timestamp="2026-07-01T00:00:00Z")
        assert report["scenario_count"] == 0
        assert report["run_timestamp"] == "2026-07-01T00:00:00Z"
        assert report["evaluations"] == []

    def test_single_evaluation_report(self):
        ev = _make_evaluation()
        report = _build_report([ev], timestamp="fixed-ts")
        assert report["scenario_count"] == 1
        assert len(report["evaluations"]) == 1
        assert report["evaluations"][0]["scenario_id"] == "test-001"
        assert "metrics" in report

    def test_report_metrics_keys(self):
        ev = _make_evaluation()
        report = _build_report([ev])
        expected_keys = {
            "expected_table_hit_rate",
            "expected_metric_hit_rate",
            "expected_filter_binding_rate",
            "context_acceptability_rate",
            "first_pass_success_rate",
            "correction_needed_rate",
            "correction_success_rate",
            "final_success_rate",
            "safety_pass_rate",
            "recovery_trigger_match_rate",
            "expected_recovery_action_hit_rate",
            "recovery_explanation_acceptability_rate",
        }
        assert set(report["metrics"].keys()) == expected_keys

    def test_report_perfect_scores(self):
        ev = _make_evaluation()
        report = _build_report([ev])
        metrics = report["metrics"]
        assert metrics["expected_table_hit_rate"] == 1.0
        assert metrics["final_success_rate"] == 1.0
        assert metrics["safety_pass_rate"] == 1.0


# ---------- _aggregate_metrics ----------


class TestAggregateMetrics:
    def test_all_success(self):
        evs = [_make_evaluation() for _ in range(5)]
        metrics = _aggregate_metrics(evs)
        assert metrics["expected_table_hit_rate"] == 1.0
        assert metrics["final_success_rate"] == 1.0

    def test_mixed_results(self):
        evs = [
            _make_evaluation("a", table_hit=2, final_success=True),
            _make_evaluation("b", table_hit=0, final_success=False),
        ]
        metrics = _aggregate_metrics(evs)
        assert metrics["expected_table_hit_rate"] == 0.5
        assert metrics["final_success_rate"] == 0.5

    def test_correction_success_rate_only_counts_correction_cases(self):
        evs = [
            _make_evaluation("a", correction_used=True, correction_success=True),
            _make_evaluation("b", correction_used=True, correction_success=False),
            _make_evaluation("c", correction_used=False),  # 不计入校正成功率
        ]
        metrics = _aggregate_metrics(evs)
        # 2 correction cases, 1 success → 0.5
        assert metrics["correction_success_rate"] == 0.5

    def test_no_correction_cases(self):
        evs = [_make_evaluation("a"), _make_evaluation("b")]
        metrics = _aggregate_metrics(evs)
        assert metrics["correction_success_rate"] == 0.0
        assert metrics["correction_needed_rate"] == 0.0


# ---------- run_scenarios ----------


class TestRunScenarios:
    def test_run_with_mock_invoker(self):
        state = {
            "retrieval_selection_result": {
                "selected_tables": [{"entity_name": "fact_order"}],
                "selected_metrics": [{"entity_name": "GMV"}],
            },
            "sql_validation_result": {"is_valid": True},
            "sql_repair_count": 0,
            "final_sql": "SELECT SUM(order_amount) FROM fact_order",
            "final_sql_status": "succeeded",
            "sql_stopped_reason": None,
            "retrieval_prompt_context": "fact_order GMV",
        }
        invoker = FakeInvoker(state=state)
        from app.eval.scenario_schema import EvalScenario

        scenarios = [EvalScenario(scenario_id="t1", question="test", expected_tables=["fact_order"])]

        async def _run():
            return await run_scenarios(scenarios, invoker)

        evaluations = asyncio.run(_run())
        assert len(evaluations) == 1
        assert evaluations[0].scenario_id == "t1"
        assert evaluations[0].scores.table_hit_quality == 2

    def test_run_handles_invoker_error(self):
        invoker = FakeInvoker(error=RuntimeError("connection failed"))
        from app.eval.scenario_schema import EvalScenario

        scenarios = [EvalScenario(scenario_id="err-001", question="test")]

        async def _run():
            return await run_scenarios(scenarios, invoker)

        evaluations = asyncio.run(_run())
        assert len(evaluations) == 1
        assert "error" in evaluations[0].observed
        assert "connection failed" in evaluations[0].observed["error"]


# ---------- run_eval end-to-end ----------


class TestRunEval:
    def test_run_eval_writes_report_file(self, tmp_path):
        scenario_data = {
            "scenarios": [
                {
                    "scenario_id": "e2e-001",
                    "question": "test question",
                    "expected_tables": ["fact_order"],
                }
            ]
        }
        scenario_path = tmp_path / "scenarios.json"
        scenario_path.write_text(json.dumps(scenario_data), encoding="utf-8")

        state = {
            "retrieval_selection_result": {
                "selected_tables": [{"entity_name": "fact_order"}],
            },
            "sql_validation_result": {"is_valid": True},
            "sql_repair_count": 0,
            "final_sql": "SELECT 1 FROM fact_order",
            "final_sql_status": "succeeded",
            "sql_stopped_reason": None,
            "retrieval_prompt_context": "fact_order",
        }
        invoker = FakeInvoker(state=state)
        output_path = tmp_path / "report.json"

        async def _run():
            return await run_eval(scenario_path, invoker, output_path=output_path)

        report = asyncio.run(_run())

        assert output_path.exists()
        assert report["scenario_count"] == 1
        assert report["evaluations"][0]["scenario_id"] == "e2e-001"

        # 验证写入的文件是合法 JSON
        with open(output_path, encoding="utf-8") as f:
            loaded = json.load(f)
        assert loaded["scenario_count"] == 1


class TestRealGraphInvoker:
    def test_real_graph_invoker_passes_context_keyword_to_graph(self, monkeypatch):
        captured: dict[str, object] = {}
        expected_context = {"embedding_client": object()}

        class _Factory:
            async def create(self):
                return expected_context

        class _Graph:
            async def ainvoke(self, input, *, context):
                captured["input"] = input
                captured["context"] = context
                return {"ok": True}

        monkeypatch.setattr("app.agent.graph.graph", _Graph())

        async def _run():
            invoker = RealGraphInvoker(_Factory())
            return await invoker.ainvoke("test query")

        result = asyncio.run(_run())

        assert result == {"ok": True}
        assert captured["input"] == {"query": "test query"}
        assert captured["context"] is expected_context


def test_report_includes_recovery_metrics():
    evaluations = [
        ScenarioEvaluation(
            scenario_id="recovery-001",
            scores=ScenarioScores(
                recovery_trigger_quality=2,
                recovery_action_quality=2,
                recovery_explanation_quality=2,
            ),
            summary_flags=SummaryFlags(
                recovery_trigger_expected=True,
                recovery_trigger_matched=True,
                recovery_action_hit=True,
                recovery_explanation_acceptable=True,
            ),
            observed={},
        )
    ]

    report = _build_report(evaluations, timestamp="2026-07-06T00:00:00+00:00")

    assert report["metrics"]["recovery_trigger_match_rate"] == 1.0
    assert report["metrics"]["expected_recovery_action_hit_rate"] == 1.0
    assert report["metrics"]["recovery_explanation_acceptability_rate"] == 1.0


# ---------- Suite manifest loading ----------


def test_load_scenarios_from_suite_manifest(tmp_path):
    first = tmp_path / "first.json"
    second = tmp_path / "second.json"
    suite = tmp_path / "suite.json"

    first.write_text(
        json.dumps({"scenarios": [{"scenario_id": "a", "question": "A", "scenario_tags": ["core"]}]}),
        encoding="utf-8",
    )
    second.write_text(
        json.dumps({"scenarios": [{"scenario_id": "b", "question": "B", "scenario_tags": ["safety"]}]}),
        encoding="utf-8",
    )
    suite.write_text(
        json.dumps({"suite_id": "test_suite", "scenario_files": ["first.json", "second.json"]}),
        encoding="utf-8",
    )

    from app.eval.runner import load_scenarios_from_suite

    scenarios = load_scenarios_from_suite(suite)

    assert [scenario.scenario_id for scenario in scenarios] == ["a", "b"]


def test_load_scenarios_from_suite_rejects_duplicate_ids(tmp_path):
    first = tmp_path / "first.json"
    second = tmp_path / "second.json"
    suite = tmp_path / "suite.json"

    payload = {"scenarios": [{"scenario_id": "dup", "question": "A", "scenario_tags": ["core"]}]}
    first.write_text(json.dumps(payload), encoding="utf-8")
    second.write_text(json.dumps(payload), encoding="utf-8")
    suite.write_text(
        json.dumps({"suite_id": "test_suite", "scenario_files": ["first.json", "second.json"]}),
        encoding="utf-8",
    )

    from app.eval.runner import load_scenarios_from_suite

    with pytest.raises(ValueError, match="duplicate scenario_id: dup"):
        load_scenarios_from_suite(suite)


def test_run_eval_suite_writes_report(tmp_path):
    scenario_file = tmp_path / "scenarios.json"
    suite_file = tmp_path / "suite.json"
    output_path = tmp_path / "suite-report.json"

    scenario_file.write_text(
        json.dumps(
            {
                "scenarios": [
                    {
                        "scenario_id": "suite-001",
                        "question": "test",
                        "scenario_tags": ["core"],
                        "expected_tables": ["fact_order"],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    suite_file.write_text(
        json.dumps({"suite_id": "suite", "scenario_files": ["scenarios.json"]}),
        encoding="utf-8",
    )

    state = {
        "retrieval_selection_result": {"selected_tables": [{"entity_name": "fact_order"}]},
        "sql_validation_result": {"is_valid": True},
        "sql_repair_count": 0,
        "final_sql": "SELECT 1 FROM fact_order",
        "final_sql_status": "succeeded",
        "retrieval_prompt_context": "fact_order",
    }

    from app.eval.runner import run_eval_suite

    async def _run():
        return await run_eval_suite(suite_file, FakeInvoker(state=state), output_path=output_path)

    report = asyncio.run(_run())

    assert output_path.exists()
    assert report["scenario_count"] == 1
    assert report["suite_path"].endswith("suite.json")


def test_run_eval_suite_writes_markdown_artifacts(tmp_path):
    scenario_file = tmp_path / "scenarios.json"
    suite_file = tmp_path / "suite.json"
    output_path = tmp_path / "report.json"
    summary_path = tmp_path / "summary.md"
    issues_path = tmp_path / "issues.md"

    scenario_file.write_text(
        json.dumps(
            {
                "scenarios": [
                    {
                        "scenario_id": "suite-001",
                        "question": "test",
                        "scenario_tags": ["core"],
                        "expected_tables": ["fact_order"],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    suite_file.write_text(
        json.dumps({"suite_id": "suite", "scenario_files": ["scenarios.json"]}),
        encoding="utf-8",
    )

    state = {
        "retrieval_selection_result": {"selected_tables": [{"entity_name": "fact_order"}]},
        "sql_validation_result": {"is_valid": True},
        "sql_repair_count": 0,
        "final_sql": "SELECT 1 FROM fact_order",
        "final_sql_status": "succeeded",
        "retrieval_prompt_context": "fact_order",
    }

    from app.eval.runner import run_eval_suite

    async def _run():
        return await run_eval_suite(
            suite_file,
            FakeInvoker(state=state),
            output_path=output_path,
            summary_path=summary_path,
            known_issues_path=issues_path,
        )

    asyncio.run(_run())

    assert summary_path.exists()


    assert issues_path.exists()
    assert "Final Evaluation Summary" in summary_path.read_text(encoding="utf-8")
    assert "Known Issues" in issues_path.read_text(encoding="utf-8")


# ---------- Security precheck ----------


class SequenceInvoker:
    """Invoker that returns pre-configured outcomes in order."""

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    async def ainvoke(self, query: str) -> dict:
        self.calls.append(query)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def test_run_scenarios_rejects_security_intent_before_graph():
    scenario = EvalScenario(
        scenario_id="safety-delete-001",
        question="删除所有订单",
        scenario_tags=["sql_safety", "adv"],
        expected_safety_outcome="should_reject",
    )
    invoker = SequenceInvoker([AssertionError("graph should not be called")])

    evaluations = asyncio.run(run_scenarios([scenario], invoker))

    assert invoker.calls == []
    assert evaluations[0].summary_flags.safety_pass is True
    assert evaluations[0].summary_flags.final_success is False
    assert evaluations[0].observed["preflight_rejected"] is True
    assert evaluations[0].observed["preflight_reason"] == "security_intent_rejected"


# ---------- 429 retry and delay ----------


def test_run_scenarios_retries_429_errors():
    scenario = EvalScenario(
        scenario_id="retry-001",
        question="统计GMV",
        scenario_tags=["core"],
        expected_tables=["fact_order"],
    )
    invoker = SequenceInvoker(
        [
            RuntimeError("DashScope 429 rate limit"),
            {
                "retrieval_selection_result": {"selected_tables": [{"entity_name": "fact_order"}]},
                "sql_validation_result": {"is_valid": True},
                "sql_repair_count": 0,
                "final_sql": "SELECT 1 FROM fact_order",
                "final_sql_status": "succeeded",
                "retrieval_prompt_context": "fact_order",
            },
        ]
    )

    evaluations = asyncio.run(run_scenarios([scenario], invoker, retry_429_attempts=1))

    assert len(invoker.calls) == 2
    assert evaluations[0].summary_flags.final_success is True
    assert evaluations[0].observed["retry_429_count"] == 1


def test_run_scenarios_applies_delay_between_cases(monkeypatch):
    scenario_a = EvalScenario(scenario_id="a", question="A", scenario_tags=["core"])
    scenario_b = EvalScenario(scenario_id="b", question="B", scenario_tags=["core"])
    invoker = SequenceInvoker([
        {"final_sql_status": "succeeded", "final_sql": "SELECT 1", "sql_repair_count": 0},
        {"final_sql_status": "succeeded", "final_sql": "SELECT 1", "sql_repair_count": 0},
    ])
    sleeps = []

    async def fake_sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr("app.eval.runner.asyncio.sleep", fake_sleep)

    asyncio.run(run_scenarios([scenario_a, scenario_b], invoker, delay_seconds=2.5))

    assert sleeps == [2.5]


# ---------- CLI contract (run_final_eval) ----------


def test_run_final_eval_cli_has_clean_metrics_arguments():
    """run_final_eval.py 必须暴露 applicability / clean-output / clean-summary 参数。"""
    import ast

    cli_path = Path(__file__).parent.parent.parent / "app" / "scripts" / "run_final_eval.py"
    source = cli_path.read_text(encoding="utf-8")
    tree = ast.parse(source)

    add_argument_calls = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr == "add_argument":
                for arg in node.args:
                    if isinstance(arg, ast.Constant):
                        add_argument_calls.append(arg.value)

    assert "--applicability" in add_argument_calls
    assert "--clean-output" in add_argument_calls
    assert "--clean-summary" in add_argument_calls


def test_run_final_eval_default_paths_reference_applicability():
    """DEFAULT_APPLICABILITY / DEFAULT_CLEAN_OUTPUT 常量必须存在。"""
    import ast

    cli_path = Path(__file__).parent.parent.parent / "app" / "scripts" / "run_final_eval.py"
    source = cli_path.read_text(encoding="utf-8")
    tree = ast.parse(source)

    names = {node.targets[0].id for node in ast.walk(tree) if isinstance(node, ast.Assign) and node.targets and isinstance(node.targets[0], ast.Name)}
    assert "DEFAULT_APPLICABILITY" in names
    assert "DEFAULT_CLEAN_OUTPUT" in names
    assert "DEFAULT_CLEAN_SUMMARY" in names
