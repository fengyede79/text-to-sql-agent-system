# Phase 07 Retrieval Selection Policy Tuning Design

## Goal

Add the seventh-stage retrieval-selection policy tuning layer on top of the existing retrieval-governance architecture.

This phase should turn `retrieval_selection` from a signal-aware selection node into a stable policy layer that makes consistent, explainable, and testable candidate decisions.

The purpose of this phase is to make the signal plumbing completed in Phase 06 materially useful by converting retrieval evidence into selection behavior that improves downstream SQL generation inputs.

## Context

The earlier phases established the current state:

- Phase 1 separated runtime, service, and route boundaries
- Phase 2 locked those boundaries with guardrails
- Phase 3 unified the event protocol
- Phase 4 added chain observability
- Phase 5 introduced the retrieval-selection architecture
- Phase 6 completed recall signal plumbing into the graph state

After Phase 6, the system now has:

- compatibility recall entities
- score-aware recall hit summaries
- keyword-support summaries
- retrieval-selection degrade semantics
- a stable place where selection decisions can happen

What it still lacks is a mature decision policy for using those signals well.

Today, `retrieval_selection` can already:

- consume backend scores
- consume compatibility entities
- bind values to columns
- backfill metadata
- build prompt-facing context

But it still behaves more like a first-pass rule executor than a tuned policy layer.

## Problem Statement

We need a retrieval-selection policy layer that answers:

- how raw retrieval score should influence candidate priority
- how repeated multi-keyword support should influence candidate priority
- how type-specific weighting should affect metric, column, value, and table candidates
- how weak, unbound, redundant, or conflicting candidates should be pruned
- how the final prompt context budget should be allocated across candidate types
- how these decisions can be tested and evaluated independently from SQL prompt tuning

Without this phase:

- the project would have real signals but only shallow selection logic
- prompt contexts would still carry avoidable noise
- downstream SQL quality improvements would be harder to attribute cleanly
- future SQL tuning would still be partially compensating for immature upstream decisions

## Non-Goals

This phase will not:

- introduce new retrieval backends
- replace the current recall architecture
- redesign route, service, runtime, or event boundaries
- introduce LLM reranking yet
- redesign the SQL generation prompt as the primary lever
- redesign correction or validation flow
- introduce dynamic graph routing yet
- merge `filter_table` and `filter_metric` into `retrieval_selection`

This phase is about maturing the policy layer inside retrieval selection, not about changing the whole downstream query strategy.

## Design Summary

Phase 07 should formalize `retrieval_selection` into three policy sublayers:

1. score policy
2. pruning policy
3. behavior evaluation policy

The central design decision of this phase is:

> do not jump to SQL prompt tuning yet; first make retrieval-selection policy strong enough that downstream SQL receives cleaner, shorter, and better-prioritized context.

This is the correct next step after Phase 06 because the system now has signals, but has not yet fully converted those signals into decision quality.

## Why This Phase Comes Now

Phase 06 solved the signal-availability problem.

Phase 07 should solve the signal-usage problem.

If we skipped this phase and moved directly into SQL prompt tuning:

- improvements would be harder to attribute
- SQL prompt changes would absorb responsibility that belongs upstream
- dirty or weak candidate sets would still leak into downstream generation

That would reduce both:

- the ceiling of SQL improvements
- the clarity of future debugging

This phase keeps the architecture disciplined by strengthening the layer that was explicitly created for retrieval decision-making.

## Core Design Decision

`retrieval_selection` should become an explicit policy layer, not just a collection of helper rules.

That does not require a large framework or deep abstraction.

It does require clearly separated policy concerns:

- how scores are interpreted
- how candidates are promoted or penalized
- how many candidates survive per type
- how behavior is verified

This is the right level of maturity for the seventh phase:

- stronger than a patchwork of heuristics
- lighter than a full ML or LLM reranker

## Recommended Approach

Phase 07 should use a structured deterministic policy approach.

It should not yet introduce a learned or model-driven reranker.

The policy should remain:

- explicit
- inspectable
- tunable
- testable through deterministic cases

This makes it possible to improve quality without sacrificing attribution clarity.

## Policy Layer 1: Score Policy

Phase 07 should define how candidate signals become `selection_score`.

The score policy should consume:

- backend `raw_score`
- `match_count`
- candidate type
- binding quality
- metadata completeness

### Raw Score Handling

Raw backend score should remain the base ranking signal.

But it should not be treated as sufficient by itself because:

- Qdrant and Elasticsearch scores have different semantics
- one strong hit can still be less useful than repeated multi-keyword support
- some candidates become more useful only after binding or metadata enrichment

### Multi-Keyword Support Handling

`match_count` should become a real policy input in Phase 07.

It should provide a modest support bonus, not dominate the whole score.

The purpose is to reward:

- repeated support

without over-rewarding:

- broad but weak noise

### Type Weight Handling

Type weights should remain explicit and tunable.

Phase 07 should refine the current ordering across:

- metric
- column
- value
- table

These weights should reflect downstream SQL usefulness, not abstract retrieval theory.

### Binding Quality Handling

Binding quality should explicitly influence score.

Examples:

- values with a clear bound column should receive a boost
- values without a bound column should receive a penalty
- columns supporting selected metrics should remain stronger than isolated weak columns

### Metadata Completeness Handling

Candidates missing crucial metadata should not necessarily fail the whole path, but should be scored more cautiously.

This creates a middle ground between:

- blind trust
and
- excessive failure

## Policy Layer 2: Pruning Policy

Phase 07 should define how candidates survive after scoring.

This includes:

- per-type budgets
- redundancy pruning
- conflict pruning
- prompt budget allocation

### Per-Type Budgets

The system should have explicit maximums for:

- metrics
- dimensions
- filters
- tables

Phase 07 should make these budgets a real policy concept rather than just fixed leftovers inside one function.

### Redundancy Pruning

The policy should remove candidates that repeat the same useful meaning without adding real value.

Examples:

- repeated aliases collapsing to one metric
- multiple low-value columns carrying the same semantic role
- weak table candidates that contribute no selected columns

### Conflict Pruning

The policy should make obvious conflict decisions early.

Examples:

- unbound values losing to bound values
- weak dimensions losing to stronger competing dimensions
- low-support candidate clusters losing to stronger candidate clusters

Phase 07 should keep this deterministic and interpretable.

### Prompt Budget Allocation

The prompt-facing retrieval context should become intentionally budgeted by type.

The objective is not only:

- fewer total items

but:

- better type mix
- better ordering
- lower noise density

This is one of the most important downstream benefits of the phase.

## Policy Layer 3: Behavior Evaluation

Phase 07 should not rely only on structural tests.

It should define and lock expected selection behavior through scenario-based tests.

These tests should answer questions such as:

- when a higher-score candidate loses or wins
- when multi-keyword support matters
- when a bound value outranks an unbound value
- when a noisy table is removed
- when prompt context should get shorter

This phase therefore needs a real behavior suite, not just contract assertions.

## Relationship To Existing Downstream Nodes

Phase 07 should preserve the existing downstream chain:

- `filter_table`
- `filter_metric`
- `generate_sql`

It should not merge them into `retrieval_selection` yet.

Why:

- the selection layer should mature without expanding scope too far
- behavior attribution is cleaner when downstream consumers remain stable
- SQL prompt improvements should be postponed until upstream candidate quality is stronger

This keeps the phase focused.

## Why Not Jump Directly To SQL Optimization

That would be tempting, but it is the wrong next move.

If SQL prompt tuning begins before retrieval-selection policy matures:

- retrieval noise still leaks downstream
- prompt changes absorb responsibility that belongs upstream
- it becomes harder to say whether later gains came from better selection or better prompting

Phase 07 should therefore strengthen the selection layer before changing the main SQL-generation strategy.

## Why Not Introduce LLM Reranking Yet

An LLM reranker could eventually become useful.

But it is still premature in this phase.

Why:

- deterministic policy is easier to test and debug
- cost and latency remain lower
- the system still benefits from explicit control over what matters

Phase 07 should first prove that rule-based signal usage is being fully exploited.

Only after that should the project consider a heavier reranking step.

## Code Shape Recommendation

Phase 07 should push `retrieval_selection` toward clearer policy boundaries.

This can remain within one node module if the code stays readable.

But the code should separate:

- score computation helpers
- pruning helpers
- prompt context assembly
- evaluation-oriented summaries

If the file grows too large, splitting helpers into focused policy modules would be appropriate.

The important rule is:

- policy concerns should become explicit
- behavior should be understandable without reading one giant monolithic function

## Observability Direction

Phase 07 should expand selection summaries so policy behavior becomes inspectable.

Recommended summary signals include:

- `selection_mode`
- candidate counts by type before pruning
- candidate counts by type after pruning
- how many values were unbound
- how many items were pruned for conflict
- how many items were pruned for budget
- prompt context size

These are not just debug details.
They are the observability substrate for evaluating whether policy tuning actually improves the chain.

## Testing Expectations

Phase 07 should add deterministic behavior tests that prove:

- score plus match-count policy behaves as intended
- binding-aware prioritization behaves as intended
- per-type budgets behave as intended
- conflicting and redundant candidates are removed as intended
- prompt context ordering is stable and meaningful
- rule-only fallback still behaves safely when signal track is weak

These tests should sit close to the selection layer and avoid depending on the full HTTP chain.

## Evaluation Expectations

This phase should also define lightweight evaluation baselines.

At minimum, the project should be able to observe:

- whether prompt contexts are shorter
- whether candidate noise is reduced
- whether more queries run in meaningful `score_enhanced` mode
- whether first-pass SQL behavior improves without SQL prompt rewrites

This does not require a full benchmark platform yet.
It does require explicit evaluation language.

## Risks And Trade-Offs

### Risk: Overfitting Rules

If the policy becomes too branch-heavy, it may become brittle.

Mitigation:

- keep rules compact
- favor strong, general signals
- verify behavior with curated scenarios

### Risk: Hidden Coupling To SQL Logic

If selection starts doing too much downstream reasoning, it can become a second SQL planner.

Mitigation:

- keep the layer focused on candidate quality
- do not move SQL synthesis semantics upstream

### Risk: Premature Generalization

If the policy layer is over-abstracted too early, it can become harder to tune.

Mitigation:

- keep abstractions close to current use cases
- split only where it improves clarity

### Risk: Missing Evaluation Discipline

If the phase adds policy complexity without behavior tests and summary metrics, it will be hard to tell whether the changes help.

Mitigation:

- require scenario tests
- require selection summaries
- require lightweight evaluation baselines

## What "Done" Looks Like For This Phase

Phase 07 is complete when:

- `retrieval_selection` uses backend signals through an explicit score policy
- candidate survival is governed by an explicit pruning policy
- behavior is locked through deterministic selection tests
- prompt contexts are cleaner and more strongly prioritized
- selection summaries reveal what the policy did
- downstream SQL generation remains unchanged in role but receives better upstream context

At that point, the project will have completed the transition from:

- “selection can read signals”
to
- “selection can make tuned decisions with signals”

That is the correct foundation for later SQL-generation optimization work.

## Open Decisions Resolved

- Phase 07 should focus on tuning `retrieval_selection`, not on redesigning SQL generation.
- The phase should use a deterministic policy layer, not LLM reranking.
- The phase should formalize score policy, pruning policy, and behavior evaluation.
- The existing downstream chain remains in place.
- The primary value of the phase is cleaner and better-prioritized prompt context, not yet broader orchestration changes.
