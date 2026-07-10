# Semantic Plan Training Preparation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prepare a training-ready semantic-plan SFT bundle, config contract, artifact layout, and pre-run gate so the first real fine-tuning run can start without inventing conventions mid-flight.

**Architecture:** Keep the existing semantic-plan contract/data/scoring foundations unchanged, and add a preparation layer under `training/semantic_plan/` plus small helper code in `app/semantic_plan/`. The preparation layer will define accepted-bundle manifests, supervised rendering, training config structure, run directory layout, and deterministic pre-run validation.

**Tech Stack:** Python 3.12, JSONL, YAML, pathlib, pytest, existing `app.semantic_plan` validator/scorer utilities

## Global Constraints

- Do not execute real fine-tuning in this phase.
- Do not modify runtime query behavior, LangGraph, or `extract_keywords` in this phase.
- Do not change the `SemanticPlan` schema or validator semantics in this phase.
- Only accepted and reviewed data may enter the first training bundle.
- `dev` and `test` remain stable human-reviewed sets; augmented data must not enter them.
- All preparation artifacts should live under `training/semantic_plan/` unless a small helper belongs naturally in `app/semantic_plan/`.

---

## File Structure

### Create

- `training/semantic_plan/data/augmented/accepted/README.md`
  - Defines what belongs in the accepted augmented pool and how batches are named.
- `training/semantic_plan/data/augmented/rejected/.gitkeep`
  - Explicit holding area for rejected or not-yet-accepted batches.
- `training/semantic_plan/manifests/first_run_bundle_manifest.json`
  - First training-ready bundle manifest.
- `training/semantic_plan/configs/semantic_plan_sft_v1.yaml`
  - First-run training config contract.
- `training/semantic_plan/runs/README.md`
  - Run directory layout contract and required files.
- `training/semantic_plan/docs/training_bundle_contract.md`
  - Human-readable contract for accepted train/dev/test composition.
- `training/semantic_plan/docs/training_rendering_contract.md`
  - Human-readable contract for supervised input/target rendering.
- `training/semantic_plan/docs/pre_run_gate.md`
  - Go/no-go checklist for starting training.
- `app/semantic_plan/training_prep.py`
  - Helpers for loading accepted records, rendering training samples, building manifests, and validating pre-run gates.
- `tests/semantic_plan/test_training_prep.py`
  - Unit tests for manifest building, rendering, and gate checks.

### Modify

- `training/semantic_plan/docs/dataset_card.md`
  - Clarify first-run target scale and accepted-source policy.
- `training/semantic_plan/data/augmented/augmentation_policy.md`
  - Align accepted-batch language with manifest/gate workflow.
- `training/semantic_plan/data/splits/split_policy.md`
  - Explicitly lock `train/dev/test` usage for first run.
- `app/semantic_plan/__init__.py`
  - Export training preparation helpers if they are considered package API.

## Task 1: Formalize Accepted Data Locations And Bundle Contract

**Files:**
- Create: `training/semantic_plan/data/augmented/accepted/README.md`
- Create: `training/semantic_plan/data/augmented/rejected/.gitkeep`
- Create: `training/semantic_plan/docs/training_bundle_contract.md`
- Modify: `training/semantic_plan/docs/dataset_card.md`
- Modify: `training/semantic_plan/data/splits/split_policy.md`

**Interfaces:**
- Consumes: existing split files and dataset policy documents.
- Produces:
  - documented accepted-source policy
  - documented first-run bundle target
  - explicit `train/dev/test` usage rules

- [ ] **Step 1: Write the failing document/structure test**

```python
from pathlib import Path


def test_training_preparation_paths_exist():
    assert Path("training/semantic_plan/data/augmented/accepted/README.md").exists()
    assert Path("training/semantic_plan/data/augmented/rejected/.gitkeep").exists()
    assert Path("training/semantic_plan/docs/training_bundle_contract.md").exists()
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/semantic_plan/test_training_prep.py -k paths_exist -q`

Expected: FAIL because the accepted/rejected structure and bundle contract docs do not exist.

- [ ] **Step 3: Create accepted/rejected data locations and bundle contract docs**

```text
training/semantic_plan/data/augmented/accepted/
  README.md
training/semantic_plan/data/augmented/rejected/
  .gitkeep
```

`training_bundle_contract.md` should state:

- train = `train_seed_v1.jsonl` + accepted augmented batches
- dev = `dev_v1.jsonl` only
- test = `test_v1.jsonl` only
- no raw generated or rejected augmented data may enter train
- first training-ready target is ~800-1000 accepted training samples total

Update `dataset_card.md` and `split_policy.md` so the wording matches this exactly.

- [ ] **Step 4: Run the test to verify it passes**

Run: `uv run pytest tests/semantic_plan/test_training_prep.py -k paths_exist -q`

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add training/semantic_plan/data/augmented/accepted/README.md training/semantic_plan/data/augmented/rejected/.gitkeep training/semantic_plan/docs/training_bundle_contract.md training/semantic_plan/docs/dataset_card.md training/semantic_plan/data/splits/split_policy.md tests/semantic_plan/test_training_prep.py
git commit -m "docs: define semantic plan training bundle contract"
```

## Task 2: Implement Supervised Rendering Contract And Bundle Helpers

**Files:**
- Create: `app/semantic_plan/training_prep.py`
- Create: `training/semantic_plan/docs/training_rendering_contract.md`
- Modify: `app/semantic_plan/__init__.py`
- Test: `tests/semantic_plan/test_training_prep.py`

**Interfaces:**
- Consumes:
  - canonical source dataset record
  - `SemanticPlan` validator assumptions from Step 1
- Produces:
  - `render_training_example(record: dict) -> dict[str, str]`
  - `load_jsonl_records(path: Path) -> list[dict]`
  - `validate_training_source_record(record: dict) -> None`

- [ ] **Step 1: Write the failing rendering tests**

```python
from app.semantic_plan.training_prep import render_training_example, validate_training_source_record


def test_render_training_example_keeps_user_query_and_strict_json_target():
    record = {
        "sample_id": "sp-core-001",
        "input": "最近7天各门店销售额排名",
        "output": {
            "action": "run_query",
            "intent": "data_query",
            "normalized_query": "最近7天各门店销售额排名",
            "metrics": ["销售额"],
            "dimensions": ["门店"],
            "filters": [],
            "time_range": {"text": "最近7天", "normalized": None, "grain": "day"},
            "comparison": {"type": "ranking", "direction": "desc", "limit": None, "text": "排名"},
            "missing_slots": [],
            "retrieval_queries": ["销售额", "门店", "最近7天", "门店销售额排名"],
            "risk_flags": [],
            "confidence": 0.9,
            "reason": "normal_business_ranking_query",
        },
        "tags": ["core"],
        "source": "human_gold",
        "review": {"review_status": "approved", "reviewer": "human", "notes": ""},
    }
    rendered = render_training_example(record)
    assert rendered["input"] == "最近7天各门店销售额排名"
    assert rendered["target"].startswith("{")
    assert '"action": "run_query"' in rendered["target"]


def test_validate_training_source_record_rejects_unapproved_review_status():
    bad = {
        "sample_id": "sp-x",
        "input": "test",
        "output": {"action": "direct_message", "intent": "unsupported", "normalized_query": "test", "metrics": [], "dimensions": [], "filters": [], "time_range": None, "comparison": {"type": "none", "direction": None, "limit": None, "text": None}, "missing_slots": [], "retrieval_queries": [], "risk_flags": [], "confidence": 0.9, "reason": "unsupported"},
        "tags": ["unsupported"],
        "source": "augmented",
        "review": {"review_status": "pending", "reviewer": "human", "notes": ""},
    }
    with pytest.raises(ValueError):
        validate_training_source_record(bad)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/semantic_plan/test_training_prep.py -k "render_training_example or validate_training_source_record" -q`

Expected: FAIL because `app.semantic_plan.training_prep` does not exist.

- [ ] **Step 3: Implement rendering helpers and doc**

```python
import json
from pathlib import Path


def load_jsonl_records(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def validate_training_source_record(record: dict) -> None:
    review = record.get("review", {})
    if review.get("review_status") != "approved":
        raise ValueError("training record must be review-approved")
    required = ["sample_id", "input", "output", "tags", "source", "review"]
    missing = [k for k in required if k not in record]
    if missing:
        raise ValueError(f"missing required fields: {missing}")


def render_training_example(record: dict) -> dict[str, str]:
    validate_training_source_record(record)
    return {
        "sample_id": record["sample_id"],
        "input": record["input"],
        "target": json.dumps(record["output"], ensure_ascii=False, separators=(",", ": ")),
    }
```

`training_rendering_contract.md` should say:

- training source record remains the canonical Step 2 JSON
- model-facing input is just the user query
- model-facing target is strict JSON `SemanticPlan`
- `sample_id/tags/source/review` stay in manifests, not in prompt text

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/semantic_plan/test_training_prep.py -k "render_training_example or validate_training_source_record" -q`

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add app/semantic_plan/training_prep.py app/semantic_plan/__init__.py training/semantic_plan/docs/training_rendering_contract.md tests/semantic_plan/test_training_prep.py
git commit -m "feat: add semantic plan training rendering helpers"
```

## Task 3: Build The First-Run Bundle Manifest And Training Config Contract

**Files:**
- Create: `training/semantic_plan/manifests/first_run_bundle_manifest.json`
- Create: `training/semantic_plan/configs/semantic_plan_sft_v1.yaml`
- Test: `tests/semantic_plan/test_training_prep.py`

**Interfaces:**
- Consumes:
  - split files under `training/semantic_plan/data/splits/`
  - accepted-source policy from Task 1
- Produces:
  - `build_bundle_manifest(...) -> dict`
  - stable config file fields for first run

- [ ] **Step 1: Write the failing manifest/config tests**

```python
from pathlib import Path
import json
import yaml


def test_first_run_bundle_manifest_has_expected_top_level_keys():
    path = Path("training/semantic_plan/manifests/first_run_bundle_manifest.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert set(data) >= {"bundle_name", "created_at", "train_sources", "dev_source", "test_source", "counts"}


def test_training_config_has_required_keys():
    path = Path("training/semantic_plan/configs/semantic_plan_sft_v1.yaml")
    cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert set(cfg) >= {
        "run_name",
        "base_model",
        "dataset_manifest",
        "train_file",
        "dev_file",
        "test_file",
        "max_seq_len",
        "per_device_batch_size",
        "gradient_accumulation_steps",
        "learning_rate",
        "num_train_epochs",
        "eval_steps",
        "save_steps",
        "seed",
        "output_dir",
    }
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/semantic_plan/test_training_prep.py -k "bundle_manifest or training_config" -q`

Expected: FAIL because the manifest and config files do not exist.

- [ ] **Step 3: Create first-run manifest and training config**

```json
{
  "bundle_name": "semantic-plan-first-run-ready-v1",
  "created_at": "2026-07-10",
  "train_sources": [
    "training/semantic_plan/data/splits/train_seed_v1.jsonl"
  ],
  "dev_source": "training/semantic_plan/data/splits/dev_v1.jsonl",
  "test_source": "training/semantic_plan/data/splits/test_v1.jsonl",
  "accepted_augmented_sources": [],
  "counts": {
    "train_seed": 100,
    "accepted_augmented": 0,
    "dev": 25,
    "test": 25
  },
  "review_requirements": {
    "train_seed": "approved",
    "accepted_augmented": "approved",
    "dev": "approved",
    "test": "approved"
  }
}
```

```yaml
run_name: semantic-plan-sft-v1
base_model: qwen2.5-1.5b-instruct
dataset_manifest: training/semantic_plan/manifests/first_run_bundle_manifest.json
train_file: training/semantic_plan/data/splits/train_seed_v1.jsonl
dev_file: training/semantic_plan/data/splits/dev_v1.jsonl
test_file: training/semantic_plan/data/splits/test_v1.jsonl
max_seq_len: 2048
per_device_batch_size: 4
gradient_accumulation_steps: 8
learning_rate: 2.0e-5
num_train_epochs: 3
warmup_ratio: 0.03
weight_decay: 0.01
eval_steps: 50
save_steps: 100
logging_steps: 10
seed: 42
output_dir: training/semantic_plan/runs/semantic-plan-sft-v1
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/semantic_plan/test_training_prep.py -k "bundle_manifest or training_config" -q`

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add training/semantic_plan/manifests/first_run_bundle_manifest.json training/semantic_plan/configs/semantic_plan_sft_v1.yaml tests/semantic_plan/test_training_prep.py
git commit -m "feat: add semantic plan first-run manifest and config contract"
```

## Task 4: Define Run Artifact Layout And Pre-Run Gate Logic

**Files:**
- Create: `training/semantic_plan/runs/README.md`
- Create: `training/semantic_plan/docs/pre_run_gate.md`
- Modify: `app/semantic_plan/training_prep.py`
- Test: `tests/semantic_plan/test_training_prep.py`

**Interfaces:**
- Consumes:
  - bundle manifest
  - training config
  - accepted/review policy
- Produces:
  - `check_pre_run_gate(manifest: dict, config: dict) -> list[str]`
  - artifact layout contract docs

- [ ] **Step 1: Write the failing pre-run gate tests**

```python
from app.semantic_plan.training_prep import check_pre_run_gate


def test_check_pre_run_gate_rejects_when_train_pool_is_below_first_run_target():
    manifest = {
        "counts": {"train_seed": 100, "accepted_augmented": 0, "dev": 25, "test": 25},
        "accepted_augmented_sources": [],
    }
    config = {"run_name": "semantic-plan-sft-v1", "output_dir": "training/semantic_plan/runs/semantic-plan-sft-v1"}
    errors = check_pre_run_gate(manifest, config)
    assert "accepted training pool below first-run target" in errors


def test_check_pre_run_gate_passes_when_basic_requirements_are_met():
    manifest = {
        "counts": {"train_seed": 100, "accepted_augmented": 750, "dev": 25, "test": 25},
        "accepted_augmented_sources": ["training/semantic_plan/data/augmented/accepted/batch_001.jsonl"],
    }
    config = {"run_name": "semantic-plan-sft-v1", "output_dir": "training/semantic_plan/runs/semantic-plan-sft-v1"}
    errors = check_pre_run_gate(manifest, config)
    assert errors == []
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/semantic_plan/test_training_prep.py -k "pre_run_gate" -q`

Expected: FAIL because `check_pre_run_gate` does not exist.

- [ ] **Step 3: Implement gate logic and artifact layout docs**

```python
def check_pre_run_gate(manifest: dict, config: dict) -> list[str]:
    errors: list[str] = []
    counts = manifest.get("counts", {})
    train_total = counts.get("train_seed", 0) + counts.get("accepted_augmented", 0)
    if train_total < 800:
        errors.append("accepted training pool below first-run target")
    if counts.get("dev", 0) <= 0:
        errors.append("dev split is missing")
    if counts.get("test", 0) <= 0:
        errors.append("test split is missing")
    if not config.get("run_name"):
        errors.append("run_name is required")
    if not config.get("output_dir"):
        errors.append("output_dir is required")
    return errors
```

`runs/README.md` should define:

- run directory naming
- required files: `manifest.json`, `dataset_manifest.json`, `training_config.yaml`
- subdirectories: `checkpoints/`, `exports/`, `metrics/`, `eval/`

`pre_run_gate.md` should list:

- data gate
- coverage gate
- reproducibility gate
- eval gate

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/semantic_plan/test_training_prep.py -k "pre_run_gate" -q`

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add training/semantic_plan/runs/README.md training/semantic_plan/docs/pre_run_gate.md app/semantic_plan/training_prep.py tests/semantic_plan/test_training_prep.py
git commit -m "feat: add semantic plan pre-run gate and run layout contract"
```

## Task 5: Verify The Full Training Preparation Layer End-To-End

**Files:**
- Modify: `tests/semantic_plan/test_training_prep.py`
- Verify docs and manifests under `training/semantic_plan/`

**Interfaces:**
- Consumes:
  - all preparation artifacts from Tasks 1-4
- Produces:
  - an end-to-end verified training-preparation layer ready for Phase 5

- [ ] **Step 1: Write the failing end-to-end preparation test**

```python
from pathlib import Path
import json
import yaml
from app.semantic_plan.training_prep import load_jsonl_records, render_training_example, check_pre_run_gate


def test_training_preparation_assets_work_together():
    manifest = json.loads(Path("training/semantic_plan/manifests/first_run_bundle_manifest.json").read_text(encoding="utf-8"))
    config = yaml.safe_load(Path("training/semantic_plan/configs/semantic_plan_sft_v1.yaml").read_text(encoding="utf-8"))
    train_records = load_jsonl_records(Path(manifest["train_sources"][0]))
    rendered = render_training_example(train_records[0])
    assert rendered["input"]
    assert rendered["target"].startswith("{")
    assert isinstance(check_pre_run_gate(manifest, config), list)
```

- [ ] **Step 2: Run the test to verify integration gaps**

Run: `uv run pytest tests/semantic_plan/test_training_prep.py -q`

Expected: FAIL until all helper functions, manifests, and docs are aligned.

- [ ] **Step 3: Finish integration details and align wording**

Make sure:

- manifest paths match actual repo paths
- config points to manifest and run output consistently
- helper code reads current split files without ad hoc conversion
- docs use the same first-run threshold and terminology

- [ ] **Step 4: Run focused semantic-plan verification**

Run: `uv run pytest tests/semantic_plan/test_training_prep.py tests/semantic_plan -q`

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add app/semantic_plan training/semantic_plan tests/semantic_plan/test_training_prep.py
git commit -m "test: verify semantic plan training preparation end to end"
```

## Final Verification

- [ ] Run the training-preparation focused tests:

```bash
uv run pytest tests/semantic_plan/test_training_prep.py -q
```

Expected: PASS

- [ ] Run the broader semantic-plan suite:

```bash
uv run pytest tests/semantic_plan -q
```

Expected: PASS

- [ ] Verify required preparation artifacts exist:

```bash
Get-ChildItem training/semantic_plan -Recurse | Select-String -Pattern "semantic-plan-sft-v1|first_run_bundle_manifest|training_bundle_contract|pre_run_gate" -SimpleMatch
```

Expected: paths and docs resolve under `training/semantic_plan/` and `app/semantic_plan/`.

## Self-Review

### Spec coverage

- Accepted training bundle contract: Tasks 1 and 3.
- Training rendering contract: Task 2.
- Training config contract: Task 3.
- Artifact layout contract: Task 4.
- Pre-run go/no-go checklist: Task 4.
- End-to-end readiness verification: Task 5.

### Placeholder scan

- No placeholder markers or vague deferred implementation steps remain.
- Every task includes exact files, concrete commands, and representative code or content.

### Type consistency

- `render_training_example`, `validate_training_source_record`, `load_jsonl_records`, and `check_pre_run_gate` are defined before later tasks depend on them.
- Manifest path and config path naming are kept consistent around `semantic-plan-sft-v1` and `first_run_bundle_manifest.json`.

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-07-10-semantic-plan-training-preparation-implementation.md`. Two execution options:

**1. Subagent-Driven (recommended)** - I dispatch a fresh subagent per task, review between tasks, fast iteration

**2. Inline Execution** - Execute tasks in this session using executing-plans, batch execution with checkpoints

Which approach?
