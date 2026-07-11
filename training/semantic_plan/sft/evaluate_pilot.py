"""Semantic Plan pilot evaluation script.

Runs the eval_runner scoring pipeline on prediction outputs.

Usage:
    uv run python -m training.semantic_plan.sft.evaluate_pilot --split dev
    uv run python -m training.semantic_plan.sft.evaluate_pilot --split test
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import yaml


def resolve_eval_paths(cfg: dict, split: str) -> tuple[Path, Path, Path]:
    """Resolve gold, prediction, and report paths for a given split."""
    eval_cfg = cfg["evaluation"]
    pred_cfg = cfg["prediction"]
    gold_path = _PROJECT_ROOT / eval_cfg[f"{split}_gold"]
    pred_path = _PROJECT_ROOT / pred_cfg[f"{split}_output"]
    report_dir = _PROJECT_ROOT / eval_cfg[f"{split}_report_dir"]
    return gold_path, pred_path, report_dir


def _load_config() -> dict:
    config_path = _PROJECT_ROOT / "training" / "semantic_plan" / "sft" / "config.yaml"
    return yaml.safe_load(config_path.read_text(encoding="utf-8"))


def _load_jsonl(path: Path) -> list[dict]:
    rows: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rows.append(json.loads(line))
    return rows


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _evaluate_split(cfg: dict, split: str) -> int:
    """Evaluate a single split using the existing eval_runner."""
    from app.semantic_plan.eval_runner import run_semantic_plan_eval

    gold_path, pred_path, report_dir = resolve_eval_paths(cfg, split)

    if not pred_path.exists():
        print(f"[ERROR] Predictions not found: {pred_path}")
        print(f"[HINT] Run predict_sft.py --split {split} first.")
        return 1

    print(f"[INFO] Gold:       {gold_path}")
    print(f"[INFO] Predictions: {pred_path}")
    print(f"[INFO] Report dir: {report_dir}")

    summary = run_semantic_plan_eval(gold_path, pred_path, report_dir)

    print(f"\n[OK] {split} evaluation complete:")
    print(f"  Samples:        {summary.sample_count}")
    print(f"  Parse valid:    {summary.parse_valid_rate:.4f}")
    print(f"  Schema valid:   {summary.schema_valid_rate:.4f}")
    print(f"  Overall score:  {summary.field_score_averages['overall']:.4f}")
    print(f"  Report: {report_dir / 'summary.json'}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Semantic Plan Pilot Evaluation")
    parser.add_argument("--split", choices=["dev", "test"], default="dev")
    args = parser.parse_args()
    cfg = _load_config()
    return _evaluate_split(cfg, args.split)


if __name__ == "__main__":
    sys.exit(main())
