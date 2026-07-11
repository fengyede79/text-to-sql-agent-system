"""Bundle validation gate for first_run_v1.

Validates the SFT bundle against all quality criteria:
- train >= 1000
- dev/test contain no augmented data
- all samples are accepted (review_status == approved)
- no duplicate sample_ids
- input duplicate rate <= 5%
- SemanticPlan validator 100% pass
- no SQL/physical schema leakage in retrieval_queries

Usage:
    uv run python training/semantic_plan/data/augmented/bundle_gate.py
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[4]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from app.semantic_plan.types import SemanticPlan

_BUNDLE_DIR = _PROJECT_ROOT / "training" / "semantic_plan" / "sft" / "bundles" / "first_run_v1"

SQL_PATTERN = re.compile(r"^\s*(select|insert|update|delete|drop|alter|create|truncate)\b", re.IGNORECASE)
PHYSICAL_ID_PATTERN = re.compile(r"\b[a-zA-Z_]\w*\.[a-zA-Z_]\w*\b")


def _load_jsonl(path: Path) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rows.append(json.loads(line))
    return rows


def _validate_records(records: list[dict], split_name: str) -> list[str]:
    """Validate records. Returns list of error strings."""
    errors = []
    inputs = []
    sample_ids = []

    for r in records:
        sid = r.get("sample_id", "?")
        sample_ids.append(sid)

        # Required fields
        for field in ["sample_id", "input", "output"]:
            if field not in r:
                errors.append(f"[{split_name}] {sid}: missing field '{field}'")

        # SemanticPlan validation
        try:
            plan = SemanticPlan.model_validate(r["output"])
        except Exception as exc:
            errors.append(f"[{split_name}] {sid}: SemanticPlan validation failed: {exc}")
            continue

        # SQL/physical leakage in retrieval_queries
        for term in plan.retrieval_queries:
            if SQL_PATTERN.search(term):
                errors.append(f"[{split_name}] {sid}: SQL in retrieval_queries: {term}")
            if PHYSICAL_ID_PATTERN.search(term) and term not in r.get("input", ""):
                errors.append(f"[{split_name}] {sid}: physical ID in retrieval_queries: {term}")

        inputs.append(r.get("input", ""))

    # Duplicate sample_ids
    if len(sample_ids) != len(set(sample_ids)):
        dup_ids = [s for s in sample_ids if sample_ids.count(s) > 1]
        errors.append(f"[{split_name}] duplicate sample_ids: {set(dup_ids)}")

    # Input duplicate rate
    unique_inputs = set(inputs)
    if inputs:
        dup_rate = 1.0 - len(unique_inputs) / len(inputs)
        if dup_rate > 0.05:
            errors.append(f"[{split_name}] input duplicate rate {dup_rate:.1%} > 5%")

    return errors


def main() -> int:
    print("=== first_run_v1 Bundle Gate ===")
    print(f"Bundle: {_BUNDLE_DIR}")
    print()

    train_path = _BUNDLE_DIR / "train.jsonl"
    dev_path = _BUNDLE_DIR / "dev.jsonl"
    test_path = _BUNDLE_DIR / "test.jsonl"
    manifest_path = _BUNDLE_DIR / "bundle_manifest.json"

    # Check files exist
    for p in [train_path, dev_path, test_path, manifest_path]:
        if not p.exists():
            print(f"[FAIL] Missing: {p}")
            return 1

    train = _load_jsonl(train_path)
    dev = _load_jsonl(dev_path)
    test = _load_jsonl(test_path)

    all_errors: list[str] = []

    # 1. train >= 1000
    print(f"train.jsonl:  {len(train)} samples")
    if len(train) < 1000:
        all_errors.append(f"train count {len(train)} < 1000")

    # 2. dev/test no augmented
    dev_aug = [r for r in dev if r.get("source") == "augmented_template"]
    test_aug = [r for r in test if r.get("source") == "augmented_template"]
    print(f"dev.jsonl:    {len(dev)} samples (augmented: {len(dev_aug)})")
    print(f"test.jsonl:   {len(test)} samples (augmented: {len(test_aug)})")
    if dev_aug:
        all_errors.append(f"dev contains {len(dev_aug)} augmented samples")
    if test_aug:
        all_errors.append(f"test contains {len(test_aug)} augmented samples")

    # 3. accepted-only check
    for split_name, records in [("train", train), ("dev", dev), ("test", test)]:
        for r in records:
            review = r.get("review", {})
            if review.get("review_status") != "approved":
                all_errors.append(f"[{split_name}] {r.get('sample_id')}: not approved")

    # 4-7. Validate records
    for split_name, records in [("train", train), ("dev", dev), ("test", test)]:
        errs = _validate_records(records, split_name)
        all_errors.extend(errs)

    # Cross-split sample_id uniqueness
    all_ids = [r["sample_id"] for r in train + dev + test]
    if len(all_ids) != len(set(all_ids)):
        dups = set(x for x in all_ids if all_ids.count(x) > 1)
        all_errors.append(f"cross-split duplicate sample_ids: {dups}")

    # Report
    print()
    if all_errors:
        print(f"[FAIL] {len(all_errors)} errors:")
        for err in all_errors[:20]:
            print(f"  - {err}")
        if len(all_errors) > 20:
            print(f"  ... and {len(all_errors) - 20} more")
        return 1

    print("[PASS] All checks passed:")
    print(f"  train >= 1000:          {len(train)} OK")
    print(f"  dev/test no augmented:  OK")
    print(f"  accepted-only:          OK")
    print(f"  sample_id unique:       OK")
    print(f"  input dup rate <= 5%:   OK")
    print(f"  SemanticPlan 100% pass: OK")
    print(f"  no SQL/physical leak:   OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
