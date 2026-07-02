# Phase 08 SQL Failure-Aware Correction Chain Design

## Goal

Add an eighth-stage SQL correction layer on top of the existing retrieval and generation chain.

This phase should turn SQL failure handling from a terminal dead end into a bounded, structured, and observable correction flow.

The purpose of this phase is not to maximize first-pass SQL accuracy directly.
The purpose is to maximize the system's ability to recover when first-pass SQL is wrong.

## Context

The earlier phases established the current state:

- Phase 1 separated runtime, service, and route boundaries
- Phase 2 locked those boundaries with guardrails
- Phase 3 unified the event protocol
- Phase 4 added full-chain observability
- Phase 5 introduced retrieval selection as an explicit upstream decision layer
- Phase 6 completed recall signal plumbing into graph state
- Phase 7 tuned retrieval selection into a deterministic policy layer

After Phase 7, the system now has:

- stable runtime and SSE boundaries
- stable event and observability boundaries
- retrieval selection with explicit score and pruning policy
- cleaner and more explainable retrieval prompt context
- a more disciplined upstream input to SQL generation

What it still lacks is a disciplined strategy for what happens after SQL generation fails.

Today, the chain still behaves too much like:

- generate once
- attempt execution
- stop on failure

That behavior wastes the new upstream quality created by Phases 5 through 7.

## Problem Statement

We need a correction layer that answers:

- how SQL should be validated before execution
- how execution failures should be classified into stable categories
- how repair attempts should be bounded
- how corrected SQL should be regenerated without collapsing back into unconstrained free-form prompting
- how correction behavior should be made observable and testable

Without this phase:

- first-pass SQL failures still terminate too early
- execution errors are not turned into structured repair signals
- the chain cannot distinguish retryable SQL failures from non-retryable infrastructure failures
- later SQL optimization work would still lack a disciplined recovery mechanism

## Core Design Decision

Phase 08 should focus first on execution-error recovery, not on broad semantic correction.

This means the chain should prioritize:

- syntax errors
- identifier errors
- function errors
- join-related execution errors

It may reserve an explicit entry point for suspicious-result or empty-result cases, but that should not become the primary correction path in this phase.

This is the correct next step because execution errors provide:

- clearer ground truth
- better stop signals
- cheaper evaluation
- stronger determinism than full semantic repair

## Non-Goals

This phase will not:

- redesign `generate_sql` into a multi-purpose correction engine
- redesign retrieval selection again
- introduce a full semantic SQL judge
- introduce LLM reranking for correction paths
- redesign graph orchestration globally
- attempt unbounded correction loops
- treat every empty result as a semantic failure to auto-repair

Phase 08 is about bounded SQL failure recovery, not about building a universal planner.

## Recommended Correction Chain

Phase 08 should use the following staged chain:

1. `generate_sql`
2. `validate_sql`
3. `execute_sql`
4. `classify_sql_failure`
5. `repair_sql`
6. `validate_sql`
7. `execute_sql`
8. `finalize_sql_result`

This chain should allow at most a small bounded number of repair cycles.

The most important design rule is:

> do not merge generation, validation, failure classification, and repair into one node.

Each stage should handle one kind of reasoning.

## Why This Phase Comes Now

Phase 07 solved the upstream candidate-quality problem.

Phase 08 should solve the downstream failure-recovery problem.

If the project skipped this phase and jumped directly into more aggressive first-pass SQL tuning:

- failures would still terminate too early
- the chain would still lack structured recovery
- later gains would be harder to attribute between generation quality and recovery quality

This phase creates a stronger foundation for later SQL optimization because it makes failure handling explicit and observable.

## Node Responsibilities

### `generate_sql`

`generate_sql` should keep its current role.

It should remain responsible for:

- producing the first candidate SQL
- consuming retrieval prompt context and the existing downstream inputs

It should not absorb correction responsibilities.

That separation matters because the project needs to preserve visibility into:

- whether first-pass generation was weak
- whether correction logic was weak

If correction is pushed back into the generation node, that distinction becomes too blurry.

### `validate_sql`

`validate_sql` should perform lightweight pre-execution checks.

Its job is not to fully understand business semantics.
Its job is to catch cheap, structural, and obviously risky issues before execution.

Suitable responsibilities include:

- empty or obviously incomplete SQL detection
- lightweight structure checks
- obvious high-risk identifier mismatches against available context
- warnings about risky or suspicious patterns

Its output should be structured and should include fields such as:

- `is_valid`
- `validation_errors`
- `validation_warnings`
- `normalized_sql`
- `validator_summary`

This node should stay intentionally lightweight.

It should be a guardrail, not a second planner.

### `execute_sql`

`execute_sql` should remain the source of execution truth.

It should:

- execute the candidate SQL
- return success results when execution succeeds
- surface structured failure output when execution fails

This phase does not need to redesign database execution architecture.
It only needs to ensure the execution layer produces enough structured output for failure classification.

### `classify_sql_failure`

`classify_sql_failure` should convert raw execution failures into a bounded set of correction-oriented categories.

It should not generate repaired SQL.
It should only interpret the failure.

Recommended outputs:

- `failure_class`
- `failure_message`
- `failure_location`
- `retryable`
- `classifier_summary`

This node is critical because it prevents `repair_sql` from receiving unstructured raw database errors and being forced to improvise.

### `repair_sql`

`repair_sql` should be a constrained repair node, not a full regeneration node.

It should consume:

- original user query
- current SQL
- retrieval prompt context
- retrieval selection summary
- validation output
- execution error
- failure classification
- repair history

It should produce:

- `repaired_sql`
- `repair_reason`
- `repair_strategy`
- `repair_target`
- `repair_summary`

The intent is:

- repair one primary failure at a time
- avoid unconstrained rewriting
- remain grounded in upstream retrieval context

### `finalize_sql_result`

`finalize_sql_result` should terminate the correction chain cleanly.

It should emit the final structured status, whether successful or failed, and make the outcome explicit.

Suitable outputs include:

- `final_sql`
- `final_sql_status`
- `was_repaired`
- `repair_count`
- `stopped_reason`
- `final_error_if_any`

## Failure Classes

Phase 08 should begin with a small explicit failure taxonomy.

Recommended classes:

- `syntax_error`
- `identifier_error`
- `function_error`
- `join_error`
- `empty_result_or_suspicious_result`
- `unknown_error`
- `non_retryable_error`

The first four are the primary correction targets for this phase.

`empty_result_or_suspicious_result` should be treated as a limited future bridge, not a primary auto-repair path yet.

`unknown_error` is necessary because the chain must be allowed to stop when it cannot classify safely.

`non_retryable_error` is necessary because not all failures belong to SQL logic.
Infrastructure or access failures should not trigger repair attempts.

## Stop Policy

Phase 08 must have explicit stop conditions.

Without them, correction becomes an uncontrolled retry loop.

Recommended stop policy:

- maximum repair attempts: `2`
- stop if the same failure class repeats twice without meaningful progress
- stop if repaired SQL is equivalent to the prior SQL
- stop if classifier marks the failure as non-retryable
- stop immediately on repeated `unknown_error`
- stop immediately once execution succeeds

The chain should prefer safe termination over speculative extra retries.

This is a high-value design decision because bounded failure recovery is more reliable than open-ended retry behavior.

## State Design

Phase 08 should extend the existing graph state rather than replacing the current SQL flow.

Recommended additions:

- `generated_sql`
- `current_sql`
- `sql_validation_result`
- `sql_execution_result`
- `sql_failure_class`
- `sql_failure_detail`
- `sql_repair_count`
- `sql_repair_history`
- `final_sql`
- `final_sql_status`
- `sql_stopped_reason`

Two fields are especially important.

### `current_sql`

This field should represent the active SQL candidate moving through the chain.

It should change when repair succeeds and should be the source consumed by re-validation and re-execution.

Without `current_sql`, the correction flow becomes much harder to reason about.

### `sql_repair_history`

This field should be structured, not free-form text.

Each repair attempt should capture at least:

- `attempt`
- `input_sql`
- `failure_class`
- `repair_strategy`
- `output_sql`
- `execution_status`

This is essential for observability, testing, and future optimization work.

## Correction Strategy

The correction strategy should be deliberately conservative.

Recommended rules:

- one repair attempt should target one primary failure
- repair should remain grounded in upstream retrieval context
- repair should not silently discard the original intent
- repair should not expand into multi-query planning

The project should prefer:

- smaller, attributable repairs

over:

- large, opaque rewrites

This is the right trade-off for this stage because the team still needs correction behavior that is easy to inspect and test.

## Relationship To Existing Architecture

Phase 08 should preserve the architecture introduced in earlier phases.

It should not:

- re-entangle route, service, and runtime logic
- bypass the event protocol
- bypass the existing observability layer

Instead, it should extend the graph-level business chain within the current architecture.

That means:

- route remains an HTTP boundary
- service remains an SSE boundary
- runtime remains orchestration
- graph nodes remain the place where business-step behavior evolves

## Event Model Integration

Phase 08 should fit into the existing event model rather than inventing a new one.

The existing event envelope types are sufficient:

- `progress`
- `result`
- `error`
- `completed`

Phase 08 therefore should add new node-level events but keep the event protocol stable.

Recommended progress events include:

- `validate_sql_started`
- `validate_sql_completed`
- `sql_execution_started`
- `sql_execution_completed`
- `sql_execution_failed`
- `sql_failure_classified`
- `sql_repair_started`
- `sql_repair_completed`
- `sql_repair_skipped`
- `sql_correction_completed`
- `sql_correction_failed`

This preserves protocol stability while still making the new correction chain visible to downstream consumers and logs.

## Observability Design

Phase 08 is especially dependent on observability because it introduces multi-step and potentially multi-attempt behavior.

Recommended structured summary signals include:

- `request_id`
- `repair_attempt_count`
- `final_sql_status`
- `failure_class_sequence`
- `stopped_reason`
- `was_repaired`
- `initial_sql_hash`
- `final_sql_hash`
- `validation_error_count`
- `execution_error_count`
- `repair_strategy_sequence`

Using hashes is recommended for repeated comparison and correlation.

The correction chain should not rely on raw SQL duplication at every layer when a hash plus targeted summaries provides better operational clarity.

The main requirement is:

- every correction attempt must be reconstructable through structured traces

## Testing Expectations

Phase 08 requires more than simple structure tests.

It should add behavior tests that prove:

- validation catches known structural issues
- failure classification maps raw errors into stable classes
- retryable and non-retryable paths diverge correctly
- repair attempts are bounded
- correction stops on repeated non-progress
- repaired SQL is re-validated and re-executed
- final result status is explicit and stable

Recommended testing layers:

- unit tests for validator, classifier, stop policy, and repair policy helpers
- node or graph tests for the bounded correction chain
- contract tests for state shape and final result structure
- regression tests for observability summaries and event emission

## Why Not Use A More Complex Solution Yet

### Why Not Fold Repair Back Into `generate_sql`

Because doing so would blur responsibility.

The team would lose the ability to cleanly distinguish:

- weak first-pass generation
from
- weak correction behavior

That would make later tuning and debugging much harder.

### Why Not Start With Full Semantic Repair

Because this phase needs stronger external truth and clearer stop signals first.

Execution errors provide:

- clearer validation
- lower ambiguity
- easier evaluation

Semantic repair is still valuable, but it should not be the first correction foundation.

### Why Not Use Unbounded LLM Self-Repair

Because it would be:

- harder to test
- harder to attribute
- more expensive
- more likely to drift away from the original query intent

This phase should prefer bounded determinism over unconstrained improvisation.

## Risks And Trade-Offs

### Risk: Over-Repairing

If the chain becomes too eager to repair, it may make correct SQL worse.

Mitigation:

- keep repair bounded
- stop on non-progress
- preserve the original candidate and history

### Risk: Misclassification

If failure classification is weak, repair will target the wrong problem.

Mitigation:

- keep taxonomy small
- test classifiers on curated failure scenarios
- allow explicit `unknown_error` termination

### Risk: Hidden Semantic Drift

Even execution-correct repaired SQL can still change meaning.

Mitigation:

- constrain repair scope
- keep retrieval context and selection summary in the repair input
- delay deeper semantic correction to a later phase

### Risk: Correction Becoming A Second Planner

If repair grows too broad, it will duplicate too much of SQL generation logic.

Mitigation:

- keep repair targeted
- keep failure classes explicit
- limit attempts tightly

## What "Done" Looks Like For This Phase

Phase 08 is complete when:

- the graph supports a bounded SQL correction chain
- validation, execution, failure classification, and repair are explicit stages
- common execution failures can be corrected in one or two attempts
- non-retryable failures stop cleanly
- final result status is explicit whether correction succeeds or fails
- event and observability layers expose correction behavior clearly
- `generate_sql` remains role-stable rather than absorbing correction logic

At that point, the project will have moved from:

- “SQL fails and stops”

to:

- “SQL fails, is diagnosed, is repaired if appropriate, and stops safely if not”

That is the right next business-chain evolution after retrieval quality became more structured and explainable in earlier phases.
