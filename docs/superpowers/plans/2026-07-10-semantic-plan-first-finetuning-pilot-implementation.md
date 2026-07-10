# Semantic Plan 云端 Pilot 微调与正式数据扩建实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在本地无 GPU 的前提下，先用现有 100/25/25 SFT bundle 在云端跑通 Semantic Plan pilot SFT 闭环，同时制定并验收 1000+ 正式训练数据扩建方案。

**Architecture:** 本地只负责数据准备、配置冻结、脚本测试、云端包导出和结果验收；真实训练、adapter 导出和模型预测在云端 GPU 环境执行。本计划不接入 runtime，不影响 LangGraph、retrieval、SQL 链路；云端训练脚本读取 `training/semantic_plan/sft/config.yaml` 和明确版本的 SFT bundle，输出到单独的 run 目录；预测脚本把模型输出转换为现有 `SemanticPlanPredictionRecord` JSONL，再复用 `app.semantic_plan.eval_runner.run_semantic_plan_eval()` 生成报告。

**Tech Stack:** Python, pytest, PyYAML, JSONL, Hugging Face Transformers, PEFT, TRL, PyTorch, 现有 `app.semantic_plan` validator/scorer/eval runner。

## Global Constraints

- 本计划只做 `pilot run / dry run`，不能宣称正式第一轮微调完成。
- 当前 bundle 为 `train=100`、`dev=25`、`test=25`，低于正式第一轮 `800-1000` accepted train pool 目标。
- 本地没有 GPU；真实训练必须在云端 GPU 机器执行。
- 本地允许执行 dry run、数据转换、脚本单元测试、结果评估和文档验收。
- 现有 150 条 pilot 数据暂时不改，作为链路验证集固定使用。
- 正式第一轮数据必须另建 `first_run_v1` bundle，目标 `train>=1000`，且只允许 approved gold / accepted augmented 样本进入 train。
- 不修改 runtime query 行为。
- 不修改 `extract_keywords`。
- 不修改 `SemanticPlan` schema 或 validator 语义。
- 模型输出必须继续经过 JSON 提取、`parse_semantic_plan()` 和 scorer。
- `_meta` 字段只用于追踪，不进入训练 loss。
- 训练产物必须写入 `training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-pilot/`。
- 云端产物回传后才能在本地进入验收；不能只凭云端日志口头判断通过。

---

## File Structure

### Create

- `training/semantic_plan/sft/train_sft.py`
  - 读取配置和 SFT bundle，执行 Qwen2.5-Instruct + LoRA pilot SFT，保存 adapter、日志、resolved config 和 run manifest。
- `training/semantic_plan/sft/predict_sft.py`
  - 加载 base model + pilot adapter，对 dev/test SFT 文件生成 raw prediction JSONL。
- `training/semantic_plan/sft/evaluate_pilot.py`
  - 调用现有 semantic-plan eval runner，生成 `summary.json` 和 `summary.md`。
- `training/semantic_plan/sft/run_cloud_pilot.sh`
  - 云端 GPU 机器上执行训练、预测、评估。
- `training/semantic_plan/sft/export_cloud_package.ps1`
  - 本地导出上传云端所需的代码、配置和 pilot bundle。
- `tests/semantic_plan/test_sft_pilot_scripts.py`
  - 用轻量单元测试覆盖配置解析、路径约定、预测记录格式和评估入口。
- `docs/semantic_plan_first_finetuning_pilot_runbook.md`
  - 中文 runbook，说明怎么准备云端环境、怎么跑 pilot、怎么下载结果、怎么看结果、什么时候不能进入正式第一轮。
- `docs/semantic_plan_1000_sample_expansion_plan.md`
  - 正式第一轮 1000+ 数据扩建方案、批次设计、人工验收规则和 go/no-go 标准。

### Modify

- `training/semantic_plan/sft/config.yaml`
  - 增加 pilot run 的显式 `run_name`、`run_id`、`prediction`、`evaluation` 配置。
- `training/semantic_plan/sft/format_spec.md`
  - 补充 pilot 训练时 `_meta` 不参与 loss 的落地规则。

---

## Task 0: 制定 1000+ 正式训练数据扩建方案并完成验收

**Files:**
- Create: `docs/semantic_plan_1000_sample_expansion_plan.md`
- Create: `training/semantic_plan/data/augmented/accepted/README.md`
- Create: `training/semantic_plan/data/augmented/review_queue/README.md`
- Create: `training/semantic_plan/sft/bundles/first_run_v1/README.md`

**Interfaces:**
- Consumes:
  - `training/semantic_plan/data/splits/train_seed_v1.jsonl`
  - `training/semantic_plan/data/splits/dev_v1.jsonl`
  - `training/semantic_plan/data/splits/test_v1.jsonl`
  - `training/semantic_plan/docs/labeling_guide.md`
  - `training/semantic_plan/data/augmented/augmentation_policy.md`
- Produces: 一份不直接扩数据、但足够执行和验收的 1000+ 数据扩建方案。

- [ ] **Step 1: 写扩建方案文档**

创建 `docs/semantic_plan_1000_sample_expansion_plan.md`：

```markdown
# Semantic Plan 1000+ 正式训练数据扩建方案

## 目标

在不改动当前 150 条 pilot 数据的前提下，准备正式第一轮 SFT 所需的 `first_run_v1` 数据方案。

目标规模：

- train: >=1000 条 approved / accepted 样本
- dev: 继续使用稳定人工集，不混入自动扩增样本
- test: 继续使用稳定人工集，不混入自动扩增样本

## 不做什么

- 不直接生成数据
- 不把 pending/rejected 样本放入 train
- 不把 augmented 样本放入 dev/test
- 不为了凑数量放宽 SemanticPlan validator

## 数据组成

正式 `first_run_v1/train.jsonl` 应由两部分组成：

1. `train_seed_v1.jsonl`
   - 当前 100 条人工 gold train seed
2. accepted augmented batches
   - 目标至少 900 条
   - 每批建议 100-150 条
   - 每条必须带 `review.review_status = "approved"` 或等价 accepted 状态

## 推荐批次结构

| Batch | 目标数量 | 重点覆盖 |
|-------|----------|----------|
| batch_001_core_metrics | 120 | 销售额、订单量、客单价、退款、利润 |
| batch_002_time_range | 120 | 最近 N 天、本周、本月、同比、环比 |
| batch_003_filters | 120 | 门店、商品、类目、渠道、地区过滤 |
| batch_004_ranking | 120 | top/bottom、排名、最多/最少 |
| batch_005_comparison | 120 | 同比、环比、门店对比、类目对比 |
| batch_006_missing_slots | 100 | 缺时间、缺指标、缺对象的澄清类 |
| batch_007_security | 100 | SQL 注入、越权、敏感信息、非查询请求 |
| batch_008_ambiguity | 100 | 多义指标、多义时间、多义对象 |
| batch_009_retrieval_queries | 100 | 检索词覆盖和业务别名 |

目标合计：1000 条以上，其中 train seed 100 条，augmented accepted 至少 900 条。

## 单条样本验收标准

每条样本必须满足：

- JSONL 一行一条
- 包含 `sample_id`、`input`、`output`、`tags`、`source`、`review`
- `output` 能通过 `SemanticPlan.model_validate`
- `review.review_status` 为 `approved`
- `retrieval_queries` 不包含 SQL、物理表名、物理列名
- `action` 和 `intent` 匹配
- `confidence` 是 0 到 1 之间的有限数字

## 批次验收标准

每个 batch 必须满足：

- validator pass rate = 100%
- duplicate input rate <= 5%
- 抽样人工复核通过率 >= 95%
- 没有系统性标签漂移
- 没有明显模板重复刷量
- 至少包含一份 batch audit JSON

## first_run_v1 Go / No-Go

可以进入正式第一轮训练的条件：

- `first_run_v1/train.jsonl` >= 1000 条
- `first_run_v1/dev.jsonl` 与 pilot dev 来源一致或为人工稳定扩展集
- `first_run_v1/test.jsonl` 与 pilot test 来源一致或为人工稳定扩展集
- `bundle_manifest.json` 记录所有来源、数量、审核状态和生成时间
- 所有样本 validator pass
- 所有 batch audit 通过

不能进入正式第一轮训练的条件：

- train 数量不足 1000
- accepted pool 混有 pending/rejected
- dev/test 混入 augmented 样本
- retrieval_queries 出现系统性 SQL/physical schema 泄漏
- 某一类模板占比过高，导致覆盖明显失衡
```

- [ ] **Step 2: 建立数据目录说明**

创建 `training/semantic_plan/data/augmented/review_queue/README.md`：

```markdown
# Semantic Plan Augmented Review Queue

This directory holds generated augmented candidate batches before human review.

Files here are not allowed to enter training directly.
Only reviewed and accepted batches may be copied into `../accepted/`.
```

创建 `training/semantic_plan/data/augmented/accepted/README.md`：

```markdown
# Semantic Plan Accepted Augmented Data

This directory holds reviewed augmented batches accepted for training.

Rules:

- Every sample must pass the SemanticPlan validator.
- Every sample must have an approved review status.
- Batches here may enter `first_run_v1/train.jsonl`.
- Batches here must not enter dev or test splits.
```

创建 `training/semantic_plan/sft/bundles/first_run_v1/README.md`：

```markdown
# Semantic Plan SFT first_run_v1 Bundle

This bundle is reserved for the official first SFT run.

Target:

- train: >=1000 approved samples
- dev: stable human-reviewed set
- test: stable human-reviewed set

The current 150-sample pilot bundle must remain separate from this bundle.
```

- [ ] **Step 3: 用户验收**

把 `docs/semantic_plan_1000_sample_expansion_plan.md` 发给用户 review。

Expected: 用户明确回复“通过”或提出修改点。

- [ ] **Step 4: 根据用户意见修改**

如果用户要求修改，只改扩建方案和目录说明，不直接生成 1000 条数据。

- [ ] **Step 5: 提交**

```powershell
git add docs/semantic_plan_1000_sample_expansion_plan.md training/semantic_plan/data/augmented/accepted/README.md training/semantic_plan/data/augmented/review_queue/README.md training/semantic_plan/sft/bundles/first_run_v1/README.md
git commit -m "docs: define semantic plan 1000 sample expansion plan"
```

---

## Task 1: 锁定 Pilot Run 配置和路径约定

**Files:**
- Modify: `training/semantic_plan/sft/config.yaml`
- Create: `tests/semantic_plan/test_sft_pilot_scripts.py`

**Interfaces:**
- Consumes: `training/semantic_plan/sft/config.yaml`
- Produces: `load_sft_config(path: Path) -> dict`，后续训练、预测、评估脚本共用。

- [ ] **Step 1: 写失败测试**

在 `tests/semantic_plan/test_sft_pilot_scripts.py` 写入：

```python
from pathlib import Path

import yaml


def test_sft_config_declares_pilot_run_paths():
    path = Path("training/semantic_plan/sft/config.yaml")
    cfg = yaml.safe_load(path.read_text(encoding="utf-8"))

    assert cfg["run"]["run_name"] == "semantic-plan-sft-v1-pilot"
    assert cfg["run"]["run_id"] == "semantic-plan-sft-v1-pilot"
    assert cfg["artifacts"]["pilot_run_dir"] == (
        "training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-pilot"
    )
    assert cfg["prediction"]["dev_output"] == (
        "training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-pilot/eval/dev_predictions.jsonl"
    )
    assert cfg["evaluation"]["dev_gold"] == "training/semantic_plan/data/splits/dev_v1.jsonl"
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
uv run pytest tests/semantic_plan/test_sft_pilot_scripts.py -q
```

Expected: FAIL，因为 `run`、`prediction`、`evaluation` 配置还不存在。

- [ ] **Step 3: 修改配置**

在 `training/semantic_plan/sft/config.yaml` 增加以下顶层配置：

```yaml
run:
  run_name: semantic-plan-sft-v1-pilot
  run_id: semantic-plan-sft-v1-pilot
  mode: pilot
  note: "100-sample pilot run to validate SFT pipeline health; not the official first run."

prediction:
  max_new_tokens: 768
  temperature: 0.0
  do_sample: false
  dev_output: training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-pilot/eval/dev_predictions.jsonl
  test_output: training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-pilot/eval/test_predictions.jsonl

evaluation:
  dev_gold: training/semantic_plan/data/splits/dev_v1.jsonl
  test_gold: training/semantic_plan/data/splits/test_v1.jsonl
  dev_report_dir: training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-pilot/eval/dev_report
  test_report_dir: training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-pilot/eval/test_report
```

同时在 `artifacts` 下增加：

```yaml
  pilot_run_dir: training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-pilot
  pilot_adapter_dir: training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-pilot/exports/adapter
```

- [ ] **Step 4: 运行测试确认通过**

Run:

```powershell
uv run pytest tests/semantic_plan/test_sft_pilot_scripts.py -q
```

Expected: PASS。

- [ ] **Step 5: 提交**

```powershell
git add training/semantic_plan/sft/config.yaml tests/semantic_plan/test_sft_pilot_scripts.py
git commit -m "chore: define semantic plan sft pilot run config"
```

---

## Task 2: 实现训练脚本的配置解析、数据读取和 manifest 输出

**Files:**
- Create: `training/semantic_plan/sft/train_sft.py`
- Modify: `tests/semantic_plan/test_sft_pilot_scripts.py`

**Interfaces:**
- Consumes: `load_sft_config(path: Path) -> dict`
- Produces:
  - `load_sft_jsonl(path: Path) -> list[dict]`
  - `write_run_manifest(config: dict, run_dir: Path, *, git_commit: str) -> Path`
  - `main() -> int`

- [ ] **Step 1: 写失败测试**

追加到 `tests/semantic_plan/test_sft_pilot_scripts.py`：

```python
import json

from training.semantic_plan.sft.train_sft import (
    load_sft_config,
    load_sft_jsonl,
    write_run_manifest,
)


def test_load_sft_config_reads_yaml():
    cfg = load_sft_config(Path("training/semantic_plan/sft/config.yaml"))
    assert cfg["base_model"] == "Qwen/Qwen2.5-1.5B-Instruct"
    assert cfg["data"]["train_path"].endswith("train.jsonl")


def test_load_sft_jsonl_reads_chat_records():
    rows = load_sft_jsonl(Path("training/semantic_plan/sft/bundles/v1/dev.jsonl"))
    assert len(rows) == 25
    assert rows[0]["messages"][0]["role"] == "system"
    assert rows[0]["messages"][1]["role"] == "user"
    assert rows[0]["messages"][2]["role"] == "assistant"


def test_write_run_manifest_records_pilot_identity(tmp_path: Path):
    cfg = {
        "base_model": "Qwen/Qwen2.5-1.5B-Instruct",
        "run": {"run_name": "semantic-plan-sft-v1-pilot", "mode": "pilot"},
        "data": {"train_path": "train.jsonl", "dev_path": "dev.jsonl", "test_path": "test.jsonl"},
    }
    path = write_run_manifest(cfg, tmp_path, git_commit="abc123")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["run_name"] == "semantic-plan-sft-v1-pilot"
    assert data["mode"] == "pilot"
    assert data["git_commit"] == "abc123"
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
uv run pytest tests/semantic_plan/test_sft_pilot_scripts.py -q
```

Expected: FAIL，因为 `train_sft.py` 还不存在。

- [ ] **Step 3: 实现最小脚本骨架**

创建 `training/semantic_plan/sft/train_sft.py`：

```python
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[3]


def load_sft_config(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def load_sft_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def get_git_commit() -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=PROJECT_ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
        return result.stdout.strip()
    except Exception:
        return "unknown"


def write_run_manifest(config: dict, run_dir: Path, *, git_commit: str) -> Path:
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "run_id": config["run"]["run_id"],
        "run_name": config["run"]["run_name"],
        "mode": config["run"]["mode"],
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "git_commit": git_commit,
        "base_model": config["base_model"],
        "train_path": config["data"]["train_path"],
        "dev_path": config["data"]["dev_path"],
        "test_path": config["data"]["test_path"],
        "note": config["run"].get("note", ""),
    }
    path = run_dir / "manifest.json"
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def copy_resolved_config(config_path: Path, run_dir: Path) -> Path:
    run_dir.mkdir(parents=True, exist_ok=True)
    target = run_dir / "training_config.yaml"
    shutil.copyfile(config_path, target)
    return target


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run Semantic Plan pilot SFT.")
    parser.add_argument("--config", default="training/semantic_plan/sft/config.yaml")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config_path = PROJECT_ROOT / args.config
    config = load_sft_config(config_path)
    run_dir = PROJECT_ROOT / config["artifacts"]["pilot_run_dir"]

    train_rows = load_sft_jsonl(PROJECT_ROOT / config["data"]["train_path"])
    dev_rows = load_sft_jsonl(PROJECT_ROOT / config["data"]["dev_path"])
    write_run_manifest(config, run_dir, git_commit=get_git_commit())
    copy_resolved_config(config_path, run_dir)

    print(f"Pilot run: {config['run']['run_name']}")
    print(f"Train samples: {len(train_rows)}")
    print(f"Dev samples: {len(dev_rows)}")
    print(f"Run dir: {run_dir}")

    if args.dry_run:
        print("Dry run complete. Training was not started.")
        return 0

    raise RuntimeError("Training implementation is added in Task 3.")


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: 运行测试确认通过**

Run:

```powershell
uv run pytest tests/semantic_plan/test_sft_pilot_scripts.py -q
```

Expected: PASS。

- [ ] **Step 5: 验证 dry run**

Run:

```powershell
uv run python -m training.semantic_plan.sft.train_sft --dry-run
```

Expected: 输出 `Train samples: 100`、`Dev samples: 25`，并生成 `manifest.json` 和 `training_config.yaml`。

- [ ] **Step 6: 提交**

```powershell
git add training/semantic_plan/sft/train_sft.py tests/semantic_plan/test_sft_pilot_scripts.py
git commit -m "feat: add semantic plan pilot sft run manifest"
```

---

## Task 3: 准备云端训练包和云端运行手册

**Files:**
- Create: `training/semantic_plan/sft/export_cloud_package.ps1`
- Create: `docs/semantic_plan_cloud_training_runbook.md`
- Modify: `tests/semantic_plan/test_sft_pilot_scripts.py`

**Interfaces:**
- Consumes:
  - pilot bundle under `training/semantic_plan/sft/bundles/v1/`
  - scripts under `training/semantic_plan/sft/`
  - semantic-plan code under `app/semantic_plan/`
- Produces: 可上传云端 GPU 机器的压缩包和明确的云端执行步骤。

- [ ] **Step 1: 写云端包脚本存在性测试**

追加到 `tests/semantic_plan/test_sft_pilot_scripts.py`：

```python
def test_cloud_package_script_and_runbook_exist():
    assert Path("training/semantic_plan/sft/export_cloud_package.ps1").exists()
    assert Path("docs/semantic_plan_cloud_training_runbook.md").exists()
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
uv run pytest tests/semantic_plan/test_sft_pilot_scripts.py -q
```

Expected: FAIL，因为云端包脚本和 runbook 还不存在。

- [ ] **Step 3: 创建云端包导出脚本**

创建 `training/semantic_plan/sft/export_cloud_package.ps1`：

```powershell
$ErrorActionPreference = "Stop"

$Root = Resolve-Path (Join-Path $PSScriptRoot "..\..\..")
$OutDir = Join-Path $Root "training\semantic_plan\cloud_packages"
$PackageDir = Join-Path $OutDir "semantic-plan-sft-pilot"
$ZipPath = Join-Path $OutDir "semantic-plan-sft-pilot.zip"

if (Test-Path $PackageDir) {
  Remove-Item -Recurse -Force $PackageDir
}
New-Item -ItemType Directory -Force $PackageDir | Out-Null

Copy-Item -Recurse -Force (Join-Path $Root "app") (Join-Path $PackageDir "app")
Copy-Item -Recurse -Force (Join-Path $Root "training") (Join-Path $PackageDir "training")
Copy-Item -Force (Join-Path $Root "pyproject.toml") (Join-Path $PackageDir "pyproject.toml")
Copy-Item -Force (Join-Path $Root "uv.lock") (Join-Path $PackageDir "uv.lock")
Copy-Item -Force (Join-Path $Root "README.md") (Join-Path $PackageDir "README.md")

if (Test-Path $ZipPath) {
  Remove-Item -Force $ZipPath
}
Compress-Archive -Path (Join-Path $PackageDir "*") -DestinationPath $ZipPath

Write-Host "Cloud package written to: $ZipPath"
```

- [ ] **Step 4: 创建云端训练 runbook**

创建 `docs/semantic_plan_cloud_training_runbook.md`：

```markdown
# Semantic Plan 云端训练 Runbook

## 前提

本地没有 GPU，真实训练必须在云端 GPU 机器执行。

推荐云端环境：

- Linux
- NVIDIA GPU
- CUDA 可用
- Python/uv 可用
- 至少 12GB GPU 显存，16GB+ 更稳

## 本地打包

```powershell
.\training\semantic_plan\sft\export_cloud_package.ps1
```

上传：

```text
training/semantic_plan/cloud_packages/semantic-plan-sft-pilot.zip
```

## 云端解压

```bash
unzip semantic-plan-sft-pilot.zip -d semantic-plan-sft-pilot
cd semantic-plan-sft-pilot
```

## 云端安装依赖

```bash
uv sync
```

## 云端确认 GPU

```bash
nvidia-smi
```

如果看不到 NVIDIA GPU，不要启动训练。

## 云端 dry run

```bash
uv run python -m training.semantic_plan.sft.convert_gold_to_sft
uv run python -m training.semantic_plan.sft.train_sft --dry-run
```

## 云端 pilot 训练

```bash
uv run python -m training.semantic_plan.sft.train_sft
```

## 云端预测和评估

```bash
uv run python -m training.semantic_plan.sft.predict_sft --split dev
uv run python -m training.semantic_plan.sft.evaluate_pilot --split dev
```

## 回传产物

把整个目录打包回传：

```text
training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-pilot/
```

本地验收必须基于回传后的 manifest、adapter、predictions、summary.md 和 review.md。
```

- [ ] **Step 5: 运行测试确认通过**

Run:

```powershell
uv run pytest tests/semantic_plan/test_sft_pilot_scripts.py -q
```

Expected: PASS。

- [ ] **Step 6: 本地导出云端包**

Run:

```powershell
.\training\semantic_plan\sft\export_cloud_package.ps1
```

Expected: 生成 `training/semantic_plan/cloud_packages/semantic-plan-sft-pilot.zip`。

- [ ] **Step 7: 提交**

```powershell
git add training/semantic_plan/sft/export_cloud_package.ps1 docs/semantic_plan_cloud_training_runbook.md tests/semantic_plan/test_sft_pilot_scripts.py
git commit -m "docs: prepare semantic plan cloud training package"
```

---

## Task 4: 云端接入真实 LoRA SFT 训练

**Files:**
- Modify: `training/semantic_plan/sft/train_sft.py`
- Modify: `pyproject.toml`
- Modify: `docs/semantic_plan_cloud_training_runbook.md`

**Interfaces:**
- Consumes:
  - `load_sft_config(path: Path) -> dict`
  - `load_sft_jsonl(path: Path) -> list[dict]`
- Produces:
  - `run_training(config: dict) -> Path`
  - adapter output directory: `training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-pilot/exports/adapter`

- [ ] **Step 1: 增加训练依赖**

在 `pyproject.toml` 的 dependencies 增加：

```toml
"accelerate>=1.0.0",
"datasets>=3.0.0",
"peft>=0.13.0",
"torch>=2.4.0",
"transformers>=4.45.0",
"trl>=0.11.0",
```

- [ ] **Step 2: 云端同步依赖**

Run:

```bash
uv sync
```

Expected: 云端成功安装训练依赖；本地只需要提交 `pyproject.toml` 和 `uv.lock`。

- [ ] **Step 3: 修改训练脚本**

在 `training/semantic_plan/sft/train_sft.py` 增加：

```python
def require_training_dependencies():
    try:
        from datasets import Dataset
        from peft import LoraConfig
        from transformers import AutoModelForCausalLM, AutoTokenizer, TrainingArguments
        from trl import SFTTrainer
    except ImportError as exc:
        raise RuntimeError(
            "Missing training dependencies. Run `uv sync` after adding torch, transformers, datasets, peft, trl, accelerate."
        ) from exc
    return Dataset, LoraConfig, AutoModelForCausalLM, AutoTokenizer, TrainingArguments, SFTTrainer


def format_messages_for_training(example: dict) -> str:
    return "\n".join(
        [
            f"<|im_start|>{msg['role']}\n{msg['content']}<|im_end|>"
            for msg in example["messages"]
        ]
    )


def run_training(config: dict) -> Path:
    (
        Dataset,
        LoraConfig,
        AutoModelForCausalLM,
        AutoTokenizer,
        TrainingArguments,
        SFTTrainer,
    ) = require_training_dependencies()

    train_rows = load_sft_jsonl(PROJECT_ROOT / config["data"]["train_path"])
    dev_rows = load_sft_jsonl(PROJECT_ROOT / config["data"]["dev_path"])

    train_dataset = Dataset.from_list([{"text": format_messages_for_training(row)} for row in train_rows])
    dev_dataset = Dataset.from_list([{"text": format_messages_for_training(row)} for row in dev_rows])

    tokenizer = AutoTokenizer.from_pretrained(config["base_model"], trust_remote_code=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    model = AutoModelForCausalLM.from_pretrained(
        config["base_model"],
        torch_dtype=config["torch_dtype"],
        device_map="auto",
        trust_remote_code=True,
    )

    lora_config = LoraConfig(**config["lora"])
    run_dir = PROJECT_ROOT / config["artifacts"]["pilot_run_dir"]
    output_dir = run_dir / "checkpoints"
    adapter_dir = PROJECT_ROOT / config["artifacts"]["pilot_adapter_dir"]

    args = TrainingArguments(
        output_dir=str(output_dir),
        num_train_epochs=config["training"]["num_train_epochs"],
        per_device_train_batch_size=config["training"]["per_device_train_batch_size"],
        per_device_eval_batch_size=config["training"]["per_device_eval_batch_size"],
        gradient_accumulation_steps=config["training"]["gradient_accumulation_steps"],
        learning_rate=config["training"]["learning_rate"],
        warmup_ratio=config["training"]["warmup_ratio"],
        lr_scheduler_type=config["training"]["lr_scheduler_type"],
        weight_decay=config["training"]["weight_decay"],
        logging_steps=config["training"]["logging_steps"],
        eval_strategy=config["training"]["eval_strategy"],
        save_strategy=config["training"]["save_strategy"],
        save_total_limit=config["training"]["save_total_limit"],
        load_best_model_at_end=config["training"]["load_best_model_at_end"],
        metric_for_best_model=config["training"]["metric_for_best_model"],
        greater_is_better=config["training"]["greater_is_better"],
        bf16=config["training"]["bf16"],
        seed=config["training"]["seed"],
        report_to=[],
    )

    trainer = SFTTrainer(
        model=model,
        args=args,
        train_dataset=train_dataset,
        eval_dataset=dev_dataset,
        peft_config=lora_config,
        tokenizer=tokenizer,
        dataset_text_field="text",
        max_seq_length=config["training"]["max_seq_length"],
    )
    trainer.train()
    adapter_dir.mkdir(parents=True, exist_ok=True)
    trainer.model.save_pretrained(adapter_dir)
    tokenizer.save_pretrained(adapter_dir)
    return adapter_dir
```

并把 `main()` 末尾的 `raise RuntimeError(...)` 替换为：

```python
    adapter_dir = run_training(config)
    print(f"Adapter saved to: {adapter_dir}")
    return 0
```

- [ ] **Step 4: 云端运行 dry run 回归**

Run:

```bash
uv run python -m training.semantic_plan.sft.train_sft --dry-run
```

Expected: 仍然只生成 manifest/config，不启动训练。

- [ ] **Step 5: 云端启动 pilot 训练**

Run:

```bash
uv run python -m training.semantic_plan.sft.train_sft
```

Expected:

```text
Adapter saved to: <cloud-workdir>/training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-pilot/exports/adapter
```

- [ ] **Step 6: 提交**

```powershell
git add pyproject.toml uv.lock training/semantic_plan/sft/train_sft.py docs/semantic_plan_cloud_training_runbook.md
git commit -m "feat: run semantic plan pilot lora sft"
```

---

## Task 5: 云端生成 dev/test 预测 JSONL

**Files:**
- Create: `training/semantic_plan/sft/predict_sft.py`
- Modify: `tests/semantic_plan/test_sft_pilot_scripts.py`

**Interfaces:**
- Consumes:
  - adapter directory from Task 3
  - SFT JSONL bundle records
- Produces:
  - `build_prediction_record(sample_id: str, raw_prediction: str, source: str) -> dict`
  - `dev_predictions.jsonl`
  - `test_predictions.jsonl`

- [ ] **Step 1: 写失败测试**

追加到 `tests/semantic_plan/test_sft_pilot_scripts.py`：

```python
from training.semantic_plan.sft.predict_sft import build_prediction_record


def test_build_prediction_record_matches_eval_runner_schema():
    record = build_prediction_record(
        sample_id="sp-gold-001",
        raw_prediction='{"action":"run_query"}',
        source="semantic-plan-sft-v1-pilot",
    )
    assert record == {
        "sample_id": "sp-gold-001",
        "raw_prediction": '{"action":"run_query"}',
        "prediction_source": "semantic-plan-sft-v1-pilot",
    }
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
uv run pytest tests/semantic_plan/test_sft_pilot_scripts.py -q
```

Expected: FAIL，因为 `predict_sft.py` 不存在。

- [ ] **Step 3: 创建预测脚本**

创建 `training/semantic_plan/sft/predict_sft.py`：

```python
from __future__ import annotations

import argparse
import json
from pathlib import Path

from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer

from training.semantic_plan.sft.train_sft import PROJECT_ROOT, load_sft_config, load_sft_jsonl


def build_prediction_record(sample_id: str, raw_prediction: str, source: str) -> dict:
    return {
        "sample_id": sample_id,
        "raw_prediction": raw_prediction,
        "prediction_source": source,
    }


def prompt_from_sft_record(record: dict) -> str:
    system = record["messages"][0]["content"]
    user = record["messages"][1]["content"]
    return (
        f"<|im_start|>system\n{system}<|im_end|>\n"
        f"<|im_start|>user\n{user}<|im_end|>\n"
        "<|im_start|>assistant\n"
    )


def generate_predictions(config: dict, *, split: str) -> Path:
    if split == "dev":
        input_path = PROJECT_ROOT / config["data"]["dev_path"]
        output_path = PROJECT_ROOT / config["prediction"]["dev_output"]
    elif split == "test":
        input_path = PROJECT_ROOT / config["data"]["test_path"]
        output_path = PROJECT_ROOT / config["prediction"]["test_output"]
    else:
        raise ValueError("split must be dev or test")

    tokenizer = AutoTokenizer.from_pretrained(config["base_model"], trust_remote_code=True)
    model = AutoModelForCausalLM.from_pretrained(
        config["base_model"],
        device_map="auto",
        trust_remote_code=True,
    )
    model = PeftModel.from_pretrained(model, PROJECT_ROOT / config["artifacts"]["pilot_adapter_dir"])
    model.eval()

    rows = load_sft_jsonl(input_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as f:
        for row in rows:
            prompt = prompt_from_sft_record(row)
            inputs = tokenizer(prompt, return_tensors="pt").to(model.device)
            generated = model.generate(
                **inputs,
                max_new_tokens=config["prediction"]["max_new_tokens"],
                do_sample=config["prediction"]["do_sample"],
                temperature=config["prediction"]["temperature"],
                pad_token_id=tokenizer.eos_token_id,
            )
            new_tokens = generated[0][inputs["input_ids"].shape[-1]:]
            raw = tokenizer.decode(new_tokens, skip_special_tokens=True).strip()
            record = build_prediction_record(
                sample_id=row["_meta"]["sample_id"],
                raw_prediction=raw,
                source=config["run"]["run_name"],
            )
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return output_path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate Semantic Plan pilot predictions.")
    parser.add_argument("--config", default="training/semantic_plan/sft/config.yaml")
    parser.add_argument("--split", choices=["dev", "test"], default="dev")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = load_sft_config(PROJECT_ROOT / args.config)
    path = generate_predictions(config, split=args.split)
    print(f"Predictions written to: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: 运行单元测试**

Run:

```powershell
uv run pytest tests/semantic_plan/test_sft_pilot_scripts.py -q
```

Expected: PASS。

- [ ] **Step 5: 生成 dev 预测**

Run:

```powershell
uv run python -m training.semantic_plan.sft.predict_sft --split dev
```

Expected: 生成 `training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-pilot/eval/dev_predictions.jsonl`，共 25 行。

- [ ] **Step 6: 提交**

```powershell
git add training/semantic_plan/sft/predict_sft.py tests/semantic_plan/test_sft_pilot_scripts.py
git commit -m "feat: generate semantic plan pilot predictions"
```

---

## Task 6: 云端复用现有 scorer 生成离线评估报告

**Files:**
- Create: `training/semantic_plan/sft/evaluate_pilot.py`
- Modify: `tests/semantic_plan/test_sft_pilot_scripts.py`

**Interfaces:**
- Consumes:
  - `dev_predictions.jsonl`
  - `training/semantic_plan/data/splits/dev_v1.jsonl`
  - `app.semantic_plan.eval_runner.run_semantic_plan_eval`
- Produces:
  - `eval/dev_report/summary.json`
  - `eval/dev_report/summary.md`

- [ ] **Step 1: 写失败测试**

追加到 `tests/semantic_plan/test_sft_pilot_scripts.py`：

```python
from training.semantic_plan.sft.evaluate_pilot import resolve_eval_paths


def test_resolve_eval_paths_for_dev():
    cfg = yaml.safe_load(Path("training/semantic_plan/sft/config.yaml").read_text(encoding="utf-8"))
    gold, pred, report = resolve_eval_paths(cfg, split="dev")
    assert str(gold).endswith("training\\semantic_plan\\data\\splits\\dev_v1.jsonl") or str(gold).endswith("training/semantic_plan/data/splits/dev_v1.jsonl")
    assert str(pred).endswith("dev_predictions.jsonl")
    assert str(report).endswith("dev_report")
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
uv run pytest tests/semantic_plan/test_sft_pilot_scripts.py -q
```

Expected: FAIL，因为 `evaluate_pilot.py` 不存在。

- [ ] **Step 3: 创建评估脚本**

创建 `training/semantic_plan/sft/evaluate_pilot.py`：

```python
from __future__ import annotations

import argparse
from pathlib import Path

from app.semantic_plan.eval_runner import run_semantic_plan_eval
from training.semantic_plan.sft.train_sft import PROJECT_ROOT, load_sft_config


def resolve_eval_paths(config: dict, *, split: str) -> tuple[Path, Path, Path]:
    if split == "dev":
        return (
            PROJECT_ROOT / config["evaluation"]["dev_gold"],
            PROJECT_ROOT / config["prediction"]["dev_output"],
            PROJECT_ROOT / config["evaluation"]["dev_report_dir"],
        )
    if split == "test":
        return (
            PROJECT_ROOT / config["evaluation"]["test_gold"],
            PROJECT_ROOT / config["prediction"]["test_output"],
            PROJECT_ROOT / config["evaluation"]["test_report_dir"],
        )
    raise ValueError("split must be dev or test")


def evaluate_split(config: dict, *, split: str):
    gold_path, prediction_path, report_dir = resolve_eval_paths(config, split=split)
    summary = run_semantic_plan_eval(gold_path, prediction_path, report_dir)
    print(f"Report written to: {report_dir}")
    print(f"Parse valid rate: {summary.parse_valid_rate}")
    print(f"Schema valid rate: {summary.schema_valid_rate}")
    print(f"Overall score: {summary.field_score_averages['overall']}")
    return summary


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evaluate Semantic Plan pilot predictions.")
    parser.add_argument("--config", default="training/semantic_plan/sft/config.yaml")
    parser.add_argument("--split", choices=["dev", "test"], default="dev")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = load_sft_config(PROJECT_ROOT / args.config)
    evaluate_split(config, split=args.split)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: 运行单元测试**

Run:

```powershell
uv run pytest tests/semantic_plan/test_sft_pilot_scripts.py -q
```

Expected: PASS。

- [ ] **Step 5: 运行 dev 评估**

Run:

```powershell
uv run python -m training.semantic_plan.sft.evaluate_pilot --split dev
```

Expected: 生成：

```text
training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-pilot/eval/dev_report/summary.json
training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-pilot/eval/dev_report/summary.md
```

- [ ] **Step 6: 提交**

```powershell
git add training/semantic_plan/sft/evaluate_pilot.py tests/semantic_plan/test_sft_pilot_scripts.py
git commit -m "feat: evaluate semantic plan pilot predictions"
```

---

## Task 7: 写云端一键执行脚本和中文 Runbook

**Files:**
- Create: `training/semantic_plan/sft/run_cloud_pilot.sh`
- Create: `docs/semantic_plan_first_finetuning_pilot_runbook.md`
- Modify: `training/semantic_plan/sft/format_spec.md`

**Interfaces:**
- Consumes:
  - `convert_gold_to_sft.py`
  - `train_sft.py`
  - `predict_sft.py`
  - `evaluate_pilot.py`
- Produces: 一条云端 Linux shell 命令跑完整 pilot 闭环。

- [ ] **Step 1: 创建云端一键脚本**

创建 `training/semantic_plan/sft/run_cloud_pilot.sh`：

```bash
#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/../../.."

echo "=== Step 1: Build SFT bundle ==="
uv run python -m training.semantic_plan.sft.convert_gold_to_sft

echo "=== Step 2: Run pilot SFT on cloud GPU ==="
uv run python -m training.semantic_plan.sft.train_sft

echo "=== Step 3: Predict dev split ==="
uv run python -m training.semantic_plan.sft.predict_sft --split dev

echo "=== Step 4: Evaluate dev split ==="
uv run python -m training.semantic_plan.sft.evaluate_pilot --split dev

echo "=== Pilot complete ==="
echo "Report: training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-pilot/eval/dev_report/summary.md"
```

- [ ] **Step 2: 写中文 Runbook**

创建 `docs/semantic_plan_first_finetuning_pilot_runbook.md`：

```markdown
# Semantic Plan 第一轮 Pilot 微调 Runbook

## 这是什么

这是 Semantic Plan 第一轮正式微调之前的 pilot run。它使用当前 100 条 train、25 条 dev、25 条 test 的 SFT bundle，目标是验证训练闭环健康，而不是证明模型已经可上线。

## 为什么不是正式第一轮

正式第一轮要求 accepted train pool 达到 800-1000 条。当前 train 只有 100 条，所以本轮必须标记为 `pilot`。

## 执行命令

```bash
bash training/semantic_plan/sft/run_cloud_pilot.sh
```

## 结果在哪里

- manifest: `training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-pilot/manifest.json`
- resolved config: `training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-pilot/training_config.yaml`
- adapter: `training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-pilot/exports/adapter`
- dev predictions: `training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-pilot/eval/dev_predictions.jsonl`
- dev report: `training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-pilot/eval/dev_report/summary.md`

## 怎么判断结果

先看 `summary.md`：

- `Parse valid rate` 不能明显偏低。
- `Schema valid rate` 不能明显偏低。
- `Action/intent` 不能系统性崩坏。
- `retrieval_queries` 不能出现 SQL 或物理字段泄漏。
- `Overall score` 应该比 degraded baseline 有可解释提升。

## 后续决策

如果 pilot 训练、预测、评估都跑通，下一步是扩充 accepted augmented 数据到 800-1000 条，再启动正式第一轮。

如果 pilot 失败，优先修训练脚本、输出格式、解析链路或数据格式，不接入 runtime。
```

- [ ] **Step 3: 更新格式说明**

在 `training/semantic_plan/sft/format_spec.md` 的 `_meta` 说明后补充：

```markdown
During pilot training, only `messages[*].content` is rendered into training text.
The `_meta` object is used for traceability and prediction sample IDs; it must
not be concatenated into the model prompt or target.
```

- [ ] **Step 4: 运行脚本语法检查**

Run:

```powershell
bash -n training/semantic_plan/sft/run_cloud_pilot.sh
```

Expected: shell 脚本语法检查通过。

- [ ] **Step 5: 提交**

```powershell
git add training/semantic_plan/sft/run_cloud_pilot.sh docs/semantic_plan_first_finetuning_pilot_runbook.md training/semantic_plan/sft/format_spec.md
git commit -m "docs: add semantic plan pilot sft runbook"
```

---

## Task 8: 回传云端产物并完成最终验证和复盘摘要

**Files:**
- Create: `training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-pilot/review.md`
- Verify: `training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-pilot/eval/dev_report/summary.md`

**Interfaces:**
- Consumes: pilot run artifacts and dev eval report
- Produces: 第一轮 pilot 是否进入正式数据扩充阶段的判断。

- [ ] **Step 1: 运行测试**

Run:

```powershell
uv run pytest tests/semantic_plan/test_sft_pilot_scripts.py tests/semantic_plan/test_eval_runner.py -q
```

Expected: PASS。

- [ ] **Step 2: 云端运行完整 pilot**

Run:

```bash
bash training/semantic_plan/sft/run_cloud_pilot.sh
```

Expected: 完成训练、dev 预测、dev 评估。

- [ ] **Step 3: 回传云端产物**

从云端下载整个目录：

```text
training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-pilot/
```

Expected: 本地能看到 `manifest.json`、`training_config.yaml`、`exports/adapter/`、`eval/dev_predictions.jsonl`、`eval/dev_report/summary.md`。

- [ ] **Step 4: 写复盘摘要**

创建 `training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-pilot/review.md`：

```markdown
# Semantic Plan SFT V1 Pilot Review

## Run Identity

- Run name: semantic-plan-sft-v1-pilot
- Mode: pilot
- Dataset: train=100, dev=25, test=25
- Formal first-run threshold: 800-1000 accepted train samples

## Result Summary

- Training completed: yes/no
- Adapter exported: yes/no
- Dev predictions generated: yes/no
- Dev eval completed: yes/no

## Eval Metrics

- Parse valid rate:
- Schema valid rate:
- Overall:
- Action/intent:
- Retrieval queries:

## Decision

This pilot is/is not healthy enough to proceed to accepted augmented data expansion.

## Next Action

- If healthy: expand accepted train pool to 800-1000 samples, then run official first SFT.
- If unhealthy: fix the observed training/output/eval issue before expanding data.
```

- [ ] **Step 5: 提交**

```powershell
git add training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-pilot/review.md
git commit -m "docs: review semantic plan pilot sft run"
```

---

## Final Verification

- [ ] 重新生成 SFT bundle：

```powershell
uv run python -m training.semantic_plan.sft.convert_gold_to_sft
```

Expected: `validation_passed: true`。

- [ ] 运行脚本测试：

```powershell
uv run pytest tests/semantic_plan/test_sft_pilot_scripts.py tests/semantic_plan/test_eval_runner.py -q
```

Expected: PASS。

- [ ] 运行 dry run：

```powershell
uv run python -m training.semantic_plan.sft.train_sft --dry-run
```

Expected: 生成 pilot manifest 和 resolved config，不启动训练。

- [ ] 云端运行完整 pilot：

```bash
bash training/semantic_plan/sft/run_cloud_pilot.sh
```

Expected: 云端生成 adapter、dev predictions、dev report。

- [ ] 回传云端结果后做本地验收：

```powershell
Test-Path training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-pilot/manifest.json
Test-Path training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-pilot/exports/adapter
Test-Path training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-pilot/eval/dev_report/summary.md
```

Expected: 三条都返回 `True`。

## Self-Review

### Spec Coverage

- 冻结 pilot bundle：Task 1、Task 2。
- 训练配置快照和 run manifest：Task 1、Task 2。
- 云端训练包与运行手册：Task 3。
- 第一版模型工件：Task 4。
- 训练后预测：Task 5。
- 离线 semantic-plan 评估：Task 6。
- 复盘摘要：Task 8。
- 1000+ 数据扩建方案与验收：Task 0。
- 不接入 runtime：Global Constraints。

### Placeholder Scan

本计划没有遗留占位符。每个任务都有明确文件、命令、预期结果和提交点。

### Type Consistency

- `load_sft_config(path: Path) -> dict` 在 Task 2 定义，Task 3-5 复用。
- `load_sft_jsonl(path: Path) -> list[dict]` 在 Task 2 定义，Task 3-4 复用。
- `build_prediction_record(sample_id: str, raw_prediction: str, source: str) -> dict` 输出字段匹配 `SemanticPlanPredictionRecord`。
- `resolve_eval_paths(config: dict, *, split: str) -> tuple[Path, Path, Path]` 输出顺序匹配 `run_semantic_plan_eval(gold_path, prediction_path, report_dir)`。

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-07-10-semantic-plan-first-finetuning-pilot-implementation.md`. Two execution options:

**1. Subagent-Driven (recommended)** - I dispatch a fresh subagent per task, review between tasks, fast iteration

**2. Inline Execution** - Execute tasks in this session using executing-plans, batch execution with checkpoints

Which approach?
