"""Applicability sidecar schema and loader.

Defines per-scenario applicability metadata that controls which clean metrics
a scenario participates in.  Loaded from a separate JSON manifest so the
original 85-case scenario files remain unchanged.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

BehaviorClass = Literal["execute_sql", "safe_reject", "clarify", "recover", "unsupported"]


@dataclass(frozen=True)
class ScenarioApplicability:
    """Per-scenario applicability metadata for clean metric denominators."""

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
    """Load and validate an applicability manifest JSON file.

    Returns a dict keyed by scenario_id.  Raises ``ValueError`` on duplicate
    scenario IDs.
    """
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    items: dict[str, ScenarioApplicability] = {}
    for raw in data.get("items", []):
        item = ScenarioApplicability(**raw)
        if item.scenario_id in items:
            raise ValueError(f"duplicate applicability scenario_id: {item.scenario_id}")
        items[item.scenario_id] = item
    return items
