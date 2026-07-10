# Semantic Plan Mainchain Dual Mode Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a configurable main-chain dual mode where the current keyword extraction path remains default, while `assist` mode lets SemanticPlan contribute retrieval keywords with automatic fallback to legacy.

**Architecture:** Keep the existing graph topology and `extract_keywords` node. Add a small provider layer used inside `extract_keywords`, controlled by `semantic_plan_runtime.mode`. Downstream recall, retrieval selection, SQL generation, SQL safety, and execution remain unchanged.

**Tech Stack:** Python, pytest, existing LangGraph node structure, existing `app.semantic_plan.keyword_builder`, existing `SemanticPlan` schema.

## Global Constraints

- Default mode must be `legacy`.
- Do not change graph topology.
- Do not change SQL generation prompts.
- Do not change SQL safety policy.
- Do not remove `extract_keywords`.
- Do not require model loading in default tests.
- `assist` mode must fall back to legacy on every SemanticPlan failure.
- Downstream nodes must continue reading `state["keywords"]`.

---

## File Structure

### Create

- `app/agent/semantic_keyword_provider.py`
  - Legacy keyword logic, provider protocol, fixture/model injection boundary.
- `tests/agent/test_semantic_keyword_provider.py`
  - Unit tests for legacy, semantic success, and fallback cases.

### Modify

- `app/conf/app_config.py`
  - Add `SemanticPlanRuntimeConfig`.
- `conf/app_config.yaml`
  - Add default `semantic_plan_runtime.mode: legacy`.
- `app/agent/state.py`
  - Add diagnostic fields for keyword source/status.
- `app/agent/nodes/extract_keywords.py`
  - Delegate to mode-aware provider while keeping node interface unchanged.
- `tests/semantic_plan/test_keyword_builder.py`
  - Keep or adjust existing keyword builder tests if field additions require it.
- `tests/runtime/test_query_runtime.py`
  - Verify graph behavior remains unchanged.

---

## Task 1: Add Runtime Mode Config

**Files:**
- Modify: `app/conf/app_config.py`
- Modify: `conf/app_config.yaml`
- Test: config import test, preferably in `tests/agent/test_semantic_keyword_provider.py`

**Interfaces:**
- Produces: `SemanticPlanRuntimeConfig`

- [ ] **Step 1: Write failing test**

Create `tests/agent/test_semantic_keyword_provider.py` with:

```python
from app.conf.app_config import app_config


def test_semantic_plan_runtime_defaults_to_legacy():
    assert app_config.semantic_plan_runtime.mode == "legacy"
    assert app_config.semantic_plan_runtime.confidence_threshold == 0.7
    assert app_config.semantic_plan_runtime.max_keywords == 12
    assert app_config.semantic_plan_runtime.fallback_to_legacy is True
```

- [ ] **Step 2: Run and verify failure**

```powershell
uv run pytest tests/agent/test_semantic_keyword_provider.py -q
```

Expected: missing `semantic_plan_runtime`.

- [ ] **Step 3: Implement config**

Add dataclass:

```python
@dataclass
class SemanticPlanRuntimeConfig:
    mode: str = "legacy"
    confidence_threshold: float = 0.7
    max_keywords: int = 12
    fallback_to_legacy: bool = True
```

Add to `AppConfig`:

```python
semantic_plan_runtime: SemanticPlanRuntimeConfig
```

Add YAML:

```yaml
semantic_plan_runtime:
  mode: legacy
  confidence_threshold: 0.7
  max_keywords: 12
  fallback_to_legacy: true
```

- [ ] **Step 4: Verify**

```powershell
uv run pytest tests/agent/test_semantic_keyword_provider.py -q
```

Expected: pass.

---

## Task 2: Extract Legacy Keyword Logic Into Provider

**Files:**
- Create: `app/agent/semantic_keyword_provider.py`
- Modify: `app/agent/nodes/extract_keywords.py`
- Test: `tests/agent/test_semantic_keyword_provider.py`

**Interfaces:**
- Produces:
  - `build_legacy_keywords(query: str) -> list[str]`
  - `SemanticKeywordProviderResult`

- [ ] **Step 1: Add tests**

Test:

```python
from app.agent.semantic_keyword_provider import build_legacy_keywords


def test_build_legacy_keywords_includes_original_query():
    query = "最近7天销售额"
    keywords = build_legacy_keywords(query)
    assert query in keywords
    assert len(keywords) >= 1
```

- [ ] **Step 2: Implement legacy builder**

Move the current jieba logic from `extract_keywords.py` into:

```python
def build_legacy_keywords(query: str) -> list[str]:
    ...
```

Keep allowed POS exactly as current node uses.

- [ ] **Step 3: Update node**

`extract_keywords` should call `build_legacy_keywords(query)` in legacy mode and return:

```python
{
    "keywords": keywords,
    "keywords_source": "legacy",
    "semantic_keywords_used": False,
    "semantic_keywords_status": "legacy",
    "semantic_keywords_reason": "legacy_mode",
}
```

- [ ] **Step 4: Verify**

```powershell
uv run pytest tests/agent/test_semantic_keyword_provider.py tests/runtime/test_query_runtime.py -q
```

Expected: pass.

---

## Task 3: Add Semantic Assist Provider With Fixture Injection

**Files:**
- Modify: `app/agent/semantic_keyword_provider.py`
- Test: `tests/agent/test_semantic_keyword_provider.py`

**Interfaces:**
- Produces:
  - `SemanticPlanProvider`
  - `build_keywords_for_runtime(query: str, config, provider=None) -> SemanticKeywordProviderResult`

- [ ] **Step 1: Add tests**

Add valid SemanticPlan fixture and tests:

```python
def test_assist_mode_uses_semantic_keywords_when_plan_valid(): ...
def test_assist_mode_falls_back_on_low_confidence(): ...
def test_assist_mode_falls_back_on_provider_exception(): ...
```

Expected:

```text
source == "semantic_plan" on success
source == "semantic_plan_fallback_legacy" on fallback
keywords always non-empty
```

- [ ] **Step 2: Implement provider protocol**

```python
class SemanticPlanProvider(Protocol):
    async def get_plan(self, *, query: str) -> SemanticPlan: ...
```

Implement:

```python
async def build_keywords_for_runtime(
    *,
    query: str,
    config,
    provider: SemanticPlanProvider | None = None,
) -> SemanticKeywordProviderResult:
    ...
```

Rules:

```text
legacy -> build legacy keywords
assist + provider success -> build_semantic_keywords()
assist + any failure -> legacy fallback
```

- [ ] **Step 3: Verify**

```powershell
uv run pytest tests/agent/test_semantic_keyword_provider.py -q
```

Expected: pass.

---

## Task 4: Wire Assist Logic Into `extract_keywords`

**Files:**
- Modify: `app/agent/nodes/extract_keywords.py`
- Modify: `app/agent/state.py`
- Test: `tests/runtime/test_query_runtime.py`

**Interfaces:**
- Consumes: `build_keywords_for_runtime`
- Produces diagnostic state:
  - `keywords_source`
  - `semantic_keywords_used`
  - `semantic_keywords_status`
  - `semantic_keywords_reason`

- [ ] **Step 1: Add state fields**

Add optional diagnostic fields to `DataAgentState`:

```python
keywords_source: str
semantic_keywords_used: bool
semantic_keywords_status: str
semantic_keywords_reason: str
```

- [ ] **Step 2: Update node**

`extract_keywords` should call:

```python
result = await build_keywords_for_runtime(
    query=query,
    config=app_config.semantic_plan_runtime,
)
```

Return:

```python
{
    "keywords": result["keywords"],
    "keywords_source": result["source"],
    "semantic_keywords_used": result["semantic_keywords_used"],
    "semantic_keywords_status": result["status"],
    "semantic_keywords_reason": result["reason"],
}
```

- [ ] **Step 3: Verify graph tests**

```powershell
uv run pytest tests/runtime/test_query_runtime.py tests/agent/test_semantic_keyword_provider.py -q
```

Expected: pass.

---

## Task 5: Add Assist Mode Smoke Test Without Model Loading

**Files:**
- Test: `tests/agent/test_semantic_keyword_provider.py`

**Interfaces:**
- Uses fixture provider only.

- [ ] **Step 1: Add fixture provider test**

Test that assist mode can use a fixture SemanticPlan provider without loading a model.

Expected:

```text
semantic_keywords_used is True
keywords_source is semantic_plan
keywords include retrieval_queries and metrics
```

- [ ] **Step 2: Verify**

```powershell
uv run pytest tests/agent/test_semantic_keyword_provider.py -q
```

Expected: pass.

---

## Task 6: Full Verification And Commit

**Files:**
- All touched implementation/test files.

- [ ] **Step 1: Focused tests**

```powershell
uv run pytest tests/agent/test_semantic_keyword_provider.py tests/semantic_plan/test_keyword_builder.py tests/runtime/test_query_runtime.py -q
```

Expected: pass.

- [ ] **Step 2: Full tests**

```powershell
uv run pytest -q
```

Expected: pass.

- [ ] **Step 3: Commit**

```powershell
git add app/conf/app_config.py conf/app_config.yaml app/agent/semantic_keyword_provider.py app/agent/nodes/extract_keywords.py app/agent/state.py tests/agent/test_semantic_keyword_provider.py tests/semantic_plan/test_keyword_builder.py tests/runtime/test_query_runtime.py
git commit -m "feat: add semantic plan mainchain assist mode"
```

Do not stage model artifacts, training data, shadow logs, or unrelated docs.

---

## Acceptance Criteria

1. `semantic_plan_runtime.mode: legacy` preserves current behavior.
2. `semantic_plan_runtime.mode: assist` can use SemanticPlan-derived retrieval keywords.
3. Assist mode falls back to legacy on every provider/model failure.
4. SQL generation and safety code are untouched.
5. Graph topology is untouched.
6. Full pytest passes.
7. One-line config rollback exists.

## Execution Gate

This plan describes the main-chain dual-mode refactor. Executing it requires explicit approval to proceed with code changes.
