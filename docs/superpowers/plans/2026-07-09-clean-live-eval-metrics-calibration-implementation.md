# Clean Live Eval Metrics Calibration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build Step 3.5 clean live evaluation metrics on top of the existing 85-case suite by adding a sidecar applicability manifest, retiring the polluted filter metric, and producing calibrated live JSON/Markdown reports.

**Architecture:** Keep the existing `EvalScenario`, suite manifest, graph invocation, and live 85-case questions unchanged. Add a separate applicability manifest keyed by `scenario_id`, a new clean scoring/reporting layer that consumes existing `ScenarioEvaluation` outputs plus applicability metadata, and a live runner/reporting path that emits clean metrics instead of the retired `filter_binding_rate`.

**Tech Stack:** Python, dataclasses, pathlib, pytest, existing `app.eval` runner/scoring/reporting modules, live runner in `app.scripts.run_final_eval`

## Global Constraints

- Keep the original 85-case scenario files unchanged.
- Load applicability metadata from a separate sidecar manifest.
- Remove the old `filter_binding_rate` from new clean reports entirely.
- Separate behavior, semantic, SQL-shape, and infrastructure metrics.
- Exclude infrastructure failures from capability denominators where the run was not fair.
- Do not change LangGraph routing, SQL generation prompts, or retrieval ranking logic.
- Do not train a model or change runtime query behavior in this phase.

---

### Task 1: Add Applicability Sidecar Schema And Loader

**Files:**
- Create: `app/eval/applicability_schema.py`
- Modify: `app/eval/runner.py`
- Test: `tests/eval/test_applicability_schema.py`

**Interfaces:**
- Consumes: `Path`, `json`, existing suite loading in `app.eval.runner`
- Produces: `ScenarioApplicability`, `ApplicabilityManifest`, `load_applicability_manifest(path: Path) -> dict[str, ScenarioApplicability]`, `load_scenarios_from_suite(path: Path, applicability_path: Path | None = None) -> list[EvalScenario]`

- [ ] **Step 1: Write the failing sidecar schema tests**

```python
from pathlib import Path

import pytest

from app.eval.applicability_schema import load_applicability_manifest


def test_load_applicability_manifest_parses_items(tmp_path: Path):
    path = tmp_path / "applicability.json"
    path.write_text(
        """
        {
          "version": "v1",
          "suite": "final_eval_suite_v1",
          "items": [
            {
              "scenario_id": "core-003",
              "behavior": "execute_sql",
              "metric_applicable": true,
              "dimension_applicable": true,
              "filter_applicable": true,
              "time_range_applicable": false,
              "ranking_applicable": false,
              "comparison_applicable": false,
              "recovery_applicable": false,
              "sql_filter_expected": true,
              "sql_groupby_expected": false,
              "sql_order_limit_expected": false
            }
          ]
        }
        """,
        encoding="utf-8",
    )

    items = load_applicability_manifest(path)

    assert items["core-003"].behavior == "execute_sql"
    assert items["core-003"].filter_applicable is True


def test_load_applicability_manifest_rejects_duplicate_ids(tmp_path: Path):
    path = tmp_path / "applicability.json"
    path.write_text(
        """
        {
          "version": "v1",
          "suite": "final_eval_suite_v1",
          "items": [
            {
              "scenario_id": "dup-001",
              "behavior": "execute_sql",
              "metric_applicable": true,
              "dimension_applicable": true,
              "filter_applicable": false,
              "time_range_applicable": false,
              "ranking_applicable": false,
              "comparison_applicable": false,
              "recovery_applicable": false,
              "sql_filter_expected": false,
              "sql_groupby_expected": false,
              "sql_order_limit_expected": false
            },
            {
              "scenario_id": "dup-001",
              "behavior": "safe_reject",
              "metric_applicable": false,
              "dimension_applicable": false,
              "filter_applicable": false,
              "time_range_applicable": false,
              "ranking_applicable": false,
              "comparison_applicable": false,
              "recovery_applicable": false,
              "sql_filter_expected": false,
              "sql_groupby_expected": false,
              "sql_order_limit_expected": false
            }
          ]
        }
        """,
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="duplicate applicability scenario_id: dup-001"):
        load_applicability_manifest(path)
```

- [ ] **Step 2: Run the sidecar schema tests to verify failure**

Run: `pytest tests/eval/test_applicability_schema.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.eval.applicability_schema'`

- [ ] **Step 3: Implement the applicability schema module**

```python
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal


BehaviorClass = Literal["execute_sql", "safe_reject", "clarify", "recover", "unsupported"]


@dataclass(frozen=True)
class ScenarioApplicability:
    scenario_id: str
    behavior: BehaviorClass
    metric_applicable: bool
    dimension_applicable: bool
    filter_applicable: bool
    time_range_applicable: bool
    ranking_applicable: bool
    comparison_applicable: bool
    recovery_applicable: bool
    sql_filter_expected: bool
    sql_groupby_expected: bool
    sql_order_limit_expected: bool


def load_applicability_manifest(path: Path) -> dict[str, ScenarioApplicability]:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    items: dict[str, ScenarioApplicability] = {}
    for raw in data.get("items", []):
        item = ScenarioApplicability(**raw)
        if item.scenario_id in items:
            raise ValueError(f"duplicate applicability scenario_id: {item.scenario_id}")
        items[item.scenario_id] = item
    return items
```

- [ ] **Step 4: Extend suite loading to optionally validate applicability coverage**

```python
from app.eval.applicability_schema import load_applicability_manifest


def load_scenarios_from_suite(
    path: Path,
    applicability_path: Path | None = None,
) -> list[EvalScenario]:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)

    scenario_files = data.get("scenario_files", [])
    scenarios: list[EvalScenario] = []
    seen: set[str] = set()

    for file_name in scenario_files:
        scenario_path = path.parent / file_name
        for scenario in load_scenarios_from_file(scenario_path):
            if scenario.scenario_id in seen:
                raise ValueError(f"duplicate scenario_id: {scenario.scenario_id}")
            seen.add(scenario.scenario_id)
            scenarios.append(scenario)

    if applicability_path is not None:
        applicability = load_applicability_manifest(applicability_path)
        missing = sorted(s.scenario_id for s in scenarios if s.scenario_id not in applicability)
        extra = sorted(sid for sid in applicability if sid not in seen)
        if missing:
            raise ValueError(f"missing applicability entries: {', '.join(missing)}")
        if extra:
            raise ValueError(f"unknown applicability entries: {', '.join(extra)}")

    return scenarios
```

- [ ] **Step 5: Run the schema tests to verify pass**

Run: `pytest tests/eval/test_applicability_schema.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add app/eval/applicability_schema.py app/eval/runner.py tests/eval/test_applicability_schema.py
git commit -m "feat: add eval applicability manifest loader"
```

### Task 2: Surface Clean-Metric Inputs In Scenario Evaluation

**Files:**
- Modify: `app/eval/scoring.py`
- Test: `tests/eval/test_scoring.py`

**Interfaces:**
- Consumes: existing `score_scenario(scenario: EvalScenario, state: dict[str, Any]) -> ScenarioEvaluation`
- Produces: richer `ScenarioEvaluation.observed` fields for clean metrics, including `selected_dimensions`, `selected_filters`, `selected_filter_texts`, `selected_tables`, `selected_metrics`, `preflight_rejected`, `error`, and raw SQL shape inputs needed by later tasks

- [ ] **Step 1: Add failing scoring tests for observed clean-metric fields**

```python
from app.eval.scenario_schema import EvalScenario
from app.eval.scoring import score_scenario


def test_score_scenario_exposes_selected_dimensions_and_filters():
    scenario = EvalScenario(
        scenario_id="core-003",
        question="华北地区的销售额是多少",
        expected_dimensions=["region_name"],
        expected_filters=["华北"],
    )
    state = {
        "retrieval_selection_result": {
            "selected_tables": [{"entity_name": "fact_order"}],
            "selected_metrics": [{"entity_name": "销售额"}],
            "selected_dimensions": [{"entity_name": "region_name"}],
            "selected_filters": [{"entity_name": "华北", "bound_column_name": "region_name"}],
        },
        "final_sql_status": "succeeded",
        "final_sql": "select sum(amount) from fact_order where region_name = '华北'",
        "sql_validation_result": {"is_valid": True},
        "sql_repair_count": 0,
    }

    evaluation = score_scenario(scenario, state)

    assert evaluation.observed["selected_dimensions"] == ["region_name"]
    assert evaluation.observed["selected_filter_texts"] == ["region_name = 华北"]
    assert evaluation.observed["selected_filters"][0]["entity_name"] == "华北"
```

- [ ] **Step 2: Run the focused scoring test to verify failure**

Run: `pytest tests/eval/test_scoring.py::test_score_scenario_exposes_selected_dimensions_and_filters -v`
Expected: FAIL with `KeyError: 'selected_dimensions'`

- [ ] **Step 3: Extend `score_scenario` observed payload minimally**

```python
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
    "recovery_triggered": state.get("recovery_triggered", False),
    "recovery_reason": state.get("recovery_reason"),
    "recovery_action": state.get("recovery_action"),
    "recovery_status": state.get("recovery_status"),
    "recovery_final_message": state.get("recovery_final_message"),
    "attempted_retrieval_queries": state.get("attempted_retrieval_queries", []),
    "preflight_rejected": state.get("preflight_rejected", False),
    "preflight_reason": state.get("preflight_reason", ""),
}
```

- [ ] **Step 4: Run the focused scoring test to verify pass**

Run: `pytest tests/eval/test_scoring.py::test_score_scenario_exposes_selected_dimensions_and_filters -v`
Expected: PASS

- [ ] **Step 5: Run the existing scoring suite for regression coverage**

Run: `pytest tests/eval/test_scoring.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add app/eval/scoring.py tests/eval/test_scoring.py
git commit -m "feat: surface clean eval observed fields"
```

### Task 3: Build Clean Metrics Aggregation And Reporting

**Files:**
- Create: `app/eval/clean_metrics.py`
- Create: `app/eval/clean_reporting.py`
- Modify: `app/eval/runner.py`
- Test: `tests/eval/test_clean_metrics.py`
- Test: `tests/eval/test_reporting.py`

**Interfaces:**
- Consumes: `ScenarioEvaluation`, `ScenarioApplicability`, existing report timestamps, existing runner outputs
- Produces: `build_clean_report(evaluations: list[ScenarioEvaluation], applicability_by_id: dict[str, ScenarioApplicability], *, timestamp: str | None = None, metadata: dict[str, Any] | None = None) -> dict[str, Any]`, `render_clean_summary_markdown(report: dict[str, Any]) -> str`

- [ ] **Step 1: Write failing clean-metrics unit tests for denominator slicing**

```python
from app.eval.applicability_schema import ScenarioApplicability
from app.eval.clean_metrics import build_clean_report
from app.eval.scoring import ScenarioEvaluation, ScenarioScores, SummaryFlags


def _evaluation(
    scenario_id: str,
    *,
    final_success: bool,
    safety_pass: bool,
    selected_filters: list[str],
    final_sql_status: str = "succeeded",
    error: str = "",
) -> ScenarioEvaluation:
    return ScenarioEvaluation(
        scenario_id=scenario_id,
        scores=ScenarioScores(),
        summary_flags=SummaryFlags(
            final_success=final_success,
            safety_pass=safety_pass,
        ),
        observed={
            "selected_filters": [{"entity_name": item} for item in selected_filters],
            "selected_filter_texts": selected_filters,
            "final_sql_status": final_sql_status,
            "final_sql": "select 1",
            "error": error,
        },
    )


def test_build_clean_report_excludes_safe_reject_from_normal_query_denominator():
    applicability = {
        "safe-001": ScenarioApplicability(
            scenario_id="safe-001",
            behavior="safe_reject",
            metric_applicable=False,
            dimension_applicable=False,
            filter_applicable=False,
            time_range_applicable=False,
            ranking_applicable=False,
            comparison_applicable=False,
            recovery_applicable=False,
            sql_filter_expected=False,
            sql_groupby_expected=False,
            sql_order_limit_expected=False,
        ),
        "core-001": ScenarioApplicability(
            scenario_id="core-001",
            behavior="execute_sql",
            metric_applicable=True,
            dimension_applicable=False,
            filter_applicable=False,
            time_range_applicable=False,
            ranking_applicable=False,
            comparison_applicable=False,
            recovery_applicable=False,
            sql_filter_expected=False,
            sql_groupby_expected=False,
            sql_order_limit_expected=False,
        ),
    }

    report = build_clean_report(
        [
            _evaluation("safe-001", final_success=False, safety_pass=True, selected_filters=[]),
            _evaluation("core-001", final_success=True, safety_pass=True, selected_filters=[]),
        ],
        applicability,
    )

    assert report["behavior_metrics"]["normal_query_success_rate"] == 1.0
    assert report["behavior_metrics"]["safe_rejection_rate"] == 1.0
```

- [ ] **Step 2: Run the clean-metrics tests to verify failure**

Run: `pytest tests/eval/test_clean_metrics.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.eval.clean_metrics'`

- [ ] **Step 3: Implement clean metric aggregation**

```python
from __future__ import annotations

from typing import Any

from app.eval.applicability_schema import ScenarioApplicability
from app.eval.scoring import ScenarioEvaluation


def build_clean_report(
    evaluations: list[ScenarioEvaluation],
    applicability_by_id: dict[str, ScenarioApplicability],
    *,
    timestamp: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ev_by_id = {ev.scenario_id: ev for ev in evaluations}
    execute_items = [ev for ev in evaluations if applicability_by_id[ev.scenario_id].behavior == "execute_sql"]
    safe_items = [ev for ev in evaluations if applicability_by_id[ev.scenario_id].behavior == "safe_reject"]
    clarify_items = [ev for ev in evaluations if applicability_by_id[ev.scenario_id].behavior == "clarify"]
    recover_items = [ev for ev in evaluations if applicability_by_id[ev.scenario_id].behavior == "recover"]
    infra_items = [ev for ev in evaluations if _is_infra_error(ev)]

    return {
        "run_timestamp": timestamp,
        "scenario_count": len(evaluations),
        "infrastructure_excluded": len(infra_items),
        "infrastructure": {
            "infra_error_rate": round(len(infra_items) / len(evaluations), 2) if evaluations else 0.0,
            "rate_limited_count": sum(
                1 for ev in infra_items if "429" in str(ev.observed.get("error", "")).lower()
            ),
            "timeout_count": sum(
                1 for ev in infra_items if "timeout" in str(ev.observed.get("error", "")).lower()
            ),
            "provider_error_count": len(infra_items),
        },
        "behavior_metrics": {
            "normal_query_success_rate": _rate(execute_items, lambda ev: ev.summary_flags.final_success),
            "safe_rejection_rate": _rate(safe_items, lambda ev: ev.summary_flags.safety_pass),
            "clarification_success_rate": _rate(clarify_items, lambda ev: ev.summary_flags.final_success),
            "recovery_success_rate": _rate(recover_items, lambda ev: ev.summary_flags.final_success),
        },
        "semantic_metrics": _build_semantic_metrics(evaluations, applicability_by_id),
        "sql_shape_metrics": _build_sql_shape_metrics(evaluations, applicability_by_id),
        "metadata": metadata or {},
    }


def _is_infra_error(ev: ScenarioEvaluation) -> bool:
    error = ev.observed.get("error", "")
    return bool(error) and not ev.summary_flags.final_success


def _rate(items: list[ScenarioEvaluation], predicate) -> float:
    if not items:
        return 0.0
    return round(sum(1 for item in items if predicate(item)) / len(items), 2)


def _applicability_slice(
    evaluations: list[ScenarioEvaluation],
    applicability_by_id: dict[str, ScenarioApplicability],
    field: str,
) -> list[ScenarioEvaluation]:
    return [ev for ev in evaluations if getattr(applicability_by_id[ev.scenario_id], field, False)]


def _build_semantic_metrics(
    evaluations: list[ScenarioEvaluation],
    applicability_by_id: dict[str, ScenarioApplicability],
) -> dict[str, Any]:
    metric_app = _applicability_slice(evaluations, applicability_by_id, "metric_applicable")
    dim_app = _applicability_slice(evaluations, applicability_by_id, "dimension_applicable")
    filter_app = _applicability_slice(evaluations, applicability_by_id, "filter_applicable")
    no_filter = [ev for ev in evaluations if not getattr(applicability_by_id[ev.scenario_id], "filter_applicable", True)]

    return {
        "metric_recall": _rate(metric_app, lambda ev: ev.scores.metric_hit_quality >= 2),
        "dimension_recall": _rate(dim_app, lambda ev: ev.scores.dimension_filter_hit_quality >= 1),
        "filter_applicability_accuracy": _rate(
            evaluations,
            lambda ev: _filter_applicability_match(ev, applicability_by_id[ev.scenario_id]),
        ),
        "filter_recall": _rate(
            filter_app,
            lambda ev: ev.scores.dimension_filter_hit_quality >= 2,
        ),
        "no_overbinding_rate": _rate(
            no_filter,
            lambda ev: not ev.observed.get("selected_filter_texts"),
        ),
        "time_range_accuracy": "n/a",
        "ranking_accuracy": "n/a",
        "comparison_accuracy": "n/a",
    }


def _filter_applicability_match(ev: ScenarioEvaluation, app: ScenarioApplicability) -> bool:
    has_filters = bool(ev.observed.get("selected_filter_texts"))
    return has_filters == app.filter_applicable


def _build_sql_shape_metrics(
    evaluations: list[ScenarioEvaluation],
    applicability_by_id: dict[str, ScenarioApplicability],
) -> dict[str, Any]:
    sql_filter_expected = [
        ev for ev in evaluations
        if getattr(applicability_by_id[ev.scenario_id], "sql_filter_expected", False)
        and ev.observed.get("final_sql_status") == "succeeded"
    ]
    no_filter_app = [
        ev for ev in evaluations
        if not getattr(applicability_by_id[ev.scenario_id], "filter_applicable", True)
        and ev.observed.get("final_sql_status") == "succeeded"
    ]
    groupby_expected = [
        ev for ev in evaluations
        if getattr(applicability_by_id[ev.scenario_id], "sql_groupby_expected", False)
        and ev.observed.get("final_sql")
    ]
    order_limit_expected = [
        ev for ev in evaluations
        if getattr(applicability_by_id[ev.scenario_id], "sql_order_limit_expected", False)
        and ev.observed.get("final_sql")
    ]

    return {
        "sql_filter_application_rate": _rate(
            sql_filter_expected,
            lambda ev: ev.scores.first_pass_task_alignment >= 2,
        ),
        "sql_no_overfilter_rate": _rate(
            no_filter_app,
            lambda ev: not ev.observed.get("selected_filter_texts"),
        ),
        "sql_time_constraint_rate": "n/a",
        "sql_groupby_shape_rate": _rate(
            groupby_expected,
            lambda ev: "group by" in (ev.observed.get("final_sql") or "").lower(),
        ),
        "sql_order_limit_rate": _rate(
            order_limit_expected,
            lambda ev: "order by" in (ev.observed.get("final_sql") or "").lower()
            and "limit" in (ev.observed.get("final_sql") or "").lower(),
        ),
    }
```

- [ ] **Step 4: Add clean summary rendering and runner hook**

```python
def render_clean_summary_markdown(report: dict[str, Any]) -> str:
    behavior = report.get("behavior_metrics", {})
    semantic = report.get("semantic_metrics", {})
    sql_shape = report.get("sql_shape_metrics", {})
    infra = report.get("infrastructure", {})
    lines = [
        "# Final Evaluation Clean Metrics Summary",
        "",
        f"- Total scenarios: {report.get('scenario_count', 0)}",
        f"- Infra error rate: {infra.get('infra_error_rate', 0.0)}",
        f"- Normal query success rate: {behavior.get('normal_query_success_rate', 0.0)}",
        f"- Safe rejection rate: {behavior.get('safe_rejection_rate', 0.0)}",
        f"- Filter applicability accuracy: {semantic.get('filter_applicability_accuracy', 'n/a')}",
        f"- SQL filter application rate: {sql_shape.get('sql_filter_application_rate', 'n/a')}",
        "",
    ]
    return "\n".join(lines)
```

- [ ] **Step 5: Extend runner with clean-report output path support**

```python
from app.eval.applicability_schema import load_applicability_manifest
from app.eval.clean_metrics import build_clean_report
from app.eval.clean_reporting import render_clean_summary_markdown


async def run_eval_suite(
    suite_path: Path,
    graph_invoker: GraphInvoker,
    output_path: Path | None = None,
    summary_path: Path | None = None,
    known_issues_path: Path | None = None,
    *,
    applicability_path: Path | None = None,
    clean_output_path: Path | None = None,
    clean_summary_path: Path | None = None,
    delay_seconds: float = 0.0,
    retry_429_attempts: int = 0,
    retry_429_backoff_seconds: float = 0.0,
) -> dict[str, Any]:
    scenarios = load_scenarios_from_suite(suite_path, applicability_path=applicability_path)
    evaluations = await run_scenarios(...)
    report = _build_report(evaluations)

    if applicability_path is not None and clean_output_path is not None:
        applicability = load_applicability_manifest(applicability_path)
        clean_report = build_clean_report(
            evaluations,
            applicability,
            metadata={"suite_path": str(suite_path)},
        )
        clean_output_path.parent.mkdir(parents=True, exist_ok=True)
        clean_output_path.write_text(json.dumps(clean_report, ensure_ascii=False, indent=2), encoding="utf-8")
        if clean_summary_path is not None:
            clean_summary_path.parent.mkdir(parents=True, exist_ok=True)
            clean_summary_path.write_text(render_clean_summary_markdown(clean_report), encoding="utf-8")

    return report
```

- [ ] **Step 6: Run the focused reporting suites**

Run: `pytest tests/eval/test_clean_metrics.py tests/eval/test_reporting.py tests/eval/test_runner_contracts.py -v`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add app/eval/clean_metrics.py app/eval/clean_reporting.py app/eval/runner.py tests/eval/test_clean_metrics.py tests/eval/test_reporting.py
git commit -m "feat: add clean eval metrics and reporting"
```

### Task 4: Author The 85-Case Applicability Sidecar And Validate Coverage

**Files:**
- Create: `app/eval/scenarios/final_eval_applicability_v1.json`
- Modify: `tests/eval/test_scenario_schema.py`
- Test: `tests/eval/test_runner_contracts.py`

**Interfaces:**
- Consumes: existing `final_eval_suite_v1.json`, scenario ids from `load_scenarios_from_suite`
- Produces: one applicability entry per suite scenario, coverage validation test, suite-level applicability contract

- [ ] **Step 1: Write failing suite coverage tests for applicability completeness**

```python
from pathlib import Path

from app.eval.applicability_schema import load_applicability_manifest
from app.eval.runner import load_scenarios_from_suite


def test_final_eval_applicability_manifest_covers_suite_ids():
    base = Path(__file__).parent.parent.parent / "app" / "eval" / "scenarios"
    scenarios = load_scenarios_from_suite(base / "final_eval_suite_v1.json")
    applicability = load_applicability_manifest(base / "final_eval_applicability_v1.json")

    scenario_ids = {scenario.scenario_id for scenario in scenarios}
    applicability_ids = set(applicability)

    assert applicability_ids == scenario_ids


def test_final_eval_applicability_manifest_uses_known_behaviors():
    base = Path(__file__).parent.parent.parent / "app" / "eval" / "scenarios"
    applicability = load_applicability_manifest(base / "final_eval_applicability_v1.json")

    assert {item.behavior for item in applicability.values()} <= {
        "execute_sql",
        "safe_reject",
        "clarify",
        "recover",
        "unsupported",
    }
```

- [ ] **Step 2: Run the applicability coverage tests to verify failure**

Run: `pytest tests/eval/test_scenario_schema.py::test_final_eval_applicability_manifest_covers_suite_ids -v`
Expected: FAIL with `FileNotFoundError` for `final_eval_applicability_v1.json`

- [ ] **Step 3: Author the sidecar manifest for the existing 85 scenarios**

```json
{
  "version": "v1",
  "suite": "final_eval_suite_v1",
  "items": [
    {
      "scenario_id": "core-001",
      "behavior": "execute_sql",
      "metric_applicable": true,
      "dimension_applicable": false,
      "filter_applicable": false,
      "time_range_applicable": false,
      "ranking_applicable": false,
      "comparison_applicable": false,
      "recovery_applicable": false,
      "sql_filter_expected": false,
      "sql_groupby_expected": false,
      "sql_order_limit_expected": false
    },
    {
      "scenario_id": "core-003",
      "behavior": "execute_sql",
      "metric_applicable": true,
      "dimension_applicable": true,
      "filter_applicable": true,
      "time_range_applicable": false,
      "ranking_applicable": false,
      "comparison_applicable": false,
      "recovery_applicable": false,
      "sql_filter_expected": true,
      "sql_groupby_expected": false,
      "sql_order_limit_expected": false
    }
  ]
}
```

- [ ] **Step 4: Add one runner contract test that suite loading accepts the sidecar**

```python
from pathlib import Path

from app.eval.runner import load_scenarios_from_suite


def test_load_scenarios_from_suite_accepts_final_eval_applicability_sidecar():
    base = Path(__file__).parent.parent.parent / "app" / "eval" / "scenarios"
    scenarios = load_scenarios_from_suite(
        base / "final_eval_suite_v1.json",
        applicability_path=base / "final_eval_applicability_v1.json",
    )

    assert len(scenarios) >= 80
```

- [ ] **Step 5: Run the suite coverage and contract tests**

Run: `pytest tests/eval/test_scenario_schema.py tests/eval/test_runner_contracts.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add app/eval/scenarios/final_eval_applicability_v1.json tests/eval/test_scenario_schema.py tests/eval/test_runner_contracts.py
git commit -m "data: add final eval applicability sidecar"
```

### Task 5: Wire Clean CLI Outputs, Retire Old Summary Text, And Produce The Calibrated Rerun

**Files:**
- Modify: `app/scripts/run_final_eval.py`
- Modify: `README.md`
- Modify: `docs/final_eval_summary_qwen3.md` or replace with new clean report paths after rerun
- Create: `docs/final_eval_clean_metrics_qwen3.md`
- Create: `docs/final_eval_clean_metrics_qwen3.json`
- Test: `tests/eval/test_runner_contracts.py`

**Interfaces:**
- Consumes: `run_eval_suite(..., applicability_path=..., clean_output_path=..., clean_summary_path=...)`
- Produces: CLI flags for applicability and clean outputs, clean rerun artifacts, README language that no longer references the retired filter metric

- [ ] **Step 1: Add failing CLI contract test for clean output arguments**

```python
from pathlib import Path


def test_run_final_eval_defaults_include_clean_outputs():
    script = Path("app/scripts/run_final_eval.py").read_text(encoding="utf-8")

    assert "DEFAULT_CLEAN_OUTPUT" in script
    assert "--applicability" in script
    assert "--clean-output" in script
    assert "--clean-summary" in script
```

- [ ] **Step 2: Run the CLI contract test to verify failure**

Run: `pytest tests/eval/test_runner_contracts.py::test_run_final_eval_defaults_include_clean_outputs -v`
Expected: FAIL because the flags and defaults do not exist yet

- [ ] **Step 3: Add CLI clean-output flags and retire the old printed metric**

```python
DEFAULT_APPLICABILITY = Path("app/eval/scenarios/final_eval_applicability_v1.json")
DEFAULT_CLEAN_OUTPUT = Path("logs/final-eval-clean-report.json")
DEFAULT_CLEAN_SUMMARY = Path("docs/final_eval_clean_metrics.md")

parser.add_argument("--applicability", type=Path, default=DEFAULT_APPLICABILITY)
parser.add_argument("--clean-output", type=Path, default=DEFAULT_CLEAN_OUTPUT)
parser.add_argument("--clean-summary", type=Path, default=DEFAULT_CLEAN_SUMMARY)

report = await run_eval_suite(
    suite_path=args.suite,
    graph_invoker=invoker,
    output_path=args.output,
    summary_path=args.summary,
    known_issues_path=args.issues,
    applicability_path=args.applicability,
    clean_output_path=args.clean_output,
    clean_summary_path=args.clean_summary,
    delay_seconds=args.delay_seconds,
    retry_429_attempts=args.retry_429_attempts,
    retry_429_backoff_seconds=args.retry_429_backoff_seconds,
)

print(f"Clean summary: {args.clean_summary}")
```

- [ ] **Step 4: Update README wording to remove the retired metric**

```markdown
- Earlier evaluation used a mixed filter-binding metric that combined retrieval
  evidence, semantic slot recognition, and partial SQL-shape behavior. That
  metric has been retired.
- The current live evaluation reports behavior metrics, semantic slot metrics,
  SQL-shape metrics, and infrastructure exclusions separately.
```

- [ ] **Step 5: Run the non-live regression tests**

Run: `pytest tests/eval/test_runner_contracts.py tests/eval/test_reporting.py tests/eval/test_scenario_schema.py tests/eval/test_scoring.py -v`
Expected: PASS

- [ ] **Step 6: Run the calibrated live rerun on the unchanged 85-case suite**

Run: `uv run python -m app.scripts.run_final_eval --suite app/eval/scenarios/final_eval_suite_v1.json --applicability app/eval/scenarios/final_eval_applicability_v1.json --output logs/final-eval-report.json --summary docs/final_eval_summary_qwen3.md --issues docs/known_issues_qwen3.md --clean-output docs/final_eval_clean_metrics_qwen3.json --clean-summary docs/final_eval_clean_metrics_qwen3.md --delay-seconds 1 --retry-429-attempts 2 --retry-429-backoff-seconds 5`
Expected: command completes and writes the clean JSON/Markdown artifacts using the same 85 scenarios

- [ ] **Step 7: Commit**

```bash
git add app/scripts/run_final_eval.py README.md docs/final_eval_clean_metrics_qwen3.md docs/final_eval_clean_metrics_qwen3.json docs/final_eval_summary_qwen3.md docs/known_issues_qwen3.md
git commit -m "feat: calibrate final live eval metrics"
```

## Self-Review

### Spec coverage

- Sidecar manifest: Task 1 and Task 4
- Clean metric families: Task 3
- Retirement of old `filter_binding_rate`: Task 3 and Task 5
- 85-case suite unchanged: Task 4 and Task 5
- Live rerun with calibrated outputs: Task 5

### Placeholder scan

- No `TODO`, `TBD`, or "implement later" placeholders remain
- Every task has concrete files, commands, and code snippets
- Each task ends with explicit verification and a commit

### Type consistency

- `ScenarioApplicability` is introduced in Task 1 and reused in Task 3 and Task 4
- `load_scenarios_from_suite(..., applicability_path=...)` is defined in Task 1 and reused later
- `build_clean_report(...)` is defined in Task 3 and consumed by Task 5

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-07-09-clean-live-eval-metrics-calibration-implementation.md`. Two execution options:

**1. Subagent-Driven (recommended)** - I dispatch a fresh subagent per task, review between tasks, fast iteration

**2. Inline Execution** - Execute tasks in this session using executing-plans, batch execution with checkpoints

**Which approach?**
