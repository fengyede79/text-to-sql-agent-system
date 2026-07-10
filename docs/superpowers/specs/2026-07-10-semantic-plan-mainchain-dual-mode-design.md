# Semantic Plan Mainchain Dual Mode Design

## Background

Semantic Plan V1.1 has passed offline validation and runtime shadow wiring exists. The next decision is to let Semantic Plan begin influencing the main query chain while preserving a guaranteed rollback path.

This stage skips additional shadow evidence collection and moves to a controlled main-chain integration.

## Decision

Introduce a dual-mode semantic input layer:

```text
legacy = current keyword extraction path
assist = SemanticPlan contributes retrieval keywords/hints, with fallback to legacy
```

The first main-chain integration must be `assist`, not full replacement.

## Goals

1. Keep the existing main chain available as the default rollback path.
2. Add a configurable `assist` mode where SemanticPlan can influence retrieval keywords.
3. Keep SQL generation, graph routing, safety policy, and execution unchanged.
4. Fail back to legacy whenever SemanticPlan is invalid, unavailable, low-confidence, or times out.
5. Make the behavior observable through state fields and logs.

## Non-Goals

This stage must not:

1. Replace SQL generation.
2. Let SemanticPlan write SQL.
3. Let SemanticPlan decide safety.
4. Change graph topology.
5. Remove `extract_keywords`.
6. Require GPU/model loading for default tests.
7. Make SemanticPlan the only path.

## Runtime Modes

Add a config group:

```yaml
semantic_plan_runtime:
  mode: legacy
  confidence_threshold: 0.7
  max_keywords: 12
  fallback_to_legacy: true
```

Allowed modes:

```text
legacy
assist
```

Future modes, not part of this stage:

```text
primary
```

## Mode Semantics

### `legacy`

Current behavior:

```text
query -> extract_keywords -> recall_metric/column/value -> retrieval_selection -> SQL
```

No SemanticPlan model output is used.

### `assist`

Controlled SemanticPlan-assisted behavior:

```text
query
  -> SemanticPlan provider
  -> build_semantic_keywords()
  -> keywords
  -> existing recall_metric/column/value
  -> existing retrieval_selection
  -> existing SQL path
```

If SemanticPlan cannot produce usable keywords, fall back:

```text
query -> legacy keyword extraction
```

## Integration Boundary

The first integration point is the keyword stage only.

Allowed:

```text
SemanticPlan.retrieval_queries -> keywords
SemanticPlan.metrics -> keywords
SemanticPlan.dimensions -> keywords
SemanticPlan.filters[].text -> keywords
SemanticPlan.time_range.text -> keywords
SemanticPlan.comparison.text -> keywords
```

Not allowed:

```text
SemanticPlan -> SQL prompt directly
SemanticPlan -> graph route
SemanticPlan -> safety allow/deny
SemanticPlan -> user-facing response
```

## Provider Interface

Introduce a small semantic keyword provider abstraction:

```python
class SemanticKeywordProvider(Protocol):
    async def build_keywords(self, *, query: str) -> SemanticKeywordProviderResult: ...
```

Result contract:

```python
class SemanticKeywordProviderResult(TypedDict):
    status: str
    keywords: list[str]
    source: str
    fallback_used: bool
    reason: str
```

Expected sources:

```text
legacy
semantic_plan
semantic_plan_fallback_legacy
```

## Implementation Shape

The existing `extract_keywords` node remains the graph node. Its internals become mode-aware:

```text
if semantic_plan_runtime.mode == "legacy":
    use current jieba keyword logic

if semantic_plan_runtime.mode == "assist":
    try semantic keywords
    if usable: return semantic keywords
    else: return legacy keywords
```

This avoids changing graph topology and keeps rollback simple.

## Fallback Rules

Assist mode must fall back to legacy when:

1. SemanticPlan provider is unavailable.
2. SemanticPlan output is not parseable.
3. SemanticPlan schema validation fails.
4. `plan.action != run_query`.
5. `plan.intent != data_query`.
6. `plan.confidence < confidence_threshold`.
7. Built semantic keywords are empty.
8. Provider raises any exception.

## Observability

Add state/log information:

```text
keywords_source
semantic_keywords_used
semantic_keywords_status
semantic_keywords_reason
```

These fields are diagnostic only. Downstream nodes should continue consuming `keywords`.

## Rollback

Rollback is config-only:

```yaml
semantic_plan_runtime:
  mode: legacy
```

No database migration, artifact deletion, or graph rewiring should be required.

## Testing Requirements

The implementation must prove:

1. `legacy` mode preserves current keyword behavior.
2. `assist` mode uses semantic keywords when provider returns valid SemanticPlan.
3. `assist` mode falls back to legacy on invalid SemanticPlan.
4. `assist` mode falls back to legacy on low confidence.
5. `assist` mode falls back to legacy on provider exception.
6. Downstream state still contains `keywords`.
7. Existing runtime graph tests continue passing.

## Acceptance Criteria

1. Default config is `legacy`.
2. Full pytest passes.
3. No SQL prompt changes.
4. No graph topology changes.
5. No safety policy changes.
6. One-config rollback exists.
7. Model-backed provider remains optional and can be injected separately.
