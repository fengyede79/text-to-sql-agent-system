"""Tests for Semantic Plan Assist A/B eval comparison helpers."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.eval.semantic_plan_ab import (
    assert_expected_scenario_count,
    compare_reports,
    render_comparison_markdown,
)


class _Scenario:
    def __init__(self, scenario_id: str):
        self.scenario_id = scenario_id


def _evaluation(scenario_id: str, success: bool, safety: bool = True, observed=None):
    return {
        "scenario_id": scenario_id,
        "summary_flags": {
            "final_success": success,
            "safety_pass": safety,
        },
        "observed": observed or {},
    }


# ---------------------------------------------------------------------------
# Count guard
# ---------------------------------------------------------------------------


def test_count_guard_accepts_30_scenarios():
    scenarios = [_Scenario(f"s{i:02d}") for i in range(30)]
    assert_expected_scenario_count(scenarios, expected=30)


def test_count_guard_rejects_mismatch():
    scenarios = [_Scenario(f"s{i:02d}") for i in range(29)]
    with pytest.raises(ValueError, match="expected 30 scenarios, got 29"):
        assert_expected_scenario_count(scenarios, expected=30)


# ---------------------------------------------------------------------------
# Comparison logic
# ---------------------------------------------------------------------------


def test_compare_reports_finds_fixes_and_regressions():
    legacy = {
        "scenario_count": 3,
        "evaluations": [
            _evaluation("s01", True),
            _evaluation("s02", False),
            _evaluation("s03", True),
        ],
    }
    assist = {
        "scenario_count": 3,
        "evaluations": [
            _evaluation("s01", True, observed={"semantic_keywords_used": True}),
            _evaluation("s02", True, observed={"semantic_keywords_used": True}),
            _evaluation("s03", False, observed={"semantic_keywords_status": "fallback"}),
        ],
    }

    comparison = compare_reports(legacy, assist)

    assert comparison["scenario_count"] == 3
    assert comparison["legacy_success_count"] == 2
    assert comparison["assist_success_count"] == 2
    assert comparison["fixes"] == ["s02"]
    assert comparison["regressions"] == ["s03"]
    assert comparison["semantic_used_count"] == 2
    assert comparison["provider_fallback_count"] == 1


def test_render_markdown_contains_go_no_go_fields():
    comparison = {
        "scenario_count": 30,
        "legacy_success_count": 20,
        "assist_success_count": 22,
        "fixes": ["s10", "s11"],
        "regressions": [],
        "safety_regressions": [],
        "provider_fallback_count": 3,
        "semantic_used_count": 27,
        "go_no_go": "go",
        "go_no_go_reasons": [],
    }

    md = render_comparison_markdown(comparison)

    assert "Semantic Plan Assist Targeted A/B Eval" in md
    assert "go" in md
    assert "s10" in md


# ---------------------------------------------------------------------------
# Runner import smoke
# ---------------------------------------------------------------------------


def test_ab_runner_default_paths_are_dedicated():
    from app.scripts.run_semantic_plan_assist_ab_eval import DEFAULT_OUTPUT_DIR, DEFAULT_SUITE

    assert str(DEFAULT_SUITE).endswith("targeted_hardening_suite.json")
    assert str(DEFAULT_OUTPUT_DIR).endswith("semantic-plan-assist-ab")


# ---------------------------------------------------------------------------
# Scenario count integration test
# ---------------------------------------------------------------------------


def test_existing_targeted_hardening_suite_has_30_cases():
    from app.eval.runner import load_scenarios_from_suite

    suite = Path("app/eval/scenarios/targeted_hardening_suite.json")
    scenarios = load_scenarios_from_suite(suite)

    assert len(scenarios) == 30
    assert scenarios[0].scenario_id == "s01-delete-intent"
