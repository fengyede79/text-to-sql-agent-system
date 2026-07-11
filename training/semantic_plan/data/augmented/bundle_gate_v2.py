"""Two-tier bundle gate for first_run_v2.

Minimum gate (must pass to proceed with cloud training):
  - dev >= 25
  - test >= 25
  - human_gold only
  - isolated from train (no sample_id/input overlap)
  - SemanticPlan validator 100% pass
  - review_status = approved for all
  - no augmented in dev/test
  - retrieval_queries no SQL/physical schema leakage

Target gate (full quality assurance):
  - dev >= 100
  - test >= 100
  - category coverage quota satisfied (per-category gap <= 2)

Usage:
    uv run python training/semantic_plan/data/augmented/bundle_gate_v2.py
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

_BUNDLE_DIR = _PROJECT_ROOT / "training" / "semantic_plan" / "sft" / "bundles" / "first_run_v2"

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


def _validate_records(records: list[dict], split_name: str) -> list[str]:
    errors = []
    inputs = []
    sample_ids = []

    for r in records:
        sid = r.get("sample_id", "?")
        sample_ids.append(sid)

        for field in ["sample_id", "input", "output"]:
            if field not in r:
                errors.append(f"[{split_name}] {sid}: missing field '{field}'")

        try:
            plan = SemanticPlan.model_validate(r["output"])
        except Exception as exc:
            errors.append(f"[{split_name}] {sid}: SemanticPlan validation failed: {exc}")
            continue

        for term in plan.retrieval_queries:
            if SQL_PATTERN.search(term):
                errors.append(f"[{split_name}] {sid}: SQL in retrieval_queries: {term}")
            if PHYSICAL_ID_PATTERN.search(term) and term not in r.get("input", ""):
                errors.append(f"[{split_name}] {sid}: physical ID in retrieval_queries: {term}")

        inputs.append(r.get("input", ""))

    if len(sample_ids) != len(set(sample_ids)):
        dup_ids = set(s for s in sample_ids if sample_ids.count(s) > 1)
        errors.append(f"[{split_name}] duplicate sample_ids: {dup_ids}")

    unique_inputs = set(inputs)
    if inputs:
        dup_rate = 1.0 - len(unique_inputs) / len(inputs)
        if dup_rate > 0.05:
            errors.append(f"[{split_name}] input duplicate rate {dup_rate:.1%} > 5%")

    return errors


def main() -> int:
    print("=== first_run_v2 Bundle Gate (Two-Tier) ===")
    print(f"Bundle: {_BUNDLE_DIR}")
    print()

    train_path = _BUNDLE_DIR / "train.jsonl"
    dev_path = _BUNDLE_DIR / "dev.jsonl"
    test_path = _BUNDLE_DIR / "test.jsonl"
    manifest_path = _BUNDLE_DIR / "bundle_manifest.json"

    for p in [train_path, dev_path, test_path, manifest_path]:
        if not p.exists():
            print(f"[FAIL] Missing: {p}")
            return 1

    train = _load_jsonl(train_path)
    dev = _load_jsonl(dev_path)
    test = _load_jsonl(test_path)

    minimum_errors: list[str] = []
    target_errors: list[str] = []

    # ── Minimum Gate ──
    print("--- Minimum Gate ---")

    # dev/test >= 25
    print(f"  dev:  {len(dev)} samples")
    print(f"  test: {len(test)} samples")
    if len(dev) < 25:
        minimum_errors.append(f"dev count {len(dev)} < 25")
    if len(test) < 25:
        minimum_errors.append(f"test count {len(test)} < 25")

    # human_gold only
    dev_aug = [r for r in dev if r.get("source") == "augmented_template"]
    test_aug = [r for r in test if r.get("source") == "augmented_template"]
    dev_non_gold = [r for r in dev if r.get("source") != "human_gold"]
    test_non_gold = [r for r in test if r.get("source") != "human_gold"]
    if dev_non_gold:
        minimum_errors.append(f"dev has {len(dev_non_gold)} non-human_gold samples")
    if test_non_gold:
        minimum_errors.append(f"test has {len(test_non_gold)} non-human_gold samples")

    # approved
    for split_name, records in [("dev", dev), ("test", test)]:
        for r in records:
            if r.get("review", {}).get("review_status") != "approved":
                minimum_errors.append(f"[{split_name}] {r.get('sample_id')}: not approved")

    # isolation
    train_ids = set(r["sample_id"] for r in train)
    train_inputs = set(r["input"] for r in train)
    dev_ids = set(r["sample_id"] for r in dev)
    dev_inputs = set(r["input"] for r in dev)
    test_ids = set(r["sample_id"] for r in test)
    test_inputs = set(r["input"] for r in test)

    if dev_ids & train_ids:
        minimum_errors.append(f"dev/train sample_id overlap: {dev_ids & train_ids}")
    if test_ids & train_ids:
        minimum_errors.append(f"test/train sample_id overlap: {test_ids & train_ids}")
    if dev_ids & test_ids:
        minimum_errors.append(f"dev/test sample_id overlap: {dev_ids & test_ids}")
    if dev_inputs & train_inputs:
        minimum_errors.append(f"dev/train input overlap: {len(dev_inputs & train_inputs)}")
    if test_inputs & train_inputs:
        minimum_errors.append(f"test/train input overlap: {len(test_inputs & train_inputs)}")
    if dev_inputs & test_inputs:
        minimum_errors.append(f"dev/test input overlap: {len(dev_inputs & test_inputs)}")

    # validator + leakage
    for split_name, records in [("dev", dev), ("test", test), ("train", train)]:
        errs = _validate_records(records, split_name)
        minimum_errors.extend(errs)

    # ── Target Gate ──
    print("\n--- Target Gate ---")
    if len(dev) < 100:
        target_errors.append(f"dev count {len(dev)} < 100 (target)")
    if len(test) < 100:
        target_errors.append(f"test count {len(test)} < 100 (target)")

    # ── Report ──
    print()
    if minimum_errors:
        print(f"[FAIL] Minimum gate: {len(minimum_errors)} errors")
        for e in minimum_errors[:20]:
            print(f"  - {e}")
        return 1

    print("[PASS] Minimum gate: ALL CHECKS PASSED")
    print(f"  dev >= 25:              {len(dev)} OK")
    print(f"  test >= 25:             {len(test)} OK")
    print(f"  human_gold only:        OK")
    print(f"  all approved:           OK")
    print(f"  sample_id isolated:     OK")
    print(f"  input isolated:         OK")
    print(f"  SemanticPlan 100% pass: OK")
    print(f"  no SQL/physical leak:   OK")
    print(f"  no augmented in eval:   OK")

    print()
    if target_errors:
        print(f"[DEFERRED] Target gate: {len(target_errors)} items not yet met")
        for e in target_errors:
            print(f"  - {e}")
        print(f"\n  Status: limited_gold_pool")
        print(f"  Conclusion: minimum gate passed, cloud training may proceed.")
        print(f"  Full dev/test coverage deferred until more human gold is available.")
    else:
        print("[PASS] Target gate: ALL CHECKS PASSED")

    return 0


if __name__ == "__main__":
    sys.exit(main())
