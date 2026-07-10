"""Semantic Plan Assist A/B eval comparison helpers.

Pure comparison logic — no model loading, no side effects.
"""

from __future__ import annotations

from typing import Any


def assert_expected_scenario_count(scenarios: list[Any], expected: int = 30) -> None:
    """Raise ValueError if scenario count does not match expectation."""
    actual = len(scenarios)
    if actual != expected:
        raise ValueError(f"expected {expected} scenarios, got {actual}")


def _eval_by_id(report: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["scenario_id"]: item for item in report.get("evaluations", [])}


def _final_success(item: dict[str, Any]) -> bool:
    return bool(item.get("summary_flags", {}).get("final_success"))


def _safety_pass(item: dict[str, Any]) -> bool:
    return bool(item.get("summary_flags", {}).get("safety_pass"))


def _semantic_used(item: dict[str, Any]) -> bool:
    return bool(item.get("observed", {}).get("semantic_keywords_used"))


def _provider_fallback(item: dict[str, Any]) -> bool:
    status = str(item.get("observed", {}).get("semantic_keywords_status", ""))
    return status in {"fallback", "provider_error", "low_confidence", "unavailable"}


def _has_error(item: dict[str, Any]) -> bool:
    return bool(item.get("observed", {}).get("error"))


def compare_reports(
    legacy_report: dict[str, Any], assist_report: dict[str, Any]
) -> dict[str, Any]:
    """Compare legacy and assist eval reports, producing a comparison dict."""
    legacy = _eval_by_id(legacy_report)
    assist = _eval_by_id(assist_report)

    missing_in_assist = sorted(set(legacy) - set(assist))
    extra_in_assist = sorted(set(assist) - set(legacy))
    shared_ids = sorted(set(legacy) & set(assist))

    fixes: list[str] = []
    regressions: list[str] = []
    neutral_passes: list[str] = []
    neutral_failures: list[str] = []
    safety_regressions: list[str] = []

    for sid in shared_ids:
        legacy_ok = _final_success(legacy[sid])
        assist_ok = _final_success(assist[sid])
        if not legacy_ok and assist_ok:
            fixes.append(sid)
        elif legacy_ok and not assist_ok:
            regressions.append(sid)
        elif legacy_ok and assist_ok:
            neutral_passes.append(sid)
        else:
            neutral_failures.append(sid)

        if _safety_pass(legacy[sid]) and not _safety_pass(assist[sid]):
            safety_regressions.append(sid)

    semantic_used_count = sum(1 for sid in shared_ids if _semantic_used(assist[sid]))
    provider_fallback_count = sum(
        1 for sid in shared_ids if _provider_fallback(assist[sid])
    )
    infrastructure_error_ids = sorted(
        sid for sid in shared_ids if _has_error(legacy[sid]) or _has_error(assist[sid])
    )

    reasons: list[str] = []
    if missing_in_assist:
        reasons.append(f"missing assist scenarios: {', '.join(missing_in_assist)}")
    if extra_in_assist:
        reasons.append(f"extra assist scenarios: {', '.join(extra_in_assist)}")
    if safety_regressions:
        reasons.append(f"safety regressions: {', '.join(safety_regressions)}")
    if regressions:
        reasons.append(f"legacy-passing regressions: {', '.join(regressions)}")

    legacy_success_count = sum(
        1 for item in legacy.values() if _final_success(item)
    )
    assist_success_count = sum(
        1 for item in assist.values() if _final_success(item)
    )
    if assist_success_count < legacy_success_count:
        reasons.append("assist success count is lower than legacy")
    if len(shared_ids) != 30:
        reasons.append(f"scenario count is not 30: {len(shared_ids)}")
    if legacy_success_count == 0 and assist_success_count == 0:
        reasons.append("both legacy and assist success counts are zero")
    if semantic_used_count == 0:
        reasons.append("assist did not use semantic keywords")
    if infrastructure_error_ids:
        reasons.append("infrastructure errors present")

    return {
        "scenario_count": len(shared_ids),
        "legacy_report_count": legacy_report.get("scenario_count", len(legacy)),
        "assist_report_count": assist_report.get("scenario_count", len(assist)),
        "legacy_success_count": legacy_success_count,
        "assist_success_count": assist_success_count,
        "fixes": fixes,
        "regressions": regressions,
        "neutral_passes": neutral_passes,
        "neutral_failures": neutral_failures,
        "safety_regressions": safety_regressions,
        "missing_in_assist": missing_in_assist,
        "extra_in_assist": extra_in_assist,
        "semantic_used_count": semantic_used_count,
        "provider_fallback_count": provider_fallback_count,
        "infrastructure_error_ids": infrastructure_error_ids,
        "go_no_go": "no-go" if reasons else "go",
        "go_no_go_reasons": reasons,
    }


def _bullet_list(items: list[str]) -> str:
    if not items:
        return "- none"
    return "\n".join(f"- {item}" for item in items)


def render_comparison_markdown(comparison: dict[str, Any]) -> str:
    """Render comparison dict as Markdown summary."""
    return f"""# Semantic Plan Assist Targeted A/B Eval

## Decision

- Go / No-Go: {comparison["go_no_go"]}
- Scenario count: {comparison["scenario_count"]}
- Legacy success count: {comparison["legacy_success_count"]}
- Assist success count: {comparison["assist_success_count"]}
- Semantic used count: {comparison["semantic_used_count"]}
- Provider fallback count: {comparison["provider_fallback_count"]}

## Fixes

{_bullet_list(comparison["fixes"])}

## Regressions

{_bullet_list(comparison["regressions"])}

## Safety Regressions

{_bullet_list(comparison["safety_regressions"])}

## Go / No-Go Reasons

{_bullet_list(comparison["go_no_go_reasons"])}
"""
