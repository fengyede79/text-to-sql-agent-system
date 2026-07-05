# Controlled Recovery Agent Design

## Goal

Add a controlled recovery layer after the main SQL agent path so the system can
notice abnormal outcomes, diagnose whether the failure came from SQL generation,
retrieval, ambiguity, or real data absence, and perform one bounded recovery
attempt before returning a final answer or clarification.

This phase should make the system feel less like a fixed workflow that simply
finishes, and more like an agent that can observe its own work and recover when
the first pass was incomplete.

The most important design decision is:

> Recovery is allowed to re-enter retrieval in a controlled way. It is not only a
> SQL repair layer.

## Context

The current project already has a stable main chain:

```text
preflight
-> extract keywords
-> recall metrics / columns / values
-> retrieval selection
-> filter metrics / tables
-> generate SQL
-> validate SQL
-> execute SQL
-> SQL failure correction
-> finalize result
```

Recent work strengthened:

- preflight routing through rules, a local small model, schema validation, and
  larger-model fallback
- retrieval selection as an explicit stateful decision layer
- SQL validation, failure classification, bounded repair, and finalization
- table-filter guardrails so bound filter dimensions are not dropped after
  retrieval selection

This gives the agent a good main path. The remaining flatness is downstream:
when the chain reaches an empty, suspicious, or failed result, it can still feel
too terminal.

Examples:

- the SQL executes but returns no rows
- the user asked for product names but the result only exposes `product_id`
- Top N returns fewer rows than requested without explanation
- SQL repair stops with repeated non-progress
- retrieval missed a business value, so SQL repair cannot solve the root cause
- the generated SQL is valid but clearly grounded in the wrong semantic asset

These failures are not all SQL failures. Some require re-retrieval.

## Problem Statement

The system needs a recovery layer that answers:

- when should a normal result be accepted without extra work?
- when is a result suspicious enough to inspect?
- when is the problem SQL generation, retrieval, user ambiguity, or real no-data?
- when should the agent retry SQL generation using the same retrieval context?
- when should the agent perform controlled re-retrieval?
- when should it ask the user instead of guessing?
- when should it explain that no data exists under the current constraints?
- how many recovery attempts are allowed before the system stops?

Without this layer:

- recovery remains too SQL-centric
- retrieval misses are hard to correct
- empty results look like dead ends
- the agent cannot show that it noticed an abnormal outcome
- more cases require manual prompt or rule fixes instead of a reusable recovery
  mechanism

## Core Design Decision

Build a local, bounded `Recovery Agent` that is triggered only after abnormal or
suspicious outcomes.

The Recovery Agent should not replace the main graph.

It should sit after result finalization or SQL failure finalization and decide
whether to:

- accept the current result
- regenerate SQL using the current retrieval context
- perform controlled re-retrieval, then return to the stable SQL path
- ask the user a clarification question
- explain that the data is unavailable under current constraints
- stop safely because recovery confidence is too low

The graph should not become global ReAct. Instead, it should gain a local
recover-observe loop:

```text
main SQL path
-> recovery trigger
-> recovery diagnosis
-> recovery action
-> optional re-retrieval / regeneration
-> validate and execute again
-> final answer, clarification, or explanation
```

## Non-Goals

This phase will not:

- replace the existing graph with a full ReAct loop
- run the large model on every successful result
- allow unbounded retry or self-correction
- let the large model directly execute SQL
- bypass SQL validation or database execution guardrails
- introduce long-term memory
- implement fine-tuning
- redesign preflight routing
- redesign retrieval selection policy globally
- solve every ambiguous natural-language query automatically

The purpose is controlled recovery, not unlimited autonomy.

## Recovery Trigger Layer

The trigger layer should be cheap and mostly deterministic.

Its job is only to decide whether recovery should be considered. It should not
perform deep semantic judgment.

Recommended trigger reasons:

- `sql_validation_failed`
- `sql_execution_failed`
- `sql_repair_failed`
- `empty_result`
- `too_few_rows`
- `unfriendly_columns`
- `retrieval_context_conflict`
- `missing_expected_dimension`
- `missing_expected_filter`
- `low_retrieval_confidence`
- `repeated_non_progress`
- `unknown_suspicious_result`

Representative trigger rules:

- if `final_sql_status == failed`, trigger recovery
- if SQL execution succeeded but result rows are empty, trigger recovery
- if the user requested Top N and returned row count is clearly below N, trigger
  recovery for inspection, not automatic correction
- if the user asked for a human-readable entity but only an ID column is
  returned, trigger recovery
- if generated SQL references fields inconsistent with retrieval context,
  trigger recovery
- if retrieval selection contains no selected filters for clear filter-like
  terms, trigger recovery

The trigger layer should be conservative. False positives cost model calls, but
false negatives preserve the old behavior. This phase should prefer triggering
only when the current result is clearly failed or suspicious.

## Recovery Diagnosis Cascade

Recovery diagnosis should use a cascade:

```text
deterministic trigger
-> local small observer model
-> larger recovery model fallback
```

### Local Small Observer

The local small model should act as a cheap observer, not as a planner.

It should inspect a compact recovery packet and produce a structured diagnosis.

Recommended output:

```json
{
  "status": "ok | suspicious | failed",
  "issue_type": "none | empty_result | too_few_rows | bad_column | missing_join | wrong_sort | sql_error | retrieval_miss | unclear_intent | no_data | unknown",
  "severity": "low | medium | high",
  "confidence": 0.0,
  "next_action": "accept_result | regenerate_sql | retry_retrieval | ask_clarification | explain_no_data | escalate",
  "reason": "",
  "repair_hint": ""
}
```

The local observer can decide that a result is acceptable, but only for low-risk
cases. It should not be trusted for high-impact recovery actions unless its
schema is valid, its confidence is high, and its action is compatible with the
trigger reason.

### Larger Recovery Model

The larger recovery model is the real recovery planner.

It should be called only when:

- the local observer output is invalid
- local observer confidence is below threshold
- local observer chooses `escalate`
- SQL repair already failed
- the issue looks like a retrieval miss
- result is empty but SQL and retrieval context are not obviously wrong
- a second pass needs a rewritten retrieval query or structured target slots
- the result is semantically suspicious and cannot be judged by rules

Recommended output:

```json
{
  "action": "accept_result | regenerate_sql | retry_retrieval | ask_clarification | explain_no_data | stop",
  "diagnosis": "",
  "confidence": 0.0,
  "retrieval_query": "",
  "target_slots": {
    "metrics": [],
    "filters": [],
    "dimensions": [],
    "time_range": null,
    "region": null
  },
  "avoid": {
    "wrong_fields": [],
    "wrong_tables": [],
    "wrong_values": []
  },
  "sql": "",
  "user_message": ""
}
```

The large model may propose SQL, but the system must still validate and execute
it through existing SQL nodes. The model should not directly decide execution
truth.

## Controlled Re-Retrieval

Controlled re-retrieval is the key capability of this phase.

It handles failures where the first retrieval pass did not collect the right
semantic assets, so downstream SQL repair cannot fix the issue.

### When Re-Retrieval Is Allowed

The large recovery model may choose `retry_retrieval` when:

- first-pass retrieval missed a clear product, region, brand, customer, store, or
  metric value
- SQL is syntactically valid but result is empty
- SQL repair failed because required tables or fields were not available
- result columns do not satisfy user-facing display intent
- selected filters look inconsistent with the original query
- the generated SQL used an ID where the user asked for a name
- the query contains business aliases that first-pass recall did not map

### Re-Retrieval Input

The second retrieval pass should not simply rerun the original user query.

It should use a recovery-generated retrieval packet:

```json
{
  "original_query": "",
  "retrieval_query": "",
  "target_slots": {
    "metrics": [],
    "filters": [],
    "dimensions": [],
    "time_range": null
  },
  "avoid": {
    "wrong_fields": [],
    "wrong_tables": [],
    "wrong_values": []
  },
  "previous_context_summary": ""
}
```

The `retrieval_query` is a rewritten search query for recall, not a user-facing
answer. It should include likely business synonyms and concrete values that the
first pass may have missed.

Example:

```json
{
  "original_query": "乐事薯片在华东的销售额是多少",
  "retrieval_query": "乐事 薯片 乐事原味薯片 华东 销售额 GMV 商品名称 品牌 地区",
  "target_slots": {
    "metrics": ["销售额", "GMV"],
    "filters": ["乐事薯片", "华东"],
    "dimensions": [],
    "time_range": null
  },
  "avoid": {
    "wrong_fields": ["fact_order.product_name", "fact_order.brand"],
    "wrong_tables": [],
    "wrong_values": []
  }
}
```

### Re-Retrieval Path

The recovery branch should re-enter existing stable nodes rather than inventing
a parallel retrieval system.

Recommended branch:

```text
recovery_plan(action = retry_retrieval)
-> extract/rewrite recovery keywords
-> recall_metric / recall_column / recall_value
-> retrieval_selection
-> filter_metric / filter_table
-> add_extra_context
-> generate_sql
-> validate_sql
-> run_sql
-> recovery final observation
```

The second pass may reuse the existing nodes with an overridden
`retrieval_query` or explicit `recovery_retrieval_query` state field. The
implementation plan should choose the least invasive integration point.

### Merge Policy

The second retrieval pass should not blindly discard first-pass candidates.

Recommended policy:

- keep previous high-confidence metrics unless recovery explicitly marks them
  wrong
- merge new value and column candidates with previous candidates
- allow new candidates to outrank old ones through normal retrieval-selection
  scoring
- record whether each selected candidate came from `initial` or `recovery`
- retain `avoid` hints so downstream generation knows which fields or mappings
  failed before

This keeps recovery from becoming a full reset while still allowing it to escape
a bad first-pass recall.

## SQL Regeneration Recovery

`regenerate_sql` is for cases where retrieval context looks good but the SQL
candidate is wrong.

Examples:

- wrong sort direction
- missing join despite available tables
- missing display column despite available dimension
- limit mismatch
- incorrect aggregation column

The regeneration prompt should consume:

- original query
- retrieval prompt context
- selected metrics, filters, dimensions, and tables
- current SQL
- current result or error
- recovery diagnosis
- repair history

The regenerated SQL must still go through validation and execution. It should
not bypass the current SQL correction chain.

## Clarification And Explanation Recovery

Recovery should sometimes stop and talk to the user instead of guessing.

### Ask Clarification

Use `ask_clarification` when:

- multiple plausible business values match the same user term
- the metric is ambiguous
- the time range is required but missing
- recovery cannot distinguish between no-data and wrong filter
- re-retrieval would be speculative

The user message should be direct and actionable.

Example:

```text
我没有唯一确定“乐事薯片”对应哪个商品规格。你想查“乐事原味薯片 150g”，还是整个乐事品牌下的薯片？
```

### Explain No Data

Use `explain_no_data` when:

- retrieval and SQL look consistent
- execution is successful
- result is empty
- recovery has no safe alternative

The answer should explain the applied conditions.

Example:

```text
我按“华东地区 + 乐事原味薯片 150g + 销售额”查询后没有找到记录。可能当前数据中这个组合没有销售记录。
```

## State Design

Extend graph state with recovery-specific fields.

Recommended fields:

- `recovery_triggered: bool`
- `recovery_reason: str | None`
- `recovery_attempt_count: int`
- `recovery_max_attempts: int`
- `recovery_status: str`
- `recovery_diagnosis: dict`
- `recovery_action: str | None`
- `recovery_plan: dict`
- `recovery_retrieval_query: str | None`
- `recovery_target_slots: dict`
- `recovery_avoid: dict`
- `recovery_history: list[dict]`
- `recovery_final_message: str | None`
- `recovery_source: str | None`

Suggested statuses:

```text
not_triggered
triggered
observed
planned
retried
succeeded
asked_user
explained_no_data
stopped
failed
```

Each history item should capture:

- `attempt`
- `trigger_reason`
- `observer_layer`
- `diagnosis`
- `action`
- `retrieval_query`
- `input_sql`
- `output_sql`
- `result_status`
- `stop_reason`

## Stop Policy

Recovery must be bounded.

Recommended first version:

- maximum recovery attempts: `1`
- maximum re-retrieval attempts: `1`
- maximum SQL regeneration attempts inside recovery: `1`
- no second large-model recovery call after a failed recovery attempt unless the
  implementation plan explicitly budgets it
- stop if action repeats without progress
- stop if generated SQL is equivalent to a previous failed SQL
- stop if recovery output fails schema validation twice
- stop if the model asks for an unsupported action
- stop if SQL validation marks the new candidate unsafe

The system should prefer a clear explanation or clarification over speculative
extra retries.

## Model Contracts

Both local observer and large recovery outputs must be validated with Pydantic
models before the system trusts them.

Validation should enforce:

- allowed enum values
- required fields
- `confidence` between 0 and 1
- action compatibility with trigger reason
- `retry_retrieval` requires a non-empty `retrieval_query`
- `ask_clarification` requires a non-empty `user_message`
- `explain_no_data` requires a non-empty `user_message`
- `regenerate_sql` requires either candidate SQL or enough structured hints for
  a regeneration prompt

Invalid local observer output should escalate. Invalid large recovery output
should stop safely.

## Graph Integration

The recovery layer should preserve existing boundaries.

Recommended conceptual graph:

```text
finalize_sql_result
-> should_recover
   -> no: emit final result
   -> yes: diagnose_recovery
       -> accept_result: emit final result with optional note
       -> regenerate_sql: generate_sql_from_recovery -> validate_sql -> run_sql -> finalize
       -> retry_retrieval: recovery_retrieval -> retrieval_selection -> SQL path -> finalize
       -> ask_clarification: emit direct clarification result
       -> explain_no_data: emit direct explanatory result
       -> stop: emit safe failure explanation
```

Implementation may choose a simpler first graph wiring, but the design boundary
should remain:

- trigger
- diagnose
- act
- observe/finalize

## Event And Observability Design

The existing SSE envelope should remain unchanged.

New node progress events may include:

- `recovery_trigger_check`
- `recovery_observe`
- `recovery_plan`
- `recovery_retry_retrieval`
- `recovery_regenerate_sql`
- `recovery_ask_clarification`
- `recovery_explain_no_data`
- `recovery_finalize`

Structured logs should include:

- `request_id`
- `recovery_triggered`
- `recovery_reason`
- `observer_layer`
- `recovery_action`
- `recovery_attempt_count`
- `recovery_retrieval_query_hash`
- `initial_sql_hash`
- `recovery_sql_hash`
- `final_status`
- `stop_reason`

The recovery path must be reconstructable from logs and state.

## Testing Strategy

Testing should prove recovery behavior without relying on exact prompt wording.

Recommended tests:

### Trigger Tests

- failed SQL finalization triggers recovery
- empty result triggers recovery
- normal non-empty result does not trigger recovery
- Top N with too few rows triggers inspection
- ID-only result for name-seeking query triggers recovery

### Observer Schema Tests

- valid local observer output is accepted
- malformed local observer output escalates
- low-confidence local observer escalates
- invalid large recovery output stops safely
- `retry_retrieval` without `retrieval_query` is rejected

### Controlled Re-Retrieval Tests

- recovery plan with `retry_retrieval` writes `recovery_retrieval_query`
- second pass uses recovery query rather than original query
- first-pass and recovery candidates can be merged
- recovery `avoid` hints are preserved in state
- re-retrieval attempt count is bounded

### SQL Recovery Tests

- good retrieval context plus bad SQL chooses regeneration rather than
  re-retrieval
- regenerated SQL is validated and executed through existing nodes
- repeated equivalent SQL stops with non-progress

### Clarification And Explanation Tests

- ambiguous recovered slots emit clarification
- empty result with consistent retrieval emits no-data explanation
- recovery final message is surfaced as a result event

### Graph Contract Tests

- normal successful path remains unchanged
- recovery path does not bypass validation
- recovery attempts do not exceed configured limits
- final state records recovery history

## Configuration

Recommended configuration fields:

- `recovery.enabled`
- `recovery.local_observer_enabled`
- `recovery.large_fallback_enabled`
- `recovery.confidence_threshold`
- `recovery.max_attempts`
- `recovery.max_retrieval_attempts`
- `recovery.max_sql_regeneration_attempts`
- `recovery.trigger_empty_result`
- `recovery.trigger_unfriendly_columns`

Default first-version values:

```text
enabled = true
local_observer_enabled = true
large_fallback_enabled = true
confidence_threshold = 0.75
max_attempts = 1
max_retrieval_attempts = 1
max_sql_regeneration_attempts = 1
trigger_empty_result = true
trigger_unfriendly_columns = true
```

## Risks And Trade-Offs

### Risk: Recovery Becomes Too Expensive

Mitigation:

- trigger only on abnormal outcomes
- use local observer before large fallback
- cap attempts at one in the first version

### Risk: Recovery Drifts Away From User Intent

Mitigation:

- always include original query
- validate action schema
- preserve retrieval context and history
- prefer clarification over speculative recovery when confidence is low

### Risk: Re-Retrieval Makes Debugging Harder

Mitigation:

- record recovery query and target slots
- tag candidates by source
- store recovery history
- expose recovery reason in logs

### Risk: The Large Model Overwrites Stable Logic

Mitigation:

- large model outputs plans, not direct execution truth
- SQL still passes through existing validation and execution
- retrieval still passes through existing retrieval and selection nodes

## Acceptance Criteria

This phase is complete when:

- abnormal SQL outcomes can trigger a structured recovery path
- local observer and large fallback outputs are schema-validated
- large fallback can choose `retry_retrieval` with a structured retrieval query
- controlled re-retrieval reuses existing recall and retrieval-selection nodes
- recovery attempts are bounded
- successful recovery returns a normal result event
- failed recovery returns a useful clarification or explanation instead of a
  silent dead end
- normal successful queries are not slowed by default recovery model calls
- recovery history is visible in state and logs

At that point, the system will have moved from:

```text
run workflow -> fail or return whatever happened
```

to:

```text
run workflow -> observe abnormal result -> recover through SQL or retrieval ->
answer, ask, or explain safely
```

That is the next meaningful step toward a stronger agent without sacrificing the
stability of the current workflow.

## Implementation Decisions After Plan Review

The first implementation should make three concrete choices to keep recovery
bounded and testable.

1. Re-retrieval uses a fresh second-pass retrieval state.

   The recovery branch should clear stale recall outputs, candidates, retrieval
   selection result, filtered table/metric context, and SQL repair state before
   re-entering recall with `recovery_retrieval_query`. The original first-pass
   context remains available through `recovery_history` and the planner input,
   but it should not silently mix with second-pass selection state in version 1.

2. The local observer must use the configured local model.

   The cheap observer layer should use `recovery.local_model_name` and
   `recovery.local_base_url`, reusing the local Ollama-style integration already
   used by preflight. It should not accidentally call the primary hosted LLM,
   because that would defeat the cost-control purpose of the observer cascade.

3. Recovery actions use one canonical action space.

   Both the local observer and the larger recovery planner should route through:

   ```text
   accept_result
   regenerate_sql
   retry_retrieval
   ask_clarification
   explain_no_data
   escalate
   stop
   ```

   The local observer may emit `escalate`; the large planner should not. Avoid
   parallel aliases such as `accept`/`accept_result` or
   `ask_user`/`ask_clarification`.
