# Phase 05 Retrieval Selection Optimization Design

## Goal

Add the fifth-stage business optimization layer on top of the existing query architecture.

This phase should improve the usefulness of retrieval results for SQL generation by introducing an explicit retrieval-selection step between recall and SQL generation.

The purpose of this phase is to turn retrieval output from a loose collection of recalled materials into a structured, ranked, and budgeted input that `generate_sql` can consume more reliably.

## Context

The first four phases already established the project foundation:

- Phase 1 separated runtime, service, and route responsibilities
- Phase 2 locked those boundaries with guardrail tests
- Phase 3 unified the query output protocol through `EventEnvelope`
- Phase 4 made the `/api/query -> QueryService -> QueryRuntime` chain observable

The codebase now has:

- stable execution boundaries
- stable test guardrails
- a stable event protocol
- stable full-chain observability

What it still lacks is a dedicated business-layer component responsible for deciding which recalled information should actually be handed to SQL generation.

Today, recall and SQL generation are already functionally connected through graph nodes such as:

- `recall_metric`
- `recall_column`
- `recall_value`
- `merge_retrieved_info`
- `generate_sql`

But the current chain still leaves an important responsibility implicit:

- selecting, ranking, binding, trimming, and organizing recalled information for SQL generation

That responsibility is currently spread across loose merge behavior and downstream prompt interpretation.

## Problem Statement

We need a retrieval-governance layer that answers:

- which recalled metric candidates are most likely to represent user intent
- which recalled column candidates are most relevant as dimensions or filters
- which recalled value candidates should be attached to which columns
- which candidates are duplicated, conflicting, or too weak to keep
- what final retrieval context should be sent to `generate_sql`

Without this phase:

- `generate_sql` continues to receive noisy or oversized retrieval context
- SQL generation must implicitly perform retrieval selection on its own
- failures in SQL generation remain harder to attribute to retrieval quality
- later SQL optimization work will still be forced to compensate for dirty upstream inputs

## Non-Goals

This phase will not:

- redesign `QueryRuntime`, `QueryService`, or `/api/query`
- redesign the `EventEnvelope` model
- add a new external retrieval backend
- introduce LLM-based reranking yet
- introduce multi-round retrieval loops yet
- introduce query-type-specific dynamic graph routing yet
- redesign SQL generation, validation, or correction responsibilities
- replace full-chain observability work

This phase is about retrieval result selection and shaping, not about expanding the retrieval stack or changing core architecture boundaries.

## Design Summary

Add a dedicated graph node named `retrieval_selection` between the existing recall nodes and `generate_sql`.

This node should:

- receive structured retrieval candidates from recall-stage outputs
- normalize and compare candidates across sources
- apply lightweight type-aware selection rules
- bind value candidates to likely column candidates
- remove duplicates and weak candidates
- enforce a prompt-context budget
- output a SQL-friendly structured retrieval-selection result

The central design decision of this phase is:

> move retrieval result selection out of `generate_sql` and into an explicit retrieval-governance node.

This gives the project one clear place where retrieval quality is shaped before SQL generation begins.

## Why This Phase Comes Now

This is the correct next step after the first four phases because the foundational engineering work is already stable.

The system no longer needs another base-layer refactor before second-development optimization can begin.

At this point, the most valuable next improvement is upstream business quality:

1. recall currently produces raw candidate material
2. SQL generation currently still has to interpret that material
3. retrieval selection should now become its own explicit step

If we skipped this and optimized SQL generation first, we would still be optimizing against inconsistent or overly broad retrieval context.

That would reduce both the ceiling and the diagnosability of later SQL improvements.

## Chain Adjustment

The current effective business chain is roughly:

- `recall_metric`
- `recall_column`
- `recall_value`
- `merge_retrieved_info`
- `generate_sql`

Phase 5 should move the chain toward:

- `recall_metric`
- `recall_column`
- `recall_value`
- `retrieval_selection`
- `generate_sql`

This means retrieval-stage outputs become first-class selection inputs rather than informal prompt materials.

## Core Design Decision

The new node is named:

- `retrieval_selection`

This name is intentional.

It should not be called:

- `retriever`, because it does not perform retrieval
- `rerank`, because its responsibility is broader than ranking
- `resolver`, because that name is too vague for long-term maintenance

`retrieval_selection` precisely communicates that:

- the inputs come from retrieval
- the behavior is selection-oriented
- the output is meant for downstream consumption

This phase should also standardize business object naming around:

- `RetrievalCandidate`
- `RetrievalSelectionResult`
- `RetrievalSelectionPolicy`

These names make the retrieval-governance boundary explicit and maintainable.

## Layer Responsibilities

### Recall Node Responsibilities

The recall nodes should continue to do what they already conceptually do:

- `recall_metric` recalls metric-oriented candidates
- `recall_column` recalls column-oriented candidates
- `recall_value` recalls value-oriented candidates

But their outputs should now be interpreted as candidate production rather than final prompt material.

They should not:

- decide the final prompt context
- decide final cross-type priority
- keep responsibility for deduplication across all candidate types

### Retrieval Selection Responsibilities

The `retrieval_selection` node should:

- unify candidates from different recall sources
- normalize candidate scores
- apply type-aware weighting
- attach values to likely columns when possible
- remove weak, duplicate, or conflicting candidates
- construct a bounded SQL-facing retrieval context

It should not:

- call external retrieval systems
- generate SQL
- correct SQL
- reinterpret HTTP or SSE concerns

### SQL Generation Responsibilities

`generate_sql` should continue to generate SQL from context.

But after Phase 5, it should consume a more curated upstream input rather than acting as an implicit retrieval selector.

This change reduces prompt burden without changing the architectural role of `generate_sql`.

## Retrieval Candidate Model

Phase 5 should introduce a unified candidate object, conceptually named `RetrievalCandidate`.

The candidate should capture at least:

- `candidate_type`
- `source_node`
- `entity_id`
- `entity_name`
- `table_name`
- `raw_score`
- `normalized_score`
- `selection_score`
- `match_signals`
- `evidence`
- `sql_hints`
- `bound_column_name`
- `bound_metric_name`
- `dropped_reason`

### Why This Model Is Needed

Different recall sources produce signals with different meanings.

Without a unified candidate model:

- scores are hard to compare
- evidence is easy to lose
- value-column binding remains implicit
- tests can only assert on loose text instead of selection behavior

The candidate model gives us one stable unit for retrieval governance.

## Retrieval Selection Result Model

Phase 5 should also introduce a structured output object, conceptually named `RetrievalSelectionResult`.

It should contain:

- `selected_metrics`
- `selected_dimensions`
- `selected_filters`
- `selected_tables`
- `dropped_candidates`
- `selection_summary`
- `prompt_context`

### Why Structured Output Matters

This phase should not end with only a free-form text blob.

If the result is only text:

- observability becomes weaker
- debugging becomes harder
- tests become brittle
- later SQL optimization loses access to structured upstream information

The result should therefore preserve both:

- structured selection outputs
- the final prompt-facing context string

## State Direction

The graph state should preserve both raw recall outputs and the retrieval-selection result.

Recommended state direction:

- `metric_candidates`
- `column_candidates`
- `value_candidates`
- `table_candidates`
- `retrieval_selection_result`

If the project prefers flatter state, the result may be split into:

- `selected_metrics`
- `selected_dimensions`
- `selected_filters`
- `selected_tables`
- `retrieval_prompt_context`

The important rule is:

- do not collapse everything into one final string

The structured data must remain available for testing, debugging, and later optimization phases.

## Selection Policy

Phase 5 should use a lightweight rule-driven policy first.

It should not begin with adaptive or model-driven selection.

The selection flow should be:

1. candidate unification
2. score normalization
3. type-aware weighting
4. value-to-column binding
5. deduplication
6. conflict trimming
7. prompt-budget enforcement
8. structured context assembly

### Candidate Unification

Convert recall outputs into `RetrievalCandidate` objects.

This is where loose recall data becomes part of a stable selection contract.

### Score Normalization

Different recall sources often produce scores that are not directly comparable.

Phase 5 should normalize them into a shared comparison range.

The first version does not need a sophisticated statistical calibration model.
It only needs a stable, explainable normalization approach.

### Type-Aware Weighting

Not all candidate types carry the same downstream importance.

A first-pass weighting model should favor candidates in an order similar to:

- metric
- column
- value
- table

This does not claim universal semantic truth.
It simply reflects the fact that SQL generation needs the intent axis first, then the structural and filter details around it.

### Value-to-Column Binding

This is one of the most important business improvements in the phase.

Value candidates should not remain isolated whenever a likely owning column can be inferred.

For example:

- if a value resembles a region, bind it to a region-like column candidate
- if a value resembles a time bucket, bind it to a time-like column candidate

Weakly bound or unbound values should receive lower priority or be dropped.

This prevents value noise from polluting SQL generation.

### Deduplication

The node should remove or merge repeated candidates such as:

- duplicate entity hits from multiple sources
- near-identical column candidates
- overlapping metric aliases that collapse to one entity

This reduces prompt noise without changing retrieval coverage.

### Conflict Trimming

Some candidate sets should not coexist at the same confidence level.

Examples include:

- values that match the wrong likely column
- dimensions that compete for the same semantic role
- metrics that overlap but should not both be treated as primary intent

The first version should resolve only the most obvious conflicts through simple deterministic rules.

### Prompt-Budget Enforcement

The final retrieval context passed to `generate_sql` should have a stable upper bound.

This phase should prefer a fixed budget over an adaptive budget.

Why:

- fixed limits are easier to reason about
- fixed limits are easier to test
- fixed limits are easier to compare during evaluation

This budget should control both:

- how many candidates survive
- how much final prompt material is assembled

### Structured Context Assembly

The final prompt context should be assembled in a fixed-role format rather than loose concatenation.

Recommended sections:

- `Resolved Metrics`
- `Resolved Dimensions`
- `Resolved Filters`
- `Relevant Tables`
- `Notes`

This helps `generate_sql` distinguish:

- what the user wants to compute
- what the user wants to group by
- what the user wants to filter on
- what supporting schema constraints matter

## Relationship To Existing Merge Logic

`merge_retrieved_info` should no longer remain the primary place for cross-type retrieval decision-making.

There are two acceptable migration directions:

1. replace or rename `merge_retrieved_info` with `retrieval_selection`
2. keep `merge_retrieved_info` as a thin compatibility layer while moving selection logic into `retrieval_selection`

The preferred direction is the first one.

Why:

- after Phase 5, the node is no longer merely merging
- continuing to use a merge-only name would misrepresent its responsibility

If compatibility requires a short transition period, the compatibility layer should remain intentionally thin.

## Why Not Use A More Complex Approach Yet

This phase intentionally avoids:

- LLM reranking
- cross-encoder reranking
- multi-round retrieval repair loops
- query-type-specific dynamic subgraphs

This is not because those approaches are always bad.

It is because they are premature before a stable selection layer exists.

If we introduced them now:

- the system would become more expensive
- root-cause analysis would become harder
- retrieval-quality changes would be harder to attribute
- observability would show more activity but less clarity

Phase 5 should first establish a stable, explicit, inspectable selection layer.

More advanced ranking or routing can be added later on top of that boundary if needed.

## Why The Existing Behavior Is Not Good Enough

The existing behavior is likely sufficient for basic chain completion, but not sufficient for stable business optimization.

Its main weaknesses are structural:

### Implicit Selection

Selection behavior currently leaks into downstream prompt interpretation rather than living in one explicit business node.

### Poor Cross-Type Comparability

Metric, column, and value results are harder to compare when they are not converted into one candidate model.

### Prompt Bloat

Too many weak or redundant retrieval results can reach SQL generation.

### Late Error Discovery

When retrieval ambiguity is not resolved upstream, SQL generation and SQL correction end up paying the cost downstream.

That means some SQL failures are actually retrieval-governance failures in disguise.

## Code Shape Recommendation

Introduce:

- `app/agent/nodes/retrieval_selection.py`

And either:

- `app/agent/retrieval_selection_types.py`

or a similarly focused module for candidate/result/policy objects.

Recommended modifications are concentrated around:

- `app/agent/nodes/recall_metric.py`
- `app/agent/nodes/recall_column.py`
- `app/agent/nodes/recall_value.py`
- `app/agent/nodes/retrieval_selection.py`
- `app/agent/state.py`
- `app/agent/nodes/generate_sql.py`
- `app/agent/graph.py`

This phase should remain inside the business graph domain and should not spill into route/service/runtime layers.

## Observability Direction

Phase 4 already established full-chain structured observability.

Phase 5 should reuse that foundation rather than inventing a new logging style.

Recommended additions include retrieval-selection-level summary records such as:

- total candidates received
- candidates selected
- candidates dropped
- prompt-context size
- selection duration

These records should remain business-focused and should fit naturally into the current observability system.

## Testing Expectations

Phase 5 should add tests that lock the selection behavior itself.

The tests should prove:

- candidates from different sources are unified into one model
- normalized and weighted selection is stable
- value candidates are correctly bound to columns where possible
- duplicate or weak candidates are removed
- the final prompt context uses the expected structured format
- empty or weak recall cases do not break downstream flow

The most valuable new tests will likely sit near:

- a new retrieval-selection test module
- graph/runtime contract tests where state or node sequencing changes
- focused `generate_sql` input-shape tests if needed

This phase does not require new HTTP-surface behavior tests as the primary guardrail.

## Risks And Trade-Offs

### Risk: Overfitting Rules Too Early

If the first version adds too many heuristic branches, the selection layer may become brittle.

Mitigation:

- keep the first policy compact
- prefer deterministic and explainable rules
- expand only after observing real failure categories

### Risk: Candidate Model Becoming Too Abstract

If the candidate model is too generic, it may stop helping the actual SQL-generation use case.

Mitigation:

- keep fields tied to SQL-facing needs
- preserve `sql_hints` as a practical downstream hook

### Risk: Selection Layer Duplicating SQL Logic

If the selection node starts interpreting too much query semantics, it may become a second SQL planner.

Mitigation:

- keep selection focused on retrieval quality
- leave SQL synthesis responsibility in `generate_sql`

### Risk: Migration Confusion Around Merge Logic

If both `merge_retrieved_info` and `retrieval_selection` coexist with overlapping responsibilities for too long, the chain becomes harder to reason about.

Mitigation:

- make the ownership transition explicit
- keep any compatibility layer thin and temporary

## What "Done" Looks Like For This Phase

Phase 5 is complete when:

- `retrieval_selection` exists as an explicit business node
- recall outputs are converted into a stable candidate model
- SQL generation consumes a structured retrieval-selection result
- prompt context is shorter, cleaner, and role-organized
- weak and duplicate candidates are filtered before SQL generation
- tests lock the new selection behavior
- observability can explain what was selected and what was dropped

At that point, the project will have completed its first true business-chain optimization phase after the foundational refactor work.

That is the correct setup for the next phases:

- SQL generation and correction optimization
- broader flow-orchestration optimization

## Open Decisions Resolved

- This phase is the fifth formal stage after boundaries, guardrails, event-model unification, and full-chain observability.
- The new core node is named `retrieval_selection`.
- The design uses explicit business objects: `RetrievalCandidate`, `RetrievalSelectionResult`, and `RetrievalSelectionPolicy`.
- The phase is a lightweight retrieval-governance layer, not a heavy reranking system.
- The first version uses deterministic rule-based selection, not LLM reranking.
- The phase is scoped to the graph business domain and does not alter route/service/runtime boundaries.
