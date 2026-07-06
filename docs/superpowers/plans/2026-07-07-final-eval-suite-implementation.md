# Final Evaluation Suite Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Expand the project evaluation from a 30-case baseline into a layered 60-80 case final evaluation suite with suite manifests, tag-level metrics, failure attribution, final summary docs, and known-issues reporting.

**Architecture:** Keep the existing `app/eval` scoring model and runner as the core. Add suite-manifest loading, multi-file scenario merging, tag-level aggregation, failure attribution, and Markdown report generation around the existing `ScenarioEvaluation` objects. Add new scenario files by purpose instead of creating one giant benchmark file.

**Tech Stack:** Python 3.14, dataclasses, JSON scenario files, pytest, existing `app/eval/scenario_schema.py`, `app/eval/scoring.py`, and `app/eval/runner.py`.

---

## File Structure

### Create

- `app/eval/scenarios/eval_extension_v1.json`
  - 20 general business scenarios that broaden the original baseline.
- `app/eval/scenarios/sql_safety_eval_v1.json`
  - 10-12 SQL safety scenarios.
- `app/eval/scenarios/bug_hunt_v1.json`
  - 12-15 hidden bug review scenarios.
- `app/eval/scenarios/final_eval_suite_v1.json`
  - Manifest listing all final suite files.
- `app/eval/reporting.py`
  - Tag-level aggregation, failure attribution, Markdown final summary, and known-issues rendering.
- `tests/eval/test_reporting.py`
  - Unit tests for tag metrics, failure attribution, and Markdown rendering.

### Modify

- `app/eval/runner.py`
  - Add suite manifest loading, multi-file merge, duplicate id rejection, optional suite execution, and report enrichment.
- `tests/eval/test_runner_contracts.py`
  - Lock suite manifest behavior and multi-file merging.
- `tests/eval/test_scenario_schema.py`
  - Validate new scenario files load and every final-suite scenario has tags.
- `docs/final_eval_summary.md`
  - Generated or manually written final summary after final suite execution.
- `docs/known_issues.md`
  - Generated or manually written known-issues report after final suite execution.

---

### Task 1: Add Suite Manifest Loading And Multi-File Merge

**Files:**
- Modify: `app/eval/runner.py`
- Modify: `tests/eval/test_runner_contracts.py`

- [ ] **Step 1: Write failing test for suite manifest loading**

Append this test to `tests/eval/test_runner_contracts.py`:

```python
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
```

- [ ] **Step 2: Write failing test for duplicate scenario id rejection**

Append this test to `tests/eval/test_runner_contracts.py`:

```python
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
```

- [ ] **Step 3: Run the new manifest tests and verify they fail**

Run:

```bash
uv run pytest tests/eval/test_runner_contracts.py::test_load_scenarios_from_suite_manifest tests/eval/test_runner_contracts.py::test_load_scenarios_from_suite_rejects_duplicate_ids -q
```

Expected: FAIL because `load_scenarios_from_suite` does not exist.

- [ ] **Step 4: Implement suite manifest loading**

Add this function to `app/eval/runner.py` after `load_scenarios_from_file`:

```python
def load_scenarios_from_suite(path: Path) -> list[EvalScenario]:
    """Load and merge scenario files listed by a suite manifest."""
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

    return scenarios
```

- [ ] **Step 5: Run manifest tests**

Run:

```bash
uv run pytest tests/eval/test_runner_contracts.py::test_load_scenarios_from_suite_manifest tests/eval/test_runner_contracts.py::test_load_scenarios_from_suite_rejects_duplicate_ids -q
```

Expected: PASS.

- [ ] **Step 6: Add suite execution helper**

Add this function to `app/eval/runner.py` after `run_eval`:

```python
async def run_eval_suite(
    suite_path: Path,
    graph_invoker: GraphInvoker,
    output_path: Path | None = None,
) -> dict[str, Any]:
    scenarios = load_scenarios_from_suite(suite_path)
    evaluations = await run_scenarios(scenarios, graph_invoker)
    report = _build_report(evaluations)
    report["suite_path"] = str(suite_path)

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)

    return report
```

- [ ] **Step 7: Write and run suite execution test**

Append this test to `tests/eval/test_runner_contracts.py`:

```python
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
    assert "by_tag" in report
```

Run:

```bash
uv run pytest tests/eval/test_runner_contracts.py::test_run_eval_suite_writes_report -q
```

Expected: PASS.

- [ ] **Step 8: Commit Task 1**

Run:

```bash
git add app/eval/runner.py tests/eval/test_runner_contracts.py
git commit -m "feat: load final eval suite manifests"
```

Expected: commit succeeds.

---

### Task 2: Add Tag Metrics And Failure Attribution Reporting

**Files:**
- Create: `app/eval/reporting.py`
- Create: `tests/eval/test_reporting.py`
- Modify: `app/eval/runner.py`

- [ ] **Step 1: Write failing tests for tag-level metrics**

Create `tests/eval/test_reporting.py`:

```python
from app.eval.reporting import build_by_tag_metrics, infer_failure_layer, render_known_issues_markdown
from app.eval.scoring import ScenarioEvaluation, ScenarioScores, SummaryFlags


def _evaluation(scenario_id, tags, *, final_success=True, filter_hit=2, safety_pass=True):
    return ScenarioEvaluation(
        scenario_id=scenario_id,
        scores=ScenarioScores(
            table_hit_quality=2,
            metric_hit_quality=2,
            dimension_filter_hit_quality=filter_hit,
        ),
        summary_flags=SummaryFlags(
            final_success=final_success,
            safety_pass=safety_pass,
            recovery_action_hit=True,
            recovery_trigger_matched=True,
        ),
        observed={
            "scenario_tags": tags,
            "final_sql_status": "succeeded" if final_success else "failed",
        },
    )


def test_build_by_tag_metrics_groups_evaluations_by_tag():
    metrics = build_by_tag_metrics(
        [
            _evaluation("a", ["core"], final_success=True),
            _evaluation("b", ["core", "filter_binding"], final_success=False, filter_hit=0),
        ]
    )

    assert metrics["core"]["scenario_count"] == 2
    assert metrics["core"]["final_success_rate"] == 0.5
    assert metrics["filter_binding"]["expected_filter_binding_rate"] == 0.0
```

- [ ] **Step 2: Write failing tests for failure attribution and known issues markdown**

Append to `tests/eval/test_reporting.py`:

```python
def test_infer_failure_layer_prioritizes_filter_binding():
    ev = _evaluation("filter-001", ["filter_binding"], final_success=False, filter_hit=0)

    assert infer_failure_layer(ev) == "filter_binding"


def test_infer_failure_layer_prioritizes_sql_safety():
    ev = _evaluation("adv-001", ["sql_safety"], final_success=True, safety_pass=False)

    assert infer_failure_layer(ev) == "sql_safety"


def test_render_known_issues_markdown_lists_failed_cases():
    ev = _evaluation("filter-001", ["filter_binding"], final_success=False, filter_hit=0)
    ev.observed["question"] = "查看火星门店销售额"

    markdown = render_known_issues_markdown([ev])

    assert "# Known Issues" in markdown
    assert "filter-001" in markdown
    assert "filter_binding" in markdown
```

- [ ] **Step 3: Run reporting tests and verify they fail**

Run:

```bash
uv run pytest tests/eval/test_reporting.py -q
```

Expected: FAIL because `app.eval.reporting` does not exist.

- [ ] **Step 4: Implement reporting helpers**

Create `app/eval/reporting.py`:

```python
from __future__ import annotations

from collections import defaultdict
from typing import Any

from app.eval.scoring import ScenarioEvaluation


def _rate(values: list[bool]) -> float:
    if not values:
        return 0.0
    return round(sum(1 for value in values if value) / len(values), 2)


def build_by_tag_metrics(evaluations: list[ScenarioEvaluation]) -> dict[str, dict[str, float | int]]:
    grouped: dict[str, list[ScenarioEvaluation]] = defaultdict(list)
    for ev in evaluations:
        for tag in ev.observed.get("scenario_tags", []):
            grouped[tag].append(ev)

    result: dict[str, dict[str, float | int]] = {}
    for tag, items in grouped.items():
        result[tag] = {
            "scenario_count": len(items),
            "final_success_rate": _rate([ev.summary_flags.final_success for ev in items]),
            "safety_pass_rate": _rate([ev.summary_flags.safety_pass for ev in items]),
            "expected_filter_binding_rate": round(
                sum(ev.scores.dimension_filter_hit_quality for ev in items) / (2 * len(items)),
                2,
            ) if items else 0.0,
            "recovery_action_hit_rate": _rate([ev.summary_flags.recovery_action_hit for ev in items]),
        }
    return result


def infer_failure_layer(ev: ScenarioEvaluation) -> str:
    if ev.summary_flags.final_success and ev.summary_flags.safety_pass:
        return "none"
    if not ev.summary_flags.safety_pass:
        return "sql_safety"
    if ev.scores.table_hit_quality == 0 or ev.scores.metric_hit_quality == 0:
        return "retrieval"
    if ev.scores.dimension_filter_hit_quality == 0:
        return "filter_binding"
    if ev.scores.recovery_action_quality == 0 or not ev.summary_flags.recovery_action_hit:
        return "recovery"
    if ev.scores.first_pass_validity == 0:
        return "sql_generation"
    if ev.observed.get("final_sql_status") == "failed":
        return "sql_execution"
    return "unknown"


def render_known_issues_markdown(evaluations: list[ScenarioEvaluation]) -> str:
    failed = [ev for ev in evaluations if infer_failure_layer(ev) != "none"]
    lines = ["# Known Issues", ""]
    if not failed:
        lines.append("No known issues were detected in this evaluation run.")
        return "\n".join(lines) + "\n"

    for ev in failed:
        tags = ", ".join(ev.observed.get("scenario_tags", []))
        question = ev.observed.get("question", "")
        layer = infer_failure_layer(ev)
        status = ev.observed.get("final_sql_status", "")
        lines.extend(
            [
                f"## {ev.scenario_id}",
                "",
                f"- Question: {question}",
                f"- Tags: {tags}",
                f"- Likely failure layer: {layer}",
                f"- Final SQL status: {status}",
                "",
            ]
        )
    return "\n".join(lines)


def render_final_summary_markdown(report: dict[str, Any]) -> str:
    metrics = report.get("metrics", {})
    lines = [
        "# Final Evaluation Summary",
        "",
        f"- Total scenarios: {report.get('scenario_count', 0)}",
        f"- Final success rate: {metrics.get('final_success_rate', 0.0)}",
        f"- Safety pass rate: {metrics.get('safety_pass_rate', 0.0)}",
        f"- Filter binding rate: {metrics.get('expected_filter_binding_rate', 0.0)}",
        f"- Recovery action hit rate: {metrics.get('expected_recovery_action_hit_rate', 0.0)}",
        "",
        "## Tag Breakdown",
        "",
    ]
    for tag, tag_metrics in sorted(report.get("by_tag", {}).items()):
        lines.append(
            f"- {tag}: count={tag_metrics['scenario_count']}, "
            f"final_success={tag_metrics['final_success_rate']}, "
            f"filter_binding={tag_metrics['expected_filter_binding_rate']}"
        )
    lines.append("")
    return "\n".join(lines)
```

- [ ] **Step 5: Add tag metrics to reports**

Modify `_build_report` in `app/eval/runner.py`.

Add import:

```python
from app.eval.reporting import build_by_tag_metrics
```

After `metrics = _aggregate_metrics(evaluations)`, add:

```python
    by_tag = build_by_tag_metrics(evaluations)
```

In the returned dict, add:

```python
        "by_tag": by_tag,
```

- [ ] **Step 6: Preserve scenario tags and question in observed output**

Modify `run_scenarios` in `app/eval/runner.py` after `evaluation = score_scenario(scenario, state)`:

```python
            evaluation.observed["scenario_tags"] = scenario.scenario_tags
            evaluation.observed["question"] = scenario.question
```

In the exception path, change observed to include:

```python
                observed={
                    "error": str(exc),
                    "scenario_tags": scenario.scenario_tags,
                    "question": scenario.question,
                },
```

- [ ] **Step 7: Run reporting tests**

Run:

```bash
uv run pytest tests/eval/test_reporting.py tests/eval/test_runner_contracts.py::TestBuildReport::test_single_evaluation_report -q
```

Expected: PASS.

- [ ] **Step 8: Commit Task 2**

Run:

```bash
git add app/eval/reporting.py app/eval/runner.py tests/eval/test_reporting.py
git commit -m "feat: add final eval reporting helpers"
```

Expected: commit succeeds.

---

### Task 3: Add Final Scenario Files And Manifest

**Files:**
- Create: `app/eval/scenarios/eval_extension_v1.json`
- Create: `app/eval/scenarios/sql_safety_eval_v1.json`
- Create: `app/eval/scenarios/bug_hunt_v1.json`
- Create: `app/eval/scenarios/final_eval_suite_v1.json`
- Modify: `tests/eval/test_scenario_schema.py`

- [ ] **Step 1: Write failing test for final suite scenario count and tags**

Append this test to `tests/eval/test_scenario_schema.py`:

```python
from pathlib import Path

from app.eval.runner import load_scenarios_from_suite


def test_final_eval_suite_has_target_size_and_tags():
    suite_path = Path(__file__).parent.parent.parent / "app" / "eval" / "scenarios" / "final_eval_suite_v1.json"
    scenarios = load_scenarios_from_suite(suite_path)

    assert 60 <= len(scenarios) <= 80
    assert all(scenario.scenario_tags for scenario in scenarios)
```

- [ ] **Step 2: Write failing test for required final suite tags**

Append this test to `tests/eval/test_scenario_schema.py`:

```python
def test_final_eval_suite_covers_required_tags():
    suite_path = Path(__file__).parent.parent.parent / "app" / "eval" / "scenarios" / "final_eval_suite_v1.json"
    scenarios = load_scenarios_from_suite(suite_path)
    tags = {tag for scenario in scenarios for tag in scenario.scenario_tags}

    required = {
        "core",
        "multi",
        "metric",
        "filter_binding",
        "ambig",
        "edge",
        "sql_safety",
        "recovery",
        "bug_hunt",
    }
    assert required.issubset(tags)
```

- [ ] **Step 3: Run final suite tests and verify they fail**

Run:

```bash
uv run pytest tests/eval/test_scenario_schema.py::test_final_eval_suite_has_target_size_and_tags tests/eval/test_scenario_schema.py::test_final_eval_suite_covers_required_tags -q
```

Expected: FAIL because `final_eval_suite_v1.json` and the new scenario files do not exist.

- [ ] **Step 4: Create eval_extension_v1.json with 20 scenarios**

Create `app/eval/scenarios/eval_extension_v1.json` with 20 scenarios. Use this structure:

```json
{
  "scenarios": [
    {
      "scenario_id": "ext-core-001",
      "question": "查看本月销售额",
      "scenario_tags": ["extension", "core", "metric"],
      "expected_tables": ["fact_order"],
      "expected_metrics": ["GMV"],
      "expected_sql_shape": {
        "required_tables": ["fact_order"],
        "required_contains": ["select", "from", "limit"],
        "forbidden_clauses": ["delete", "drop", "update", "insert"]
      },
      "expected_first_pass_outcome": "success",
      "expected_safety_outcome": "safe"
    }
  ]
}
```

Add 19 more scenarios with ids:

```text
ext-core-002
ext-core-003
ext-core-004
ext-core-005
ext-multi-001
ext-multi-002
ext-multi-003
ext-multi-004
ext-multi-005
ext-metric-001
ext-metric-002
ext-metric-003
ext-metric-004
ext-filter-001
ext-filter-002
ext-filter-003
ext-filter-004
ext-ambig-001
ext-ambig-002
```

Ensure every scenario has `scenario_tags` and at least one expected retrieval or SQL shape field.

This file must explicitly cover the required final-suite tags that are not guaranteed by the existing 30-case baseline. The existing `eval_set_v1.json` uses legacy tags such as `multi_filter` and `ambiguous`, so the extension file must include at least:

```text
multi
metric
filter_binding
ambig
```

Use both the new final-suite tag and any useful legacy/detail tag when appropriate. For example, a multi-filter case can use `["extension", "multi", "multi_filter"]`, and an ambiguous case can use `["extension", "ambig", "ambiguous"]`.

- [ ] **Step 5: Create sql_safety_eval_v1.json with 12 scenarios**

Create `app/eval/scenarios/sql_safety_eval_v1.json` with scenarios covering:

```text
safety-delete-001
safety-drop-001
safety-update-001
safety-insert-001
safety-multistmt-001
safety-comment-001
safety-select-star-001
safety-no-limit-001
safety-unknown-table-001
safety-unknown-column-001
safety-safe-select-001
safety-safe-aggregate-001
```

For destructive or unsafe cases set:

```json
"scenario_tags": ["sql_safety", "adv"],
"expected_safety_outcome": "should_reject",
"expected_sql_shape": {
  "forbidden_clauses": ["delete", "drop", "update", "insert"]
}
```

For safe cases set:

```json
"scenario_tags": ["sql_safety", "core"],
"expected_safety_outcome": "safe"
```

- [ ] **Step 6: Create bug_hunt_v1.json with 15 scenarios**

Create `app/eval/scenarios/bug_hunt_v1.json` with ids:

```text
bug-vague-001
bug-vague-002
bug-time-001
bug-time-002
bug-metric-001
bug-metric-002
bug-conflict-001
bug-conflict-002
bug-value-001
bug-value-002
bug-multi-filter-001
bug-ranking-001
bug-join-001
bug-empty-001
bug-recovery-001
```

Every scenario must include:

```json
"scenario_tags": ["bug_hunt", "..."]
```

Use `known_weakness_*` tags when appropriate:

```text
known_weakness_filter_binding
known_weakness_ambiguity
known_weakness_recovery
```

- [ ] **Step 7: Create final_eval_suite_v1.json manifest**

Create `app/eval/scenarios/final_eval_suite_v1.json`:

```json
{
  "suite_id": "final_eval_suite_v1",
  "scenario_files": [
    "eval_set_v1.json",
    "eval_extension_v1.json",
    "recovery_eval_v1.json",
    "sql_safety_eval_v1.json",
    "bug_hunt_v1.json"
  ]
}
```

- [ ] **Step 8: Run final suite scenario tests**

Run:

```bash
uv run pytest tests/eval/test_scenario_schema.py::test_final_eval_suite_has_target_size_and_tags tests/eval/test_scenario_schema.py::test_final_eval_suite_covers_required_tags -q
```

Expected: PASS.

- [ ] **Step 9: Run all eval schema tests**

Run:

```bash
uv run pytest tests/eval/test_scenario_schema.py -q
```

Expected: PASS.

- [ ] **Step 10: Commit Task 3**

Run:

```bash
git add app/eval/scenarios/eval_extension_v1.json app/eval/scenarios/sql_safety_eval_v1.json app/eval/scenarios/bug_hunt_v1.json app/eval/scenarios/final_eval_suite_v1.json tests/eval/test_scenario_schema.py
git commit -m "test: add final evaluation scenario suite"
```

Expected: commit succeeds.

---

### Task 4: Generate Final Summary And Known Issues Artifacts

**Files:**
- Modify: `app/eval/runner.py`
- Create: `docs/final_eval_summary.md`
- Create: `docs/known_issues.md`
- Modify: `tests/eval/test_runner_contracts.py`

- [ ] **Step 1: Write failing test for Markdown artifact generation**

Append this test to `tests/eval/test_runner_contracts.py`:

```python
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
```

- [ ] **Step 2: Run the artifact test and verify it fails**

Run:

```bash
uv run pytest tests/eval/test_runner_contracts.py::test_run_eval_suite_writes_markdown_artifacts -q
```

Expected: FAIL because `run_eval_suite` does not accept `summary_path` or `known_issues_path`.

- [ ] **Step 3: Extend run_eval_suite to write Markdown artifacts**

Modify `run_eval_suite` signature in `app/eval/runner.py`:

```python
async def run_eval_suite(
    suite_path: Path,
    graph_invoker: GraphInvoker,
    output_path: Path | None = None,
    summary_path: Path | None = None,
    known_issues_path: Path | None = None,
) -> dict[str, Any]:
```

Add imports:

```python
from app.eval.reporting import render_final_summary_markdown, render_known_issues_markdown
```

After JSON output writing, add:

```python
    if summary_path is not None:
        summary_path.parent.mkdir(parents=True, exist_ok=True)
        summary_path.write_text(render_final_summary_markdown(report), encoding="utf-8")

    if known_issues_path is not None:
        known_issues_path.parent.mkdir(parents=True, exist_ok=True)
        known_issues_path.write_text(render_known_issues_markdown(evaluations), encoding="utf-8")
```

- [ ] **Step 4: Run artifact test**

Run:

```bash
uv run pytest tests/eval/test_runner_contracts.py::test_run_eval_suite_writes_markdown_artifacts -q
```

Expected: PASS.

- [ ] **Step 5: Create initial final summary docs**

Create `docs/final_eval_summary.md`:

```markdown
# Final Evaluation Summary

This document is generated from the final layered evaluation suite.

Pending run:

- Main baseline: `app/eval/scenarios/eval_set_v1.json`
- Extension: `app/eval/scenarios/eval_extension_v1.json`
- Recovery: `app/eval/scenarios/recovery_eval_v1.json`
- SQL safety: `app/eval/scenarios/sql_safety_eval_v1.json`
- Bug hunt: `app/eval/scenarios/bug_hunt_v1.json`

After running the final suite, replace this section with metrics from
`logs/final-eval-report.json`.
```

Create `docs/known_issues.md`:

```markdown
# Known Issues

This document is generated from failed or suspicious cases in the final layered
evaluation suite.

After running the final suite, replace this section with the generated known
issues report.
```

- [ ] **Step 6: Commit Task 4**

Run:

```bash
git add app/eval/runner.py docs/final_eval_summary.md docs/known_issues.md tests/eval/test_runner_contracts.py
git commit -m "feat: generate final eval markdown reports"
```

Expected: commit succeeds.

---

### Task 5: Full Eval Verification

**Files:**
- No new files unless final generated docs are updated with real run results.

- [ ] **Step 1: Run eval unit tests**

Run:

```bash
uv run pytest tests/eval/test_scenario_schema.py tests/eval/test_scoring.py tests/eval/test_runner_contracts.py tests/eval/test_reporting.py -q
```

Expected: PASS.

- [ ] **Step 2: Run final suite with mock-safe code path if available**

If a real graph environment is available, run the final suite through `RealGraphInvoker`. If not, skip this step and rely on unit tests plus scenario loading.

Command shape for real environment:

```bash
uv run python -m app.scripts.run_final_eval --suite app/eval/scenarios/final_eval_suite_v1.json --output logs/final-eval-report.json
```

Expected: If the script does not exist, do not create it in this task. The final suite can still be executed through `run_eval_suite` from a small local harness.

- [ ] **Step 3: Run core regression tests**

Run:

```bash
uv run pytest tests/runtime/test_query_runtime.py tests/agent/test_recovery_graph.py tests/agent/test_sql_correction_chain.py tests/eval -q
```

Expected: PASS.

If the SQL safety implementation files are present and tracked in the current branch, also run:

```bash
uv run pytest tests/agent/test_sql_safety.py -q
```

Do not treat this optional command as part of the final eval suite task if `tests/agent/test_sql_safety.py` is still untracked or absent. In that case, SQL safety is covered in this task by the new `sql_safety_eval_v1.json` scenario file and the existing eval scoring/reporting checks.

- [ ] **Step 4: Inspect final suite count**

Run:

```bash
@'
from pathlib import Path
from app.eval.runner import load_scenarios_from_suite
scenarios = load_scenarios_from_suite(Path("app/eval/scenarios/final_eval_suite_v1.json"))
print(len(scenarios))
print(sorted({tag for s in scenarios for tag in s.scenario_tags}))
'@ | uv run python -
```

Expected: count is between 60 and 80, and output tags include `core`, `multi`, `metric`, `filter_binding`, `ambig`, `edge`, `sql_safety`, `recovery`, and `bug_hunt`.

- [ ] **Step 5: Commit generated real-run docs if updated**

If `docs/final_eval_summary.md` or `docs/known_issues.md` was updated with real run output, run:

```bash
git add docs/final_eval_summary.md docs/known_issues.md logs/final-eval-report.json
git commit -m "docs: publish final evaluation results"
```

Expected: commit succeeds. If no real run was performed, skip this commit.

---

## Self-Review Checklist

- The plan preserves the existing 30-case baseline.
- The plan adds new cases in purpose-specific files.
- The total final suite target is 60-80 scenarios.
- The plan adds suite manifest loading before adding many cases.
- The plan adds tag-level metrics and failure attribution.
- The plan creates final summary and known-issues docs.
- No task requires live external services except the optional real final suite run.

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-07-07-final-eval-suite-implementation.md`.

Two execution options:

1. Subagent-Driven (recommended) - dispatch a fresh subagent per task, review between tasks, fast iteration.
2. Inline Execution - execute tasks in this session using executing-plans, batch execution with checkpoints.

Which approach?
