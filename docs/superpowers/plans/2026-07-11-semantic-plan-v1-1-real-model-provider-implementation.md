# Semantic Plan V1.1 Real Model Provider Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a real V1.1 SemanticPlan provider that can load Qwen2.5 base model plus LoRA adapter in cloud mode, inject it into assist-mode keyword extraction, and preserve legacy fallback.

**Architecture:** Keep `extract_keywords` as the graph node. Inject an optional provider through `QueryRuntime` and `DataAgentContext`. The provider layer supports disabled, fixture, and model modes. Real model loading is isolated behind lazy imports so local tests do not require GPU or model artifacts.

**Tech Stack:** Python, pytest, Transformers, PEFT, PyTorch, Pydantic `SemanticPlan`, existing `build_semantic_keywords()`, existing `QueryRuntime`.

## Global Constraints

- Default runtime mode remains `legacy`.
- Default provider mode remains `disabled`.
- No graph topology changes.
- No SQL prompt changes.
- No SQL safety changes.
- No model artifacts committed.
- Local tests must pass without GPU.
- Any provider failure must fall back to legacy keywords.

---

## File Structure

### Create

- `app/semantic_plan/model_provider.py`
  - `DisabledSemanticPlanProvider`
  - `FixtureSemanticPlanProvider`
  - `HFLoRASemanticPlanProvider`
  - `build_semantic_plan_provider(config)`
- `tests/semantic_plan/test_model_provider.py`
  - Provider factory and failure behavior tests.
- `docs/semantic_plan_v1_1_model_provider_cloud_smoke.md`
  - Cloud DSW smoke commands and expected outputs.

### Modify

- `app/conf/app_config.py`
  - Extend `SemanticPlanRuntimeConfig`.
- `conf/app_config.yaml`
  - Add provider mode and path fields.
- `app/agent/context.py`
  - Add optional `semantic_plan_provider`.
- `app/runtime/query_runtime.py`
  - Accept provider and pass it to graph context.
- `app/runtime/builders.py`
  - Build provider from config.
- `app/agent/nodes/extract_keywords.py`
  - Pass `runtime.context.get("semantic_plan_provider")` into `build_keywords_for_runtime`.
- `tests/runtime/test_query_runtime.py`
  - Verify provider reaches graph context.
- `tests/agent/test_semantic_keyword_provider.py`
  - Verify extract/assist path uses injected provider through fixture.

---

## Task 1: Extend Runtime Provider Config

**Files:**
- Modify: `app/conf/app_config.py`
- Modify: `conf/app_config.yaml`
- Test: `tests/semantic_plan/test_model_provider.py`

**Interfaces:**
- Produces extended `SemanticPlanRuntimeConfig` fields:
  - `provider_mode: str`
  - `base_model_path: str | None`
  - `adapter_path: str | None`
  - `max_new_tokens: int`
  - `device: str`

- [ ] **Step 1: Write failing config test**

Create `tests/semantic_plan/test_model_provider.py`:

```python
from app.conf.app_config import app_config


def test_semantic_plan_runtime_provider_defaults_are_safe():
    cfg = app_config.semantic_plan_runtime
    assert cfg.mode == "legacy"
    assert cfg.provider_mode == "disabled"
    assert cfg.base_model_path is None
    assert cfg.adapter_path is None
    assert cfg.max_new_tokens == 256
    assert cfg.device == "auto"
```

- [ ] **Step 2: Run and verify failure**

```powershell
uv run pytest tests/semantic_plan/test_model_provider.py -q
```

Expected: missing config fields.

- [ ] **Step 3: Implement config fields**

Extend `SemanticPlanRuntimeConfig`:

```python
provider_mode: str
base_model_path: str | None
adapter_path: str | None
max_new_tokens: int
device: str
```

Extend YAML:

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

- [ ] **Step 4: Verify**

```powershell
uv run pytest tests/semantic_plan/test_model_provider.py -q
```

Expected: pass.

---

## Task 2: Add Provider Factory And Disabled/Fixture Providers

**Files:**
- Create: `app/semantic_plan/model_provider.py`
- Test: `tests/semantic_plan/test_model_provider.py`

**Interfaces:**
- Produces:
  - `DisabledSemanticPlanProvider`
  - `FixtureSemanticPlanProvider`
  - `build_semantic_plan_provider(config)`

- [ ] **Step 1: Add failing tests**

Append:

```python
import pytest

from app.conf.app_config import SemanticPlanRuntimeConfig
from app.semantic_plan.model_provider import build_semantic_plan_provider


def _cfg(**overrides):
    base = dict(
        mode="legacy",
        confidence_threshold=0.7,
        max_keywords=12,
        fallback_to_legacy=True,
        provider_mode="disabled",
        base_model_path=None,
        adapter_path=None,
        max_new_tokens=256,
        device="auto",
    )
    base.update(overrides)
    return SemanticPlanRuntimeConfig(**base)


def test_build_provider_disabled_returns_none():
    assert build_semantic_plan_provider(_cfg()) is None


def test_build_provider_fixture_returns_provider():
    provider = build_semantic_plan_provider(_cfg(provider_mode="fixture"))
    assert provider is not None


def test_build_provider_model_requires_paths():
    with pytest.raises(ValueError, match="base_model_path and adapter_path are required"):
        build_semantic_plan_provider(_cfg(provider_mode="model"))
```

- [ ] **Step 2: Run and verify failure**

```powershell
uv run pytest tests/semantic_plan/test_model_provider.py -q
```

Expected: missing module.

- [ ] **Step 3: Implement disabled/fixture factory**

Create `app/semantic_plan/model_provider.py`:

```python
from __future__ import annotations

import json
from typing import Any

from app.semantic_plan.types import SemanticPlan


VALID_FIXTURE_PLAN = {
    "action": "run_query",
    "intent": "data_query",
    "normalized_query": "fixture",
    "metrics": ["fixture"],
    "dimensions": [],
    "filters": [],
    "time_range": {"text": "", "normalized": None, "grain": None},
    "comparison": {"type": "none", "direction": None, "limit": None, "text": ""},
    "missing_slots": [],
    "retrieval_queries": ["fixture"],
    "risk_flags": [],
    "confidence": 0.9,
    "reason": "fixture_provider",
}


class FixtureSemanticPlanProvider:
    def __init__(self, plan: dict[str, Any] | None = None) -> None:
        self.plan = SemanticPlan.model_validate(plan or VALID_FIXTURE_PLAN)

    async def get_plan(self, *, query: str) -> SemanticPlan:
        return self.plan


class HFLoRASemanticPlanProvider:
    def __init__(
        self,
        *,
        base_model_path: str,
        adapter_path: str,
        max_new_tokens: int,
        device: str,
    ) -> None:
        self.base_model_path = base_model_path
        self.adapter_path = adapter_path
        self.max_new_tokens = max_new_tokens
        self.device = device

    async def get_plan(self, *, query: str) -> SemanticPlan:
        raise RuntimeError(
            "HFLoRASemanticPlanProvider inference is implemented in Task 4"
        )


def build_semantic_plan_provider(config):
    if config.provider_mode == "disabled":
        return None
    if config.provider_mode == "fixture":
        return FixtureSemanticPlanProvider()
    if config.provider_mode == "model":
        if not config.base_model_path or not config.adapter_path:
            raise ValueError("base_model_path and adapter_path are required for model provider")
        return HFLoRASemanticPlanProvider(
            base_model_path=config.base_model_path,
            adapter_path=config.adapter_path,
            max_new_tokens=config.max_new_tokens,
            device=config.device,
        )
    return None
```

Task 4 replaces `HFLoRASemanticPlanProvider.get_plan()` with real HF/PEFT inference.

- [ ] **Step 4: Verify**

```powershell
uv run pytest tests/semantic_plan/test_model_provider.py -q
```

Expected: all Task 2 provider factory tests pass. `provider_mode="model"` with valid paths can construct `HFLoRASemanticPlanProvider`, but `get_plan()` still raises until Task 4.

---

## Task 3: Inject Provider Through Runtime Context

**Files:**
- Modify: `app/agent/context.py`
- Modify: `app/runtime/query_runtime.py`
- Modify: `app/runtime/builders.py`
- Modify: `app/agent/nodes/extract_keywords.py`
- Test: `tests/runtime/test_query_runtime.py`
- Test: `tests/agent/test_semantic_keyword_provider.py`

**Interfaces:**
- Produces runtime path:
  - `QueryRuntime.semantic_plan_provider`
  - `DataAgentContext["semantic_plan_provider"]`
  - `extract_keywords(... provider=runtime.context.get("semantic_plan_provider"))`

- [ ] **Step 1: Add failing runtime test**

In `tests/runtime/test_query_runtime.py`, add:

```python
def test_query_runtime_passes_semantic_plan_provider_to_graph_context():
    semantic_plan_provider = object()
    fake_runner = FakeGraphRunner(
        chunks=[{"type": "progress", "step": "test", "status": "running"}]
    )
    runtime = QueryRuntime(
        meta_mysql_repository=object(),
        embedding_client=object(),
        dw_mysql_repository=object(),
        column_qdrant_repository=object(),
        metric_qdrant_repository=object(),
        value_es_repository=object(),
        graph_runner=fake_runner,
        preflight_decider=_run_query_preflight(),
        semantic_plan_provider=semantic_plan_provider,
    )

    async def collect():
        return [chunk async for chunk in runtime.stream("sales by region")]

    asyncio.run(collect())

    assert fake_runner.calls[0]["context"]["semantic_plan_provider"] is semantic_plan_provider
```

- [ ] **Step 2: Run and verify failure**

```powershell
uv run pytest tests/runtime/test_query_runtime.py::test_query_runtime_passes_semantic_plan_provider_to_graph_context -q
```

Expected: `QueryRuntime.__init__()` does not accept `semantic_plan_provider`.

- [ ] **Step 3: Implement runtime injection**

Modify `QueryRuntime.__init__`:

```python
semantic_plan_provider: object | None = None,
```

Store:

```python
self.semantic_plan_provider = semantic_plan_provider
```

Add to `DataAgentContext` construction:

```python
semantic_plan_provider=self.semantic_plan_provider,
```

Add optional field in `app/agent/context.py`:

```python
semantic_plan_provider: Any | None
```

Modify `extract_keywords.py`:

```python
provider = runtime.context.get("semantic_plan_provider")
result = await build_keywords_for_runtime(
    query=query,
    config=app_config.semantic_plan_runtime,
    provider=provider,
)
```

Modify `build_query_runtime()`:

```python
semantic_plan_provider=build_semantic_plan_provider(app_config.semantic_plan_runtime)
```

- [ ] **Step 4: Verify**

```powershell
uv run pytest tests/runtime/test_query_runtime.py tests/agent/test_semantic_keyword_provider.py -q
```

Expected: pass.

---

## Task 4: Implement HF/PEFT LoRA Provider

**Files:**
- Modify: `app/semantic_plan/model_provider.py`
- Test: `tests/semantic_plan/test_model_provider.py`

**Interfaces:**
- Produces:
  - `HFLoRASemanticPlanProvider`

- [ ] **Step 1: Add model provider tests without loading real model**

Use monkeypatch to fake imports/classes where needed. Test:

```text
constructor stores paths
missing optional deps raise RuntimeError on get_plan
raw generated text is parsed through SemanticPlan
```

- [ ] **Step 2: Implement lazy imports**

Inside provider load method only:

```python
from transformers import AutoModelForCausalLM, AutoTokenizer
from peft import PeftModel
import torch
```

Do not import these at module import time.

- [ ] **Step 3: Implement generation**

Provider should:

1. lazily load tokenizer/model/adapter on first call;
2. format prompt using the same chat style as training;
3. generate with `do_sample=False`;
4. strip prompt prefix from generated tokens;
5. extract JSON using `extract_json_object`;
6. validate with `SemanticPlan.model_validate`;
7. return `SemanticPlan`.

- [ ] **Step 4: Verify lightweight tests**

```powershell
uv run pytest tests/semantic_plan/test_model_provider.py -q
```

Expected: pass without GPU.

---

## Task 5: Cloud Smoke Script And Runbook

**Files:**
- Create: `docs/semantic_plan_v1_1_model_provider_cloud_smoke.md`
- Optional create: `training/semantic_plan/sft/smoke_model_provider.py`

**Interfaces:**
- Produces cloud smoke command and expected output.

- [ ] **Step 1: Write smoke doc**

Include:

```bash
cd /mnt/workspace/<repo>
python - <<'PY'
from app.conf.app_config import SemanticPlanRuntimeConfig
from app.semantic_plan.model_provider import build_semantic_plan_provider

cfg = SemanticPlanRuntimeConfig(
    mode="assist",
    confidence_threshold=0.7,
    max_keywords=12,
    fallback_to_legacy=True,
    provider_mode="model",
    base_model_path="/mnt/workspace/models/Qwen2.5-1.5B-Instruct",
    adapter_path="/mnt/workspace/semantic-plan-sft-v1-1/training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-1/exports/adapter",
    max_new_tokens=256,
    device="auto",
)
provider = build_semantic_plan_provider(cfg)
plan = __import__("asyncio").run(provider.get_plan(query="最近7天销售额"))
print(plan.model_dump(mode="json"))
PY
```

Expected:

```text
prints a SemanticPlan JSON object with action=run_query and intent=data_query
```

- [ ] **Step 2: Verify doc only locally**

No local model execution required.

---

## Task 6: Full Verification And Commit

**Files:**
- All implementation and test files from Tasks 1-5.

- [ ] **Step 1: Focused tests**

```powershell
uv run pytest tests/semantic_plan/test_model_provider.py tests/agent/test_semantic_keyword_provider.py tests/runtime/test_query_runtime.py tests/runtime/test_builders.py -q
```

Expected: pass.

- [ ] **Step 2: Full tests**

```powershell
uv run pytest -q
```

Expected: pass.

- [ ] **Step 3: Commit**

```powershell
git add app/conf/app_config.py conf/app_config.yaml app/semantic_plan/model_provider.py app/agent/context.py app/runtime/query_runtime.py app/runtime/builders.py app/agent/nodes/extract_keywords.py tests/semantic_plan/test_model_provider.py tests/agent/test_semantic_keyword_provider.py tests/runtime/test_query_runtime.py tests/runtime/test_builders.py docs/semantic_plan_v1_1_model_provider_cloud_smoke.md
git commit -m "feat: add semantic plan v1.1 real model provider"
```

Do not stage model artifacts, training data, cloud packages, or shadow logs.

---

## Acceptance Criteria

1. Local default remains `legacy + provider disabled`.
2. `assist + fixture` works inside runtime context.
3. `assist + model` can construct provider only with explicit paths.
4. Provider failures fall back to legacy.
5. Local full pytest passes without GPU.
6. Cloud smoke command is documented.
7. No model artifacts are committed.

## Execution Gate

This plan does not authorize implementation by itself. Execute only after explicit approval.
