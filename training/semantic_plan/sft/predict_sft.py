"""Semantic Plan SFT prediction script.

Loads a trained LoRA adapter and runs inference on dev/test splits.

Usage:
    uv run python -m training.semantic_plan.sft.predict_sft --dry-run
    uv run python -m training.semantic_plan.sft.predict_sft --split dev
    uv run python -m training.semantic_plan.sft.predict_sft --split test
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


def build_prediction_record(sample_id: str, raw_prediction: str, source: str) -> dict:
    """Build a prediction record for eval_runner."""
    return {
        "sample_id": sample_id,
        "raw_prediction": raw_prediction,
        "prediction_source": source,
    }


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


def _write_jsonl(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(r, ensure_ascii=False) for r in records]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _dry_run(cfg: dict, split: str) -> int:
    """Generate stub predictions for pipeline validation."""
    print(f"=== predict_sft.py DRY RUN (split={split}) ===")
    data_cfg = cfg["data"]
    bundle_path = _PROJECT_ROOT / data_cfg[f"{split}_path"]
    records = _load_jsonl(bundle_path)
    run_name = cfg["run"]["run_name"]
    output_key = f"{split}_output"
    output_path = _PROJECT_ROOT / cfg["prediction"][output_key]

    predictions: list[dict] = []
    for record in records:
        meta = record.get("_meta", {})
        sample_id = meta.get("sample_id", "unknown")
        actual_output = record["messages"][2]["content"]
        pred = build_prediction_record(
            sample_id=sample_id, raw_prediction=actual_output, source=run_name
        )
        predictions.append(pred)

    _write_jsonl(output_path, predictions)
    print(f"[OK] {len(predictions)} stub predictions -> {output_path}")
    print("[PASS] Dry-run complete.")
    return 0


def _real_predict(cfg: dict, split: str) -> int:
    """Run real inference with the trained adapter."""
    try:
        import torch
        from peft import PeftModel
        from transformers import AutoModelForCausalLM, AutoTokenizer
    except ImportError as exc:
        print(f"[ERROR] Missing dependency: {exc}")
        return 1

    adapter_dir = _PROJECT_ROOT / cfg["artifacts"]["pilot_adapter_dir"]
    if not adapter_dir.exists():
        print(f"[ERROR] Adapter not found: {adapter_dir}")
        return 1

    print(f"Loading model + adapter from {adapter_dir}")
    tokenizer = AutoTokenizer.from_pretrained(str(adapter_dir), trust_remote_code=True)
    base_model = AutoModelForCausalLM.from_pretrained(
        cfg["base_model"], torch_dtype=torch.bfloat16, device_map="auto",
        trust_remote_code=True,
    )
    model = PeftModel.from_pretrained(base_model, str(adapter_dir))
    model.eval()

    data_cfg = cfg["data"]
    bundle_path = _PROJECT_ROOT / data_cfg[f"{split}_path"]
    records = _load_jsonl(bundle_path)
    pred_cfg = cfg["prediction"]
    output_path = _PROJECT_ROOT / cfg["prediction"][f"{split}_output"]
    run_name = cfg["run"]["run_name"]

    predictions: list[dict] = []
    for i, record in enumerate(records):
        meta = record.get("_meta", {})
        sample_id = meta.get("sample_id", "unknown")
        system_msg = record["messages"][0]["content"]
        user_msg = record["messages"][1]["content"]
        bos = tokenizer.bos_token or ""
        prompt = f"{bos}<|im_start|>system\n{system_msg}<|im_end|>\n<|im_start|>user\n{user_msg}<|im_end|>\n<|im_start|>assistant\n"
        inputs = tokenizer(prompt, return_tensors="pt").to(model.device)
        with torch.no_grad():
            outputs = model.generate(
                **inputs,
                max_new_tokens=pred_cfg["max_new_tokens"],
                temperature=pred_cfg["temperature"],
                do_sample=pred_cfg["do_sample"],
            )
        new_tokens = outputs[0][inputs["input_ids"].shape[1]:]
        raw_pred = tokenizer.decode(new_tokens, skip_special_tokens=True)
        pred = build_prediction_record(
            sample_id=sample_id, raw_prediction=raw_pred, source=run_name
        )
        predictions.append(pred)
        if (i + 1) % 10 == 0:
            print(f"  predicted {i + 1}/{len(records)}")

    _write_jsonl(output_path, predictions)
    print(f"[OK] {len(predictions)} predictions -> {output_path}")
    print("[PASS] Prediction complete.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Semantic Plan SFT Prediction")
    parser.add_argument("--split", choices=["dev", "test"], default="dev")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    cfg = _load_config()
    if args.dry_run:
        return _dry_run(cfg, args.split)
    return _real_predict(cfg, args.split)


if __name__ == "__main__":
    sys.exit(main())
