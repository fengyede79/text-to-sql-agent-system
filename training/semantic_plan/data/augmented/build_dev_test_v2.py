"""Build dev_v2/test_v2 splits and first_run_v2 bundle.

Strategy: accept current 25/25 dev/test as dev_v2/test_v2.
Gold pool is limited (120 total). Target 120/120 deferred until more gold arrives.

Produces:
  training/semantic_plan/data/splits/dev_v2.jsonl
  training/semantic_plan/data/splits/test_v2.jsonl
  training/semantic_plan/data/splits/dev_test_v2_manifest.json
  training/semantic_plan/data/splits/dev_test_v2_audit.json

  training/semantic_plan/sft/bundles/first_run_v2/
    train.jsonl   (copied from first_run_v1)
    dev.jsonl     (= dev_v2)
    test.jsonl    (= test_v2)
    bundle_manifest.json

Usage:
    uv run python training/semantic_plan/data/augmented/build_dev_test_v2.py
"""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[4]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from app.semantic_plan.types import SemanticPlan

_SPLITS_DIR = _PROJECT_ROOT / "training" / "semantic_plan" / "data" / "splits"
_BUNDLE_V1 = _PROJECT_ROOT / "training" / "semantic_plan" / "sft" / "bundles" / "first_run_v1"
_BUNDLE_V2 = _PROJECT_ROOT / "training" / "semantic_plan" / "sft" / "bundles" / "first_run_v2"

SQL_PATTERN = re.compile(
    r"^\s*(select|insert|update|delete|drop|alter|create|truncate)\b", re.IGNORECASE
)
PHYSICAL_ID_PATTERN = re.compile(r"\b[a-zA-Z_]\w*\.[a-zA-Z_]\w*\b")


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


def _validate_record(r: dict) -> list[str]:
    errors = []
    sid = r.get("sample_id", "?")
    try:
        plan = SemanticPlan.model_validate(r["output"])
    except Exception as exc:
        errors.append(f"{sid}: SemanticPlan validation failed: {exc}")
        return errors
    for term in plan.retrieval_queries:
        if SQL_PATTERN.search(term):
            errors.append(f"{sid}: SQL in retrieval_queries: {term}")
        if PHYSICAL_ID_PATTERN.search(term) and term not in r.get("input", ""):
            errors.append(f"{sid}: physical ID in retrieval_queries: {term}")
    return errors


def _tag_counts(records: list[dict]) -> dict[str, int]:
    from collections import Counter
    counts: Counter[str] = Counter()
    for r in records:
        for t in r.get("tags", []):
            counts[t] += 1
    return dict(counts.most_common())


def main() -> int:
    print("=== Build dev_v2 / test_v2 & first_run_v2 ===")
    print()

    # Load source data
    dev_v1 = _load_jsonl(_SPLITS_DIR / "dev_v1.jsonl")
    test_v1 = _load_jsonl(_SPLITS_DIR / "test_v1.jsonl")
    train_v1 = _load_jsonl(_BUNDLE_V1 / "train.jsonl")

    # dev_v2 = dev_v1, test_v2 = test_v1 (same human gold)
    dev_v2 = dev_v1
    test_v2 = test_v1

    # ── Validate ──
    all_errors: list[str] = []

    for name, records in [("dev_v2", dev_v2), ("test_v2", test_v2)]:
        for r in records:
            errs = _validate_record(r)
            all_errors.extend(f"[{name}] {e}" for e in errs)
            if r.get("source") != "human_gold":
                all_errors.append(f"[{name}] {r.get('sample_id')}: source is not human_gold")
            if r.get("review", {}).get("review_status") != "approved":
                all_errors.append(f"[{name}] {r.get('sample_id')}: not approved")

    # Isolation checks
    train_ids = set(r["sample_id"] for r in train_v1)
    train_inputs = set(r["input"] for r in train_v1)
    dev_ids = set(r["sample_id"] for r in dev_v2)
    dev_inputs = set(r["input"] for r in dev_v2)
    test_ids = set(r["sample_id"] for r in test_v2)
    test_inputs = set(r["input"] for r in test_v2)

    if dev_ids & train_ids:
        all_errors.append(f"dev/train sample_id overlap: {dev_ids & train_ids}")
    if test_ids & train_ids:
        all_errors.append(f"test/train sample_id overlap: {test_ids & train_ids}")
    if dev_ids & test_ids:
        all_errors.append(f"dev/test sample_id overlap: {dev_ids & test_ids}")
    if dev_inputs & train_inputs:
        all_errors.append(f"dev/train input overlap: {len(dev_inputs & train_inputs)}")
    if test_inputs & train_inputs:
        all_errors.append(f"test/train input overlap: {len(test_inputs & train_inputs)}")
    if dev_inputs & test_inputs:
        all_errors.append(f"dev/test input overlap: {len(dev_inputs & test_inputs)}")

    # No augmented
    dev_aug = [r for r in dev_v2 if r.get("source") == "augmented_template"]
    test_aug = [r for r in test_v2 if r.get("source") == "augmented_template"]
    if dev_aug:
        all_errors.append(f"dev contains {len(dev_aug)} augmented samples")
    if test_aug:
        all_errors.append(f"test contains {len(test_aug)} augmented samples")

    if all_errors:
        print("[FAIL] Validation errors:")
        for e in all_errors:
            print(f"  - {e}")
        return 1

    # ── Write splits ──
    _SPLITS_DIR.mkdir(parents=True, exist_ok=True)
    _write_jsonl(_SPLITS_DIR / "dev_v2.jsonl", dev_v2)
    _write_jsonl(_SPLITS_DIR / "test_v2.jsonl", test_v2)
    print(f"[OK] dev_v2.jsonl: {len(dev_v2)} samples")
    print(f"[OK] test_v2.jsonl: {len(test_v2)} samples")

    # ── Manifest ──
    manifest = {
        "name": "dev_test_v2",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "limited_gold_pool",
        "target": {"dev": 120, "test": 120},
        "current": {"dev": len(dev_v2), "test": len(test_v2)},
        "dev": {
            "file": "dev_v2.jsonl",
            "count": len(dev_v2),
            "source": "human_gold",
            "tag_counts": _tag_counts(dev_v2),
        },
        "test": {
            "file": "test_v2.jsonl",
            "count": len(test_v2),
            "source": "human_gold",
            "tag_counts": _tag_counts(test_v2),
        },
        "notes": (
            "Gold pool is 120 total. 70 in train, 25 in dev, 25 in test. "
            "No unused gold available. dev_v2/test_v2 reuse current dev_v1/test_v1. "
            "Target 120/120 deferred until new human gold is produced."
        ),
    }
    manifest_path = _SPLITS_DIR / "dev_test_v2_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[OK] manifest: {manifest_path}")

    # ── Audit ──
    audit = {
        "audit_type": "dev_test_v2_construction",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "checks": {
            "human_gold_only": True,
            "all_approved": True,
            "no_augmented": True,
            "sample_id_isolation": True,
            "input_isolation": True,
            "validator_pass": True,
            "no_sql_leakage": True,
            "no_physical_leakage": True,
        },
        "dev_v2": {
            "count": len(dev_v2),
            "source_breakdown": {"human_gold": len(dev_v2)},
            "review_breakdown": {"approved": len(dev_v2)},
        },
        "test_v2": {
            "count": len(test_v2),
            "source_breakdown": {"human_gold": len(test_v2)},
            "review_breakdown": {"approved": len(test_v2)},
        },
    }
    audit_path = _SPLITS_DIR / "dev_test_v2_audit.json"
    audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[OK] audit: {audit_path}")

    # ── Build first_run_v2 bundle ──
    _BUNDLE_V2.mkdir(parents=True, exist_ok=True)

    # train = copy from v1
    _write_jsonl(_BUNDLE_V2 / "train.jsonl", train_v1)
    _write_jsonl(_BUNDLE_V2 / "dev.jsonl", dev_v2)
    _write_jsonl(_BUNDLE_V2 / "test.jsonl", test_v2)

    bundle_manifest = {
        "bundle_name": "first_run_v2",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "limited_gold_pool",
        "train": {
            "file": "train.jsonl",
            "count": len(train_v1),
            "source": "first_run_v1/train.jsonl (100 gold + 999 augmented)",
        },
        "dev": {
            "file": "dev.jsonl",
            "count": len(dev_v2),
            "source": "human_gold (dev_v2)",
            "target": 120,
        },
        "test": {
            "file": "test.jsonl",
            "count": len(test_v2),
            "source": "human_gold (test_v2)",
            "target": 120,
        },
        "data_sources": {
            "train": "first_run_v1/train.jsonl",
            "dev": "splits/dev_v2.jsonl",
            "test": "splits/test_v2.jsonl",
        },
    }
    bm_path = _BUNDLE_V2 / "bundle_manifest.json"
    bm_path.write_text(json.dumps(bundle_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"\n=== first_run_v2 Bundle ===")
    print(f"  train.jsonl: {len(train_v1)} samples")
    print(f"  dev.jsonl:   {len(dev_v2)} samples")
    print(f"  test.jsonl:  {len(test_v2)} samples")
    print(f"\n[PASS] dev_v2/test_v2 + first_run_v2 built successfully")
    return 0


if __name__ == "__main__":
    sys.exit(main())
