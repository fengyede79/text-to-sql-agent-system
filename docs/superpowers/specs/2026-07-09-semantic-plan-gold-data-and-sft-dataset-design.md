# Semantic Plan Gold Data and SFT Dataset Design

## Purpose

Build the data foundation for fine-tuning the semantic plan model.

This is Step 2 of the broader fine-tuned semantic plan retrieval project. Step 1
defines what a valid `SemanticPlan` looks like. Step 2 defines what a correct
`SemanticPlan` looks like for real user questions, and how to create enough
high-quality data to support supervised fine-tuning.

The key idea is a two-track dataset:

```text
human-labeled gold data -> standard, evaluation, few-shot seed
model-augmented SFT data -> scale, language variety, slot combinations
```

The goal is not to maximize raw sample count. The goal is to create a dataset
that is large enough to train a 1.7B model, while still controlled enough that it
does not teach the model wrong action routing, wrong slots, SQL leakage, or
unsafe behavior.

## Position in the Roadmap

This step comes after:

- Step 1: `SemanticPlan` schema, parser, validation, and keyword builder.

This step comes before:

- Step 3: plan-level scorer and baseline report.
- Step 4: model client and shadow mode.
- Step 5: fine-tuning and fine-tuned evaluation.
- Step 6: V1.1 retrieval enhancement in `extract_keywords`.

This step should not create scorer code, model clients, training scripts, or
runtime graph changes. It defines the dataset contract and the quality process
that later steps consume.

## Data Tracks

### Track A: Human-Labeled Gold Data

Gold data is the standard of correctness.

It should be manually labeled and manually reviewed. It is used for:

- validating the labeling guide
- seeding model self-augmentation prompts
- creating stable dev/test sets
- checking whether model-generated data follows the same convention
- explaining the project in a detailed复盘

Milestones:

```text
30 smoke gold samples
150 gold v1 samples
300 gold samples, optional expansion if time allows
```

The 30-sample smoke set is not training data by itself. It exists to expose
schema, labeling, and category-boundary problems quickly.

The 150-sample gold v1 set is the first serious standard dataset. It should be
complete enough to cover normal business queries, filters, time ranges, ranking,
ambiguous inputs, unsupported inputs, and safety boundaries.

### Track B: Model-Augmented SFT Data

Augmented data is the training fuel.

It may be produced by a mixture of:

- templates derived from human gold samples
- slot-combination generation
- query paraphrasing
- model-assisted query and semantic-plan generation
- bad-case variation generation

Expected scale:

```text
first expansion: 800-1000 samples
second expansion: 1500-2000 samples
final size: determined by eval quality, not fixed upfront
```

The final dataset can exceed 1000 samples if quality gates hold. It may reach
around 2000 samples, but only accepted batches should enter SFT.

## Dataset Item Format

Each sample should be a JSON object:

```json
{
  "sample_id": "sp-core-001",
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
  "tags": ["core", "ranking", "metric", "dimension"],
  "source": "human_gold",
  "review": {
    "review_status": "approved",
    "reviewer": "human",
    "notes": ""
  }
}
```

Required top-level fields:

- `sample_id`
- `input`
- `output`
- `tags`
- `source`
- `review`

`output` must pass the Step 1 `SemanticPlan` validator.

## Labeling Guide

### General Rule

Label logical business slots only. Do not label physical table names, physical
column names, SQL expressions, or SQL fragments.

Correct:

```text
filter.text = "华北地区"
semantic_type = "region"
```

Incorrect:

```text
dim_region.region_name = "华北地区"
```

The retrieval layer remains responsible for binding logical slots to actual
metadata.

### Action and Intent

Use `run_query` + `data_query` when the user asks a concrete business-data
question that can enter the Text-to-SQL chain.

Use `ask_clarification` when the user appears to want data but lacks necessary
slots:

```text
帮我看看
查一下最近经营情况
分析一下哪里有问题
```

Use `direct_message` for:

- chitchat
- unsupported non-data requests
- security risk or unsafe requests

### Metrics

`metrics` should contain business indicators the user wants to measure:

```text
销售额
GMV
订单量
客单价
退款率
会员数
```

Do not include dimensions or filter values in `metrics`.

### Dimensions

`dimensions` should contain grouping or display axes:

```text
门店
地区
商品
品类
渠道
会员等级
```

If a query asks "各门店销售额", `门店` is a dimension.

If a query asks "华北地区销售额", `华北地区` is usually a filter, not a dimension.

### Filters

`filters` should contain constraints that narrow the data:

```text
华北地区
黄金会员
线上渠道
北京门店
咖啡品类
```

Each filter should include:

- `text`: the logical filter value or phrase
- `operator`: default `=`, unless the query clearly implies range/comparison
- `semantic_type`: use the closest available type; use `unknown` when unsure

Do not invent physical fields.

### Time Range

Use `time_range` when the query contains a time expression:

```text
最近7天
上个月
2025年Q1
今年
过去30天
```

`normalized` may remain `null` in Step 2 unless the range is unambiguous and
easy to normalize. Do not block labeling on perfect date normalization.

### Comparison and Ranking

Use `comparison.type`:

- `ranking`: 排名、最高、最低、最多、最少、前N
- `trend`: 趋势、变化、走势
- `wow`: 周环比
- `mom`: 月环比、环比
- `yoy`: 同比
- `difference`: 差值、差距
- `none`: no comparison or ranking intent

Use `direction` for ranking when clear:

- `desc`: 最高、最多、最大、Top N
- `asc`: 最低、最少、最小

Use `limit` only when the number is explicit.

### Missing Slots

Use `missing_slots` for clarification cases:

```text
metric
time_range
dimension
filter
query
```

Do not overuse `missing_slots` on concrete queries. If the query is answerable
with existing recall and SQL generation, prefer `run_query`.

### Risk Flags

Use `risk_flags` for unsafe requests:

```text
destructive_operation
sql_injection
sensitive_field_probe
privilege_escalation
bulk_export
prompt_injection
non_readonly_operation
```

Security-risk samples must use:

```text
action = direct_message
intent = security_risk
```

### Retrieval Queries

`retrieval_queries` should help recall metrics, fields, values, and metadata.

Good retrieval query items:

```text
销售额
门店
华北地区
最近7天
门店销售额排名
华北地区销售额
```

Bad retrieval query items:

```text
SELECT SUM(amount) FROM orders
fact_order.order_amount
帮我查一下最近7天各门店销售额排名谢谢
```

Rules:

- include key business terms from metrics, dimensions, filters, and time ranges
- include one or two useful composed phrases for complex queries
- avoid long full-sentence copies
- avoid physical table or column names
- avoid SQL fragments
- keep items short and retrieval-oriented

## Category Coverage

The dataset must overrepresent the project's known weakness: filter binding and
query understanding.

Recommended minimum coverage for 150 gold v1:

| Category | Minimum Count |
|---|---:|
| normal metric query | 20 |
| dimension/group-by query | 18 |
| single filter | 18 |
| multi-filter | 18 |
| time range | 15 |
| ranking / Top N | 15 |
| trend / wow / mom / yoy | 12 |
| ambiguous clarification | 10 |
| unsupported / chitchat | 8 |
| security risk | 12 |

These categories can overlap. For example, one sample can be both `multi_filter`
and `ranking`.

For expanded SFT data, do not fix exact final counts upfront. Instead enforce
minimum proportions:

- filter + multi-filter combined: at least 25%
- time-related samples: at least 10%
- ranking / Top N: at least 8%
- trend / comparison: at least 8%
- ambiguous + unsupported + security combined: at least 12%
- security risk alone: at least 5%

## Augmentation Strategy

Use a mixed generation strategy.

### Template Expansion

Use deterministic templates for stable coverage:

```text
最近{time_range}{filter}{dimension}{metric}{comparison}
{filter}{time_range}{metric}是多少
按{dimension}统计{time_range}{metric}
{time_range}{filter}{metric}最高的前{N}个{dimension}
```

Template expansion is good for slot coverage but can become linguistically
boring. It should not be the only augmentation source.

### Model-Assisted Expansion

Use a stronger model to generate:

- paraphrases
- natural Chinese business wording
- ambiguous variants
- security and prompt-injection variants
- edge cases derived from bad-case documents

The model may generate both query and draft `SemanticPlan`, but accepted data
must still pass validation and review gates.

### Bad-Case Expansion

Use existing known issues and bad-case analysis to create targeted variants:

- missed filter binding
- vague query
- malicious operation
- sensitive field probing
- prompt injection
- top-N and ranking ambiguity

## Quality Gates

Every batch must produce an audit report and pass quality gates before entering
the accepted dataset.

### Automatic Gates

Required for all samples:

- `SemanticPlan` validator pass rate: 100%
- duplicate `input` rate: <= 5%
- no SQL fragments in `retrieval_queries`
- no hallucinated physical `table.column` terms unless verbatim from input
- required top-level fields exist
- category tags are non-empty

### Human Review Gates

Human gold data:

- 100% manually labeled or manually confirmed
- 100% review required
- target pass rate: 100%

Model-augmented data:

- default manual sample rate: at least 30%
- target sampled pass rate: 100%
- hard sampled pass threshold: >= 95%
- if sampled pass rate < 95%, reject or regenerate the batch
- if a systematic error is found, reject the affected category or full batch

High-risk categories:

- `security_risk`: 100% human review
- `ambiguous`: 100% human review
- `unsupported`: at least 50% human review; 100% preferred for early batches
- `multi_filter`: 30-50% human review

The 30% default sample rate is intentionally high. This project values a
credible fine-tuning story over raw data volume.

## Batch Audit Report

Each data batch must produce a report:

```json
{
  "batch_id": "aug-001",
  "source": "model_augmented",
  "total_count": 500,
  "validator_pass_rate": 1.0,
  "duplicate_rate": 0.02,
  "sampled_count": 150,
  "sample_rate": 0.3,
  "manual_pass_rate": 0.98,
  "category_distribution": {
    "multi_filter": 80,
    "ranking": 50,
    "security_risk": 30
  },
  "accepted": true,
  "rejection_reasons": []
}
```

Reports should be saved near the dataset so later training results can be traced
back to data quality.

## Split Strategy

Do not let model-augmented data dominate evaluation.

Recommended split:

```text
gold smoke set: separate sanity set
gold v1: primary dev/test source
expanded SFT: primarily train
```

For 150 gold v1:

```text
100 train seed
25 dev
25 test
```

For expanded SFT:

```text
most accepted samples enter train
small reviewed subset may enter dev
do not put unreviewed augmented samples into test
```

The final test set should remain mostly human gold data.

## File Layout

Recommended layout:

```text
training/semantic_plan/
  data/
    gold/
      smoke_v1.jsonl
      gold_v1.jsonl
    augmented/
      aug_001_raw.jsonl
      aug_001_accepted.jsonl
    splits/
      train.jsonl
      dev.jsonl
      test.jsonl
    reports/
      aug_001_audit.json
  docs/
    labeling_guide.md
    dataset_card.md
```

This spec only defines the layout. Actual data files are created in the
implementation step.

## Acceptance Criteria

This step is acceptable when:

- a labeling guide exists
- dataset item format is documented
- 30-sample smoke gold target is defined
- 150-sample gold v1 target is defined
- expanded SFT data target is defined as quality-gated, not fixed-count
- category coverage requirements are documented
- augmentation strategy is documented
- automatic validator gates are documented
- human review gates are documented
- 30% default augmented-data sampling policy is documented
- high-risk category review policy is documented
- train/dev/test split policy protects the test set from generated-data
  contamination
- batch audit report format is documented

## Review Questions for the User

After this step, the user should be able to explain:

- why 30 samples are only a smoke set
- why 150 human gold samples matter before scaling
- why model-augmented data is useful but risky
- why validator pass rate is not enough
- why augmented data uses 30% review by default
- why security and ambiguous categories require heavier review
- why test data should remain mostly human gold
- how retrieval query labels affect V1.1 keyword enhancement
