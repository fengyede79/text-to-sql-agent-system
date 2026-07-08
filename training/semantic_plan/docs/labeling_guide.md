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
