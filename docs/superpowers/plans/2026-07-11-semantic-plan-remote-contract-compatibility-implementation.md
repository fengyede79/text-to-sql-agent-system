# Semantic Plan Remote Contract Compatibility Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a narrow compatibility layer so the DSW-hosted V1.1 SemanticPlan model can return canonical, observable, main-chain-compatible plans instead of causing remote 500s and legacy fallback.

**Architecture:** Keep the canonical `SemanticPlan` schema unchanged. Insert a normalizer between raw model JSON extraction and canonical Pydantic validation, and update the remote server/provider response contract so contract failures are structured diagnostics rather than HTTP 500s.

**Tech Stack:** Python, Pydantic, FastAPI, httpx, pytest, existing `SemanticPlan`, existing `HFLoRASemanticPlanProvider`, existing `RemoteSemanticPlanProvider`, existing A/B eval runner.

## Global Constraints

- Do not change canonical `SemanticPlan` schema.
- Do not change `build_semantic_keywords()`.
- Do not change SQL prompts.
- Do not change SQL safety.
- Do not change graph topology.
- Do not retrain the model in this phase.
- Do not add business-specific prompt optimization for individual test cases.
- Default runtime must remain `mode: legacy` and `provider_mode: disabled`.
- Remote/model failures must continue to fall back to legacy in the local main chain.
- Do not commit model artifacts, cloud logs, or A/B result artifacts.

---

## File Structure

### Create

- `app/semantic_plan/compatibility.py`
  - Owns compact/alternate raw JSON normalization.
  - Does not import torch, transformers, peft, or runtime graph code.

- `tests/semantic_plan/test_semantic_plan_compatibility.py`
  - Unit coverage for canonical passthrough, compact normalization, rejection cases, and validation boundary.

### Modify

- `app/semantic_plan/model_provider.py`
  - Use compatibility normalizer inside `HFLoRASemanticPlanProvider.get_plan()`.
  - Update `RemoteSemanticPlanProvider.get_plan()` to understand `usable=false` responses.

- `app/semantic_plan/remote_server.py`
  - Return structured model contract diagnostics instead of HTTP 500 for validation/compatibility rejections.

- `tests/semantic_plan/test_remote_provider.py`
  - Extend server/provider tests for structured rejection and remote unusable payload handling.

- `docs/semantic_plan_remote_provider_runbook.md`
  - Add tunnel-based compatibility smoke commands and expected outcomes.

---

## Task 1: Add Compatibility Normalizer

**Files:**
- Create: `app/semantic_plan/compatibility.py`
- Test: `tests/semantic_plan/test_semantic_plan_compatibility.py`

**Interfaces:**
- Produces:
  - `SemanticPlanCompatibilityResult`
  - `normalize_semantic_plan_payload(payload: dict[str, Any], query: str) -> SemanticPlanCompatibilityResult`

- [ ] **Step 1: Write failing tests**

Create `tests/semantic_plan/test_semantic_plan_compatibility.py`:

```python
from app.semantic_plan.compatibility import normalize_semantic_plan_payload


def test_canonical_payload_passes_through():
    payload = {
        "action": "run_query",
        "intent": "data_query",
        "normalized_query": "查销售额",
        "metrics": ["销售额"],
        "dimensions": [],
        "filters": [],
        "time_range": None,
        "comparison": {"type": "none", "direction": None, "limit": None, "text": ""},
        "missing_slots": [],
        "retrieval_queries": ["销售额"],
        "risk_flags": [],
        "confidence": 0.91,
        "reason": "canonical",
    }

    result = normalize_semantic_plan_payload(payload, query="查销售额")

    assert result.status == "already_canonical"
    assert result.plan == payload
    assert result.reason == "canonical_payload"
    assert result.raw_keys == sorted(payload.keys())


def test_compact_payload_is_normalized():
    payload = {
        "v": "1.0",
        "a": "run_query",
        "i": "data_query",
        "q": "查销售额",
        "m": ["销售额"],
        "d": ["地区"],
        "f": [{"text": "华东", "operator": "=", "semantic_type": "region"}],
        "rq": ["销售额", "华东"],
        "p": 0.88,
        "e": "compact",
    }

    result = normalize_semantic_plan_payload(payload, query="查销售额")

    assert result.status == "normalized"
    assert result.plan["action"] == "run_query"
    assert result.plan["intent"] == "data_query"
    assert result.plan["metrics"] == ["销售额"]
    assert result.plan["dimensions"] == ["地区"]
    assert result.plan["filters"][0]["text"] == "华东"
    assert result.plan["retrieval_queries"] == ["销售额", "华东"]
    assert result.plan["confidence"] == 0.88
    assert result.plan["reason"] == "compact"


def test_missing_action_is_rejected():
    result = normalize_semantic_plan_payload(
        {"i": "data_query", "m": ["销售额"]},
        query="查销售额",
    )

    assert result.status == "rejected"
    assert result.plan is None
    assert result.reason == "missing_action"


def test_clarification_without_missing_slots_is_rejected():
    result = normalize_semantic_plan_payload(
        {
            "a": "ask_clarification",
            "i": "ambiguous_data_query",
            "q": "查一下这个",
            "p": 0.8,
        },
        query="查一下这个",
    )

    assert result.status == "rejected"
    assert result.plan is None
    assert result.reason == "clarification_missing_slots"
```

- [ ] **Step 2: Run tests and verify failure**

Run:

```powershell
uv run pytest tests/semantic_plan/test_semantic_plan_compatibility.py -q
```

Expected: import failure because `app.semantic_plan.compatibility` does not exist.

- [ ] **Step 3: Implement the normalizer**

Create `app/semantic_plan/compatibility.py`:

```python
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel


class SemanticPlanCompatibilityResult(BaseModel):
    status: Literal["normalized", "already_canonical", "rejected"]
    plan: dict[str, Any] | None
    reason: str
    raw_keys: list[str]


_KEY_MAP = {
    "a": "action",
    "cmd": "action",
    "i": "intent",
    "q": "normalized_query",
    "nq": "normalized_query",
    "m": "metrics",
    "d": "dimensions",
    "f": "filters",
    "t": "time_range",
    "tr": "time_range",
    "c": "comparison",
    "cmp": "comparison",
    "ms": "missing_slots",
    "rq": "retrieval_queries",
    "r": "retrieval_queries",
    "rf": "risk_flags",
    "conf": "confidence",
    "p": "confidence",
    "why": "reason",
    "e": "reason",
}

_CANONICAL_KEYS = {
    "action",
    "intent",
    "normalized_query",
    "metrics",
    "dimensions",
    "filters",
    "time_range",
    "comparison",
    "missing_slots",
    "retrieval_queries",
    "risk_flags",
    "confidence",
    "reason",
}


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _normalize_filters(value: Any) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for item in _as_list(value):
        if isinstance(item, dict):
            result.append(
                {
                    "text": str(item.get("text") or item.get("value") or item.get("name") or "").strip(),
                    "operator": item.get("operator") or item.get("op") or "=",
                    "semantic_type": item.get("semantic_type") or item.get("type") or "unknown",
                }
            )
        else:
            text = str(item).strip()
            if text:
                result.append({"text": text, "operator": "=", "semantic_type": "unknown"})
    return [item for item in result if item["text"]]


def normalize_semantic_plan_payload(
    payload: dict[str, Any],
    *,
    query: str,
) -> SemanticPlanCompatibilityResult:
    raw_keys = sorted(str(key) for key in payload.keys())

    if _CANONICAL_KEYS.issubset(payload.keys()):
        return SemanticPlanCompatibilityResult(
            status="already_canonical",
            plan=dict(payload),
            reason="canonical_payload",
            raw_keys=raw_keys,
        )

    normalized: dict[str, Any] = {}
    changed = False
    for key, value in payload.items():
        target = _KEY_MAP.get(str(key), str(key))
        changed = changed or target != key
        if target in _CANONICAL_KEYS and target not in normalized:
            normalized[target] = value

    if "action" not in normalized:
        return SemanticPlanCompatibilityResult(status="rejected", plan=None, reason="missing_action", raw_keys=raw_keys)
    if "intent" not in normalized:
        return SemanticPlanCompatibilityResult(status="rejected", plan=None, reason="missing_intent", raw_keys=raw_keys)

    normalized.setdefault("normalized_query", query)
    normalized["metrics"] = [str(item).strip() for item in _as_list(normalized.get("metrics")) if str(item).strip()]
    normalized["dimensions"] = [str(item).strip() for item in _as_list(normalized.get("dimensions")) if str(item).strip()]
    normalized["filters"] = _normalize_filters(normalized.get("filters"))
    normalized.setdefault("time_range", None)
    normalized.setdefault("comparison", {"type": "none", "direction": None, "limit": None, "text": ""})
    normalized["missing_slots"] = [str(item).strip() for item in _as_list(normalized.get("missing_slots")) if str(item).strip()]
    normalized["retrieval_queries"] = [
        str(item).strip() for item in _as_list(normalized.get("retrieval_queries")) if str(item).strip()
    ]
    normalized["risk_flags"] = [str(item).strip() for item in _as_list(normalized.get("risk_flags")) if str(item).strip()]
    normalized.setdefault("confidence", 0.0)
    normalized.setdefault("reason", "compatibility_default")

    if normalized["action"] == "ask_clarification" and not normalized["missing_slots"]:
        return SemanticPlanCompatibilityResult(
            status="rejected",
            plan=None,
            reason="clarification_missing_slots",
            raw_keys=raw_keys,
        )
    if normalized["intent"] == "security_risk" and not normalized["risk_flags"]:
        return SemanticPlanCompatibilityResult(
            status="rejected",
            plan=None,
            reason="security_risk_missing_flags",
            raw_keys=raw_keys,
        )
    if (
        normalized["action"] == "run_query"
        and not normalized["retrieval_queries"]
        and (
            normalized["metrics"]
            or normalized["dimensions"]
            or normalized["filters"]
            or normalized["time_range"] is not None
            or normalized["normalized_query"]
        )
    ):
        normalized["retrieval_queries"] = [normalized["normalized_query"]]

    return SemanticPlanCompatibilityResult(
        status="normalized" if changed else "already_canonical",
        plan=normalized,
        reason="compact_keys_mapped" if changed else "canonical_payload",
        raw_keys=raw_keys,
    )
```

- [ ] **Step 4: Verify normalizer tests**

Run:

```powershell
uv run pytest tests/semantic_plan/test_semantic_plan_compatibility.py -q
```

Expected: 4 passed.

- [ ] **Step 5: Commit**

```powershell
git add app/semantic_plan/compatibility.py tests/semantic_plan/test_semantic_plan_compatibility.py
git commit -m "feat: add semantic plan compatibility normalizer"
```

---

## Task 2: Apply Normalizer In HF LoRA Provider

**Files:**
- Modify: `app/semantic_plan/model_provider.py`
- Test: `tests/semantic_plan/test_semantic_plan_compatibility.py`

**Interfaces:**
- Consumes:
  - `normalize_semantic_plan_payload(payload: dict[str, Any], query: str)`
- Produces:
  - `HFLoRASemanticPlanProvider._validate_plan_payload(payload: dict[str, Any], query: str) -> SemanticPlan`

- [ ] **Step 1: Add focused provider validation tests**

Append to `tests/semantic_plan/test_semantic_plan_compatibility.py`:

```python
import pytest

from app.semantic_plan.model_provider import HFLoRASemanticPlanProvider


def _provider():
    return HFLoRASemanticPlanProvider(
        base_model_path="/unused/base",
        adapter_path="/unused/adapter",
        max_new_tokens=256,
        device="cpu",
    )


def test_hf_provider_accepts_compact_payload_after_normalization():
    provider = _provider()

    plan = provider._validate_plan_payload(
        {"a": "run_query", "i": "data_query", "q": "查销售额", "m": ["销售额"], "p": 0.9, "e": "ok"},
        query="查销售额",
    )

    assert plan.action == "run_query"
    assert plan.intent == "data_query"
    assert plan.metrics == ["销售额"]
    assert plan.retrieval_queries == ["查销售额"]


def test_hf_provider_rejects_unusable_payload_with_reason():
    provider = _provider()

    with pytest.raises(ValueError, match="semantic_plan_contract_rejected: missing_action"):
        provider._validate_plan_payload({"i": "data_query"}, query="查销售额")
```

- [ ] **Step 2: Run and verify failure**

Run:

```powershell
uv run pytest tests/semantic_plan/test_semantic_plan_compatibility.py -q
```

Expected: `HFLoRASemanticPlanProvider` has no `_validate_plan_payload`.

- [ ] **Step 3: Implement validation helper**

In `app/semantic_plan/model_provider.py`, import the normalizer:

```python
from app.semantic_plan.compatibility import normalize_semantic_plan_payload
```

Add this method to `HFLoRASemanticPlanProvider`:

```python
    def _validate_plan_payload(self, payload: dict[str, Any], *, query: str) -> SemanticPlan:
        compatibility = normalize_semantic_plan_payload(payload, query=query)
        if compatibility.plan is None:
            raise ValueError(f"semantic_plan_contract_rejected: {compatibility.reason}")
        try:
            return SemanticPlan.model_validate(compatibility.plan)
        except Exception as exc:
            raise ValueError(f"semantic_plan_validation_failed: {exc}") from exc
```

Then replace the final line in `get_plan()`:

```python
        plan_dict = self._extract_json(raw_text)
        return SemanticPlan.model_validate(plan_dict)
```

with:

```python
        plan_dict = self._extract_json(raw_text)
        return self._validate_plan_payload(plan_dict, query=query)
```

- [ ] **Step 4: Verify**

Run:

```powershell
uv run pytest tests/semantic_plan/test_semantic_plan_compatibility.py -q
```

Expected: 6 passed.

- [ ] **Step 5: Commit**

```powershell
git add app/semantic_plan/model_provider.py tests/semantic_plan/test_semantic_plan_compatibility.py
git commit -m "feat: normalize semantic plan model payloads"
```

---

## Task 3: Return Structured Contract Diagnostics From Remote Server

**Files:**
- Modify: `app/semantic_plan/remote_server.py`
- Modify: `tests/semantic_plan/test_remote_provider.py`

**Interfaces:**
- Produces response shapes:
  - Success: `{"plan": {...}, "usable": true}`
  - Contract rejection: `{"plan": null, "usable": false, "error": {"type": "contract_rejected", "reason": "...", "raw_keys": []}}`

- [ ] **Step 1: Add failing remote server rejection test**

Append to `tests/semantic_plan/test_remote_provider.py`:

```python
def test_remote_server_returns_structured_contract_rejection():
    from fastapi.testclient import TestClient

    from app.semantic_plan.remote_server import create_app

    class Provider:
        async def get_plan(self, *, query: str):
            raise ValueError("semantic_plan_contract_rejected: missing_action")

    app = create_app(provider=Provider())
    client = TestClient(app)

    response = client.post("/semantic-plan", json={"query": "查销售额"})

    assert response.status_code == 200
    payload = response.json()
    assert payload["usable"] is False
    assert payload["plan"] is None
    assert payload["error"]["type"] == "contract_rejected"
    assert payload["error"]["reason"] == "missing_action"
```

- [ ] **Step 2: Run and verify failure**

Run:

```powershell
uv run pytest tests/semantic_plan/test_remote_provider.py::test_remote_server_returns_structured_contract_rejection -q
```

Expected: current server returns HTTP 500.

- [ ] **Step 3: Implement structured response**

In `app/semantic_plan/remote_server.py`, update the endpoint exception handling:

```python
        try:
            plan = await provider.get_plan(query=request.query)
        except ValueError as exc:
            message = str(exc)
            if message.startswith("semantic_plan_contract_rejected:"):
                reason = message.split(":", 1)[1].strip()
                return {
                    "plan": None,
                    "usable": False,
                    "error": {
                        "type": "contract_rejected",
                        "reason": reason,
                        "raw_keys": [],
                    },
                }
            if message.startswith("semantic_plan_validation_failed:"):
                return {
                    "plan": None,
                    "usable": False,
                    "error": {
                        "type": "validation_failed",
                        "reason": message.split(":", 1)[1].strip()[:500],
                        "raw_keys": [],
                    },
                }
            raise HTTPException(status_code=500, detail=message) from exc
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        return {"plan": plan.model_dump(), "usable": True}
```

- [ ] **Step 4: Verify remote server tests**

Run:

```powershell
uv run pytest tests/semantic_plan/test_remote_provider.py -q
```

Expected: all remote provider tests pass.

- [ ] **Step 5: Commit**

```powershell
git add app/semantic_plan/remote_server.py tests/semantic_plan/test_remote_provider.py
git commit -m "feat: return semantic plan contract diagnostics"
```

---

## Task 4: Update Local Remote Provider For `usable=false`

**Files:**
- Modify: `app/semantic_plan/model_provider.py`
- Modify: `tests/semantic_plan/test_remote_provider.py`

**Interfaces:**
- Consumes:
  - Remote response `{"plan": None, "usable": False, "error": {...}}`
- Produces:
  - `RuntimeError("remote semantic plan unusable: <type>: <reason>")`

- [ ] **Step 1: Add failing local provider test**

Append to `tests/semantic_plan/test_remote_provider.py`:

```python
async def _remote_provider_raises_on_unusable_payload():
    from app.semantic_plan.model_provider import RemoteSemanticPlanProvider

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "plan": None,
                "usable": False,
                "error": {"type": "contract_rejected", "reason": "missing_action"},
            },
        )

    provider = RemoteSemanticPlanProvider(
        remote_url="http://semantic-plan.test/semantic-plan",
        timeout_seconds=20,
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(RuntimeError, match="remote semantic plan unusable: contract_rejected: missing_action"):
        await provider.get_plan(query="查销售额")


def test_remote_provider_raises_on_unusable_payload():
    asyncio.run(_remote_provider_raises_on_unusable_payload())
```

- [ ] **Step 2: Run and verify failure**

Run:

```powershell
uv run pytest tests/semantic_plan/test_remote_provider.py::test_remote_provider_raises_on_unusable_payload -q
```

Expected: current provider attempts to validate `None` or raises a less useful error.

- [ ] **Step 3: Implement `usable=false` handling**

In `RemoteSemanticPlanProvider.get_plan()`, after `payload = response.json()` add:

```python
        if payload.get("usable") is False:
            error = payload.get("error") or {}
            error_type = error.get("type", "unknown")
            reason = error.get("reason", "unknown")
            raise RuntimeError(f"remote semantic plan unusable: {error_type}: {reason}")
```

Keep the existing old-shape support:

```python
        plan_payload = payload.get("plan", payload)
        return SemanticPlan.model_validate(plan_payload)
```

- [ ] **Step 4: Verify**

Run:

```powershell
uv run pytest tests/semantic_plan/test_remote_provider.py -q
```

Expected: all remote provider tests pass.

- [ ] **Step 5: Commit**

```powershell
git add app/semantic_plan/model_provider.py tests/semantic_plan/test_remote_provider.py
git commit -m "feat: handle unusable remote semantic plans"
```

---

## Task 5: Runbook And Verification

**Files:**
- Modify: `docs/semantic_plan_remote_provider_runbook.md`

**Interfaces:**
- Produces:
  - DSW smoke command expectations.
  - Local A/B rerun command through SSH tunnel.

- [ ] **Step 1: Update runbook**

Add this section to `docs/semantic_plan_remote_provider_runbook.md`:

```markdown
## Contract Compatibility Smoke

After starting the DSW remote server and SSH tunnel:

```powershell
Invoke-RestMethod "http://127.0.0.1:7860/health"
```

Expected:

```json
{"status":"ok"}
```

Then test a normal query:

```powershell
$body = @{ query = "统计各地区的销售总额" } | ConvertTo-Json -Compress
Invoke-RestMethod "http://127.0.0.1:7860/semantic-plan" -Method Post -ContentType "application/json" -Body $body
```

Acceptable outcomes:

1. `usable: true` with a canonical `plan`.
2. `usable: false` with `error.type` and `error.reason`.

Unacceptable outcome:

1. HTTP 500 caused by model-output contract validation.

Then rerun:

```powershell
uv run python -m app.scripts.run_semantic_plan_assist_ab_eval `
  --suite app/eval/scenarios/targeted_hardening_suite.json `
  --expected-count 30 `
  --provider-mode remote `
  --remote-url "http://127.0.0.1:7860/semantic-plan" `
  --remote-timeout-seconds 90 `
  --delay-seconds 1 `
  --retry-429-attempts 2 `
  --retry-429-backoff-seconds 5
```

The run is meaningful only if the final report distinguishes semantic usage from compatibility rejection.
```

- [ ] **Step 2: Run focused tests**

Run:

```powershell
uv run pytest tests/semantic_plan/test_semantic_plan_compatibility.py tests/semantic_plan/test_remote_provider.py -q
```

Expected: all focused tests pass.

- [ ] **Step 3: Run full local tests**

Run:

```powershell
uv run pytest
```

Expected: full suite passes.

- [ ] **Step 4: Commit**

```powershell
git add docs/semantic_plan_remote_provider_runbook.md
git commit -m "docs: add semantic plan compatibility smoke steps"
```

---

## Task 6: DSW Compatibility Smoke And 30-Case Rerun

**Files:**
- No code changes.
- Do not commit generated logs.

**Interfaces:**
- Consumes:
  - DSW server running updated code.
  - SSH tunnel `127.0.0.1:7860 -> DSW 127.0.0.1:7860`.
- Produces:
  - New local A/B summary.

- [ ] **Step 1: Push code and pull on DSW**

Local:

```powershell
git push origin main
```

DSW:

```bash
cd /mnt/workspace/text-to-sql-agent-system
git pull origin main
```

- [ ] **Step 2: Restart DSW remote server**

DSW:

```bash
cd /mnt/workspace/text-to-sql-agent-system
export PYTHONPATH=/mnt/workspace/text-to-sql-agent-system

python -m app.semantic_plan.remote_server \
  --base-model-path /mnt/workspace/models/Qwen2.5-1.5B-Instruct \
  --adapter-path /mnt/workspace/training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-1/exports/adapter \
  --host 0.0.0.0 \
  --port 7860 \
  --device auto \
  --max-new-tokens 256
```

- [ ] **Step 3: Verify tunnel**

Local:

```powershell
Invoke-RestMethod "http://127.0.0.1:7860/health"
```

Expected:

```json
{"status":"ok"}
```

- [ ] **Step 4: Verify compatibility endpoint**

Local:

```powershell
$body = @{ query = "统计各地区的销售总额" } | ConvertTo-Json -Compress
Invoke-RestMethod "http://127.0.0.1:7860/semantic-plan" -Method Post -ContentType "application/json" -Body $body
```

Expected: HTTP 200. Response must contain either:

```json
{"usable": true, "plan": {}}
```

or:

```json
{"usable": false, "error": {"type": "contract_rejected"}}
```

- [ ] **Step 5: Re-run 30-case A/B**

Local:

```powershell
uv run python -m app.scripts.run_semantic_plan_assist_ab_eval `
  --suite app/eval/scenarios/targeted_hardening_suite.json `
  --expected-count 30 `
  --provider-mode remote `
  --remote-url "http://127.0.0.1:7860/semantic-plan" `
  --remote-timeout-seconds 90 `
  --delay-seconds 1 `
  --retry-429-attempts 2 `
  --retry-429-backoff-seconds 5
```

- [ ] **Step 6: Inspect result**

Local:

```powershell
Get-Content docs/semantic_plan_assist_targeted_ab_eval_summary.md
Get-Content logs/semantic-plan-assist-ab/comparison.json
```

Expected interpretation:

1. If `semantic_used_count > 0`, the integration path is now real and quality can be judged.
2. If `semantic_used_count == 0` but compatibility rejection counts are explicit, the next step is model/data hardening against those rejection classes.
3. If HTTP 500 still appears for contract failures, Task 3 is incomplete.

---

## Self-Review Checklist

- [ ] Every spec acceptance criterion maps to a task.
- [ ] Normalizer scope is key/schema compatibility only, not domain guessing.
- [ ] Remote 500s are preserved for infrastructure failures but removed for model contract rejections.
- [ ] Local main chain still falls back to legacy on unusable remote output.
- [ ] No default config changes enable assist/model behavior.
- [ ] No model artifacts or generated logs are staged.
