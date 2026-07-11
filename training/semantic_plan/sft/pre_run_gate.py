"""Pre-run gate for semantic plan SFT training.

Verifies all prerequisites before Phase 5 training can start.

Usage:
    uv run python training/semantic_plan/sft/pre_run_gate.py

Exit codes:
    0 - all checks passed, training may proceed
    1 - one or more checks failed
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

try:
    import yaml
except ImportError:
    yaml = None  # type: ignore[assignment]

from app.semantic_plan.types import SemanticPlan

_CONFIG_PATH = _PROJECT_ROOT / "training" / "semantic_plan" / "sft" / "config.yaml"
_ARTIFACTS_DIR = _PROJECT_ROOT / "training" / "semantic_plan" / "artifacts"

EXPECTED_SYSTEM_PROMPT = (
    "\u4f60\u662f\u4e00\u4e2a\u7535\u5546\u6570\u636e\u5206\u6790\u52a9\u624b\u3002"
    "\u6839\u636e\u7528\u6237\u7684\u81ea\u7136\u8bed\u8a00\u95ee\u9898\uff0c"
    "\u8f93\u51fa\u4e00\u4e2a\u7ed3\u6784\u5316\u7684 SemanticPlan JSON \u5bf9\u8c61\u3002"
)


class GateCheck:
    def __init__(self) -> None:
        self.passed: list[str] = []
        self.failed: list[str] = []

    def ok(self, name: str, detail: str = "") -> None:
        msg = f"  [PASS] {name}"
        if detail:
            msg += f" -- {detail}"
        print(msg)
        self.passed.append(name)

    def fail(self, name: str, detail: str = "") -> None:
        msg = f"  [FAIL] {name}"
        if detail:
            msg += f" -- {detail}"
        print(msg)
        self.failed.append(name)

    @property
    def all_passed(self) -> bool:
        return len(self.failed) == 0


def load_jsonl(path: Path) -> list[dict]:
    rows: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rows.append(json.loads(line))
    return rows


def load_config() -> dict:
    if yaml is None:
        raise RuntimeError("pyyaml is required for pre-run gate")
    return yaml.safe_load(_CONFIG_PATH.read_text(encoding="utf-8"))


def bundle_dir_from_config(config: dict) -> Path:
    train_path = _PROJECT_ROOT / config["data"]["train_path"]
    return train_path.parent


def check_bundle_files(gate: GateCheck, bundle_dir: Path) -> None:
    for name in ["train.jsonl", "dev.jsonl", "test.jsonl", "bundle_manifest.json"]:
        path = bundle_dir / name
        if path.exists():
            gate.ok(f"bundle file: {name}")
        else:
            gate.fail(f"bundle file: {name}", "file missing")


def check_bundle_manifest(gate: GateCheck, bundle_dir: Path) -> dict | None:
    manifest_path = bundle_dir / "bundle_manifest.json"
    if not manifest_path.exists():
        gate.fail("bundle manifest", "file missing")
        return None

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    counts = {
        "train": manifest.get("train", {}).get("count"),
        "dev": manifest.get("dev", {}).get("count"),
        "test": manifest.get("test", {}).get("count"),
    }
    if all(isinstance(value, int) and value > 0 for value in counts.values()):
        gate.ok("manifest split counts", str(counts))
    else:
        gate.fail("manifest split counts", str(counts))

    return manifest


def check_sft_validity(gate: GateCheck, bundle_dir: Path) -> None:
    all_sample_ids: list[str] = []
    system_prompts: set[str] = set()

    for split_name in ["train", "dev", "test"]:
        path = bundle_dir / f"{split_name}.jsonl"
        if not path.exists():
            gate.fail(f"sft validity: {split_name}", "file missing")
            continue

        records = load_jsonl(path)
        errors: list[str] = []

        for i, record in enumerate(records):
            messages = record.get("messages", [])
            if len(messages) != 3:
                errors.append(f"line {i+1}: expected 3 messages")
                continue

            roles = [m.get("role") for m in messages]
            if roles != ["system", "user", "assistant"]:
                errors.append(f"line {i+1}: wrong roles {roles}")

            system_prompts.add(messages[0].get("content", ""))

            assistant_content = messages[2].get("content", "")
            try:
                parsed = json.loads(assistant_content)
                SemanticPlan.model_validate(parsed)
            except Exception as exc:
                sid = record.get("_meta", {}).get("sample_id", f"line-{i+1}")
                errors.append(f"{sid}: {exc}")

            sid = record.get("_meta", {}).get("sample_id", "")
            if sid:
                all_sample_ids.append(sid)

        if errors:
            gate.fail(f"sft validity: {split_name}", f"{len(errors)} errors")
            for err in errors[:3]:
                print(f"    {err}")
        else:
            gate.ok(f"sft validity: {split_name}", f"{len(records)} records ok")

    if len(system_prompts) == 1:
        gate.ok("system prompt consistency", "identical across all splits")
    elif len(system_prompts) == 0:
        gate.fail("system prompt consistency", "no system prompts found")
    else:
        gate.fail("system prompt consistency", f"{len(system_prompts)} distinct prompts")

    seen: set[str] = set()
    duplicates: list[str] = []
    for sid in all_sample_ids:
        if sid in seen:
            duplicates.append(sid)
        seen.add(sid)

    if not duplicates:
        gate.ok("no duplicate sample_ids", f"{len(all_sample_ids)} unique")
    else:
        gate.fail("no duplicate sample_ids", f"duplicates: {duplicates[:5]}")


def check_config(gate: GateCheck) -> None:
    if not _CONFIG_PATH.exists():
        gate.fail("training config", "file missing")
        return

    if yaml is None:
        gate.ok("training config", "file exists (yaml not available for deep check)")
        return

    config_text = _CONFIG_PATH.read_text(encoding="utf-8")
    try:
        config = yaml.safe_load(config_text)
    except Exception as exc:
        gate.fail("training config", f"yaml parse error: {exc}")
        return

    required_keys = ["base_model", "data", "lora", "training", "artifacts"]
    missing = [k for k in required_keys if k not in config]
    if not missing:
        gate.ok("config required keys", str(required_keys))
    else:
        gate.fail("config required keys", f"missing: {missing}")

    data_cfg = config.get("data", {})
    for key in ["train_path", "dev_path", "test_path"]:
        rel_path = data_cfg.get(key, "")
        abs_path = _PROJECT_ROOT / rel_path
        if abs_path.exists():
            gate.ok(f"config data.{key}", f"{rel_path} exists")
        else:
            gate.fail(f"config data.{key}", f"{rel_path} not found")


def check_artifact_dirs(gate: GateCheck) -> None:
    if not _ARTIFACTS_DIR.exists():
        gate.fail("artifacts directory", "missing")
        return

    for name in ["runs", "final", "reports"]:
        path = _ARTIFACTS_DIR / name
        if path.exists() and path.is_dir():
            gate.ok(f"artifact dir: {name}")
        else:
            gate.fail(f"artifact dir: {name}", "missing")


def check_eval_infrastructure(gate: GateCheck) -> None:
    fixtures = _PROJECT_ROOT / "training" / "semantic_plan" / "eval" / "fixtures"
    if fixtures.exists():
        gate.ok("eval fixtures", "available")
    else:
        gate.fail("eval fixtures", "missing")

    try:
        from app.semantic_plan.scoring import score_semantic_plan_pair  # noqa: F401
        gate.ok("scorer module", "importable")
    except ImportError as exc:
        gate.fail("scorer module", str(exc))


def main() -> int:
    print("=" * 60)
    print("Semantic Plan SFT Pre-Run Gate")
    print("=" * 60)
    print()

    gate = GateCheck()
    config = load_config()
    bundle_dir = bundle_dir_from_config(config)
    print(f"Bundle: {bundle_dir}")
    print()

    print("1. Bundle files")
    check_bundle_files(gate, bundle_dir)
    print()

    print("2. Bundle manifest")
    check_bundle_manifest(gate, bundle_dir)
    print()

    print("3. SFT data validity")
    check_sft_validity(gate, bundle_dir)
    print()

    print("4. Training config")
    check_config(gate)
    print()

    print("5. Artifact directories")
    check_artifact_dirs(gate)
    print()

    print("6. Eval infrastructure")
    check_eval_infrastructure(gate)
    print()

    print("=" * 60)
    total = len(gate.passed) + len(gate.failed)
    print(f"Results: {len(gate.passed)}/{total} passed")

    if gate.all_passed:
        print("[PASS] Pre-run gate passed. Training may proceed.")
    else:
        print("[FAIL] Pre-run gate failed. Fix issues before training.")

    return 0 if gate.all_passed else 1


if __name__ == "__main__":
    sys.exit(main())
