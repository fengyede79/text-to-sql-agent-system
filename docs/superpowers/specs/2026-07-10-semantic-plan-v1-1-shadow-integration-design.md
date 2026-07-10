# Semantic Plan V1.1 Shadow Integration Design

## Background

Semantic Plan SFT V1.1 has produced a candidate adapter and passed the pre-defined offline go/no-go threshold.

Local cloud artifact archive:

```text
training/semantic_plan/artifacts/cloud_results/semantic-plan-sft-v1-1-results.tar.gz
```

Extracted local artifact directory:

```text
training/semantic_plan/artifacts/cloud_results/semantic-plan-sft-v1-1-results/
```

Candidate adapter:

```text
training/semantic_plan/artifacts/cloud_results/semantic-plan-sft-v1-1-results/training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-1/exports/adapter/
```

Offline results:

| Split | Parse Valid | Schema Valid | Overall |
|---|---:|---:|---:|
| dev_v2 | 0.95 | 0.95 | 0.8478 |
| test_v2 | 0.94 | 0.94 | 0.8280 |

V1.1 improves V1 substantially:

| Split | V1 Overall | V1.1 Overall | Delta |
|---|---:|---:|---:|
| dev | 0.6808 | 0.8478 | +0.1670 |
| test | 0.6624 | 0.8280 | +0.1656 |

## Decision

V1.1 is a candidate usable adapter.

It may enter **shadow integration**.

It must not directly replace the current runtime query path yet.

## Why Shadow First

The current evaluation verifies SemanticPlan output quality, not end-to-end business query quality.

Main runtime risks still need proof:

1. Retrieval input quality may not improve even if SemanticPlan JSON is valid.
2. SQL generation may regress if the new hints over-constrain retrieval.
3. Latency may be too high for interactive use.
4. Safety/risk behavior still has a known `risk_flags` weakness.
5. Some comparison slices remain weak, especially `yoy` and `wow`.

## Scope

This design covers the next local integration stage:

```text
Semantic Plan V1.1 shadow mode
```

The shadow mode should:

1. Load the V1.1 adapter through a dedicated inference wrapper.
2. Run beside the existing keyword/retrieval path.
3. Record model output and validation status.
4. Never affect SQL, retrieval, execution, or user-facing answers.
5. Support offline replay and metric comparison before any runtime influence.

## Non-goals

This stage does not:

1. Replace `extract_keywords`.
2. Change SQL generation prompts.
3. Change query graph routing.
4. Change safety policy.
5. Normalize invalid model output into passing output.
6. Expand `SemanticPlan` schema.
7. Send shadow output to users.
8. Use the adapter for production decisions.

## Artifact Policy

The downloaded cloud artifact is large and should remain local.

Allowed local storage:

```text
training/semantic_plan/artifacts/cloud_results/
```

Do not push these files to public GitHub:

```text
*.tar.gz
adapter_model.safetensors
checkpoint-*/
optimizer.pt
scheduler.pt
training_args.bin
```

The implementation may add `.gitignore` rules if needed.

## Runtime Boundary

Shadow output is observational only.

Allowed:

```text
input query -> existing preflight/runtime path -> normal answer
input query -> semantic-plan shadow inference -> shadow log only
```

Not allowed:

```text
semantic-plan shadow output -> retrieval selection
semantic-plan shadow output -> SQL prompt
semantic-plan shadow output -> graph routing
semantic-plan shadow output -> user response
```

## Inference Contract

The shadow runner must return a structured record:

```json
{
  "query_id": "string",
  "input": "string",
  "run_name": "semantic-plan-sft-v1-1",
  "raw_prediction": "string",
  "parse_valid": true,
  "schema_valid": true,
  "semantic_plan": {},
  "error": null,
  "latency_ms": 0,
  "created_at": "ISO-8601"
}
```

If parsing or schema validation fails:

```json
{
  "parse_valid": false,
  "schema_valid": false,
  "semantic_plan": null,
  "error": "short error string"
}
```

Failures must not raise into the main query path.

## Model Loading

The local wrapper should be explicit about model paths:

```text
base_model_path
adapter_path
```

No implicit Hugging Face network download is allowed in normal local validation.

The wrapper must support a disabled/no-op mode so local development without GPU can still run tests.

## Shadow Output Storage

Shadow logs should be written to:

```text
training/semantic_plan/artifacts/shadow/
```

Suggested layout:

```text
training/semantic_plan/artifacts/shadow/
  semantic-plan-sft-v1-1/
    replay_<timestamp>.jsonl
    summary_<timestamp>.json
```

## Offline Replay

Before runtime shadowing live requests, run offline replay over existing evaluation query sets.

Inputs should include:

```text
app/eval/scenarios/
training/semantic_plan/data/splits/dev_v2.jsonl
training/semantic_plan/data/splits/test_v2.jsonl
```

Replay must compare:

1. Existing keyword extraction output.
2. SemanticPlan extracted `metrics`, `dimensions`, `filters`, `time_range`, `comparison`, `risk_flags`, and `retrieval_queries`.
3. Parse/schema validity.
4. Latency.
5. Retrieval-hint overlap against expected business terms.

## Required Monitoring Slices

The V1.1 summary shows these remaining weaknesses:

| Slice / Field | Dev | Test | Required Shadow Treatment |
|---|---:|---:|---|
| `risk_flags` field | 0.78 | 0.7367 | Track separately; never trust alone for safety decisions |
| Security risk flag accuracy | 0.0909 | 0.0606 | Keep existing safety path authoritative |
| `retrieval_queries` field | 0.7289 | 0.7262 | Compare with current keyword extraction before any retrieval use |
| `comparison` tag | 0.6886 | 0.6033 | Monitor separately |
| `single_filter` tag | 0.7398 | 0.7148 | Monitor separately |
| `ambiguity` tag | 0.6644 | 0.6788 | Monitor separately |
| `wow` tag | 0.6667 | 0.496 | Hardening target for V1.2 |
| `yoy` tag | 0.4091 | 0.0 | Hardening target for V1.2 |

## Go / No-Go for Runtime Influence

V1.1 may be used as retrieval hint only after all are true:

1. Shadow parse valid rate >= 0.95 on replay.
2. Shadow schema valid rate >= 0.95 on replay.
3. Median shadow inference latency is acceptable for local target hardware or async background mode.
4. `retrieval_queries` improves or matches current keyword extraction in manual review.
5. No security regression: existing safety path remains authoritative.
6. Worst-sample review does not show systematic harmful routing behavior.

## V1.2 Data Direction

If further hardening is needed before runtime influence, prioritize:

1. `yoy` comparison samples.
2. `wow` comparison samples.
3. `risk_flags` exact labels.
4. `single_filter` boundary samples.
5. Ambiguity and clarification boundary samples.

Target next offline quality:

```text
parse valid >= 0.98
schema valid >= 0.98
overall >= 0.90
```

This target should not be achieved by post-hoc normalization. It should be achieved by data and training improvement.
