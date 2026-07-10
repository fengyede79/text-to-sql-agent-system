# Semantic Plan V1.1 Real Model Provider Design

## Background

Semantic Plan V1.1 has produced a usable candidate adapter from cloud training.

Current engineering state:

1. `semantic_plan_shadow` exists as a runtime observation channel.
2. `semantic_plan_runtime` exists as a planned main-chain keyword strategy switch.
3. `assist` mode has a provider abstraction, but no real V1.1 model provider is wired into runtime.
4. The existing `ModelShadowBackend` is still a non-operational stub and does not load PyTorch, Transformers, PEFT, base model, or LoRA adapter.

The next stage is to make the trained V1.1 adapter executable through a dedicated provider while preserving legacy rollback.

## Decision

Implement a real SemanticPlan provider for V1.1 using HuggingFace Transformers + PEFT:

```text
Qwen2.5-1.5B-Instruct base model
+ Semantic Plan V1.1 LoRA adapter
-> SemanticPlanProvider.get_plan(query)
-> SemanticPlan
-> build_semantic_keywords()
-> assist mode retrieval keywords
```

This provider must be optional and disabled by default. It should be developed so unit tests do not require GPU or model artifacts.

## Goals

1. Add a real provider interface that can load base model + LoRA adapter.
2. Keep `legacy` as the default main-chain behavior.
3. Let `assist` mode use the real provider only when explicitly configured.
4. Fall back to legacy when model loading, inference, parsing, schema validation, timeout, or confidence checks fail.
5. Support cloud DSW execution as the primary real-model environment.
6. Keep local tests lightweight and model-free.

## Non-Goals

This stage must not:

1. Merge LoRA into a full standalone model.
2. Convert the adapter to GGUF or Ollama.
3. Replace SQL generation.
4. Let SemanticPlan generate SQL.
5. Let SemanticPlan decide safety.
6. Remove legacy keyword extraction.
7. Require local GPU to run the test suite.
8. Commit model weights, adapters, or cloud artifacts.

## Why Not Ollama First

The trained artifact is a PEFT LoRA adapter, not an Ollama-ready model.

Ollama would require a separate conversion path:

```text
base model + LoRA adapter
-> merge adapter into full model
-> convert to GGUF
-> create Ollama Modelfile
-> load through Ollama
```

That path adds conversion risk and is not required for the first controlled integration. The shortest correct path is HF/PEFT in the same style used for cloud training and prediction.

## Provider Contract

The runtime-facing provider should expose:

```python
class SemanticPlanProvider(Protocol):
    async def get_plan(self, *, query: str) -> SemanticPlan: ...
```

The real implementation should:

1. Accept explicit `base_model_path` and `adapter_path`.
2. Load tokenizer from the base model path.
3. Load base model from the base model path.
4. Attach LoRA adapter from the adapter path.
5. Generate deterministic output.
6. Extract assistant output text.
7. Extract JSON object.
8. Validate with `SemanticPlan.model_validate()`.
9. Return `SemanticPlan`.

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
  max_new_tokens: 256
  device: auto
```

Allowed `provider_mode` values:

```text
disabled
fixture
model
```

Default must remain:

```yaml
mode: legacy
provider_mode: disabled
```

## Cloud Runtime Target

The first real-model smoke should run on DSW or equivalent GPU environment.

Expected paths:

```text
base_model_path: /mnt/workspace/models/Qwen2.5-1.5B-Instruct
adapter_path: /mnt/workspace/semantic-plan-sft-v1-1/training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-1/exports/adapter
```

Local CPU execution is allowed only for small smoke/debug if feasible, but it is not the primary target.

## Main-Chain Integration

Runtime flow in `assist` mode:

```text
extract_keywords
  -> build_keywords_for_runtime(query, config, provider)
  -> provider.get_plan(query)
  -> build_semantic_keywords(plan)
  -> keywords
  -> existing recall_metric / recall_column / recall_value
  -> existing retrieval_selection
  -> existing SQL generation and safety
```

Fallback flow:

```text
provider unavailable / invalid / timeout / low confidence
  -> build_legacy_keywords(query)
  -> existing main chain
```

## Injection Boundary

Provider injection should happen through runtime context, not global state inside `extract_keywords`.

Target path:

```text
build_query_runtime()
  -> build_semantic_plan_provider(app_config.semantic_plan_runtime)
  -> QueryRuntime(semantic_plan_provider=provider)
  -> DataAgentContext["semantic_plan_provider"]
  -> extract_keywords()
```

`extract_keywords` should not construct the real model directly.

## Testing Strategy

Unit tests must use fixture providers and fake model loaders.

Required coverage:

1. Config defaults remain safe.
2. `provider_mode=disabled` returns no provider.
3. `provider_mode=fixture` returns a fixture provider for tests.
4. `provider_mode=model` constructs the real provider only when paths are present.
5. Missing model paths fail closed.
6. `QueryRuntime` passes provider through `DataAgentContext`.
7. `extract_keywords` uses runtime provider in `assist` mode.
8. Provider exception falls back to legacy keywords.
9. Full test suite runs without GPU/model artifacts.

Cloud smoke tests should verify:

1. Provider loads base model + adapter.
2. One query returns a schema-valid SemanticPlan.
3. Assist mode produces semantic keywords.
4. Main chain still falls back to legacy if provider errors.

## Acceptance Criteria

1. Default local behavior is unchanged.
2. `legacy` rollback is one config change.
3. `assist + fixture` proves runtime injection works without GPU.
4. `assist + model` can run on cloud DSW with explicit paths.
5. No model artifacts are committed.
6. Full local pytest passes.
7. Cloud smoke command and expected output are documented.
