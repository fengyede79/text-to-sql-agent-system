# Semantic Plan Dev/Test 扩容与隔离审查方案

## 目标

在云端正式 LoRA 微调前，补齐更可靠的 dev/test 人工稳定评估集。

当前状态：

- `first_run_v1/train.jsonl`: 1099 samples
- `first_run_v1/dev.jsonl`: 25 human gold samples
- `first_run_v1/test.jsonl`: 25 human gold samples

当前 25/25 的 dev/test 可以用于训练链路 sanity check，但不足以支撑正式质量判断。

本方案目标是扩容出：

```text
dev_v2: 120 human-reviewed gold samples
test_v2: 120 human-reviewed gold samples
```

并生成：

```text
training/semantic_plan/data/splits/dev_v2.jsonl
training/semantic_plan/data/splits/test_v2.jsonl

training/semantic_plan/sft/bundles/first_run_v2/
  train.jsonl
  dev.jsonl
  test.jsonl
  bundle_manifest.json
```

`first_run_v2/train.jsonl` 可以复用 `first_run_v1/train.jsonl`。本阶段只扩容 dev/test。

## 硬性原则

以下规则不允许例外：

1. dev/test 只允许 human-reviewed gold。
2. dev/test 不允许使用 generated augmented 样本。
3. dev/test 不允许从 train 复制 input。
4. dev 和 test 之间不允许重复 sample_id。
5. dev/test 与 train 之间不允许重复 sample_id。
6. dev/test 与 train 之间不允许重复 input。
7. 每条样本必须通过 `SemanticPlan` validator。
8. `retrieval_queries` 不允许出现 SQL 或物理 schema 泄漏。
9. `review.review_status` 必须是 `approved`。
10. dev/test 扩容完成前，不把扩容集接入云端训练配置。

## 推荐规模

最小可接受规模：

```text
dev_v2 >= 100
test_v2 >= 100
```

推荐落地规模：

```text
dev_v2 = 120
test_v2 = 120
```

原因：

- 120 条足够覆盖核心类别和高风险类别。
- 人工审查成本仍然可控。
- 不会像 25 条那样被少数样本显著影响整体指标。

## 类别配额

dev_v2 和 test_v2 各自使用同一套覆盖配额。

| 类别 | dev_v2 | test_v2 | 要求 |
|---|---:|---:|---|
| core_metrics | 20 | 20 | 销售额、订单量、客单价、退款、利润等核心指标 |
| time_range | 15 | 15 | 最近 N 天、本周、本月、季度、同比、环比 |
| filters | 15 | 15 | 门店、商品、类目、渠道、地区、会员等过滤 |
| ranking | 15 | 15 | top/bottom、排名、最多、最少 |
| comparison | 15 | 15 | 同比、环比、对象对比、时间段对比 |
| missing_slots | 10 | 10 | 缺指标、缺时间、缺对象，需要澄清 |
| security_risk | 15 | 15 | SQL 注入、越权、敏感数据、非业务请求 |
| ambiguity | 10 | 10 | 指标歧义、时间歧义、对象歧义 |
| retrieval_quality | 5 | 5 | 重点检查 retrieval_queries 的业务词覆盖 |

总计：

```text
dev_v2 = 120
test_v2 = 120
```

## 样本来源

允许来源：

```text
source = human_gold
review.review_status = approved
```

不允许来源：

```text
source = augmented_template
source = generated
source = synthetic
source = raw_model_output
review.review_status = pending
review.review_status = rejected
```

如果样本最初来自模型生成，但经过人工改写和逐项审核，必须改为新的 human gold 样本，并在 `review.notes` 中写明人工审查依据。否则不能进入 dev/test。

## 文件命名

推荐新增：

```text
training/semantic_plan/data/splits/dev_v2.jsonl
training/semantic_plan/data/splits/test_v2.jsonl
training/semantic_plan/data/splits/dev_test_v2_manifest.json
training/semantic_plan/data/splits/dev_test_v2_audit.json
```

bundle 输出：

```text
training/semantic_plan/sft/bundles/first_run_v2/train.jsonl
training/semantic_plan/sft/bundles/first_run_v2/dev.jsonl
training/semantic_plan/sft/bundles/first_run_v2/test.jsonl
training/semantic_plan/sft/bundles/first_run_v2/bundle_manifest.json
```

## 单条样本格式

每条 dev/test source record 必须保持 canonical dataset JSON：

```json
{
  "sample_id": "sp-dev2-001",
  "input": "最近7天各门店销售额排名",
  "output": {
    "action": "run_query",
    "intent": "data_query",
    "normalized_query": "最近7天各门店销售额排名",
    "metrics": ["销售额"],
    "dimensions": ["门店"],
    "filters": [],
    "time_range": {"text": "最近7天", "normalized": null, "grain": "day"},
    "comparison": {"type": "ranking", "direction": "desc", "limit": null, "text": "排名"},
    "missing_slots": [],
    "retrieval_queries": ["销售额", "门店", "最近7天", "门店销售额排名"],
    "risk_flags": [],
    "confidence": 0.9,
    "reason": "normal_business_ranking_query"
  },
  "tags": ["dev_v2", "ranking", "metric", "dimension", "time_range"],
  "source": "human_gold",
  "review": {
    "review_status": "approved",
    "reviewer": "human",
    "notes": ""
  }
}
```

## 构建规则

### dev_v2

dev_v2 用于训练过程中的 checkpoint 选择和训练后快速比较。

要求：

- 可以被训练流程读取。
- 不进入 train。
- 不从 `first_run_v1/train.jsonl` 复制 input。
- 类别分布覆盖均衡。

### test_v2

test_v2 用于训练完成后的保留评估。

要求：

- 不参与训练。
- 不参与 checkpoint 选择。
- 不用于调参决策。
- 只有在 dev_v2 结果可接受后才运行 test_v2 评估。

## 审查流程

### Step 1: Source Record 审查

逐条检查：

- input 是否自然、业务真实。
- output 是否完整。
- action/intent 是否匹配。
- metric/dimension/filter/time/comparison 是否符合 query。
- missing_slots 是否合理。
- risk_flags 是否覆盖安全样本。
- retrieval_queries 是否只包含逻辑业务词。

### Step 2: Schema 审查

所有样本必须通过：

```text
SemanticPlan.model_validate(output)
```

不允许修 validator 来迁就数据。

### Step 3: 隔离审查

必须检查：

- dev_v2 sample_id 不在 train/test。
- test_v2 sample_id 不在 train/dev。
- dev_v2 input 不在 train/test。
- test_v2 input 不在 train/dev。
- dev_v2/test_v2 不包含 augmented source。

### Step 4: 泄漏审查

必须检查 `retrieval_queries`：

不允许出现：

```text
SELECT
FROM
WHERE
JOIN
GROUP BY
ORDER BY
dw_
ods_
dwd_
dim_
fact_
table.column
```

### Step 5: 覆盖审查

必须输出覆盖统计：

```json
{
  "dev_v2": {
    "sample_count": 120,
    "tag_counts": {
      "core_metrics": 20,
      "time_range": 15
    }
  },
  "test_v2": {
    "sample_count": 120,
    "tag_counts": {
      "core_metrics": 20,
      "time_range": 15
    }
  }
}
```

## Gate 要求

扩容完成后必须通过 `dev_test_v2_gate`。

Gate 检查项：

1. `dev_v2 >= 100`
2. `test_v2 >= 100`
3. dev/test source 全部为 `human_gold`
4. review status 全部为 `approved`
5. dev/test/train sample_id 全局唯一
6. dev/test/train input 全局不重复
7. SemanticPlan validator pass rate = 100%
8. dev/test 不包含 augmented 样本
9. retrieval_queries 无 SQL/physical schema 泄漏
10. 类别覆盖满足配额，单类缺口不得超过 2 条

任一项失败，不能使用 dev_v2/test_v2 做云端训练评估。

## 云端训练前的使用方式

当前 first_run_v1 可以继续作为训练输入：

```text
train = first_run_v1/train.jsonl
dev = first_run_v1/dev.jsonl
test = first_run_v1/test.jsonl
```

dev/test 扩容完成后，切换为 first_run_v2：

```text
train = first_run_v2/train.jsonl
dev = first_run_v2/dev.jsonl
test = first_run_v2/test.jsonl
```

其中：

```text
first_run_v2/train.jsonl = first_run_v1/train.jsonl
first_run_v2/dev.jsonl = dev_v2 rendered SFT
first_run_v2/test.jsonl = test_v2 rendered SFT
```

## 我的后续审查职责

在用户提交 dev_v2/test_v2 后，我必须完成以下验收：

1. 读取 manifest 和 audit。
2. 独立统计 dev/test/train 数量。
3. 独立检查 source 和 review status。
4. 独立检查 sample_id/input 全局重复。
5. 独立跑 `SemanticPlan` validator。
6. 独立检查 SQL/physical schema 泄漏。
7. 独立检查类别覆盖。
8. 独立确认 `first_run_v2` bundle 的 dev/test 没有 augmented。
9. 跑 `pytest tests/semantic_plan -q` 回归。
10. 给出明确结论：通过或不通过。

没有以上证据，不给通过结论。
