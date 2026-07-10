"""Tests for applicability sidecar schema and loader."""

from __future__ import annotations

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
    assert items["core-003"].sql_filter_expected is True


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


def test_load_applicability_manifest_empty_items(tmp_path: Path):
    path = tmp_path / "applicability.json"
    path.write_text('{"version": "v1", "suite": "test", "items": []}', encoding="utf-8")

    items = load_applicability_manifest(path)

    assert items == {}
