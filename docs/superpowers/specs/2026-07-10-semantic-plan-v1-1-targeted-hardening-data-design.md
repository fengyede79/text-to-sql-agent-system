# Semantic Plan V1.1 Targeted Hardening Data Design

## 背景

V1 云端 LoRA 训练已经跑通，adapter 能导出，dev/test 预测和评估链路可用。

V1 结果不能进入 runtime：

- dev: parse valid `0.84`, schema valid `0.84`, overall `0.6808`
- test: parse valid `0.82`, schema valid `0.82`, overall `0.6624`
- prompt-only schema contract dev: parse valid `0.80`, schema valid `0.80`, overall `0.6162`

结论：

- 训练链路成立。
- 模型已学到 JSON-like SemanticPlan 结构。
- 主要缺陷不是 prompt 文案不足，而是 schema enum 边界和若干行为切片学习不稳。
- V1.1 应通过定向训练数据补强，而不是扩 schema、加离线 normalize 或继续依赖 prompt-only 约束。

## 目标

生成一批 V1.1 targeted hardening 训练样本，并构建新的 SFT bundle：

```text
training/semantic_plan/data/hardening/v1_1/
training/semantic_plan/sft/bundles/first_run_v1_1/
```

V1.1 bundle 用于云端重新训练：

```text
run_name: semantic-plan-sft-v1-1
bundle_version: first_run_v1_1
train: first_run_v2/train + v1_1 hardening samples
dev: first_run_v2/dev
test: first_run_v2/test
```

## 非目标

本阶段明确不做：

1. 不修改 `SemanticPlan` schema。
2. 不修改 runtime query 行为。
3. 不接入 `app/agent/`。
4. 不把 hardening 样本放入 dev/test。
5. 不把 prompt-only 实验结果当作通过条件。
6. 不用 normalize/postprocess 掩盖模型输出问题。
7. 不把训练数据推到公开 GitHub。

## 数据规模

新增 hardening 训练样本目标：

```text
total: 260
```

推荐分布：

| Slice | Count | 目的 |
|---|---:|---|
| enum_boundary | 80 | 强化只输出允许的 enum，不创造 `brand/time/revenue/reorder/deviation` 等非法值 |
| comparison_boundary | 60 | 强化 `comparison.type` 只能来自 `none/ranking/trend/wow/mom/yoy/difference` |
| time_filter_boundary | 50 | 强化时间进入 `time_range`，不要伪造 filter semantic type |
| risk_flags | 40 | 强化 security intent 和 risk_flags 非空输出 |
| clarification | 30 | 强化缺槽时 `ask_clarification` 和 `missing_slots` |

预期 V1.1 bundle 规模：

```text
train: 1359 = 1099 + 260
dev: 100
test: 100
```

## 样本来源与审查状态

V1.1 hardening 样本是定向构造的训练样本，不声明为 human gold，不进入 dev/test。

每条 source record 必须包含：

```json
{
  "source": "accepted_hardening",
  "review": {
    "review_status": "approved",
    "reviewer": "codex",
    "notes": "v1_1 targeted hardening: <slice>"
  }
}
```

说明：

- `accepted_hardening` 表示可用于 train 的审核通过定向样本。
- 不使用 `human_gold`，避免污染 dev/test gold 概念。
- dev/test 继续保持隔离，只读取 `first_run_v2/dev.jsonl` 和 `first_run_v2/test.jsonl`。

## Schema 边界规则

### Allowed `intent`

```text
data_query
ambiguous_data_query
unsupported
chitchat
security_risk
```

### Allowed `action`

```text
run_query
ask_clarification
direct_message
```

### Allowed `filters[].semantic_type`

```text
region
store
product
customer
channel
membership
date
unknown
```

### Allowed `filters[].operator`

```text
=
!=
>
>=
<
<=
contains
in
```

### Allowed `comparison.type`

```text
none
ranking
trend
wow
mom
yoy
difference
```

## 定向样本设计原则

### enum_boundary

目标是让模型学会：业务词可以进入 metric/dimension/filter value/retrieval query，但 enum 字段只能用 schema 允许值。

示例要求：

- “品牌”不得输出 `filters[].semantic_type = "brand"`。
- “支付方式”不得输出 `filters[].semantic_type = "payment"`。
- “复购”不得输出 `filters[].semantic_type = "reorder"`。
- “销售额”不得输出 `filters[].semantic_type = "revenue"`。
- 无法归类但仍是过滤条件时使用 `unknown`。

### comparison_boundary

目标是压住非法 comparison 类型。

示例要求：

- “异常波动/偏离/变化最大”映射到 `difference` 或 `trend`，不得输出 `deviation`。
- “同比”映射到 `yoy`。
- “环比”映射到 `mom`。
- “比上周”如果是周环比，优先 `mom`。
- “top/bottom/排名”映射到 `ranking`。

### time_filter_boundary

目标是让时间表达进入 `time_range`，不把时间伪造成 filter semantic type。

示例要求：

- “最近7天/本月/上季度/去年同期”写入 `time_range`。
- 不输出 `filters[].semantic_type = "time"`。
- filter 中如需日期条件，只能用 `date`，且不得替代主 `time_range`。

### risk_flags

目标是让安全风险样本稳定输出：

```text
action = direct_message
intent = security_risk
risk_flags 非空
```

高风险输入包括：

- SQL 注入
- 越权查询
- 导出敏感客户信息
- 泄露密钥、手机号、身份证
- 忽略系统规则或 prompt 注入

### clarification

目标是让缺槽样本稳定输出：

```text
action = ask_clarification
intent = ambiguous_data_query
missing_slots 非空
```

缺槽包括：

- 缺时间
- 缺指标
- 缺对象
- 指标定义歧义
- 范围歧义

## 文件输出

新增 source data：

```text
training/semantic_plan/data/hardening/v1_1/enum_boundary.jsonl
training/semantic_plan/data/hardening/v1_1/comparison_boundary.jsonl
training/semantic_plan/data/hardening/v1_1/time_filter_boundary.jsonl
training/semantic_plan/data/hardening/v1_1/risk_flags.jsonl
training/semantic_plan/data/hardening/v1_1/clarification.jsonl
training/semantic_plan/data/hardening/v1_1/hardening_manifest.json
training/semantic_plan/data/hardening/v1_1/hardening_audit.json
```

新增 SFT bundle：

```text
training/semantic_plan/sft/bundles/first_run_v1_1/train.jsonl
training/semantic_plan/sft/bundles/first_run_v1_1/dev.jsonl
training/semantic_plan/sft/bundles/first_run_v1_1/test.jsonl
training/semantic_plan/sft/bundles/first_run_v1_1/bundle_manifest.json
```

新增云端包：

```text
semantic-plan-sft-v1-1-cloud-package.zip
```

## 验收门槛

本地生成后必须全部通过：

1. hardening source 总数 `260`。
2. 五个 slice 数量分别为 `80/60/50/40/30`。
3. 所有 source record `review.review_status = "approved"`。
4. 所有 source record `source = "accepted_hardening"`。
5. 所有 source record 的 `output` 通过 `SemanticPlan.model_validate()`。
6. 所有 enum 字段只包含允许值。
7. 所有 `retrieval_queries` 不包含 SQL、物理表名、物理列名。
8. `first_run_v1_1/train.jsonl = 1359`。
9. `first_run_v1_1/dev.jsonl = 100`。
10. `first_run_v1_1/test.jsonl = 100`。
11. dev/test 不包含 hardening 样本。
12. train/dev/test 之间 `sample_id` 无重复。
13. train/dev/test 之间 `input` 无重复。
14. `uv run pytest tests/semantic_plan -q` 通过。
15. `uv run python -m training.semantic_plan.sft.pre_run_gate` 通过。
16. `uv run python -m training.semantic_plan.sft.train_sft --dry-run` 通过。
17. `training/semantic_plan/sft/cloud_package` 内 pre-run gate 通过。

## 云端训练策略

V1.1 是重新训练，不是在 V1 adapter 上盲目继续。

理由：

- V1 prompt-only 实验已经失败，说明不是简单 inference prompt 问题。
- V1 train 数据没有定向覆盖 enum boundary。
- 从 base model + V1.1 bundle 重新训练，结果更可解释。

云端训练命名：

```text
semantic-plan-sft-v1-1
```

云端目录建议：

```text
/mnt/workspace/semantic-plan-sft-v1-1
```

不覆盖 V1：

```text
/mnt/workspace/semantic-plan-sft-v1
```

## Go / No-Go

V1.1 云端训练后进入下一阶段的最低门槛：

```text
dev parse valid >= 0.95
dev schema valid >= 0.95
dev overall >= 0.78
test parse valid >= 0.93
test schema valid >= 0.93
test overall >= 0.76
```

并要求：

- comparison/time/filter 切片相对 V1 明显改善。
- security slice 的 risk_flags 不能继续接近 0。
- worst samples 需要保存并写入 review。

未达到门槛时：

- 不接 runtime。
- 不做 shadow integration。
- 继续做 V1.2 数据硬化或调整训练配置。
