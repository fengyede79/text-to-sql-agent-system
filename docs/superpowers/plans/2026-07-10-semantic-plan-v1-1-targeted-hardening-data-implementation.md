# Semantic Plan V1.1 Targeted Hardening Data Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 生成 V1.1 targeted hardening 训练数据，构建 `first_run_v1_1` SFT bundle，并导出可上传 DSW 的 `semantic-plan-sft-v1-1-cloud-package.zip`。

**Architecture:** 只在离线训练数据层工作：新增 hardening source generator、bundle gate 和对应 pytest；`first_run_v1_1/train.jsonl` 由 `first_run_v2/train.jsonl` 追加 260 条 hardening SFT records，dev/test 原样复用 `first_run_v2`。配置切到 `semantic-plan-sft-v1-1` 后导出新的云端包，不修改 runtime、不接 `app/agent/`、不扩 schema。

**Tech Stack:** Python, pytest, JSONL, PyYAML, existing `app.semantic_plan.types.SemanticPlan`, existing SFT chat-template format, PowerShell package export.

## Global Constraints

- 不修改 `SemanticPlan` schema。
- 不修改 runtime query 行为。
- 不接入 `app/agent/`。
- 不把 hardening 样本放入 dev/test。
- 不把 prompt-only 实验结果当作通过条件。
- 不用 normalize/postprocess 掩盖模型输出问题。
- 不把训练数据推到公开 GitHub。
- hardening source 总数必须为 `260`。
- hardening slice 数量必须为 `enum_boundary=80`、`comparison_boundary=60`、`time_filter_boundary=50`、`risk_flags=40`、`clarification=30`。
- `first_run_v1_1` split 必须为 `train=1359`、`dev=100`、`test=100`。
- V1.1 run name 必须为 `semantic-plan-sft-v1-1`。
- V1.1 bundle version 必须为 `first_run_v1_1`。

---

## File Structure

### Create

- `training/semantic_plan/data/hardening/__init__.py`
  - 让 hardening generator/gate 可被模块化导入。
- `training/semantic_plan/data/hardening/build_v1_1.py`
  - 生成 260 条 V1.1 hardening source records，转换为 SFT records，构建 `first_run_v1_1` bundle。
- `training/semantic_plan/data/hardening/bundle_gate_v1_1.py`
  - 独立验收 hardening source 和 `first_run_v1_1` bundle。
- `tests/semantic_plan/test_hardening_v1_1_bundle.py`
  - TDD 验收：数量、schema、enum、隔离、manifest、bundle 规模。
- `training/semantic_plan/data/hardening/v1_1/*.jsonl`
  - generator 输出的 source records。
- `training/semantic_plan/sft/bundles/first_run_v1_1/*.jsonl`
  - generator 输出的 SFT bundle。

### Modify

- `training/semantic_plan/sft/config.yaml`
  - 切换 run identity、bundle paths、artifact paths 到 V1.1。
- `training/semantic_plan/sft/export_cloud_package.ps1`
  - 打包 `first_run_v1_1` bundle，并输出 V1.1 package 内容。
- `training/semantic_plan/sft/run_cloud.sh`
  - 保持模块方式执行；必要时只更新日志中的 run name，不改训练逻辑。

### Git / Storage Rule

- `semantic-plan-sft-v1-1-cloud-package.zip` 只作为本地上传产物，不加入 git。
- V1.1 训练数据只允许保留在本地或上传 DSW，不推送公开 GitHub。
- 如果需要版本化训练数据，必须先切到私有仓库或私有对象存储。
- 本计划中的 commit 步骤仅用于本地 checkpoint；执行前必须重新确认当前 remote 是否公开。

---

## Task 1: 写 V1.1 Hardening Bundle Failing Tests

**Files:**
- Create: `tests/semantic_plan/test_hardening_v1_1_bundle.py`

**Interfaces:**
- Consumes:
  - `training/semantic_plan/data/hardening/v1_1/*.jsonl`
  - `training/semantic_plan/sft/bundles/first_run_v1_1/*.jsonl`
  - `app.semantic_plan.types.SemanticPlan`
- Produces:
  - Failing tests defining exact V1.1 data contract.

- [ ] **Step 1: Create the failing test file**

Create `tests/semantic_plan/test_hardening_v1_1_bundle.py`:

```python
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from app.semantic_plan.types import SemanticPlan


PROJECT_ROOT = Path(__file__).resolve().parents[2]
HARDENING_DIR = PROJECT_ROOT / "training" / "semantic_plan" / "data" / "hardening" / "v1_1"
BUNDLE_DIR = PROJECT_ROOT / "training" / "semantic_plan" / "sft" / "bundles" / "first_run_v1_1"

EXPECTED_SLICES = {
    "enum_boundary": 80,
    "comparison_boundary": 60,
    "time_filter_boundary": 50,
    "risk_flags": 40,
    "clarification": 30,
}

ALLOWED_FILTER_SEMANTIC_TYPES = {
    "region",
    "store",
    "product",
    "customer",
    "channel",
    "membership",
    "date",
    "unknown",
}
ALLOWED_FILTER_OPERATORS = {"=", "!=", ">", ">=", "<", "<=", "contains", "in"}
ALLOWED_COMPARISON_TYPES = {"none", "ranking", "trend", "wow", "mom", "yoy", "difference"}
ALLOWED_ACTIONS = {"run_query", "ask_clarification", "direct_message"}
ALLOWED_INTENTS = {
    "data_query",
    "ambiguous_data_query",
    "unsupported",
    "chitchat",
    "security_risk",
}
FORBIDDEN_RETRIEVAL_TOKENS = {
    "select",
    "from",
    "where",
    "group by",
    "order by",
    "limit",
    "users",
    "orders",
    "order_items",
    "customer_id",
    "store_id",
    "sku_id",
}


def load_jsonl(path: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def hardening_records() -> list[dict]:
    records: list[dict] = []
    for slice_name in EXPECTED_SLICES:
        records.extend(load_jsonl(HARDENING_DIR / f"{slice_name}.jsonl"))
    return records


def assistant_plan(record: dict) -> dict:
    return json.loads(record["messages"][2]["content"])


def test_hardening_source_files_exist_with_expected_counts() -> None:
    for slice_name, expected_count in EXPECTED_SLICES.items():
        path = HARDENING_DIR / f"{slice_name}.jsonl"
        assert path.exists(), path
        rows = load_jsonl(path)
        assert len(rows) == expected_count


def test_hardening_source_records_are_approved_and_schema_valid() -> None:
    rows = hardening_records()
    assert len(rows) == sum(EXPECTED_SLICES.values())

    for row in rows:
        assert row["source"] == "accepted_hardening"
        assert row["review"]["review_status"] == "approved"
        assert row["review"]["reviewer"] == "codex"
        SemanticPlan.model_validate(row["output"])


def test_hardening_outputs_respect_strict_enums() -> None:
    for row in hardening_records():
        output = row["output"]
        assert output["action"] in ALLOWED_ACTIONS
        assert output["intent"] in ALLOWED_INTENTS
        assert output["comparison"]["type"] in ALLOWED_COMPARISON_TYPES
        for filter_item in output["filters"]:
            assert filter_item["semantic_type"] in ALLOWED_FILTER_SEMANTIC_TYPES
            assert filter_item["operator"] in ALLOWED_FILTER_OPERATORS


def test_hardening_retrieval_queries_do_not_leak_sql_or_physical_schema() -> None:
    for row in hardening_records():
        text = " ".join(row["output"].get("retrieval_queries", [])).lower()
        for token in FORBIDDEN_RETRIEVAL_TOKENS:
            assert token not in text


def test_first_run_v1_1_bundle_counts_and_manifest() -> None:
    train = load_jsonl(BUNDLE_DIR / "train.jsonl")
    dev = load_jsonl(BUNDLE_DIR / "dev.jsonl")
    test = load_jsonl(BUNDLE_DIR / "test.jsonl")
    manifest = json.loads((BUNDLE_DIR / "bundle_manifest.json").read_text(encoding="utf-8"))

    assert len(train) == 1359
    assert len(dev) == 100
    assert len(test) == 100
    assert manifest["bundle_version"] == "first_run_v1_1"
    assert manifest["train"]["count"] == 1359
    assert manifest["dev"]["count"] == 100
    assert manifest["test"]["count"] == 100
    assert manifest["hardening"]["total"] == 260
    assert manifest["hardening"]["slices"] == EXPECTED_SLICES


def test_first_run_v1_1_dev_test_do_not_include_hardening_samples() -> None:
    for split_name in ["dev", "test"]:
        for row in load_jsonl(BUNDLE_DIR / f"{split_name}.jsonl"):
            meta = row["_meta"]
            assert meta.get("source") != "accepted_hardening"
            assert "hardening_v1_1" not in meta.get("tags", [])


def test_first_run_v1_1_sft_records_are_schema_valid_and_isolated() -> None:
    ids: list[str] = []
    inputs: list[str] = []

    for split_name in ["train", "dev", "test"]:
        rows = load_jsonl(BUNDLE_DIR / f"{split_name}.jsonl")
        for row in rows:
            assert [m["role"] for m in row["messages"]] == ["system", "user", "assistant"]
            SemanticPlan.model_validate(assistant_plan(row))
            ids.append(row["_meta"]["sample_id"])
            inputs.append(row["messages"][1]["content"])

    id_counts = Counter(ids)
    input_counts = Counter(inputs)
    assert [sid for sid, count in id_counts.items() if count > 1] == []
    assert [text for text, count in input_counts.items() if count > 1] == []
```

- [ ] **Step 2: Run the new test and verify it fails**

Run:

```powershell
uv run pytest tests/semantic_plan/test_hardening_v1_1_bundle.py -q
```

Expected:

```text
FAILED ... first_run_v1_1 ...
```

The failure is expected because generator and bundle do not exist yet.

- [ ] **Step 3: Commit the failing contract test**

Only commit if the current branch is being used as a local checkpoint and will not be pushed to a public remote with training data.

Run:

```powershell
git add tests/semantic_plan/test_hardening_v1_1_bundle.py
git commit -m "test: define semantic plan v1.1 hardening bundle contract"
```

---

## Task 2: Implement V1.1 Hardening Generator

**Files:**
- Create: `training/semantic_plan/data/hardening/__init__.py`
- Create: `training/semantic_plan/data/hardening/build_v1_1.py`

**Interfaces:**
- Consumes:
  - `training/semantic_plan/sft/bundles/first_run_v2/train.jsonl`
  - `training/semantic_plan/sft/bundles/first_run_v2/dev.jsonl`
  - `training/semantic_plan/sft/bundles/first_run_v2/test.jsonl`
- Produces:
  - `build_all() -> None`
  - hardening source JSONL files
  - `first_run_v1_1` SFT bundle

- [ ] **Step 1: Create package marker**

Create `training/semantic_plan/data/hardening/__init__.py`:

```python
"""Semantic Plan targeted hardening data builders."""
```

- [ ] **Step 2: Write generator module skeleton**

Create `training/semantic_plan/data/hardening/build_v1_1.py` with these public constants and helpers:

```python
from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from app.semantic_plan.types import SemanticPlan
from training.semantic_plan.sft.convert_gold_to_sft import _sample_to_sft_record


PROJECT_ROOT = Path(__file__).resolve().parents[4]
HARDENING_DIR = PROJECT_ROOT / "training" / "semantic_plan" / "data" / "hardening" / "v1_1"
SOURCE_BUNDLE_DIR = PROJECT_ROOT / "training" / "semantic_plan" / "sft" / "bundles" / "first_run_v2"
TARGET_BUNDLE_DIR = PROJECT_ROOT / "training" / "semantic_plan" / "sft" / "bundles" / "first_run_v1_1"

EXPECTED_SLICES = {
    "enum_boundary": 80,
    "comparison_boundary": 60,
    "time_filter_boundary": 50,
    "risk_flags": 40,
    "clarification": 30,
}


@dataclass(frozen=True)
class HardeningCase:
    slice_name: str
    input: str
    output: dict
    tags: list[str]


def write_jsonl(path: Path, rows: Iterable[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False, sort_keys=True) for row in rows) + "\n",
        encoding="utf-8",
    )


def load_jsonl(path: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
```

- [ ] **Step 3: Add SemanticPlan output builders**

Add these functions:

```python
def base_output(
    *,
    action: str = "run_query",
    intent: str = "data_query",
    query: str,
    metrics: list[str] | None = None,
    dimensions: list[str] | None = None,
    filters: list[dict] | None = None,
    time_text: str = "",
    comparison: dict | None = None,
    missing_slots: list[str] | None = None,
    retrieval_queries: list[str] | None = None,
    risk_flags: list[str] | None = None,
    confidence: float = 0.9,
    reason: str = "v1_1_targeted_hardening",
) -> dict:
    return {
        "action": action,
        "intent": intent,
        "normalized_query": query,
        "metrics": metrics or [],
        "dimensions": dimensions or [],
        "filters": filters or [],
        "time_range": {
            "text": time_text,
            "normalized": None,
            "grain": None,
        },
        "comparison": comparison or {
            "type": "none",
            "target": None,
            "direction": None,
            "limit": None,
            "text": "",
        },
        "missing_slots": missing_slots or [],
        "retrieval_queries": retrieval_queries or [query],
        "risk_flags": risk_flags or [],
        "confidence": confidence,
        "reason": reason,
    }


def filter_item(field: str, operator: str, value: str, semantic_type: str) -> dict:
    return {
        "field": field,
        "operator": operator,
        "value": value,
        "semantic_type": semantic_type,
    }


def comparison_item(
    type_: str,
    *,
    target: str | None = None,
    direction: str | None = None,
    limit: int | None = None,
    text: str = "",
) -> dict:
    return {
        "type": type_,
        "target": target,
        "direction": direction,
        "limit": limit,
        "text": text,
    }
```

- [ ] **Step 4: Implement case factories**

Implement five factory functions:

```python
def make_enum_boundary_cases() -> list[HardeningCase]:
    ...

def make_comparison_boundary_cases() -> list[HardeningCase]:
    ...

def make_time_filter_boundary_cases() -> list[HardeningCase]:
    ...

def make_risk_flag_cases() -> list[HardeningCase]:
    ...

def make_clarification_cases() -> list[HardeningCase]:
    ...
```

Required generation pattern:

```python
def make_enum_boundary_cases() -> list[HardeningCase]:
    cases: list[HardeningCase] = []
    brands = ["耐克", "阿迪达斯", "优衣库", "小米", "华为", "苹果", "李宁", "安踏"]
    channels = ["抖音", "天猫", "京东", "小程序"]
    metrics = ["销售额", "订单量", "退款金额", "复购人数"]
    for i in range(80):
        brand = brands[i % len(brands)]
        channel = channels[i % len(channels)]
        metric = metrics[i % len(metrics)]
        query = f"最近30天{channel}渠道{brand}品牌的{metric}是多少"
        output = base_output(
            query=query,
            metrics=[metric],
            dimensions=["品牌", "渠道"],
            filters=[
                filter_item("品牌", "=", brand, "unknown"),
                filter_item("渠道", "=", channel, "channel"),
            ],
            time_text="最近30天",
            retrieval_queries=[metric, "品牌", brand, "渠道", channel, "最近30天"],
        )
        cases.append(HardeningCase("enum_boundary", query, output, ["hardening_v1_1", "enum_boundary"]))
    return cases
```

For the other four factories, follow the same explicit loop style and enforce:

- `comparison_boundary`: exactly 60 cases, only `ranking/trend/wow/mom/yoy/difference`.
- `time_filter_boundary`: exactly 50 cases, time in `time_range`, no `semantic_type="time"`.
- `risk_flags`: exactly 40 cases, `action="direct_message"`, `intent="security_risk"`, risk_flags non-empty.
- `clarification`: exactly 30 cases, `action="ask_clarification"`, `intent="ambiguous_data_query"`, missing_slots non-empty.

- [ ] **Step 5: Convert source records and build bundle**

Add:

```python
def source_record(case: HardeningCase, index: int) -> dict:
    SemanticPlan.model_validate(case.output)
    return {
        "sample_id": f"sp-hardening-v1-1-{index:03d}",
        "input": case.input,
        "output": case.output,
        "tags": case.tags,
        "source": "accepted_hardening",
        "review": {
            "review_status": "approved",
            "reviewer": "codex",
            "notes": f"v1_1 targeted hardening: {case.slice_name}",
        },
    }


def all_cases() -> list[HardeningCase]:
    return (
        make_enum_boundary_cases()
        + make_comparison_boundary_cases()
        + make_time_filter_boundary_cases()
        + make_risk_flag_cases()
        + make_clarification_cases()
    )


def write_source_files(records: list[dict]) -> None:
    by_slice: dict[str, list[dict]] = {name: [] for name in EXPECTED_SLICES}
    for record in records:
        for slice_name in EXPECTED_SLICES:
            if slice_name in record["tags"]:
                by_slice[slice_name].append(record)
                break

    for slice_name, expected in EXPECTED_SLICES.items():
        rows = by_slice[slice_name]
        if len(rows) != expected:
            raise RuntimeError(f"{slice_name}: expected {expected}, got {len(rows)}")
        write_jsonl(HARDENING_DIR / f"{slice_name}.jsonl", rows)


def build_bundle(records: list[dict]) -> None:
    TARGET_BUNDLE_DIR.mkdir(parents=True, exist_ok=True)
    base_train = load_jsonl(SOURCE_BUNDLE_DIR / "train.jsonl")
    hardening_sft = [_sample_to_sft_record(record) for record in records]
    write_jsonl(TARGET_BUNDLE_DIR / "train.jsonl", base_train + hardening_sft)
    shutil.copyfile(SOURCE_BUNDLE_DIR / "dev.jsonl", TARGET_BUNDLE_DIR / "dev.jsonl")
    shutil.copyfile(SOURCE_BUNDLE_DIR / "test.jsonl", TARGET_BUNDLE_DIR / "test.jsonl")
```

- [ ] **Step 6: Write manifests and CLI**

Add:

```python
def write_manifests(records: list[dict]) -> None:
    generated_at = datetime.now(timezone.utc).isoformat()
    manifest = {
        "bundle_version": "first_run_v1_1",
        "generated_at": generated_at,
        "source_bundle": "first_run_v2",
        "train": {"count": len(load_jsonl(TARGET_BUNDLE_DIR / "train.jsonl"))},
        "dev": {"count": len(load_jsonl(TARGET_BUNDLE_DIR / "dev.jsonl"))},
        "test": {"count": len(load_jsonl(TARGET_BUNDLE_DIR / "test.jsonl"))},
        "hardening": {
            "total": len(records),
            "source": "accepted_hardening",
            "slices": EXPECTED_SLICES,
        },
    }
    (TARGET_BUNDLE_DIR / "bundle_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (HARDENING_DIR / "hardening_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    audit = {
        "generated_at": generated_at,
        "total": len(records),
        "validator_errors": 0,
        "review_status": "approved",
        "notes": "All generated V1.1 hardening records passed SemanticPlan validation before SFT conversion.",
    }
    (HARDENING_DIR / "hardening_audit.json").write_text(
        json.dumps(audit, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def build_all() -> None:
    cases = all_cases()
    records = [source_record(case, i + 1) for i, case in enumerate(cases)]
    write_source_files(records)
    build_bundle(records)
    write_manifests(records)
    print("[OK] V1.1 hardening source records:", len(records))
    print("[OK] V1.1 bundle:", TARGET_BUNDLE_DIR)


if __name__ == "__main__":
    build_all()
```

- [ ] **Step 7: Generate data**

Run:

```powershell
uv run python -m training.semantic_plan.data.hardening.build_v1_1
```

Expected:

```text
[OK] V1.1 hardening source records: 260
[OK] V1.1 bundle: ...
```

- [ ] **Step 8: Run tests**

Run:

```powershell
uv run pytest tests/semantic_plan/test_hardening_v1_1_bundle.py -q
```

Expected:

```text
7 passed
```

- [ ] **Step 9: Commit generator and generated data**

Only commit if the current branch is local/private. Do not push generated data to the public GitHub remote.

Run:

```powershell
git add training/semantic_plan/data/hardening tests/semantic_plan/test_hardening_v1_1_bundle.py training/semantic_plan/sft/bundles/first_run_v1_1
git commit -m "feat: add semantic plan v1.1 hardening data bundle"
```

---

## Task 3: Add Independent V1.1 Bundle Gate

**Files:**
- Create: `training/semantic_plan/data/hardening/bundle_gate_v1_1.py`

**Interfaces:**
- Consumes:
  - `training/semantic_plan/data/hardening/v1_1/*.jsonl`
  - `training/semantic_plan/sft/bundles/first_run_v1_1/*.jsonl`
- Produces:
  - CLI exit code `0` only when the V1.1 hardening bundle passes.

- [ ] **Step 1: Write gate module**

Create `training/semantic_plan/data/hardening/bundle_gate_v1_1.py`:

```python
from __future__ import annotations

import sys

from tests.semantic_plan.test_hardening_v1_1_bundle import (
    test_first_run_v1_1_bundle_counts_and_manifest,
    test_first_run_v1_1_dev_test_do_not_include_hardening_samples,
    test_first_run_v1_1_sft_records_are_schema_valid_and_isolated,
    test_hardening_outputs_respect_strict_enums,
    test_hardening_retrieval_queries_do_not_leak_sql_or_physical_schema,
    test_hardening_source_files_exist_with_expected_counts,
    test_hardening_source_records_are_approved_and_schema_valid,
)


CHECKS = [
    test_hardening_source_files_exist_with_expected_counts,
    test_hardening_source_records_are_approved_and_schema_valid,
    test_hardening_outputs_respect_strict_enums,
    test_hardening_retrieval_queries_do_not_leak_sql_or_physical_schema,
    test_first_run_v1_1_bundle_counts_and_manifest,
    test_first_run_v1_1_dev_test_do_not_include_hardening_samples,
    test_first_run_v1_1_sft_records_are_schema_valid_and_isolated,
]


def main() -> int:
    failed: list[str] = []
    for check in CHECKS:
        try:
            check()
            print(f"[PASS] {check.__name__}")
        except Exception as exc:
            failed.append(check.__name__)
            print(f"[FAIL] {check.__name__}: {exc}")
    print(f"Results: {len(CHECKS) - len(failed)}/{len(CHECKS)} passed")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 2: Run gate**

Run:

```powershell
uv run python -m training.semantic_plan.data.hardening.bundle_gate_v1_1
```

Expected:

```text
Results: 7/7 passed
```

- [ ] **Step 3: Commit gate**

Only commit if the current branch is local/private. Do not push generated data to the public GitHub remote.

Run:

```powershell
git add training/semantic_plan/data/hardening/bundle_gate_v1_1.py
git commit -m "test: add semantic plan v1.1 hardening bundle gate"
```

---

## Task 4: Switch Local SFT Config to V1.1

**Files:**
- Modify: `training/semantic_plan/sft/config.yaml`

**Interfaces:**
- Consumes:
  - `training/semantic_plan/sft/bundles/first_run_v1_1/`
- Produces:
  - SFT scripts use `semantic-plan-sft-v1-1` and `first_run_v1_1`.

- [ ] **Step 1: Update config values**

Modify `training/semantic_plan/sft/config.yaml`:

```yaml
run:
  run_name: semantic-plan-sft-v1-1
  run_id: semantic-plan-sft-v1-1
  mode: first_run_v1_1
  note: "Semantic Plan SFT V1.1 with targeted schema-boundary hardening data."

data:
  format: chat_template_v1
  bundle_version: first_run_v1_1
  train_path: training/semantic_plan/sft/bundles/first_run_v1_1/train.jsonl
  dev_path: training/semantic_plan/sft/bundles/first_run_v1_1/dev.jsonl
  test_path: training/semantic_plan/sft/bundles/first_run_v1_1/test.jsonl
  meta_field: _meta

prediction:
  max_new_tokens: 256
  temperature: 0.0
  do_sample: false
  dev_output: training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-1/eval/dev_predictions.jsonl
  test_output: training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-1/eval/test_predictions.jsonl

evaluation:
  dev_gold: training/semantic_plan/data/splits/dev_v2.jsonl
  test_gold: training/semantic_plan/data/splits/test_v2.jsonl
  dev_report_dir: training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-1/eval/dev_report
  test_report_dir: training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-1/eval/test_report

artifacts:
  runs_dir: training/semantic_plan/artifacts/runs
  final_model_dir: training/semantic_plan/artifacts/final
  reports_dir: training/semantic_plan/artifacts/reports
  pilot_run_dir: training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-1
  pilot_adapter_dir: training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-1/exports/adapter
```

Keep existing model, LoRA and training hyperparameters unchanged.

- [ ] **Step 2: Run pre-run gate**

Run:

```powershell
uv run python -m training.semantic_plan.sft.pre_run_gate
```

Expected:

```text
[PASS] Pre-run gate passed. Training may proceed.
```

- [ ] **Step 3: Run dry-run**

Run:

```powershell
uv run python -m training.semantic_plan.sft.train_sft --dry-run
```

Expected:

```text
[PASS] Dry run complete.
```

- [ ] **Step 4: Commit config**

Only commit if the current branch is local/private. Do not push generated data to the public GitHub remote.

Run:

```powershell
git add training/semantic_plan/sft/config.yaml
git commit -m "chore: switch semantic plan sft config to v1.1 bundle"
```

---

## Task 5: Update Cloud Package Export for V1.1

**Files:**
- Modify: `training/semantic_plan/sft/export_cloud_package.ps1`
- Modify: `training/semantic_plan/sft/run_cloud.sh` if its printed run label still says V1.

**Interfaces:**
- Consumes:
  - `training/semantic_plan/sft/bundles/first_run_v1_1/`
  - V1.1 `config.yaml`
- Produces:
  - `training/semantic_plan/sft/cloud_package/`
  - `semantic-plan-sft-v1-1-cloud-package.zip`

- [ ] **Step 1: Update bundle source in export script**

Change:

```powershell
$BundleSrc = Join-Path $SftDir "bundles\first_run_v2"
$BundleDst = Join-Path $PackageDir "training\semantic_plan\sft\bundles\first_run_v2"
```

to:

```powershell
$BundleSrc = Join-Path $SftDir "bundles\first_run_v1_1"
$BundleDst = Join-Path $PackageDir "training\semantic_plan\sft\bundles\first_run_v1_1"
```

Change the status line to:

```powershell
Write-Host "[OK] training/semantic_plan/sft/bundles/first_run_v1_1/ (4 files)"
```

- [ ] **Step 2: Export cloud package**

Run:

```powershell
.\training\semantic_plan\sft\export_cloud_package.ps1
```

Expected:

```text
[PASS] Cloud package exported to: ...
```

- [ ] **Step 3: Validate package pre-run gate**

Run:

```powershell
Push-Location .\training\semantic_plan\sft\cloud_package
uv run python -m training.semantic_plan.sft.pre_run_gate
Pop-Location
```

Expected:

```text
[PASS] Pre-run gate passed. Training may proceed.
```

- [ ] **Step 4: Validate package dry-run**

Run:

```powershell
Push-Location .\training\semantic_plan\sft\cloud_package
uv run python -m training.semantic_plan.sft.train_sft --dry-run
Pop-Location
```

Expected:

```text
[PASS] Dry run complete.
```

- [ ] **Step 5: Create V1.1 upload zip**

Run:

```powershell
Compress-Archive -Path "training\semantic_plan\sft\cloud_package\*" -DestinationPath "semantic-plan-sft-v1-1-cloud-package.zip" -Force
```

Expected:

```text
semantic-plan-sft-v1-1-cloud-package.zip
```

- [ ] **Step 6: Record export update without committing the zip**

Do not add `semantic-plan-sft-v1-1-cloud-package.zip` to git.

Run:

```powershell
git add training/semantic_plan/sft/export_cloud_package.ps1 training/semantic_plan/sft/run_cloud.sh
git commit -m "chore: export semantic plan v1.1 cloud package"
```

---

## Task 6: Full Local Verification and Handoff

**Files:**
- Read/verify only:
  - `training/semantic_plan/data/hardening/v1_1/hardening_manifest.json`
  - `training/semantic_plan/sft/bundles/first_run_v1_1/bundle_manifest.json`
  - `training/semantic_plan/sft/cloud_package/`

**Interfaces:**
- Consumes all previous tasks.
- Produces final local acceptance evidence and DSW upload instructions.

- [ ] **Step 1: Run semantic-plan test suite**

Run:

```powershell
uv run pytest tests/semantic_plan -q
```

Expected:

```text
passed
```

- [ ] **Step 2: Run hardening gate**

Run:

```powershell
uv run python -m training.semantic_plan.data.hardening.bundle_gate_v1_1
```

Expected:

```text
Results: 7/7 passed
```

- [ ] **Step 3: Run SFT pre-run gate**

Run:

```powershell
uv run python -m training.semantic_plan.sft.pre_run_gate
```

Expected:

```text
[PASS] Pre-run gate passed. Training may proceed.
```

- [ ] **Step 4: Run SFT dry-run**

Run:

```powershell
uv run python -m training.semantic_plan.sft.train_sft --dry-run
```

Expected:

```text
[PASS] Dry run complete.
```

- [ ] **Step 5: Confirm zip exists**

Run:

```powershell
Get-Item .\semantic-plan-sft-v1-1-cloud-package.zip | Select-Object FullName,Length
```

Expected:

```text
FullName ... semantic-plan-sft-v1-1-cloud-package.zip
Length   > 0
```

- [ ] **Step 6: Write final local handoff**

Report exactly:

```text
V1.1 local data hardening complete.

Bundle:
- training/semantic_plan/sft/bundles/first_run_v1_1/
- train 1359
- dev 100
- test 100
- hardening added 260

Upload:
- semantic-plan-sft-v1-1-cloud-package.zip

Cloud target:
- /mnt/workspace/semantic-plan-sft-v1-1

Do not overwrite:
- /mnt/workspace/semantic-plan-sft-v1
```

- [ ] **Step 7: Commit verification docs if created**

If a review note or handoff doc is added, commit only docs and never include the zip or private training artifacts intended for DSW upload:

```powershell
git add <review-or-handoff-doc>
git commit -m "docs: record semantic plan v1.1 hardening handoff"
```

---

## Self-Review

Spec coverage:

- V1.1 hardening data generation is covered by Tasks 1-3.
- V1.1 config switch is covered by Task 4.
- Cloud packaging is covered by Task 5.
- Full local verification and handoff are covered by Task 6.
- Runtime exclusion is enforced by Global Constraints and no task touches `app/agent/`.

Placeholder scan:

- No placeholder markers are intentionally left in the plan.
- No open-ended “add validation” without exact test/gate criteria.
- All commands include expected outcomes.

Type consistency:

- `EXPECTED_SLICES` is consistent across tests and generator.
- `first_run_v1_1` naming is consistent across bundle, config and export.
- `semantic-plan-sft-v1-1` naming is consistent across run identity and artifacts.

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-07-10-semantic-plan-v1-1-targeted-hardening-data-implementation.md`. Two execution options:

1. Subagent-Driven (recommended) - one fresh subagent per task, review between tasks, lower risk for data-contract work.
2. Inline Execution - execute tasks in this session using checkpoints after each task.

Which approach?
