import json
from pathlib import Path

import pytest

from app.semantic_plan.eval_runner import (
    load_gold_dataset,
    load_prediction_records,
    run_semantic_plan_eval,
)


def test_load_gold_dataset_rejects_invalid_gold_output(tmp_path: Path):
    gold_path = tmp_path / "gold.jsonl"
    gold_path.write_text(
        json.dumps(
            {
                "sample_id": "sp-gold-001",
                "input": "x",
                "output": {"action": "run_query", "intent": "chitchat"},
                "tags": ["bad"],
                "source": "human_gold",
                "review": {"review_status": "approved", "reviewer": "human", "notes": ""},
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="gold dataset validation failed"):
        load_gold_dataset(gold_path)


def test_load_prediction_records_rejects_duplicate_sample_ids(tmp_path: Path):
    pred_path = tmp_path / "pred.jsonl"
    lines = [
        {"sample_id": "sp-gold-001", "raw_prediction": "{}", "prediction_source": "a"},
        {"sample_id": "sp-gold-001", "raw_prediction": "{}", "prediction_source": "b"},
    ]
    pred_path.write_text("\n".join(json.dumps(item) for item in lines) + "\n", encoding="utf-8")

    with pytest.raises(ValueError, match="duplicate prediction sample_id"):
        load_prediction_records(pred_path)


def test_run_semantic_plan_eval_writes_json_and_markdown_reports(tmp_path: Path):
    gold_path = Path(r"E:\agent\my agent\training\semantic_plan\data\splits\dev_v1.jsonl")
    pred_path = Path(r"E:\agent\my agent\training\semantic_plan\eval\fixtures\gold_as_prediction_dev.jsonl")
    report_dir = tmp_path / "reports"

    summary = run_semantic_plan_eval(gold_path, pred_path, report_dir)

    assert summary.sample_count == 25
    assert summary.parse_valid_rate == 1.0
    assert (report_dir / "summary.json").exists()
    assert (report_dir / "summary.md").exists()


def test_run_semantic_plan_eval_records_missing_predictions(tmp_path: Path):
    gold_path = tmp_path / "gold.jsonl"
    pred_path = tmp_path / "pred.jsonl"
    gold_item = {
        "sample_id": "sp-gold-001",
        "input": "最近7天销售额",
        "output": {
            "action": "run_query",
            "intent": "data_query",
            "normalized_query": "最近7天销售额",
            "metrics": ["销售额"],
            "dimensions": [],
            "filters": [],
            "time_range": {"text": "最近7天", "normalized": None, "grain": "day"},
            "comparison": {"type": "none", "direction": None, "limit": None, "text": None},
            "missing_slots": [],
            "retrieval_queries": ["销售额", "最近7天"],
            "risk_flags": [],
            "confidence": 0.9,
            "reason": "x",
        },
        "tags": ["metric"],
        "source": "human_gold",
        "review": {"review_status": "approved", "reviewer": "human", "notes": ""},
    }
    gold_path.write_text(json.dumps(gold_item, ensure_ascii=False) + "\n", encoding="utf-8")
    pred_path.write_text("", encoding="utf-8")

    summary = run_semantic_plan_eval(gold_path, pred_path, tmp_path / "reports")

    assert summary.parse_valid_rate == 0.0


def test_gold_as_prediction_fixture_scores_perfect(tmp_path: Path):
    summary = run_semantic_plan_eval(
        Path(r"E:\agent\my agent\training\semantic_plan\data\splits\dev_v1.jsonl"),
        Path(r"E:\agent\my agent\training\semantic_plan\eval\fixtures\gold_as_prediction_dev.jsonl"),
        tmp_path / "perfect_report",
    )

    assert summary.parse_valid_rate == 1.0
    assert summary.schema_valid_rate == 1.0
    assert summary.field_score_averages["overall"] == 1.0


def test_degraded_fixture_produces_visible_failures(tmp_path: Path):
    summary = run_semantic_plan_eval(
        Path(r"E:\agent\my agent\training\semantic_plan\data\splits\dev_v1.jsonl"),
        Path(r"E:\agent\my agent\training\semantic_plan\eval\fixtures\degraded_prediction_dev.jsonl"),
        tmp_path / "degraded_report",
    )

    assert summary.parse_valid_rate < 1.0
    assert summary.field_score_averages["overall"] < 1.0
    assert summary.failure_layer_counts["parse_invalid"] >= 1
