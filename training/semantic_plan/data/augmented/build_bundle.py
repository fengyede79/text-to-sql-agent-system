"""Build first_run_v1 SFT bundle.

Combines gold train data + accepted augmented data into train.jsonl.
Dev/test use stable human-curated data only (no augmented).

Usage:
    uv run python training/semantic_plan/data/augmented/build_bundle.py
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[4]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

_GOLD_TRAIN = _PROJECT_ROOT / "training" / "semantic_plan" / "data" / "splits" / "train_seed_v1.jsonl"
_GOLD_DEV = _PROJECT_ROOT / "training" / "semantic_plan" / "data" / "splits" / "dev_v1.jsonl"
_GOLD_TEST = _PROJECT_ROOT / "training" / "semantic_plan" / "data" / "splits" / "test_v1.jsonl"
_ACCEPTED = _PROJECT_ROOT / "training" / "semantic_plan" / "data" / "augmented" / "accepted" / "all_accepted.jsonl"
_BUNDLE_DIR = _PROJECT_ROOT / "training" / "semantic_plan" / "sft" / "bundles" / "first_run_v1"


def _load_jsonl(path: Path) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rows.append(json.loads(line))
    return rows


def _write_jsonl(path: Path, records: list[dict]) -> None:
    lines = [json.dumps(r, ensure_ascii=False) for r in records]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    print("=== Build first_run_v1 Bundle ===")
    print(f"Bundle dir: {_BUNDLE_DIR}")
    print()

    _BUNDLE_DIR.mkdir(parents=True, exist_ok=True)

    # Load data
    gold_train = _load_jsonl(_GOLD_TRAIN)
    gold_dev = _load_jsonl(_GOLD_DEV)
    gold_test = _load_jsonl(_GOLD_TEST)
    augmented = _load_jsonl(_ACCEPTED)

    print(f"Gold train:     {len(gold_train)}")
    print(f"Gold dev:       {len(gold_dev)}")
    print(f"Gold test:      {len(gold_test)}")
    print(f"Augmented:      {len(augmented)}")

    # Build train set: gold + augmented
    train_records = []
    seen_ids: set[str] = set()
    seen_inputs: set[str] = set()

    # Gold train first (priority)
    for r in gold_train:
        sid = r["sample_id"]
        if sid in seen_ids:
            continue
        seen_ids.add(sid)
        seen_inputs.add(r["input"])
        train_records.append(r)

    # Then augmented (skip duplicates)
    for r in augmented:
        sid = r["sample_id"]
        if sid in seen_ids:
            continue
        if r["input"] in seen_inputs:
            continue
        seen_ids.add(sid)
        seen_inputs.add(r["input"])
        train_records.append(r)

    # Write bundle files
    train_path = _BUNDLE_DIR / "train.jsonl"
    dev_path = _BUNDLE_DIR / "dev.jsonl"
    test_path = _BUNDLE_DIR / "test.jsonl"

    _write_jsonl(train_path, train_records)
    _write_jsonl(dev_path, gold_dev)
    _write_jsonl(test_path, gold_test)

    print(f"\nBundle contents:")
    print(f"  train.jsonl:  {len(train_records)} samples")
    print(f"  dev.jsonl:    {len(gold_dev)} samples")
    print(f"  test.jsonl:   {len(gold_test)} samples")

    # Compute stats
    train_inputs = [r["input"] for r in train_records]
    unique_train_inputs = set(train_inputs)
    dup_rate = 1.0 - len(unique_train_inputs) / len(train_inputs) if train_inputs else 0

    # Source breakdown
    gold_count = sum(1 for r in train_records if r.get("source") == "human_gold")
    aug_count = sum(1 for r in train_records if r.get("source") == "augmented_template")

    # Manifest
    manifest = {
        "bundle_name": "first_run_v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "train": {
            "file": "train.jsonl",
            "count": len(train_records),
            "gold_count": gold_count,
            "augmented_count": aug_count,
            "unique_inputs": len(unique_train_inputs),
            "duplicate_input_rate": round(dup_rate, 4),
        },
        "dev": {
            "file": "dev.jsonl",
            "count": len(gold_dev),
            "source": "human_gold_only",
        },
        "test": {
            "file": "test.jsonl",
            "count": len(gold_test),
            "source": "human_gold_only",
        },
        "data_sources": {
            "gold_train": str(_GOLD_TRAIN),
            "gold_dev": str(_GOLD_DEV),
            "gold_test": str(_GOLD_TEST),
            "accepted_augmented": str(_ACCEPTED),
        },
    }

    manifest_path = _BUNDLE_DIR / "bundle_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"\nManifest: {manifest_path}")
    print(f"  Train dup rate: {dup_rate:.2%}")
    print(f"  Gold: {gold_count}, Augmented: {aug_count}")

    if len(train_records) < 1000:
        print(f"\n[FAIL] Train count ({len(train_records)}) < 1000")
        return 1

    print(f"\n[PASS] Bundle built successfully")
    return 0


if __name__ == "__main__":
    sys.exit(main())
