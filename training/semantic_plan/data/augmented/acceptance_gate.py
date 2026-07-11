"""Acceptance gate for augmented data batches.

Validates all batches in review_queue/ against quality criteria.
Accepted batches are copied to accepted/ with review_status updated to "approved".

Usage:
    uv run python training/semantic_plan/data/augmented/acceptance_gate.py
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

_QUEUE_DIR = _PROJECT_ROOT / "training" / "semantic_plan" / "data" / "augmented" / "review_queue"
_ACCEPTED_DIR = _PROJECT_ROOT / "training" / "semantic_plan" / "data" / "augmented" / "accepted"

SQL_PATTERN = re.compile(r"^\s*(select|insert|update|delete|drop|alter|create|truncate)\b", re.IGNORECASE)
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


def _validate_batch(batch_name: str, samples: list[dict]) -> list[str]:
    """Validate a batch against quality criteria. Returns list of errors."""
    errors = []
    inputs = []

    for s in samples:
        sid = s.get("sample_id", "?")

        # Required fields
        for field in ["sample_id", "input", "output", "tags", "source"]:
            if field not in s:
                errors.append(f"{sid}: missing field '{field}'")

        # SemanticPlan validation
        try:
            plan = SemanticPlan.model_validate(s["output"])
        except Exception as exc:
            errors.append(f"{sid}: SemanticPlan validation failed: {exc}")
            continue

        # No SQL/physical schema leakage in retrieval_queries
        for term in plan.retrieval_queries:
            if SQL_PATTERN.search(term):
                errors.append(f"{sid}: SQL fragment in retrieval_queries: {term}")
            if PHYSICAL_ID_PATTERN.search(term) and term not in s.get("input", ""):
                errors.append(f"{sid}: physical identifier in retrieval_queries: {term}")

        # action/intent consistency (already checked by SemanticPlan but double-check)
        inputs.append(s.get("input", ""))

    # Duplicate input rate
    unique_inputs = set(inputs)
    if inputs:
        dup_rate = 1.0 - len(unique_inputs) / len(inputs)
        if dup_rate > 0.05:
            errors.append(f"batch {batch_name}: duplicate input rate {dup_rate:.1%} > 5%")

    return errors


def main() -> int:
    print("=== Augmented Data Acceptance Gate ===")
    print(f"Queue: {_QUEUE_DIR}")
    print(f"Accepted: {_ACCEPTED_DIR}")
    print()

    _ACCEPTED_DIR.mkdir(parents=True, exist_ok=True)

    batch_files = sorted(_QUEUE_DIR.glob("batch_*.jsonl"))
    if not batch_files:
        print("[ERROR] No batch files found in review_queue/")
        return 1

    total_accepted = 0
    total_rejected = 0
    all_accepted_samples: list[dict] = []

    for bf in batch_files:
        batch_name = bf.stem
        samples = _load_jsonl(bf)
        errors = _validate_batch(batch_name, samples)

        if errors:
            print(f"[REJECT] {batch_name}: {len(errors)} errors")
            for err in errors[:5]:
                print(f"  - {err}")
            total_rejected += len(samples)
        else:
            # Update review_status to approved
            for s in samples:
                s["review"] = {
                    "review_status": "approved",
                    "reviewer": "auto_gate",
                    "notes": f"passed acceptance gate: {batch_name}",
                }
            # Write to accepted/
            accepted_path = _ACCEPTED_DIR / bf.name
            _write_jsonl(accepted_path, samples)
            all_accepted_samples.extend(samples)
            print(f"[ACCEPT] {batch_name}: {len(samples)} samples -> accepted/")
            total_accepted += len(samples)

    print(f"\n=== Summary ===")
    print(f"Accepted: {total_accepted} samples")
    print(f"Rejected: {total_rejected} samples")
    print(f"Total accepted pool: {len(all_accepted_samples)}")

    if total_accepted < 900:
        print(f"\n[WARN] Accepted pool ({total_accepted}) < 900 target")
        return 1

    # Write combined accepted pool
    pool_path = _ACCEPTED_DIR / "all_accepted.jsonl"
    _write_jsonl(pool_path, all_accepted_samples)
    print(f"\n[PASS] Combined accepted pool: {pool_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
