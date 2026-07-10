# Semantic Plan V1.1 Runtime Shadow Observer Design

## Background

Semantic Plan V1.1 has passed offline validation and is already documented as a shadow-only candidate.

Current offline result:

| Split | Parse Valid | Schema Valid | Overall |
|---|---:|---:|---:|
| dev_v2 | 0.95 | 0.95 | 0.8478 |
| test_v2 | 0.94 | 0.94 | 0.8280 |

This is strong enough to observe in the real runtime, but not strong enough to influence retrieval, SQL generation, safety, or user-facing answers.

## Decision

Add a runtime shadow observer that records Semantic Plan V1.1 output beside normal queries.

The observer is not a replacement for the current agent graph. It is a side-channel measurement layer.

## Goals

1. Capture real runtime query inputs and Semantic Plan shadow outputs.
2. Preserve current main-chain behavior exactly.
3. Make the observer disabled by default.
4. Make rollback immediate by config.
5. Collect enough evidence to decide whether V1.1 may later become a retrieval hint.

## Non-Goals

This stage must not:

1. Replace `extract_keywords`.
2. Change retrieval selection.
3. Change SQL prompts.
4. Change graph routing.
5. Change preflight decisions.
6. Change safety policy.
7. Return SemanticPlan output to the user.
8. Normalize invalid model output into a valid plan.
9. Load large model artifacts during default unit tests.

## Runtime Boundary

Current path remains authoritative:

```text
user query
  -> QueryRuntime.stream()
  -> preflight
  -> graph / extract_keywords / retrieval / SQL
  -> user-visible stream
```

Shadow path is observational only:

```text
user query
  -> QueryRuntime.stream()
  -> ShadowRuntimeObserver.observe()
  -> shadow runner
  -> JSONL record
```

The shadow path must not feed data back into the runtime state, graph context, SQL prompt, retrieval query, or API response.

## Proposed Insertion Point

The safest insertion point is inside `QueryRuntime.stream()` after preflight has produced a decision and before any graph execution is started.

Reason:

1. The observer can record the original input and preflight metadata.
2. It can observe both `run_query` and skipped graph cases.
3. It does not require changing graph nodes.
4. It is easy to disable or remove from `QueryRuntime`.

## Component Design

### `ShadowRuntimeObserver`

Responsibility:

- Accept query input and runtime metadata.
- Decide whether shadow observation should run.
- Call `SemanticPlanShadowRunner`.
- Append JSONL record.
- Contain all exceptions.

It must expose an async interface:

```python
class ShadowRuntimeObserver(Protocol):
    async def observe(self, *, query_id: str, query: str, metadata: dict) -> None: ...
```

### Disabled Observer

Default behavior:

```text
enabled = false
```

When disabled, `observe()` returns immediately.

### File Observer

When enabled, records are written under:

```text
training/semantic_plan/artifacts/shadow/runtime/semantic-plan-sft-v1-1/
```

Suggested file:

```text
runtime_shadow_<YYYYMMDD>.jsonl
```

### Runtime Record

Each record should include:

```json
{
  "query_id": "string",
  "query": "string",
  "run_name": "semantic-plan-sft-v1-1",
  "preflight_action": "run_query",
  "preflight_intent": "data_query",
  "preflight_confidence": 0.9,
  "shadow": {
    "parse_valid": true,
    "schema_valid": true,
    "semantic_plan": {},
    "raw_prediction": "string",
    "error": null,
    "latency_ms": 123
  },
  "observer_error": null,
  "created_at": "ISO-8601"
}
```

If the shadow runner fails, `observer_error` is set and the main runtime still continues.

## Execution Mode

Initial implementation should use awaitable fail-soft observation, not background fire-and-forget.

Reason:

1. Tests can deterministically assert the observer was called.
2. Exceptions are easier to contain and log.
3. The observer remains disabled by default, so default latency is zero.

If enabled latency is too high, a later approved plan may move the observer behind a bounded background queue.

## Configuration

Add a dedicated config group:

```yaml
semantic_plan_shadow:
  enabled: false
  run_name: semantic-plan-sft-v1-1
  output_dir: training/semantic_plan/artifacts/shadow/runtime
  mode: disabled
  timeout_ms: 3000
```

Allowed `mode` values:

```text
disabled
fixture
model
```

Default must be `disabled`.

`model` mode may exist as a configuration value, but implementation must not load PyTorch in default tests.

## Rollback

Rollback must require only one of:

1. Set `semantic_plan_shadow.enabled: false`.
2. Construct `QueryRuntime` with `shadow_observer=None`.
3. Revert the observer wiring commit.

No data migration should be required.

## Tests Required

The implementation must prove:

1. Disabled observer does not write files.
2. Enabled fixture observer writes one JSONL record.
3. Observer exceptions do not fail `QueryRuntime.stream()`.
4. `run_query` still executes graph exactly once.
5. `ask_clarification` and `direct_message` still skip graph and complete.
6. Runtime output events are byte-shape compatible with current tests.
7. Existing semantic-plan shadow tests continue passing.

## Go / No-Go For Next Stage

Runtime shadow logs must be reviewed before SemanticPlan can influence runtime.

Minimum evidence:

1. At least one replay or real-request shadow log set.
2. Parse valid rate >= 0.95 on observed runtime samples.
3. Schema valid rate >= 0.95 on observed runtime samples.
4. Median observer latency acceptable or moved to background mode.
5. No observed security regression.
6. `retrieval_queries` review shows equal or better business-term coverage than current keyword extraction.

Only after this evidence should a separate spec consider using SemanticPlan as a retrieval hint.
