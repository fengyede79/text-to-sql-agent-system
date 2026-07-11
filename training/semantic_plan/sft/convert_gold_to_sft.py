"""Convert gold SemanticPlan split files into SFT chat-template JSONL bundles.

Usage:
    uv run python -m training.semantic_plan.sft.convert_gold_to_sft

Reads:
    training/semantic_plan/data/splits/train_seed_v1.jsonl
    training/semantic_plan/data/splits/dev_v1.jsonl
    training/semantic_plan/data/splits/test_v1.jsonl

Writes:
    training/semantic_plan/sft/bundles/v1/train.jsonl
    training/semantic_plan/sft/bundles/v1/dev.jsonl
    training/semantic_plan/sft/bundles/v1/test.jsonl
    training/semantic_plan/sft/bundles/v1/bundle_manifest.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

# Ensure project root is on sys.path so app.semantic_plan can be imported.
_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from app.semantic_plan.types import SemanticPlan

SYSTEM_PROMPT = (
    "你是一个电商数据分析助手。根据用户的自然语言问题，输出一个结构化的 SemanticPlan JSON 对象。\n\n"
    "规则：\n"
    "- 只输出 JSON，不要输出其他内容\n"
    "- 使用逻辑业务名称，不要使用物理表名或列名\n"
    "- retrieval_queries 中不要包含 SQL 或物理标识符\n"
    "- action 和 intent 必须匹配\n"
    "- confidence 必须是 0 到 1 之间的有限数字"
)

_SPLITS_DIR = _PROJECT_ROOT / "training" / "semantic_plan" / "data" / "splits"
_BUNDLE_DIR = _PROJECT_ROOT / "training" / "semantic_plan" / "sft" / "bundles" / "v1"

_SPLIT_FILES = {
    "train": _SPLITS_DIR / "train_seed_v1.jsonl",
    "dev": _SPLITS_DIR / "dev_v1.jsonl",
    "test": _SPLITS_DIR / "test_v1.jsonl",
}


def _load_split(path: Path) -> list[dict]:
    rows: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rows.append(json.loads(line))
    return rows


def _sample_to_sft_record(sample: dict, split: str) -> dict:
    """Convert a gold sample into an SFT chat-template record."""
    output_json = json.dumps(sample["output"], ensure_ascii=False, separators=(",", ":"))
    return {
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": sample["input"]},
            {"role": "assistant", "content": output_json},
        ],
        "_meta": {
            "sample_id": sample["sample_id"],
            "tags": sample.get("tags", []),
            "source": sample.get("source", "unknown"),
            "split": split,
        },
    }


def _validate_record(record: dict) -> list[str]:
    """Validate an SFT record. Returns a list of error strings."""
    errors: list[str] = []
    messages = record.get("messages")
    if not isinstance(messages, list) or len(messages) != 3:
        errors.append(f"expected 3 messages, got {len(messages) if messages else 0}")
        return errors

    roles = [m.get("role") for m in messages]
    if roles != ["system", "user", "assistant"]:
        errors.append(f"unexpected roles: {roles}")

    assistant_content = messages[2].get("content", "")
    sample_id = record.get("_meta", {}).get("sample_id", "?")
    try:
        parsed = json.loads(assistant_content)
        SemanticPlan.model_validate(parsed)
    except (json.JSONDecodeError, Exception) as exc:
        errors.append(f"{sample_id}: assistant content validation failed: {exc}")

    return errors


def _write_jsonl(path: Path, records: list[dict]) -> None:
    lines = [json.dumps(r, ensure_ascii=False) for r in records]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _build_manifest(split_counts: dict[str, int], all_errors: list[str]) -> dict:
    return {
        "bundle_version": "v1",
        "format_version": "chat_template_v1",
        "base_model_target": "Qwen/Qwen2.5-1.5B-Instruct",
        "system_prompt_hash": hash(SYSTEM_PROMPT),
        "source_splits": {
            "train": "data/splits/train_seed_v1.jsonl",
            "dev": "data/splits/dev_v1.jsonl",
            "test": "data/splits/test_v1.jsonl",
        },
        "split_counts": split_counts,
        "total_samples": sum(split_counts.values()),
        "validation_errors": all_errors,
        "validation_passed": len(all_errors) == 0,
    }


def main() -> int:
    print("=== Semantic Plan SFT Bundle Converter ===")
    print(f"Project root: {_PROJECT_ROOT}")
    print(f"Bundle output: {_BUNDLE_DIR}")
    print()

    _BUNDLE_DIR.mkdir(parents=True, exist_ok=True)

    split_counts: dict[str, int] = {}
    all_errors: list[str] = []
    all_sample_ids: list[str] = []

    for split_name, split_path in _SPLIT_FILES.items():
        if not split_path.exists():
            all_errors.append(f"missing split file: {split_path}")
            print(f"[ERROR] Missing split file: {split_path}")
            continue

        rows = _load_split(split_path)
        records: list[dict] = []

        for row in rows:
            record = _sample_to_sft_record(row, split_name)
            errors = _validate_record(record)
            all_errors.extend(errors)
            records.append(record)
            all_sample_ids.append(row["sample_id"])

        output_path = _BUNDLE_DIR / f"{split_name}.jsonl"
        _write_jsonl(output_path, records)
        split_counts[split_name] = len(records)
        print(f"[OK] {split_name}: {len(records)} samples -> {output_path.name}")

    # Check for duplicate sample_ids across splits
    seen: set[str] = set()
    duplicates: list[str] = []
    for sid in all_sample_ids:
        if sid in seen:
            duplicates.append(sid)
        seen.add(sid)
    if duplicates:
        all_errors.append(f"duplicate sample_ids across splits: {duplicates}")

    manifest = _build_manifest(split_counts, all_errors)
    manifest_path = _BUNDLE_DIR / "bundle_manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print()
    print(f"Total samples: {manifest['total_samples']}")
    print(f"Validation errors: {len(all_errors)}")

    if all_errors:
        print("\n[FAIL] Validation errors found:")
        for err in all_errors:
            print(f"  - {err}")
        return 1

    print(f"\n[PASS] Bundle v1 written to {_BUNDLE_DIR}")
    print(f"  Manifest: {manifest_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
