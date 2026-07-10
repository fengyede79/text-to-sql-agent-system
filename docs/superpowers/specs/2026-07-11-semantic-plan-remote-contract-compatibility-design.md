# Semantic Plan Remote Contract Compatibility Design

## Background

The local targeted A/B eval can now reach the DSW-hosted SemanticPlan service through an SSH tunnel:

```text
Local -> http://127.0.0.1:7860 -> SSH tunnel -> DSW 127.0.0.1:7860
```

The earlier `403 account check error` from the DSW browser proxy has been removed from the critical path. The latest 30-case A/B run reached the remote server, but still produced:

```text
Decision: no-go
Legacy success count: 13
Assist success count: 13
Semantic used count: 0
Provider fallback count: 15
```

This is a different failure class. The transport works, but the remote model output is not being accepted by the main-chain SemanticPlan contract.

## Problem Statement

`HFLoRASemanticPlanProvider.get_plan()` currently extracts model JSON and directly runs:

```python
SemanticPlan.model_validate(plan_dict)
```

The remote model often emits JSON that is syntactically valid but incompatible with `app.semantic_plan.types.SemanticPlan`. Observed failures include:

1. Compact key schema such as:

```json
{"v": "1.0", "a": "run_query"}
```

instead of:

```json
{"action": "run_query"}
```

2. Alternative command keys such as:

```json
{"cmd": "ask_clarification"}
```

instead of:

```json
{"action": "ask_clarification"}
```

3. Clarification plans missing `missing_slots`, which violates the existing model validator:

```text
clarification plan has no missing slots
```

4. Remote server returns HTTP 500 for model contract failures, so the local remote provider sees provider exceptions and falls back to legacy.

The result is that assist mode never actually uses semantic keywords:

```text
semantic_keywords_used = false
keywords_source = semantic_plan_fallback_legacy
```

## Goal

Add a narrow compatibility layer at the SemanticPlan model boundary so remote model outputs can be classified, normalized when safe, rejected when unsafe, and observed without crashing the remote server.

The target is not to improve semantic quality yet. The target is to make the next A/B run answer one concrete question:

```text
Can the V1.1 model produce usable SemanticPlan-derived keywords for the existing 30-case suite?
```

## Non-Goals

This phase must not:

1. Change the canonical `SemanticPlan` schema.
2. Change `build_semantic_keywords()`.
3. Change `extract_keywords` routing semantics.
4. Change SQL prompts.
5. Change SQL safety.
6. Change graph topology.
7. Retrain the model.
8. Add heuristic business-specific prompt optimization for individual test cases.
9. Commit model artifacts, cloud logs, or A/B result artifacts.

## Design Decision

Use a three-layer boundary:

```text
raw model text
  -> JSON extraction
  -> compatibility normalization
  -> canonical SemanticPlan validation
```

Only the compatibility normalization layer is new.

## Compatibility Normalizer

Create a focused normalizer that accepts a Python `dict` extracted from model output and returns a structured result:

```python
class SemanticPlanCompatibilityResult(BaseModel):
    status: Literal["normalized", "already_canonical", "rejected"]
    plan: dict[str, Any] | None
    reason: str
    raw_keys: list[str]
```

The normalizer may map only known compact keys:

| Compact / Alternate | Canonical |
|---|---|
| `a` | `action` |
| `cmd` | `action` |
| `i` | `intent` |
| `q` | `normalized_query` |
| `nq` | `normalized_query` |
| `m` | `metrics` |
| `d` | `dimensions` |
| `f` | `filters` |
| `t` | `time_range` |
| `tr` | `time_range` |
| `c` | `comparison` |
| `cmp` | `comparison` |
| `ms` | `missing_slots` |
| `rq` | `retrieval_queries` |
| `r` | `retrieval_queries` |
| `rf` | `risk_flags` |
| `conf` | `confidence` |
| `p` | `confidence` |
| `why` | `reason` |
| `e` | `reason` |

The normalizer must not guess domain semantics. It may rename keys, fill safe structural defaults, and normalize enum aliases, but it must not invent metrics, dimensions, filters, or business meaning.

## Safe Defaults

The normalizer may fill only these defaults:

```json
{
  "metrics": [],
  "dimensions": [],
  "filters": [],
  "missing_slots": [],
  "retrieval_queries": [],
  "risk_flags": [],
  "comparison": {"type": "none", "direction": null, "limit": null, "text": ""},
  "time_range": null,
  "confidence": 0.0,
  "reason": "compatibility_default"
}
```

Defaulting rules:

1. If `normalized_query` is missing, use the original user query.
2. If `retrieval_queries` is empty but the plan has `metrics`, `dimensions`, `filters`, `time_range`, or `normalized_query`, add `normalized_query` as a retrieval query.
3. If `action == "ask_clarification"` and `missing_slots` is empty, reject the plan instead of inventing slots.
4. If `intent == "security_risk"` and `risk_flags` is empty, reject the plan instead of inventing risk flags.
5. If action/intent are missing after key normalization, reject the plan.
6. If action/intent are inconsistent with the canonical validator, reject the plan.

## Remote Server Behavior

The remote server should stop returning HTTP 500 for model-output contract failures.

For provider unavailable or infrastructure failure, keep non-200.

For model output that cannot be normalized into a valid canonical `SemanticPlan`, return HTTP 200 with a structured payload:

```json
{
  "plan": null,
  "usable": false,
  "error": {
    "type": "contract_rejected",
    "reason": "missing_action",
    "raw_keys": ["v", "a", "m"]
  }
}
```

For normalized/canonical output:

```json
{
  "plan": {
    "action": "run_query",
    "intent": "data_query"
  },
  "usable": true,
  "compatibility": {
    "status": "normalized",
    "reason": "compact_keys_mapped",
    "raw_keys": ["v", "a", "m", "rq"]
  }
}
```

## Local Remote Provider Behavior

`RemoteSemanticPlanProvider` should:

1. Accept both the old response shape:

```json
{"plan": {...}}
```

and the new shape:

```json
{"plan": {...}, "usable": true}
```

2. Raise a clear provider exception if `usable == false` or `plan is null`.
3. Preserve legacy fallback behavior in `build_keywords_for_runtime()`.
4. Include the remote rejection reason in fallback diagnostics.

This keeps the main chain safe: unusable model output still falls back to legacy.

## Observability

The phase must produce enough evidence to distinguish:

1. Remote transport failure.
2. Remote model output parse failure.
3. Compatibility rejection.
4. Compatibility normalization success.
5. Canonical plan accepted but keyword builder skipped due to low confidence or non-runnable action.
6. Semantic keywords actually used.

Minimum diagnostics:

```text
compatibility_status
compatibility_reason
raw_keys
remote_usable
semantic_keywords_status
semantic_keywords_reason
semantic_keywords_used
keywords_source
```

The A/B summary must remain `no-go` when `semantic_used_count == 0`.

## Acceptance Criteria

1. Unit tests cover canonical payload passthrough.
2. Unit tests cover compact payload normalization.
3. Unit tests cover unsupported compact payload rejection.
4. Unit tests cover clarification-without-missing-slots rejection.
5. Unit tests cover remote server returning structured rejection instead of 500 for contract failures.
6. Unit tests cover local remote provider raising a clear exception for `usable=false`.
7. Existing default runtime remains `mode: legacy`, `provider_mode: disabled`.
8. Full local pytest passes.
9. DSW smoke through SSH tunnel returns either `usable=true` or structured `usable=false`, not HTTP 500, for sampled model outputs.
10. Re-running the 30-case A/B produces a valid diagnostic split:
    - `semantic_used_count > 0`, or
    - explicit compatibility rejection counts explaining why it is still zero.

## Rollback

Rollback is configuration-only for the main chain:

```yaml
semantic_plan_runtime:
  mode: legacy
  provider_mode: disabled
```

The compatibility layer lives only at the model/remote-provider boundary. If it is wrong, the default runtime remains unaffected.

## Open Follow-Up After This Phase

If compatibility normalization works but semantic quality is still weak, the next phase should be data hardening or retraining. It should target the exact failure slices found by the 30-case run, not prompt-only optimization.
