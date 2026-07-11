"""Semantic Plan SFT training script (LoRA).

Usage:
    # Local dry-run (no GPU required):
    uv run python -m training.semantic_plan.sft.train_sft --dry-run

    # Real training (requires GPU + training deps):
    uv run python -m training.semantic_plan.sft.train_sft

Reads config from: training/semantic_plan/sft/config.yaml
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


def _build_dataset(cfg: dict, split: str) -> list[dict]:
    """Load SFT records from the bundle for the given split."""
    data_cfg = cfg["data"]
    path_key = f"{split}_path"
    rel_path = data_cfg[path_key]
    abs_path = _PROJECT_ROOT / rel_path
    records = _load_jsonl(abs_path)
    # Strip _meta field — not used in training loss
    for r in records:
        r.pop("_meta", None)
    return records


def _dry_run(cfg: dict) -> int:
    """Validate data loading and config without touching torch/transformers."""
    print("=== train_sft.py — DRY RUN ===")
    print(f"Run name: {cfg['run']['run_name']}")
    print(f"Base model: {cfg['base_model']}")
    print(f"LoRA r={cfg['lora']['r']}, alpha={cfg['lora']['lora_alpha']}")
    print()

    for split in ["train", "dev", "test"]:
        records = _build_dataset(cfg, split)
        print(f"[OK] {split}: {len(records)} records loaded")

    # Validate output dir
    pilot_run_dir = _PROJECT_ROOT / cfg["artifacts"]["pilot_run_dir"]
    pilot_run_dir.mkdir(parents=True, exist_ok=True)
    print(f"\n[OK] Output dir: {pilot_run_dir}")

    # Check that training deps are available (informational only)
    missing_deps: list[str] = []
    for mod in ["torch", "transformers", "peft", "trl"]:
        try:
            __import__(mod)
        except ImportError:
            missing_deps.append(mod)

    if missing_deps:
        print(f"\n[INFO] Training deps not installed: {missing_deps}")
        print("[INFO] Install with: uv pip install torch transformers peft trl")
        print("[INFO] Dry-run passed — real training requires these deps.")
    else:
        print("\n[OK] All training deps available.")

    print("\n[PASS] Dry-run complete.")
    return 0


def _real_train(cfg: dict) -> int:
    """Execute real LoRA SFT training. Requires GPU + all training deps."""
    try:
        import torch
        from datasets import Dataset
        from peft import LoraConfig, get_peft_model, TaskType
        from transformers import (
            AutoModelForCausalLM,
            AutoTokenizer,
        )
        from trl import SFTTrainer, SFTConfig
    except ImportError as exc:
        print(f"[ERROR] Missing training dependency: {exc}")
        print("Install with: uv pip install torch transformers peft trl datasets")
        return 1

    run_name = cfg["run"]["run_name"]
    pilot_run_dir = _PROJECT_ROOT / cfg["artifacts"]["pilot_run_dir"]
    pilot_run_dir.mkdir(parents=True, exist_ok=True)

    print(f"=== Loading model: {cfg['base_model']} ===")
    tokenizer = AutoTokenizer.from_pretrained(
        cfg["base_model"], trust_remote_code=True
    )
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    model = AutoModelForCausalLM.from_pretrained(
        cfg["base_model"],
        torch_dtype=torch.bfloat16,
        device_map="auto",
        trust_remote_code=True,
    )

    # LoRA config
    lora_cfg = cfg["lora"]
    peft_config = LoraConfig(
        r=lora_cfg["r"],
        lora_alpha=lora_cfg["lora_alpha"],
        lora_dropout=lora_cfg.get("lora_dropout", 0.05),
        target_modules=lora_cfg["target_modules"],
        task_type=TaskType.CAUSAL_LM,
        bias="none",
    )
    model = get_peft_model(model, peft_config)
    model.print_trainable_parameters()

    # Data
    train_records = _build_dataset(cfg, "train")
    dev_records = _build_dataset(cfg, "dev")

    # Build chat-formatted dataset
    def _format_record(record: dict) -> str:
        messages = record["messages"]
        parts = []
        for msg in messages:
            role = msg["role"]
            content = msg["content"]
            parts.append(f"<|im_start|>{role}\n{content}<|im_end|>")
        parts.append("<|im_start|>assistant\n")
        return "\n".join(parts)

    train_texts = [_format_record(r) for r in train_records]
    dev_texts = [_format_record(r) for r in dev_records]

    # Build HuggingFace Dataset objects (required by SFTTrainer)
    train_dataset = Dataset.from_dict({"text": train_texts})
    eval_dataset = Dataset.from_dict({"text": dev_texts})

    # Training args
    train_cfg = cfg["training"]
    sft_config = SFTConfig(
        output_dir=str(pilot_run_dir),
        run_name=run_name,
        num_train_epochs=train_cfg["num_train_epochs"],
        per_device_train_batch_size=train_cfg["per_device_train_batch_size"],
        per_device_eval_batch_size=train_cfg["per_device_eval_batch_size"],
        gradient_accumulation_steps=train_cfg["gradient_accumulation_steps"],
        learning_rate=train_cfg["learning_rate"],
        warmup_ratio=train_cfg["warmup_ratio"],
        lr_scheduler_type=train_cfg["lr_scheduler_type"],
        weight_decay=train_cfg["weight_decay"],
        logging_steps=train_cfg["logging_steps"],
        eval_strategy=train_cfg["eval_strategy"],
        save_strategy=train_cfg["save_strategy"],
        save_total_limit=train_cfg["save_total_limit"],
        load_best_model_at_end=train_cfg["load_best_model_at_end"],
        metric_for_best_model=train_cfg["metric_for_best_model"],
        greater_is_better=train_cfg["greater_is_better"],
        bf16=train_cfg["bf16"],
        seed=train_cfg["seed"],
        max_seq_length=train_cfg["max_seq_length"],
        report_to="none",
    )

    trainer = SFTTrainer(
        model=model,
        args=sft_config,
        train_dataset=train_dataset,
        eval_dataset=eval_dataset,
        processing_class=tokenizer,
    )

    print("=== Starting training ===")
    trainer.train()

    # Save adapter
    adapter_dir = _PROJECT_ROOT / cfg["artifacts"]["pilot_adapter_dir"]
    adapter_dir.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(str(adapter_dir))
    tokenizer.save_pretrained(str(adapter_dir))
    print(f"\n[OK] Adapter saved to: {adapter_dir}")

    # Write run manifest
    run_manifest = {
        "run_name": run_name,
        "base_model": cfg["base_model"],
        "lora_r": lora_cfg["r"],
        "lora_alpha": lora_cfg["lora_alpha"],
        "train_samples": len(train_records),
        "dev_samples": len(dev_records),
        "epochs": train_cfg["num_train_epochs"],
        "adapter_dir": str(adapter_dir),
    }
    manifest_path = pilot_run_dir / "run_manifest.json"
    manifest_path.write_text(
        json.dumps(run_manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"[OK] Run manifest: {manifest_path}")
    print("\n[PASS] Training complete.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Semantic Plan SFT Training")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate data and config without training",
    )
    args = parser.parse_args()

    cfg = _load_config()

    if args.dry_run:
        return _dry_run(cfg)
    return _real_train(cfg)


if __name__ == "__main__":
    sys.exit(main())
