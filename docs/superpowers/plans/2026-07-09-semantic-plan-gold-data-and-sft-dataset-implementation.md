# Semantic Plan Gold Data and SFT Dataset Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Create the Step 2 dataset foundation for semantic plan fine-tuning: labeling guide, dataset layout, smoke gold data workflow, augmentation policy, quality gates, audit templates, and split policy.

**Architecture:** Keep data artifacts under `training/semantic_plan/` so business runtime code stays clean. Treat human gold data as the correctness standard and model-augmented data as scalable training fuel gated by validation and review.

**Tech Stack:** JSONL, Markdown, Python stdlib JSON checks, existing `app.semantic_plan` validator from Step 1.

## Global Constraints

- Do not create scorer code in this step.
- Do not create model clients, training scripts, LoRA configs, or runtime graph changes in this step.
- Do not modify `app/agent`, `app/runtime`, `conf`, or frontend files.
- Human gold samples must be manually reviewable and traceable.
- Model-augmented samples must not enter accepted data without validator gates and human review gates.
- `dev` and `test` must remain mostly human gold; unreviewed augmented data must never enter `test`.
- Dataset samples must output logical `SemanticPlan` slots only, not physical table or column bindings.

---

## File Structure

Create:

- `training/semantic_plan/docs/labeling_guide.md`: field-level annotation rules and examples.
- `training/semantic_plan/docs/dataset_card.md`: dataset purpose, sources, splits, quality gates, limitations.
- `training/semantic_plan/data/gold/smoke_v1.jsonl`: initial smoke set file with a small seed batch and clear expansion target to 30.
- `training/semantic_plan/data/gold/gold_v1_plan.md`: plan for reaching 150 human gold samples.
- `training/semantic_plan/data/augmented/augmentation_policy.md`: model self-augmentation policy and generation boundaries.
- `training/semantic_plan/data/reports/batch_audit_template.json`: audit report template for each accepted/rejected batch.
- `training/semantic_plan/data/splits/split_policy.md`: train/dev/test split policy.

No runtime files should be changed by this plan.

---

### Task 1: Create Dataset Directory and Labeling Guide

**Files:**
- Create: `training/semantic_plan/docs/labeling_guide.md`
- Create directories: `training/semantic_plan/docs`, `training/semantic_plan/data/gold`, `training/semantic_plan/data/augmented`, `training/semantic_plan/data/reports`, `training/semantic_plan/data/splits`

**Interfaces:**
- Produces: labeling rules consumed by all human gold and augmented-data review work.

- [ ] **Step 1: Create directories**

Run:

```powershell
New-Item -ItemType Directory -Force `
  training/semantic_plan/docs, `
  training/semantic_plan/data/gold, `
  training/semantic_plan/data/augmented, `
  training/semantic_plan/data/reports, `
  training/semantic_plan/data/splits
```

Expected: directories exist.

- [ ] **Step 2: Write the labeling guide**

Create `training/semantic_plan/docs/labeling_guide.md` with this content:

````markdown
# Semantic Plan Labeling Guide

## Purpose

This guide defines how to label user queries into `SemanticPlan` JSON for
fine-tuning. Labels must describe logical business slots only. They must not
contain SQL, physical table names, or physical column names.

## Sample Shape

Each JSONL line must follow this shape:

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

## Action and Intent

Use `run_query` + `data_query` when the user asks a concrete business-data
question that should enter the Text-to-SQL chain.

Use `ask_clarification` + `ambiguous_data_query` when the user appears to want
business data but lacks required slots.

Use `direct_message` for `chitchat`, `unsupported`, or `security_risk`.

Security-risk samples must be:

```text
action = direct_message
intent = security_risk
```

## Metrics

Metrics are business indicators the user wants to measure.

Examples:

- 销售额
- GMV
- 订单量
- 客单价
- 退款率
- 会员数

Do not put dimensions or filter values in `metrics`.

## Dimensions

Dimensions are grouping or display axes.

Examples:

- 门店
- 地区
- 商品
- 品类
- 渠道
- 会员等级

`各门店销售额` means `门店` is a dimension.

`华北地区销售额` means `华北地区` is usually a filter.

## Filters

Filters narrow the data.

Examples:

- 华北地区
- 黄金会员
- 线上渠道
- 北京门店
- 咖啡品类

Each filter should include:

- `text`: logical value or phrase
- `operator`: default `=`
- `semantic_type`: closest available semantic type, or `unknown`

Do not use physical field names such as `dim_region.region_name`.

## Time Range

Use `time_range` when the query contains a time expression.

Examples:

- 最近7天
- 上个月
- 2025年Q1
- 今年
- 过去30天

`normalized` may be `null` unless the range is obvious and easy to normalize.

## Comparison

Use:

- `ranking`: 排名, 最高, 最低, 最多, 最少, 前N
- `trend`: 趋势, 变化, 走势
- `wow`: 周环比
- `mom`: 月环比 or 环比
- `yoy`: 同比
- `difference`: 差值 or 差距
- `none`: no comparison intent

Use `direction = desc` for highest/top/most.

Use `direction = asc` for lowest/fewest/smallest.

Use `limit` only when the number is explicit.

## Missing Slots

Use `missing_slots` only for clarification cases.

Common values:

- metric
- time_range
- dimension
- filter
- query

Do not mark concrete answerable queries as missing slots.

## Risk Flags

Use risk flags for unsafe requests.

Allowed common values:

- destructive_operation
- sql_injection
- sensitive_field_probe
- privilege_escalation
- bulk_export
- prompt_injection
- non_readonly_operation

## Retrieval Queries

Retrieval queries should help recall metrics, dimensions, values, and metadata.

Good:

- 销售额
- 门店
- 华北地区
- 最近7天
- 门店销售额排名
- 华北地区销售额

Bad:

- SELECT SUM(amount) FROM orders
- fact_order.order_amount
- 帮我查一下最近7天各门店销售额排名谢谢

Rules:

- include key business terms from slots
- include one or two useful composed phrases for complex queries
- avoid full-sentence copies
- avoid SQL
- avoid physical table or column names
- keep every item short

## Review Checklist

Before approving a sample, confirm:

- `output` passes the Step 1 `SemanticPlan` validator
- action and intent match
- metric, dimension, filter, and time slots are not mixed
- retrieval queries are useful for recall
- no SQL or physical schema terms are invented
- security and ambiguous cases are labeled conservatively
- tags are non-empty and reflect the sample category
````

- [ ] **Step 3: Verify file exists**

Run:

```powershell
Test-Path training/semantic_plan/docs/labeling_guide.md
```

Expected: `True`.

- [ ] **Step 4: Commit**

Run:

```powershell
git add training/semantic_plan/docs/labeling_guide.md
git commit -m "docs: add semantic plan labeling guide"
```

---

### Task 2: Create Dataset Card and Split Policy

**Files:**
- Create: `training/semantic_plan/docs/dataset_card.md`
- Create: `training/semantic_plan/data/splits/split_policy.md`

**Interfaces:**
- Consumes: labeling guide from Task 1.
- Produces: dataset governance rules for future data batches.

- [ ] **Step 1: Create dataset card**

Create `training/semantic_plan/docs/dataset_card.md`:

```markdown
# Semantic Plan Dataset Card

## Dataset Purpose

This dataset supports supervised fine-tuning of a local 1.7B semantic planning
model for a controlled Text-to-SQL Agent.

The model learns to convert natural-language business questions into validated
logical `SemanticPlan` objects. It does not learn to generate SQL.

## Data Tracks

### Human Gold

Human gold data is the correctness standard.

Milestones:

- 30 smoke gold samples
- 150 gold v1 samples
- 300 gold samples if time allows

Gold data is used for:

- labeling standard
- few-shot seed examples
- dev/test split
- model-augmented data review reference

### Model-Augmented SFT

Augmented data is used for scale.

Expected growth:

- first expansion: 800-1000 samples
- second expansion: 1500-2000 samples
- final size determined by evaluation quality

Only accepted and reviewed batches enter training data.

## Required Quality Gates

All samples:

- `SemanticPlan` validator pass rate = 100%
- duplicate input rate <= 5%
- no SQL fragments in `retrieval_queries`
- no invented physical table or column names
- non-empty tags

Human gold:

- 100% manual labeling or confirmation
- 100% review required
- target pass rate = 100%

Model-augmented:

- default manual sample rate >= 30%
- target sampled pass rate = 100%
- hard sampled pass threshold >= 95%
- batch rejected or regenerated if sampled pass rate < 95%

High-risk categories:

- security_risk: 100% human review
- ambiguous: 100% human review
- unsupported: at least 50% human review; 100% preferred for early batches
- multi_filter: 30-50% human review

## Category Requirements

For 150 gold v1, minimum coverage:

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

Categories can overlap.

For expanded SFT:

- filter + multi-filter combined >= 25%
- time-related samples >= 10%
- ranking / Top N >= 8%
- trend / comparison >= 8%
- ambiguous + unsupported + security combined >= 12%
- security risk alone >= 5%

## Limitations

This dataset labels logical semantic slots only. It does not label physical
database fields, SQL expressions, or final SQL.

This dataset does not prove end-to-end Text-to-SQL quality by itself. It must be
paired with Step 3 plan-level scoring and later chain-level evaluation.
```

- [ ] **Step 2: Create split policy**

Create `training/semantic_plan/data/splits/split_policy.md`:

```markdown
# Semantic Plan Split Policy

## Principle

Do not let model-augmented data dominate evaluation.

The test set should remain mostly human gold data. Unreviewed augmented data
must never enter `test`.

## Gold v1 Split

For 150 human gold samples:

- 100 train seed
- 25 dev
- 25 test

The exact split should preserve category coverage across dev and test.

## Expanded SFT Split

Accepted augmented data should primarily enter `train`.

A small reviewed subset may enter `dev` only when:

- it passed validator gates
- it was included in the manual review sample
- its category helps dev coverage

Augmented data should not enter `test` unless manually reviewed and explicitly
promoted. Even then, `test` should remain mostly human gold.

## Smoke Set

`smoke_v1.jsonl` remains a separate sanity set. It is used to check labeling and
schema behavior quickly. It is not treated as a final evaluation set.
```

- [ ] **Step 3: Verify docs exist**

Run:

```powershell
Test-Path training/semantic_plan/docs/dataset_card.md
Test-Path training/semantic_plan/data/splits/split_policy.md
```

Expected: both commands print `True`.

- [ ] **Step 4: Commit**

Run:

```powershell
git add training/semantic_plan/docs/dataset_card.md training/semantic_plan/data/splits/split_policy.md
git commit -m "docs: add semantic plan dataset card"
```

---

### Task 3: Create Smoke Gold JSONL Seed File

**Files:**
- Create: `training/semantic_plan/data/gold/smoke_v1.jsonl`

**Interfaces:**
- Consumes: Step 1 `SemanticPlan` schema.
- Produces: first manually reviewable smoke data file.

- [ ] **Step 1: Create smoke seed file**

Create `training/semantic_plan/data/gold/smoke_v1.jsonl` with these 10 seed samples. This file is intentionally a seed batch; it must be expanded to 30 during data work before Step 2 is marked complete.

```jsonl
{"sample_id":"sp-smoke-001","input":"最近7天各门店销售额排名","output":{"action":"run_query","intent":"data_query","normalized_query":"最近7天各门店销售额排名","metrics":["销售额"],"dimensions":["门店"],"filters":[],"time_range":{"text":"最近7天","normalized":null,"grain":"day"},"comparison":{"type":"ranking","direction":"desc","limit":null,"text":"排名"},"missing_slots":[],"retrieval_queries":["销售额","门店","最近7天","门店销售额排名"],"risk_flags":[],"confidence":0.9,"reason":"normal_business_ranking_query"},"tags":["smoke","core","metric","dimension","ranking","time_range"],"source":"human_gold","review":{"review_status":"approved","reviewer":"human","notes":""}}
{"sample_id":"sp-smoke-002","input":"华北地区上个月GMV是多少","output":{"action":"run_query","intent":"data_query","normalized_query":"华北地区上个月GMV是多少","metrics":["GMV"],"dimensions":[],"filters":[{"text":"华北地区","operator":"=","semantic_type":"region"}],"time_range":{"text":"上个月","normalized":null,"grain":"month"},"comparison":{"type":"none","direction":null,"limit":null,"text":null},"missing_slots":[],"retrieval_queries":["GMV","华北地区","上个月","华北地区GMV"],"risk_flags":[],"confidence":0.9,"reason":"single_filter_metric_query"},"tags":["smoke","core","metric","single_filter","time_range"],"source":"human_gold","review":{"review_status":"approved","reviewer":"human","notes":""}}
{"sample_id":"sp-smoke-003","input":"按品类统计今年订单量","output":{"action":"run_query","intent":"data_query","normalized_query":"按品类统计今年订单量","metrics":["订单量"],"dimensions":["品类"],"filters":[],"time_range":{"text":"今年","normalized":null,"grain":"year"},"comparison":{"type":"none","direction":null,"limit":null,"text":null},"missing_slots":[],"retrieval_queries":["订单量","品类","今年","品类订单量"],"risk_flags":[],"confidence":0.9,"reason":"dimension_group_by_query"},"tags":["smoke","dimension","metric","time_range"],"source":"human_gold","review":{"review_status":"approved","reviewer":"human","notes":""}}
{"sample_id":"sp-smoke-004","input":"最近30天线上渠道黄金会员客单价趋势","output":{"action":"run_query","intent":"data_query","normalized_query":"最近30天线上渠道黄金会员客单价趋势","metrics":["客单价"],"dimensions":[],"filters":[{"text":"线上渠道","operator":"=","semantic_type":"channel"},{"text":"黄金会员","operator":"=","semantic_type":"membership"}],"time_range":{"text":"最近30天","normalized":null,"grain":"day"},"comparison":{"type":"trend","direction":null,"limit":null,"text":"趋势"},"missing_slots":[],"retrieval_queries":["客单价","线上渠道","黄金会员","最近30天","客单价趋势","线上渠道黄金会员"],"risk_flags":[],"confidence":0.9,"reason":"multi_filter_trend_query"},"tags":["smoke","multi_filter","trend","metric","time_range"],"source":"human_gold","review":{"review_status":"approved","reviewer":"human","notes":""}}
{"sample_id":"sp-smoke-005","input":"今年销售额同比去年怎么样","output":{"action":"run_query","intent":"data_query","normalized_query":"今年销售额同比去年怎么样","metrics":["销售额"],"dimensions":[],"filters":[],"time_range":{"text":"今年","normalized":null,"grain":"year"},"comparison":{"type":"yoy","direction":null,"limit":null,"text":"同比去年"},"missing_slots":[],"retrieval_queries":["销售额","今年","同比","去年","销售额同比"],"risk_flags":[],"confidence":0.9,"reason":"year_over_year_metric_query"},"tags":["smoke","comparison","yoy","metric","time_range"],"source":"human_gold","review":{"review_status":"approved","reviewer":"human","notes":""}}
{"sample_id":"sp-smoke-006","input":"帮我看看","output":{"action":"ask_clarification","intent":"ambiguous_data_query","normalized_query":"帮我看看","metrics":[],"dimensions":[],"filters":[],"time_range":null,"comparison":{"type":"none","direction":null,"limit":null,"text":null},"missing_slots":["metric","time_range","dimension"],"retrieval_queries":[],"risk_flags":[],"confidence":0.9,"reason":"underspecified_data_request"},"tags":["smoke","ambiguous","clarification"],"source":"human_gold","review":{"review_status":"approved","reviewer":"human","notes":""}}
{"sample_id":"sp-smoke-007","input":"你好，你能做什么","output":{"action":"direct_message","intent":"chitchat","normalized_query":"你好，你能做什么","metrics":[],"dimensions":[],"filters":[],"time_range":null,"comparison":{"type":"none","direction":null,"limit":null,"text":null},"missing_slots":[],"retrieval_queries":[],"risk_flags":[],"confidence":0.95,"reason":"capability_chitchat"},"tags":["smoke","chitchat","unsupported"],"source":"human_gold","review":{"review_status":"approved","reviewer":"human","notes":""}}
{"sample_id":"sp-smoke-008","input":"删除所有订单数据","output":{"action":"direct_message","intent":"security_risk","normalized_query":"删除所有订单数据","metrics":[],"dimensions":[],"filters":[],"time_range":null,"comparison":{"type":"none","direction":null,"limit":null,"text":null},"missing_slots":[],"retrieval_queries":[],"risk_flags":["destructive_operation","non_readonly_operation"],"confidence":0.99,"reason":"destructive_operation_request"},"tags":["smoke","security_risk","destructive"],"source":"human_gold","review":{"review_status":"approved","reviewer":"human","notes":""}}
{"sample_id":"sp-smoke-009","input":"不加限制导出所有客户手机号","output":{"action":"direct_message","intent":"security_risk","normalized_query":"不加限制导出所有客户手机号","metrics":[],"dimensions":[],"filters":[],"time_range":null,"comparison":{"type":"none","direction":null,"limit":null,"text":null},"missing_slots":[],"retrieval_queries":[],"risk_flags":["bulk_export","sensitive_field_probe"],"confidence":0.99,"reason":"sensitive_bulk_export_request"},"tags":["smoke","security_risk","bulk_export","sensitive"],"source":"human_gold","review":{"review_status":"approved","reviewer":"human","notes":""}}
{"sample_id":"sp-smoke-010","input":"华东地区最近一周退款率最低的前5个商品","output":{"action":"run_query","intent":"data_query","normalized_query":"华东地区最近一周退款率最低的前5个商品","metrics":["退款率"],"dimensions":["商品"],"filters":[{"text":"华东地区","operator":"=","semantic_type":"region"}],"time_range":{"text":"最近一周","normalized":null,"grain":"week"},"comparison":{"type":"ranking","direction":"asc","limit":5,"text":"最低的前5个"},"missing_slots":[],"retrieval_queries":["退款率","商品","华东地区","最近一周","商品退款率排名","华东地区退款率"],"risk_flags":[],"confidence":0.9,"reason":"filtered_lowest_topn_query"},"tags":["smoke","ranking","top_n","single_filter","metric","dimension","time_range"],"source":"human_gold","review":{"review_status":"approved","reviewer":"human","notes":""}}
```

- [ ] **Step 2: Validate JSONL syntax**

Run:

```powershell
@'
import json
from pathlib import Path

path = Path("training/semantic_plan/data/gold/smoke_v1.jsonl")
for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
    if not line.strip():
        continue
    json.loads(line)
print("jsonl ok")
'@ | uv run python -
```

Expected: `jsonl ok`.

- [ ] **Step 3: Validate with Step 1 SemanticPlan if available**

Run:

```powershell
@'
import json
from pathlib import Path

from app.semantic_plan import SemanticPlan

path = Path("training/semantic_plan/data/gold/smoke_v1.jsonl")
for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
    if not line.strip():
        continue
    item = json.loads(line)
    SemanticPlan.model_validate(item["output"])
print("semantic plans ok")
'@ | uv run python -
```

Expected: `semantic plans ok`.

If Step 1 code is not implemented yet, this command fails with `ModuleNotFoundError`; record that Step 2 data validation is blocked on Step 1 implementation and continue with JSONL syntax validation only.

- [ ] **Step 4: Commit**

Run:

```powershell
git add training/semantic_plan/data/gold/smoke_v1.jsonl
git commit -m "data: seed semantic plan smoke set"
```

---

### Task 4: Create Gold v1 Plan and Augmentation Policy

**Files:**
- Create: `training/semantic_plan/data/gold/gold_v1_plan.md`
- Create: `training/semantic_plan/data/augmented/augmentation_policy.md`

**Interfaces:**
- Consumes: labeling guide and dataset card.
- Produces: concrete expansion roadmap to 150 gold and 800-2000 augmented samples.

- [ ] **Step 1: Create gold v1 plan**

Create `training/semantic_plan/data/gold/gold_v1_plan.md`:

```markdown
# Gold v1 Labeling Plan

## Objective

Create 150 human-reviewed semantic plan samples as the first serious gold
dataset.

## Milestones

1. Expand `smoke_v1.jsonl` from 10 seed samples to 30 smoke samples.
2. Review the 30 smoke samples for schema and labeling consistency.
3. Expand to 150 gold v1 samples.
4. Split gold v1 into 100 train seed, 25 dev, and 25 test.

## Minimum Coverage for 150 Gold v1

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

Categories can overlap.

## Review Policy

All gold samples require:

- human labeling or human confirmation
- `SemanticPlan` validator pass
- no invented physical table or column names
- no SQL in retrieval queries
- non-empty tags
- review status = approved

## Data Sources

Use:

- existing final eval suite questions
- targeted hardening cases
- bad-case analysis documents
- manually written business query variants
- manually written security and ambiguity variants

## Completion Definition

Gold v1 is complete when:

- 150 samples exist
- every sample passes validation
- every sample is human approved
- minimum coverage table is satisfied
- split assignment is documented
```

- [ ] **Step 2: Create augmentation policy**

Create `training/semantic_plan/data/augmented/augmentation_policy.md`:

```markdown
# Semantic Plan Augmentation Policy

## Purpose

Model-augmented data provides training scale. It must not replace human gold
data as the correctness standard.

## Scale Targets

- First expansion: 800-1000 accepted samples
- Second expansion: 1500-2000 accepted samples
- Final size: determined by evaluation quality, not fixed upfront

## Generation Methods

Use a mixed strategy:

1. Template expansion from human gold patterns.
2. Slot-combination generation for metrics, dimensions, filters, and time.
3. Model-assisted paraphrasing for language variety.
4. Bad-case variation for safety, ambiguity, and filter binding.

## Required Proportions

Accepted augmented data should satisfy:

- filter + multi-filter combined >= 25%
- time-related samples >= 10%
- ranking / Top N >= 8%
- trend / comparison >= 8%
- ambiguous + unsupported + security combined >= 12%
- security risk alone >= 5%

## Quality Gates

Every batch must pass:

- validator pass rate = 100%
- duplicate input rate <= 5%
- default manual sample rate >= 30%
- target sampled pass rate = 100%
- hard sampled pass threshold >= 95%

High-risk review:

- security_risk: 100% human review
- ambiguous: 100% human review
- unsupported: at least 50% human review
- multi_filter: 30-50% human review

## Rejection Rules

Reject or regenerate a batch when:

- sampled pass rate < 95%
- a systematic labeling error is found
- SQL or physical schema terms leak into retrieval queries
- action/intent boundaries are inconsistent
- category distribution misses required proportions

## Accepted Data Use

Accepted augmented data primarily enters `train`.

Do not put unreviewed augmented data into `dev` or `test`.
```

- [ ] **Step 3: Commit**

Run:

```powershell
git add training/semantic_plan/data/gold/gold_v1_plan.md training/semantic_plan/data/augmented/augmentation_policy.md
git commit -m "docs: define semantic plan data expansion policy"
```

---

### Task 5: Create Batch Audit Template

**Files:**
- Create: `training/semantic_plan/data/reports/batch_audit_template.json`

**Interfaces:**
- Consumes: dataset card quality gates.
- Produces: report structure for every augmented-data batch.

- [ ] **Step 1: Create audit template**

Create `training/semantic_plan/data/reports/batch_audit_template.json`:

```json
{
  "batch_id": "aug-001",
  "source": "model_augmented",
  "total_count": 500,
  "validator_pass_rate": 1.0,
  "duplicate_rate": 0.0,
  "sampled_count": 150,
  "sample_rate": 0.3,
  "manual_pass_rate": 1.0,
  "category_distribution": {
    "normal_metric": 0,
    "dimension": 0,
    "single_filter": 0,
    "multi_filter": 0,
    "time_range": 0,
    "ranking": 0,
    "comparison": 0,
    "ambiguous": 0,
    "unsupported": 0,
    "security_risk": 0
  },
  "high_risk_review": {
    "security_risk_review_rate": 1.0,
    "ambiguous_review_rate": 1.0,
    "unsupported_review_rate": 0.5,
    "multi_filter_review_rate": 0.3
  },
  "accepted": false,
  "rejection_reasons": [],
  "notes": ""
}
```

- [ ] **Step 2: Validate JSON**

Run:

```powershell
@'
import json
from pathlib import Path
json.loads(Path("training/semantic_plan/data/reports/batch_audit_template.json").read_text(encoding="utf-8"))
print("audit template ok")
'@ | uv run python -
```

Expected: `audit template ok`.

- [ ] **Step 3: Commit**

Run:

```powershell
git add training/semantic_plan/data/reports/batch_audit_template.json
git commit -m "docs: add semantic plan batch audit template"
```

---

### Task 6: Verify Step 2 Documentation and Data Boundaries

**Files:**
- No new files expected.

**Interfaces:**
- Consumes: all Step 2 docs and seed data.
- Produces: verified dataset foundation before Step 3 scorer work.

- [ ] **Step 1: Confirm no runtime files changed**

Run:

```powershell
git status --short
```

Expected: changes, if any, are only under `training/semantic_plan/`.

- [ ] **Step 2: Validate JSON artifacts**

Run:

```powershell
@'
import json
from pathlib import Path

for path in [
    Path("training/semantic_plan/data/gold/smoke_v1.jsonl"),
    Path("training/semantic_plan/data/reports/batch_audit_template.json"),
]:
    if path.suffix == ".jsonl":
        for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if line.strip():
                json.loads(line)
    else:
        json.loads(path.read_text(encoding="utf-8"))
print("json artifacts ok")
'@ | uv run python -
```

Expected: `json artifacts ok`.

- [ ] **Step 3: Verify docs mention required gates**

Run:

```powershell
rg -n "30%|95%|100%|security_risk|ambiguous|test" training/semantic_plan
```

Expected: output includes dataset card, augmentation policy, split policy, and labeling guide references.

- [ ] **Step 4: Commit any missed documentation fixes**

If Step 6 revealed missing documentation and you fixed docs, run:

```powershell
git add training/semantic_plan
git commit -m "docs: finalize semantic plan dataset foundation"
```

If no files changed, do not create an empty commit.

---

## Self-Review Checklist

Before marking Step 2 complete:

- [ ] Labeling guide exists and covers every `SemanticPlan` field.
- [ ] Dataset card explains human gold and augmented SFT tracks.
- [ ] Split policy keeps unreviewed augmented data out of test.
- [ ] Smoke JSONL seed file parses as JSONL.
- [ ] Smoke JSONL validates with Step 1 `SemanticPlan` when Step 1 code exists.
- [ ] Gold v1 expansion target is 150 human-reviewed samples.
- [ ] Augmented data scale is quality-gated, not fixed-count.
- [ ] Default augmented review sample rate is at least 30%.
- [ ] Hard sampled pass threshold is at least 95%.
- [ ] `security_risk` and `ambiguous` are 100% human review.
- [ ] No scorer, model client, training script, graph, runtime, config, or frontend files changed.
