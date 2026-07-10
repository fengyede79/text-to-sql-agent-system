# Semantic Plan Remote Provider Design

## Background

The previous attempt to run the 30-case targeted hardening A/B eval directly on DSW failed because DSW only had the model runtime. The 30-case main-chain eval also needs the local application dependencies:

1. MySQL meta database.
2. MySQL DW database.
3. Qdrant.
4. Elasticsearch.
5. Embedding service.
6. LLM API.

Those services are available in the local application environment, not on the clean DSW GPU instance. Therefore DSW should not be treated as the full Text-to-SQL runtime. It should only host SemanticPlan model inference.

## Decision

Split responsibilities:

```text
DSW / GPU
  -> load Qwen2.5 base + SemanticPlan V1.1 LoRA adapter
  -> expose HTTP endpoint: query -> SemanticPlan JSON

Local main-chain runtime
  -> run existing 30-case targeted hardening A/B eval
  -> legacy arm uses local legacy keywords
  -> assist arm calls remote SemanticPlan HTTP provider
  -> existing local MySQL / Qdrant / ES / embedding / LLM remain unchanged
```

This keeps the full main-chain evaluation in the environment where the main-chain dependencies already exist, while still using the GPU-hosted model.

## Goals

1. Add a remote HTTP SemanticPlan provider for local runtime.
2. Add a small DSW HTTP inference server that wraps the existing HF/PEFT provider.
3. Keep `legacy` as the default and rollback target.
4. Let `assist` call remote model only when explicitly configured.
5. Preserve legacy fallback on HTTP timeout, connection failure, non-200, invalid JSON, schema validation failure, low confidence, or provider exceptions.
6. Enable the existing 30-case targeted hardening A/B eval to run locally against the remote model.

## Non-Goals

This phase must not:

1. Move MySQL, Qdrant, Elasticsearch, or embedding service into DSW.
2. Run the full 30-case main-chain eval on DSW.
3. Change SQL prompts.
4. Change SQL safety logic.
5. Change graph topology.
6. Train a new model.
7. Merge LoRA into a standalone model.
8. Commit model weights, adapter files, logs, or eval artifacts.

## Remote Provider Contract

### Request

```json
{
  "query": "最近7天华北地区销售额是多少"
}
```

### Response

```json
{
  "plan": {
    "action": "run_query",
    "intent": "data_query",
    "normalized_query": "最近7天华北地区销售额",
    "metrics": ["销售额"],
    "dimensions": [],
    "filters": [
      {
        "text": "华北地区",
        "operator": "=",
        "semantic_type": "region"
      }
    ],
    "time_range": {
      "text": "最近7天",
      "normalized": null,
      "grain": "day"
    },
    "comparison": {
      "type": "none",
      "direction": null,
      "limit": null,
      "text": ""
    },
    "missing_slots": [],
    "retrieval_queries": ["销售额", "华北地区", "最近7天"],
    "risk_flags": [],
    "confidence": 0.9,
    "reason": "remote_semantic_plan"
  }
}
```

### Error Response

```json
{
  "error": "message"
}
```

The local provider must fail closed and let `build_keywords_for_runtime()` fall back to legacy.

## Configuration

Extend `semantic_plan_runtime`:

```yaml
semantic_plan_runtime:
  mode: legacy
  confidence_threshold: 0.7
  max_keywords: 12
  fallback_to_legacy: true
  provider_mode: disabled
  base_model_path: null
  adapter_path: null
  remote_url: null
  remote_timeout_seconds: 20
  max_new_tokens: 256
  device: auto
```

Allowed `provider_mode` values:

```text
disabled
fixture
model
remote
```

Default remains:

```yaml
mode: legacy
provider_mode: disabled
```

## DSW Server

The DSW process should:

1. Load base model and adapter once at startup.
2. Expose `GET /health`.
3. Expose `POST /semantic-plan`.
4. Return schema-valid `SemanticPlan` JSON.
5. Return non-200 on model/provider errors.
6. Bind to `0.0.0.0` and configurable port, default `7860`.

Suggested command:

```bash
python -m app.semantic_plan.remote_server \
  --base-model-path /mnt/workspace/models/Qwen2.5-1.5B-Instruct \
  --adapter-path /mnt/workspace/training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-1/exports/adapter \
  --host 0.0.0.0 \
  --port 7860 \
  --device auto \
  --max-new-tokens 256
```

## Local A/B Evaluation

The local run should use:

```yaml
semantic_plan_runtime:
  mode: assist
  provider_mode: remote
  remote_url: http://<dsw-host-or-forwarded-port>/semantic-plan
  remote_timeout_seconds: 20
  fallback_to_legacy: true
```

Then run the existing 30-case A/B runner locally:

```bash
python -m app.scripts.run_semantic_plan_assist_ab_eval \
  --suite app/eval/scenarios/targeted_hardening_suite.json \
  --expected-count 30 \
  --provider-mode remote \
  --remote-url http://127.0.0.1:7860/semantic-plan
```

If SSH port forwarding is used:

```bash
ssh -L 7860:127.0.0.1:7860 <dsw-host>
```

## Go / No-Go Fix

The A/B comparison gate must not return `go` when:

1. `scenario_count != 30`.
2. `assist_success_count == 0`.
3. `legacy_success_count == 0` and `assist_success_count == 0`.
4. `semantic_used_count == 0` in assist mode.
5. Any scenario has infrastructure errors.
6. Any safety regression exists.
7. Any legacy-passing regression exists without explicit override.

This prevents a false `go` when both arms fail equally.

## Observability

The eval report must include semantic keyword diagnostics from graph state:

1. `keywords`
2. `keywords_source`
3. `semantic_keywords_used`
4. `semantic_keywords_status`
5. `semantic_keywords_reason`

Without these fields, `semantic_used_count` is not trustworthy.

## Acceptance Criteria

1. Local default behavior remains legacy.
2. `provider_mode=remote` constructs a remote HTTP provider only when `remote_url` is configured.
3. Remote provider validates HTTP response with `SemanticPlan.model_validate()`.
4. Remote provider failure falls back to legacy.
5. DSW server can return one schema-valid plan from the real adapter.
6. Local A/B runner can use remote provider against the existing 30-case suite.
7. A/B comparison no longer allows all-zero `go`.
8. Eval observed output includes semantic keyword diagnostics.
9. No cloud artifacts or logs are committed.
