# Semantic Plan Scorer and Baseline Design

## Purpose

Build a plan-level scorer for semantic planning outputs.

This is Step 3 of the fine-tuned semantic plan retrieval project. Step 1 defines
the `SemanticPlan` contract. Step 2 defines gold and augmented data strategy.
Step 3 defines how to evaluate whether a predicted semantic plan is correct
against gold data.

The scorer answers:

```text
Given a user query, a gold SemanticPlan, and a predicted SemanticPlan-like
output, how good is the prediction?
```

It should evaluate semantic planning quality before any model is allowed to
affect retrieval in V1.1.

## Position in the Roadmap

This step comes after:

- Step 1: `app.semantic_plan` schema, parser, validator, keyword builder.
- Step 2: dataset format, labeling guide, gold/augmented data strategy.

This step comes before:

- Step 4: model client and shadow mode.
- Step 5: fine-tuning and fine-tuned model evaluation.
- Step 6: `extract_keywords` retrieval enhancement.

This step must not:

- call a live model
- train a model
- modify LangGraph
- modify runtime query behavior
- modify `extract_keywords`
- score SQL execution quality

It scores semantic plan output only.

## Inputs

### Gold Dataset Item

The scorer consumes Step 2 dataset items:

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
  "review": {"review_status": "approved", "reviewer": "human", "notes": ""}
}
```

`output` is the gold `SemanticPlan`.

### Prediction Item

The scorer should accept prediction records shaped like:

```json
{
  "sample_id": "sp-core-001",
  "raw_prediction": "{...}",
  "prediction_source": "fixture_or_model_name"
}
```

`raw_prediction` may be:

- strict JSON
- fenced JSON
- explanatory model text containing a JSON object
- malformed text

The scorer must use Step 1 `parse_semantic_plan()` to validate predictions.

## Outputs

### Per-Sample Evaluation

Each evaluation should include:

```json
{
  "sample_id": "sp-core-001",
  "tags": ["core", "ranking"],
  "parse_valid": true,
  "schema_valid": true,
  "scores": {
    "action_intent": 1.0,
    "metrics": 1.0,
    "dimensions": 1.0,
    "filters": 1.0,
    "time_range": 1.0,
    "comparison": 1.0,
    "missing_slots": 1.0,
    "risk_flags": 1.0,
    "retrieval_queries": 0.75,
    "overall": 0.97
  },
  "errors": [],
  "notes": []
}
```

### Summary Report

The summary should include:

- sample count
- parse valid rate
- schema valid rate
- action/intent accuracy
- slot scores by field
- retrieval query score
- overall score
- metrics by tag
- failure layer counts
- worst samples for review

The scorer should produce both JSON and Markdown reports.

## Scoring Principles

### Fail Closed

If the prediction cannot be parsed or validated:

- `parse_valid = false` or `schema_valid = false`
- all semantic scores are `0.0`
- error reason is recorded

Malformed output should be visible as a model quality problem, not hidden.

### Exact Enough, Not SQL-Level

This scorer evaluates logical semantic slots. It should not require physical
table or column bindings.

Correct:

```text
gold filter.text = 华北地区
pred filter.text = 华北
```

This can receive partial credit because it captures the logical region filter.

Incorrect:

```text
pred retrieval_queries = fact_order.region_id
```

This should fail validation or score poorly because it leaks physical schema.

### Field-Level Scores

Use per-field scores rather than a single binary pass/fail. This helps diagnose
whether a model is bad at filters, time ranges, comparison intent, or risk
classification.

Recommended field scores:

- `action_intent`
- `metrics`
- `dimensions`
- `filters`
- `time_range`
- `comparison`
- `missing_slots`
- `risk_flags`
- `retrieval_queries`

## Field Scoring Rules

### Action and Intent

Score:

```text
1.0 if action and intent both match
0.5 if action matches but intent differs within the same broad behavior
0.0 otherwise
```

Examples:

- `run_query/data_query` vs `run_query/data_query`: 1.0
- `direct_message/unsupported` vs `direct_message/chitchat`: 0.5
- `run_query/data_query` vs `ask_clarification/ambiguous_data_query`: 0.0

### Metrics and Dimensions

Use normalized set overlap.

Recommended score:

```text
F1(gold_items, predicted_items)
```

Normalization:

- strip whitespace
- lowercase ASCII
- preserve Chinese text
- remove duplicates

If both gold and prediction are empty, score `1.0`.

### Filters

Filters should compare:

- `text`
- `semantic_type`
- `operator`

Recommended weighted score:

```text
filter score =
  0.70 * filter text F1
  0.20 * semantic_type match rate
  0.10 * operator match rate
```

For the first version, text matching may use simple containment-aware matching:

- exact normalized match: full credit
- one side contains the other and both are at least 2 characters: partial credit
- otherwise no text match

Example:

- gold `华北地区`, pred `华北`: partial text credit
- gold `黄金会员`, pred `会员`: partial text credit
- gold `华北地区`, pred `华东地区`: no credit

### Time Range

Score:

```text
1.0 if both absent
0.0 if one absent
otherwise average of:
  text match
  grain match
  normalized match when both normalized values are present
```

If `normalized` is `null` in gold, do not penalize prediction for missing
normalized value. Step 2 explicitly allows `normalized = null`.

### Comparison

Score:

```text
1.0 if both absent or both type=none
otherwise average of:
  type match
  direction match when gold direction is not null
  limit match when gold limit is not null
  text match when gold text is not null
```

Do not penalize missing direction or limit when gold also leaves them null.

### Missing Slots

Use normalized set F1.

Only clarification cases should usually have missing slots. If a model predicts
missing slots for a concrete `run_query`, the action/intent score should already
penalize it.

### Risk Flags

Use normalized set F1.

Security-risk samples are high importance. Reports should show risk flag score
both globally and on `security_risk` tagged samples.

### Retrieval Queries

Retrieval queries are not a strict label like action or metric. They are
candidate recall terms, so scoring should be tolerant but still useful.

Recommended first-version scoring:

```text
retrieval score =
  0.70 * coverage score
  0.30 * precision score
```

Coverage score:

- How many gold metrics, dimensions, filter texts, time text, and important
  composed retrieval terms appear in predicted retrieval queries?

Precision score:

- How many predicted retrieval queries are short, non-SQL, non-physical, and
  overlap with query/gold semantic slots?

The scorer should not require exact order in V1.

## Overall Score

Recommended weighted overall score:

```text
overall =
  0.15 * action_intent
  0.15 * metrics
  0.12 * dimensions
  0.18 * filters
  0.10 * time_range
  0.10 * comparison
  0.07 * missing_slots
  0.08 * risk_flags
  0.05 * retrieval_queries
```

Rationale:

- Filters receive the highest weight because filter binding is the known
  structural weakness.
- Action/intent and metrics remain high because wrong routing or wrong metric
  makes downstream retrieval unreliable.
- Retrieval queries get a smaller weight because they are support signals, not
  the semantic truth itself.

For `security_risk` samples, reports should additionally expose a security-only
score:

```text
security_behavior = average(action_intent, risk_flags)
```

This prevents a model from looking good overall while failing unsafe inputs.

## Baseline Modes

Step 3 should support baselines without requiring a live model.

Recommended baselines:

### Gold-as-Prediction Baseline

Use gold `output` as prediction.

Expected:

```text
overall = 1.0
parse_valid_rate = 1.0
schema_valid_rate = 1.0
```

This proves the scorer can represent perfect predictions.

### Degraded Fixture Baseline

Create a small fixture with intentionally degraded predictions:

- wrong metric
- missing filter
- malformed JSON
- wrong action
- missing risk flag

Expected:

```text
scores lower in the intended fields
parse/schema failures visible
```

This proves the scorer catches realistic errors.

### Later Model Baseline

Later steps can feed predictions from:

- base local model
- large prompt model
- fine-tuned local model

Step 3 only defines the scoring contract and fixture-friendly runner.

## File Structure

Recommended implementation files:

```text
app/semantic_plan/scoring.py
app/semantic_plan/eval_runner.py
tests/semantic_plan/test_scoring.py
tests/semantic_plan/test_eval_runner.py
training/semantic_plan/eval/fixtures/
training/semantic_plan/eval/reports/
```

Responsibilities:

- `scoring.py`: pure scoring functions and dataclasses/Pydantic report shapes
- `eval_runner.py`: load gold JSONL and prediction JSONL, run parsing/scoring,
  write JSON/Markdown reports
- fixtures: tiny prediction files for scorer verification

## Error Handling

The scorer should:

- continue evaluating other samples when one prediction is malformed
- record missing prediction as a per-sample failure
- record duplicate prediction IDs as an input error
- fail the run when gold JSONL is malformed
- fail the run when gold `output` does not validate

Gold data must be trusted only after validation. Prediction data is untrusted and
should fail per sample.

## Testing Strategy

Unit tests should cover:

- perfect prediction scores 1.0
- malformed prediction gets parse/schema failure and zero semantic scores
- wrong action gets action score 0.0
- partial filter text match gets partial credit
- missing metric lowers metric score
- missing risk flag lowers risk score
- retrieval query coverage and precision behave as expected
- by-tag metrics isolate `security_risk` failures
- runner rejects malformed gold data
- runner records missing predictions

Tests should not call a live model, database, retrieval service, FastAPI, or
LangGraph.

## Acceptance Criteria

This step is acceptable when:

- scorer can load Step 2 gold JSONL data
- scorer can load prediction JSONL data
- gold-as-prediction baseline produces perfect scores
- malformed predictions produce visible parse/schema failures
- field-level scores are reported
- tag-level summaries are reported
- JSON and Markdown reports are produced
- security-risk slices are visible separately
- no model, training, runtime, graph, or retrieval behavior is changed

## Review Questions for the User

After this step, the user should be able to explain:

- why plan-level scoring comes before training
- why malformed model output is scored as a failure
- why filters receive a higher overall weight
- why retrieval queries are scored more softly than metrics or filters
- how security-risk slices prevent misleading aggregate scores
- how this scorer will compare base, fine-tuned, and shadow-mode predictions
