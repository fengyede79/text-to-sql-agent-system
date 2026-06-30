# Phase 06 Recall Signal Plumbing Design

## Goal

Add the sixth-stage retrieval-signal plumbing layer on top of the existing query architecture.

This phase should make backend retrieval signals flow all the way from repository search results into the graph state and into `retrieval_selection`, while preserving compatibility with the current downstream business chain.

The purpose of this phase is to let retrieval-governance logic operate on real recall evidence instead of entity-only recall outputs.

## Context

The earlier phases established the execution foundation:

- Phase 1 separated runtime, service, and route responsibilities
- Phase 2 locked those boundaries with guardrail tests
- Phase 3 unified the query event model
- Phase 4 added full-chain observability
- Phase 5 defined the retrieval-selection optimization direction

What remains missing after the Phase 5 design is the actual signal path needed to support that design.

Today, the recall layer returns business entities such as:

- `retrieved_metric_infos`
- `retrieved_column_infos`
- `retrieved_value_infos`

These objects are useful to downstream business nodes, but they discard a crucial part of retrieval behavior:

- backend relevance scores
- hit-level payload provenance
- which keywords matched one entity
- how many distinct keywords matched one entity

As a result, the system can recall entities, but it cannot yet expose retrieval evidence cleanly to the new selection layer.

## Problem Statement

We need a retrieval-signal plumbing layer that answers:

- which backend hits produced one recalled entity
- what score the backend gave that entity
- which keywords matched that entity
- how many unique keywords matched that entity
- how that signal can flow into `retrieval_selection` without breaking the current downstream business chain

Without this phase:

- `retrieval_selection` would only receive entity objects, not retrieval evidence
- any ranking or candidate selection would still be mostly rule-only
- later retrieval optimization work would remain under-instrumented
- the project would still be unable to distinguish “entity recalled” from “entity strongly recalled”

## Non-Goals

This phase will not:

- replace the existing recall backends
- redesign runtime, service, route, or event boundaries
- remove the current `retrieved_*_infos` state fields yet
- force `filter_table`, `filter_metric`, or `generate_sql` to consume the new hit model directly
- replace `retrieval_selection` design with a different business strategy
- introduce a separate second recall graph
- introduce a replay system or metrics backend

This phase is about signal plumbing and compatibility-preserving state expansion, not full downstream model migration.

## Design Summary

Phase 06 should introduce a dual-track recall output model:

1. the existing entity track
2. a new signal track

The existing entity track remains:

- `retrieved_metric_infos`
- `retrieved_column_infos`
- `retrieved_value_infos`

The new signal track becomes:

- `recalled_metric_hits`
- `recalled_column_hits`
- `recalled_value_hits`

The central design decision of this phase is:

> do not replace the existing recall outputs yet; add a parallel signal track and let `retrieval_selection` consume both tracks.

This gives the project a low-risk migration path:

- the old business chain remains compatible
- the new selection layer gains access to real retrieval signals

## Why This Phase Comes Now

Phase 5 defined the business selection layer, but that layer still needs real signal inputs to be useful.

If we skipped this phase and implemented `retrieval_selection` using only entity outputs:

- score-driven selection would be fake or placeholder-based
- later ranking claims would be overstated
- observability would still miss retrieval-strength evidence

This phase is therefore the natural bridge between:

- “selection exists conceptually”
and
- “selection can use real retrieval evidence”

## Core Design Decision

Phase 06 should use a compatibility-first dual-track state design.

It should not:

- fully replace the old entity outputs
- force the whole graph to consume a new unified recall object immediately

Instead, it should let one recall step produce two parallel results:

- business entities for compatibility
- hit summaries for signal-aware selection

This is the correct migration strategy because it separates:

- retrieval signal plumbing
from
- downstream consumer migration

Those are different problems and should not be solved in one risky step.

## The Two Recall Tracks

### Entity Track

The entity track contains business entities used by current downstream consumers.

Examples:

- `ColumnInfo`
- `MetricInfo`
- `ValueInfo`

This track is optimized for:

- current graph compatibility
- business readability
- stable downstream inputs

It intentionally does not preserve backend scoring semantics.

### Signal Track

The signal track contains hit-level retrieval summaries used by `retrieval_selection`.

Examples:

- `recalled_metric_hits`
- `recalled_column_hits`
- `recalled_value_hits`

This track is optimized for:

- ranking inputs
- observability
- future retrieval-quality analysis

It preserves the retrieval evidence that the entity track drops.

## Signal Model

Phase 06 should introduce one shared hit-summary shape conceptually named `RecallHitState`.

Recommended fields:

- `entity_id`
- `entity_name`
- `score`
- `payload`
- `matched_keywords`
- `match_count`
- `score_history`

### Field Meaning

#### `entity_id`

The stable identity used for deduplication inside one recall node.

#### `entity_name`

The human-readable business name for logs, tests, and selection summaries.

#### `score`

The best backend score among all hits that collapsed into this entity.

This is not a new score computed by the application.
It is the preserved backend score from Qdrant or Elasticsearch.

#### `payload`

The payload belonging to the best-scoring hit.

This lets downstream consumers reconstruct or inspect the winning hit representation.

#### `matched_keywords`

The set of unique keywords that matched the entity.

This gives the selection layer a weak notion of support breadth rather than only single-hit strength.

#### `match_count`

The count of unique matched keywords.

Phase 06 resolves this definition explicitly as:

- unique keyword count

It should not mean “raw total hit count”.

This makes the number more stable and less noisy.

#### `score_history`

The list of backend scores observed for that entity across all matched keywords.

Phase 06 does not require selection to use this field immediately, but the field is worth preserving for later tuning and observability.

## Repository Responsibilities

Repositories should begin exposing raw scored hits without doing business-level deduplication.

Recommended repository direction:

- keep existing `search(...)` methods for compatibility
- add `search_with_scores(...)` methods that return score-carrying hits

Why:

- existing callers remain stable
- recall nodes gain access to true backend score signals
- the repository layer stays faithful to backend retrieval results

Repositories should not:

- collapse entities by business identity
- decide final best hit semantics
- perform cross-keyword aggregation

That responsibility belongs one layer up.

## Recall Node Responsibilities

Each recall node should now produce both tracks:

- `retrieved_*_infos`
- `recalled_*_hits`

The recall node is the correct place to do entity-level hit aggregation.

### Why Recall Nodes Own Aggregation

Repositories only know backend search results.
`retrieval_selection` should focus on business-level candidate choice, not raw search noise cleanup.

Therefore recall nodes should:

- call backend `search_with_scores(...)`
- group hits by `entity_id`
- choose the best-scoring hit as the winning representative
- preserve unique matched keywords
- preserve score history
- output both the entity object and the hit summary

This gives `retrieval_selection` signal-rich inputs without forcing it to process every raw backend hit.

## Aggregation Rules

Phase 06 resolves hit aggregation this way:

1. group by `entity_id`
2. keep the highest backend `score`
3. keep the `payload` from that highest-scoring hit
4. collect `matched_keywords` as a unique set
5. set `match_count = len(matched_keywords)`
6. preserve all observed scores in `score_history`

This is intentionally simple and stable.

It is not yet:

- weighted keyword coverage
- learned reranking
- cross-source probabilistic merging

Those would be later-phase concerns.

## Relationship To Retrieval Selection

After Phase 06, `retrieval_selection` should consume:

- the entity track
- the signal track

The entity track remains useful because it already contains business-friendly objects and downstream compatibility structures.

The signal track becomes useful because it provides:

- real backend scores
- keyword support breadth
- hit provenance

This means `retrieval_selection` is no longer forced to operate on “entity exists” alone.
It can finally distinguish:

- weak recall
- strong recall
- repeated multi-keyword support

## Why Not Replace The Entity Track Yet

A more aggressive approach would make the whole graph consume one unified hit model immediately.

That approach is not recommended in this phase.

Why:

- it would expand the migration surface too quickly
- it would couple signal plumbing with downstream consumer rewrites
- it would make debugging failures harder because too many layers would change together

The compatibility-first dual-track design is safer because it isolates the new work to recall and selection boundaries first.

## Why The Existing Single Track Is Not Good Enough

The current entity-only recall track discards information that matters for selection.

Its limits are structural:

### No Strength Signal

An entity is either recalled or not, but the downstream system cannot tell how strongly it was recalled.

### No Keyword Support Breadth

An entity hit by three distinct keywords looks the same as one hit by one weak keyword.

### No Provenance Layer

The system cannot easily explain which retrieval evidence produced one candidate.

### No Ranked-Selection Input

Any later selection step is forced to rely on business heuristics without true backend scoring support.

## Error Handling And Degrade Strategy

Phase 06 should follow a compatibility-first degrade model:

- new signal track may degrade
- old entity track should continue whenever safely possible

### Repository-Level Degrade

If the backend search itself fails, the recall node should fail as it already does today.

If backend search succeeds but score extraction is partially missing:

- keep entity conversion if possible
- allow hit summaries to degrade
- log the anomaly

### Recall-Level Degrade

If hit aggregation fails but entity conversion still works:

- keep `retrieved_*_infos`
- degrade `recalled_*_hits` to empty or partial data
- log the issue

If entity conversion itself fails, the recall node should fail.

### Selection-Level Degrade

If `recalled_*_hits` are missing or weak:

- `retrieval_selection` should degrade into rule-first selection
- it should not require score signals to exist in order to continue

If specific metadata lookups fail:

- skip the missing object
- log the missing metadata
- continue assembling the remaining context

If the whole selection node fails structurally:

- fail explicitly
- do not silently fall back to the retired merge node

## Observability Direction

Phase 04 already established chain-level observability.

Phase 06 should reuse that foundation and make retrieval signal quality inspectable.

Recommended summary signals include:

- whether signal track was present
- whether selection ran in `score_enhanced` or `rule_only_fallback` mode
- how many entities had multiple matched keywords
- how many scores were missing
- how many metadata lookups were skipped due to missing records

This phase does not need a new telemetry platform.
It only needs to preserve and expose the right signal fields.

## Testing Expectations

Phase 06 should prove:

- repositories can return scored hits
- recall nodes preserve both compatibility entities and signal hits
- deduplicated hit summaries keep the highest score
- `matched_keywords` are unique
- `match_count` equals unique keyword count
- `score_history` is preserved
- `retrieval_selection` can consume hit summaries
- missing metadata does not crash the whole path unnecessarily

The most valuable new tests will sit near:

- repository score-return behavior
- recall-node aggregation behavior
- retrieval-selection signal consumption behavior
- state contract tests

## Risks And Trade-Offs

### Risk: State Expansion Noise

Adding both entity and signal tracks makes state larger.

Mitigation:

- keep the dual-track design intentionally transitional
- make each track's purpose explicit

### Risk: Overusing Score Too Early

Backend scores are useful, but not sufficient on their own to define business correctness.

Mitigation:

- use scores as inputs, not absolute truth
- keep business selection logic layered above raw scores

### Risk: Hidden Fallbacks

If signal-track problems silently collapse into old behavior, debugging becomes harder.

Mitigation:

- use explicit degrade modes
- expose mode and missing-signal counts in summaries

### Risk: Too Much Migration In One Phase

If the system tries to replace all downstream consumers immediately, the phase becomes fragile.

Mitigation:

- keep downstream compatibility
- migrate consumers only after signal plumbing is proven stable

## What "Done" Looks Like For This Phase

Phase 06 is complete when:

- repositories can expose raw scored hits
- recall nodes produce both entity and signal tracks
- hit summaries preserve score and keyword support information
- graph state can carry these summaries without breaking existing downstream consumers
- `retrieval_selection` can read real retrieval evidence
- the main downstream chain still works through compatibility outputs

At that point, the project will have completed the retrieval-signal bridge needed to make the retrieval-selection architecture genuinely signal-aware.

That is the correct basis for deeper ranking, SQL optimization, and later orchestration work.

## Open Decisions Resolved

- Phase 06 uses a compatibility-first dual-track data model.
- The project does not introduce a second recall graph.
- Repositories expose scored hits through additive methods rather than breaking existing search APIs.
- Recall nodes own entity-level hit aggregation.
- Hit aggregation groups by `entity_id`, keeps the highest score, and preserves unique matched keywords.
- `match_count` means unique keyword count.
- `retrieval_selection` consumes both tracks.
- Missing signal data may degrade, but the system should avoid breaking the old compatible path unless the underlying recall itself fails.
