# Semantic Plan Remote Provider Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a remote HTTP SemanticPlan provider so local 30-case main-chain A/B evaluation can use the GPU-hosted V1.1 LoRA model without moving local MySQL/Qdrant/ES/embedding services into DSW.

**Architecture:** DSW runs a small FastAPI server around the existing `HFLoRASemanticPlanProvider`. Local runtime adds `provider_mode=remote`, calls the DSW endpoint through a remote provider, and falls back to legacy on any failure. The A/B report is hardened so all-zero runs and missing semantic diagnostics cannot produce a false `go`.

**Tech Stack:** Python, FastAPI, httpx, pytest, Pydantic `SemanticPlan`, existing `HFLoRASemanticPlanProvider`, existing `build_keywords_for_runtime()`, existing A/B eval runner.

## Global Constraints

- Do not move MySQL, Qdrant, Elasticsearch, or embedding service into DSW.
- Do not run the full 30-case main-chain eval on DSW.
- DSW only hosts SemanticPlan model inference.
- Local runtime runs the 30-case A/B eval.
- Default remains `mode: legacy` and `provider_mode: disabled`.
- No SQL prompt changes.
- No SQL safety changes.
- No graph topology changes.
- No training.
- No model artifacts, adapter files, logs, or eval artifacts committed.
- Remote provider failure must fall back to legacy.

---

## File Structure

### Create

- `app/semantic_plan/remote_server.py`
  - FastAPI app factory and CLI entrypoint for DSW.
  - Endpoints:
    - `GET /health`
    - `POST /semantic-plan`

- `tests/semantic_plan/test_remote_provider.py`
  - Unit tests for remote provider and server behavior using fake transports/providers.

- `docs/semantic_plan_remote_provider_runbook.md`
  - DSW server command, local port-forward/local A/B command, rollback instructions.

### Modify

- `app/conf/app_config.py`
  - Add:
    - `remote_url: str | None = None`
    - `remote_timeout_seconds: float = 20`

- `conf/app_config.yaml`
  - Add:
    - `remote_url: null`
    - `remote_timeout_seconds: 20`

- `app/semantic_plan/model_provider.py`
  - Add `RemoteSemanticPlanProvider`.
  - Extend `build_semantic_plan_provider()` to support `provider_mode="remote"`.

- `app/eval/scoring.py`
  - Add semantic keyword diagnostic fields into `observed`.

- `app/eval/semantic_plan_ab.py`
  - Harden go/no-go logic:
    - all-zero run is no-go
    - `semantic_used_count == 0` is no-go when assist report ran in assist mode
    - scenario count mismatch is no-go
    - infrastructure errors are no-go

- `app/scripts/run_semantic_plan_assist_ab_eval.py`
  - Add CLI flags:
    - `--provider-mode {model,remote}`
    - `--remote-url`
    - `--remote-timeout-seconds`
  - In assist arm, configure either local model provider or remote provider.

---

## Task 1: Extend Config For Remote Provider

**Files:**
- Modify: `app/conf/app_config.py`
- Modify: `conf/app_config.yaml`
- Test: `tests/semantic_plan/test_remote_provider.py`

**Interfaces:**
- Produces:
  - `SemanticPlanRuntimeConfig.remote_url: str | None`
  - `SemanticPlanRuntimeConfig.remote_timeout_seconds: float`

- [ ] **Step 1: Write failing config test**

Create `tests/semantic_plan/test_remote_provider.py`:

```python
from app.conf.app_config import app_config


def test_semantic_plan_runtime_remote_defaults_are_safe():
    cfg = app_config.semantic_plan_runtime
    assert cfg.provider_mode == "disabled"
    assert cfg.remote_url is None
    assert cfg.remote_timeout_seconds == 20
```

- [ ] **Step 2: Run and verify failure**

Run:

```powershell
uv run pytest tests/semantic_plan/test_remote_provider.py -q
```

Expected: missing `remote_url` or `remote_timeout_seconds`.

- [ ] **Step 3: Implement config fields**

In `app/conf/app_config.py`, extend `SemanticPlanRuntimeConfig`:

```python
remote_url: str | None = None
remote_timeout_seconds: float = 20
```

In `conf/app_config.yaml`, extend `semantic_plan_runtime`:

```yaml
remote_url: null
remote_timeout_seconds: 20
```

- [ ] **Step 4: Verify**

Run:

```powershell
uv run pytest tests/semantic_plan/test_remote_provider.py -q
```

Expected: pass.

- [ ] **Step 5: Commit**

```powershell
git add app/conf/app_config.py conf/app_config.yaml tests/semantic_plan/test_remote_provider.py
git commit -m "feat: add semantic plan remote provider config"
```

---

## Task 2: Add Remote HTTP Provider

**Files:**
- Modify: `app/semantic_plan/model_provider.py`
- Test: `tests/semantic_plan/test_remote_provider.py`

**Interfaces:**
- Produces:
  - `RemoteSemanticPlanProvider(remote_url: str, timeout_seconds: float)`
  - `async get_plan(self, *, query: str) -> SemanticPlan`

- [ ] **Step 1: Add failing tests**

Append to `tests/semantic_plan/test_remote_provider.py`:

```python
import json

import httpx
import pytest

from app.conf.app_config import SemanticPlanRuntimeConfig
from app.semantic_plan.model_provider import build_semantic_plan_provider


def _cfg(**overrides):
    base = dict(
        mode="assist",
        confidence_threshold=0.7,
        max_keywords=12,
        fallback_to_legacy=True,
        provider_mode="remote",
        base_model_path=None,
        adapter_path=None,
        remote_url="http://semantic-plan.test/semantic-plan",
        remote_timeout_seconds=20,
        max_new_tokens=256,
        device="auto",
    )
    base.update(overrides)
    return SemanticPlanRuntimeConfig(**base)


def _valid_plan():
    return {
        "action": "run_query",
        "intent": "data_query",
        "normalized_query": "fixture",
        "metrics": ["销售额"],
        "dimensions": [],
        "filters": [],
        "time_range": {"text": "", "normalized": None, "grain": None},
        "comparison": {"type": "none", "direction": None, "limit": None, "text": ""},
        "missing_slots": [],
        "retrieval_queries": ["销售额"],
        "risk_flags": [],
        "confidence": 0.9,
        "reason": "remote_fixture",
    }


@pytest.mark.asyncio
async def test_remote_provider_returns_semantic_plan(monkeypatch):
    from app.semantic_plan.model_provider import RemoteSemanticPlanProvider

    async def handler(request: httpx.Request) -> httpx.Response:
        assert json.loads(request.content.decode("utf-8")) == {"query": "查销售额"}
        return httpx.Response(200, json={"plan": _valid_plan()})

    transport = httpx.MockTransport(handler)
    provider = RemoteSemanticPlanProvider(
        remote_url="http://semantic-plan.test/semantic-plan",
        timeout_seconds=20,
        transport=transport,
    )

    plan = await provider.get_plan(query="查销售额")

    assert plan.metrics == ["销售额"]
    assert plan.confidence == 0.9


@pytest.mark.asyncio
async def test_remote_provider_raises_on_non_200():
    from app.semantic_plan.model_provider import RemoteSemanticPlanProvider

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "boom"})

    provider = RemoteSemanticPlanProvider(
        remote_url="http://semantic-plan.test/semantic-plan",
        timeout_seconds=20,
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(RuntimeError, match="remote semantic plan request failed"):
        await provider.get_plan(query="查销售额")


def test_build_provider_remote_requires_url():
    with pytest.raises(ValueError, match="remote_url is required"):
        build_semantic_plan_provider(_cfg(remote_url=None))


def test_build_provider_remote_constructs_provider():
    from app.semantic_plan.model_provider import RemoteSemanticPlanProvider

    provider = build_semantic_plan_provider(_cfg())

    assert isinstance(provider, RemoteSemanticPlanProvider)
```

- [ ] **Step 2: Run and verify failure**

Run:

```powershell
uv run pytest tests/semantic_plan/test_remote_provider.py -q
```

Expected: missing `RemoteSemanticPlanProvider`.

- [ ] **Step 3: Implement remote provider**

In `app/semantic_plan/model_provider.py`, add:

```python
class RemoteSemanticPlanProvider:
    def __init__(
        self,
        *,
        remote_url: str,
        timeout_seconds: float,
        transport: Any | None = None,
    ) -> None:
        self.remote_url = remote_url
        self.timeout_seconds = timeout_seconds
        self._transport = transport

    async def get_plan(self, *, query: str) -> SemanticPlan:
        import httpx

        async with httpx.AsyncClient(
            timeout=self.timeout_seconds,
            transport=self._transport,
        ) as client:
            response = await client.post(self.remote_url, json={"query": query})

        if response.status_code != 200:
            raise RuntimeError(
                f"remote semantic plan request failed: {response.status_code} {response.text[:200]}"
            )

        payload = response.json()
        plan_payload = payload.get("plan", payload)
        return SemanticPlan.model_validate(plan_payload)
```

Extend `build_semantic_plan_provider(config)`:

```python
if config.provider_mode == "remote":
    if not config.remote_url:
        raise ValueError("remote_url is required for remote provider")
    return RemoteSemanticPlanProvider(
        remote_url=config.remote_url,
        timeout_seconds=config.remote_timeout_seconds,
    )
```

- [ ] **Step 4: Verify**

Run:

```powershell
uv run pytest tests/semantic_plan/test_remote_provider.py tests/semantic_plan/test_model_provider.py -q
```

Expected: pass.

- [ ] **Step 5: Commit**

```powershell
git add app/semantic_plan/model_provider.py tests/semantic_plan/test_remote_provider.py
git commit -m "feat: add remote semantic plan provider"
```

---

## Task 3: Add DSW Remote Inference Server

**Files:**
- Create: `app/semantic_plan/remote_server.py`
- Test: `tests/semantic_plan/test_remote_provider.py`

**Interfaces:**
- Produces FastAPI app:
  - `create_app(provider) -> FastAPI`
  - `GET /health`
  - `POST /semantic-plan`

- [ ] **Step 1: Add server tests**

Append to `tests/semantic_plan/test_remote_provider.py`:

```python
def test_remote_server_health_endpoint():
    from fastapi.testclient import TestClient
    from app.semantic_plan.remote_server import create_app

    app = create_app(provider=None)
    client = TestClient(app)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_remote_server_semantic_plan_endpoint():
    import asyncio
    from fastapi.testclient import TestClient
    from app.semantic_plan.remote_server import create_app

    class Provider:
        async def get_plan(self, *, query: str):
            from app.semantic_plan.types import SemanticPlan
            return SemanticPlan.model_validate(_valid_plan())

    app = create_app(provider=Provider())
    client = TestClient(app)

    response = client.post("/semantic-plan", json={"query": "查销售额"})

    assert response.status_code == 200
    assert response.json()["plan"]["metrics"] == ["销售额"]
```

- [ ] **Step 2: Run and verify failure**

Run:

```powershell
uv run pytest tests/semantic_plan/test_remote_provider.py -q
```

Expected: missing `app.semantic_plan.remote_server`.

- [ ] **Step 3: Implement server**

Create `app/semantic_plan/remote_server.py`:

```python
from __future__ import annotations

import argparse
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from app.conf.app_config import SemanticPlanRuntimeConfig
from app.semantic_plan.model_provider import build_semantic_plan_provider


class SemanticPlanRequest(BaseModel):
    query: str


def create_app(provider: Any) -> FastAPI:
    app = FastAPI(title="Semantic Plan Remote Provider")

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/semantic-plan")
    async def semantic_plan(request: SemanticPlanRequest) -> dict[str, Any]:
        if provider is None:
            raise HTTPException(status_code=503, detail="provider unavailable")
        try:
            plan = await provider.get_plan(query=request.query)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        return {"plan": plan.model_dump()}

    return app


def _build_provider_from_args(args: argparse.Namespace) -> Any:
    config = SemanticPlanRuntimeConfig(
        mode="assist",
        confidence_threshold=0.7,
        max_keywords=12,
        fallback_to_legacy=True,
        provider_mode="model",
        base_model_path=args.base_model_path,
        adapter_path=args.adapter_path,
        remote_url=None,
        remote_timeout_seconds=20,
        max_new_tokens=args.max_new_tokens,
        device=args.device,
    )
    return build_semantic_plan_provider(config)


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve SemanticPlan V1.1 model over HTTP.")
    parser.add_argument("--base-model-path", required=True)
    parser.add_argument("--adapter-path", required=True)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=7860)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--max-new-tokens", type=int, default=256)
    args = parser.parse_args()

    provider = _build_provider_from_args(args)
    app = create_app(provider)
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Verify**

Run:

```powershell
uv run pytest tests/semantic_plan/test_remote_provider.py -q
```

Expected: pass.

- [ ] **Step 5: Commit**

```powershell
git add app/semantic_plan/remote_server.py tests/semantic_plan/test_remote_provider.py
git commit -m "feat: add semantic plan remote inference server"
```

---

## Task 4: Fix A/B Report Observability And Go/No-Go Gate

**Files:**
- Modify: `app/eval/scoring.py`
- Modify: `app/eval/semantic_plan_ab.py`
- Modify: `tests/eval/test_semantic_plan_ab.py`

**Interfaces:**
- Produces trustworthy comparison:
  - all-zero run is no-go
  - missing semantic usage is no-go
  - infrastructure errors are no-go
  - observed includes semantic keyword diagnostics

- [ ] **Step 1: Add tests for no-go gates**

Append to `tests/eval/test_semantic_plan_ab.py`:

```python
def test_compare_reports_all_zero_is_no_go():
    legacy = {"scenario_count": 1, "evaluations": [_evaluation("s01", False)]}
    assist = {"scenario_count": 1, "evaluations": [_evaluation("s01", False)]}

    comparison = compare_reports(legacy, assist)

    assert comparison["go_no_go"] == "no-go"
    assert "both legacy and assist success counts are zero" in comparison["go_no_go_reasons"]


def test_compare_reports_semantic_never_used_is_no_go():
    legacy = {"scenario_count": 1, "evaluations": [_evaluation("s01", False)]}
    assist = {"scenario_count": 1, "evaluations": [_evaluation("s01", True)]}

    comparison = compare_reports(legacy, assist)

    assert comparison["go_no_go"] == "no-go"
    assert "assist did not use semantic keywords" in comparison["go_no_go_reasons"]


def test_compare_reports_infrastructure_error_is_no_go():
    legacy = {"scenario_count": 1, "evaluations": [_evaluation("s01", True)]}
    assist = {
        "scenario_count": 1,
        "evaluations": [
            _evaluation("s01", True, observed={"error": "No module named loguru"})
        ],
    }

    comparison = compare_reports(legacy, assist)

    assert comparison["go_no_go"] == "no-go"
    assert "infrastructure errors present" in comparison["go_no_go_reasons"]
```

- [ ] **Step 2: Add observed diagnostics test**

Append:

```python
def test_score_scenario_observed_includes_semantic_keyword_diagnostics():
    from app.eval.scenario_schema import EvalScenario
    from app.eval.scoring import score_scenario

    scenario = EvalScenario(scenario_id="s01", question="查销售额")
    state = {
        "keywords": ["销售额"],
        "keywords_source": "semantic_plan",
        "semantic_keywords_used": True,
        "semantic_keywords_status": "used",
        "semantic_keywords_reason": "ok",
        "final_sql_status": "succeeded",
    }

    ev = score_scenario(scenario, state)

    assert ev.observed["keywords"] == ["销售额"]
    assert ev.observed["keywords_source"] == "semantic_plan"
    assert ev.observed["semantic_keywords_used"] is True
    assert ev.observed["semantic_keywords_status"] == "used"
    assert ev.observed["semantic_keywords_reason"] == "ok"
```

- [ ] **Step 3: Run and verify failure**

Run:

```powershell
uv run pytest tests/eval/test_semantic_plan_ab.py -q
```

Expected: new tests fail.

- [ ] **Step 4: Harden comparison**

In `app/eval/semantic_plan_ab.py`, add:

```python
def _has_error(item: dict[str, Any]) -> bool:
    return bool(item.get("observed", {}).get("error"))
```

Inside `compare_reports()`, compute:

```python
infrastructure_error_ids = sorted(
    sid for sid in shared_ids if _has_error(legacy[sid]) or _has_error(assist[sid])
)
```

Add no-go reasons:

```python
if len(shared_ids) != 30:
    reasons.append(f"scenario count is not 30: {len(shared_ids)}")
if legacy_success_count == 0 and assist_success_count == 0:
    reasons.append("both legacy and assist success counts are zero")
if semantic_used_count == 0:
    reasons.append("assist did not use semantic keywords")
if infrastructure_error_ids:
    reasons.append("infrastructure errors present")
```

Include `infrastructure_error_ids` in returned dict.

- [ ] **Step 5: Add observed semantic fields**

In `app/eval/scoring.py`, inside `score_scenario()` observed dict, add:

```python
"keywords": state.get("keywords", []),
"keywords_source": state.get("keywords_source"),
"semantic_keywords_used": state.get("semantic_keywords_used"),
"semantic_keywords_status": state.get("semantic_keywords_status"),
"semantic_keywords_reason": state.get("semantic_keywords_reason"),
```

- [ ] **Step 6: Verify**

Run:

```powershell
uv run pytest tests/eval/test_semantic_plan_ab.py -q
```

Expected: pass.

- [ ] **Step 7: Commit**

```powershell
git add app/eval/scoring.py app/eval/semantic_plan_ab.py tests/eval/test_semantic_plan_ab.py
git commit -m "fix: harden semantic plan ab eval gates"
```

---

## Task 5: Extend A/B Runner For Remote Provider

**Files:**
- Modify: `app/scripts/run_semantic_plan_assist_ab_eval.py`
- Test: `tests/eval/test_semantic_plan_ab.py`

**Interfaces:**
- Adds:
  - `--provider-mode model|remote`
  - `--remote-url`
  - `--remote-timeout-seconds`

- [ ] **Step 1: Add default/path test**

Append:

```python
def test_ab_runner_exposes_remote_provider_mode_parser():
    from app.scripts.run_semantic_plan_assist_ab_eval import build_arg_parser

    parser = build_arg_parser()
    args = parser.parse_args([
        "--provider-mode", "remote",
        "--remote-url", "http://127.0.0.1:7860/semantic-plan",
    ])

    assert args.provider_mode == "remote"
    assert args.remote_url == "http://127.0.0.1:7860/semantic-plan"
```

- [ ] **Step 2: Run and verify failure**

Run:

```powershell
uv run pytest tests/eval/test_semantic_plan_ab.py::test_ab_runner_exposes_remote_provider_mode_parser -q
```

Expected: missing `build_arg_parser`.

- [ ] **Step 3: Refactor parser and assist runtime setup**

In `app/scripts/run_semantic_plan_assist_ab_eval.py`, add:

```python
def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run SemanticPlan assist A/B eval on targeted hardening suite."
    )
    parser.add_argument("--suite", type=Path, default=DEFAULT_SUITE)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--summary", type=Path, default=DEFAULT_SUMMARY)
    parser.add_argument("--expected-count", type=int, default=30)
    parser.add_argument("--provider-mode", choices=["model", "remote"], default="model")
    parser.add_argument("--base-model-path")
    parser.add_argument("--adapter-path")
    parser.add_argument("--remote-url")
    parser.add_argument("--remote-timeout-seconds", type=float, default=20)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--max-new-tokens", type=int, default=256)
    parser.add_argument("--delay-seconds", type=float, default=0.0)
    parser.add_argument("--retry-429-attempts", type=int, default=0)
    parser.add_argument("--retry-429-backoff-seconds", type=float, default=0.0)
    return parser
```

Update `_main()` to use `build_arg_parser()`.

Update `_set_assist_runtime(...)`:

```python
def _set_assist_runtime(
    *,
    provider_mode: str,
    base_model_path: str | None,
    adapter_path: str | None,
    remote_url: str | None,
    remote_timeout_seconds: float,
    device: str,
    max_new_tokens: int,
) -> None:
    cfg = app_config.semantic_plan_runtime
    cfg.mode = "assist"
    cfg.provider_mode = provider_mode
    cfg.base_model_path = base_model_path
    cfg.adapter_path = adapter_path
    cfg.remote_url = remote_url
    cfg.remote_timeout_seconds = remote_timeout_seconds
    cfg.device = device
    cfg.max_new_tokens = max_new_tokens
    cfg.fallback_to_legacy = True
```

Validate arguments:

```python
if args.provider_mode == "model" and (not args.base_model_path or not args.adapter_path):
    parser.error("--base-model-path and --adapter-path are required for provider-mode=model")
if args.provider_mode == "remote" and not args.remote_url:
    parser.error("--remote-url is required for provider-mode=remote")
```

- [ ] **Step 4: Verify**

Run:

```powershell
uv run pytest tests/eval/test_semantic_plan_ab.py -q
```

Expected: pass.

- [ ] **Step 5: Commit**

```powershell
git add app/scripts/run_semantic_plan_assist_ab_eval.py tests/eval/test_semantic_plan_ab.py
git commit -m "feat: support remote provider in semantic plan ab eval"
```

---

## Task 6: Add Runbook

**Files:**
- Create: `docs/semantic_plan_remote_provider_runbook.md`

**Interfaces:**
- Documents DSW server startup and local A/B command.

- [ ] **Step 1: Create runbook**

Create `docs/semantic_plan_remote_provider_runbook.md`:

```markdown
# Semantic Plan Remote Provider Runbook

## Correct Runtime Boundary

DSW runs only SemanticPlan model inference.

Local environment runs the full 30-case Text-to-SQL A/B eval because local has MySQL, Qdrant, Elasticsearch, and embedding service.

## DSW: Start Remote Provider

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

## Local: Port Forward

```bash
ssh -L 7860:127.0.0.1:7860 <dsw-host>
```

If using a web-accessible DSW port, set `--remote-url` to that URL instead.

## Local: Health Check

```bash
curl http://127.0.0.1:7860/health
```

Expected:

```json
{"status":"ok"}
```

## Local: Run A/B Eval

```bash
python -m app.scripts.run_semantic_plan_assist_ab_eval \
  --suite app/eval/scenarios/targeted_hardening_suite.json \
  --expected-count 30 \
  --provider-mode remote \
  --remote-url http://127.0.0.1:7860/semantic-plan \
  --remote-timeout-seconds 20 \
  --delay-seconds 1 \
  --retry-429-attempts 2 \
  --retry-429-backoff-seconds 5
```

## Valid Result Requirements

- `scenario_count == 30`
- `assist_success_count > 0`
- `semantic_used_count > 0`
- no infrastructure errors
- no safety regressions
- no legacy-passing regressions

## Rollback

```yaml
semantic_plan_runtime:
  mode: legacy
  provider_mode: disabled
```
```

- [ ] **Step 2: Commit**

```powershell
git add docs/semantic_plan_remote_provider_runbook.md
git commit -m "docs: add semantic plan remote provider runbook"
```

---

## Task 7: Final Verification

**Files:**
- No new files.

- [ ] **Step 1: Run focused tests**

Run:

```powershell
uv run pytest tests/semantic_plan/test_remote_provider.py tests/semantic_plan/test_model_provider.py tests/eval/test_semantic_plan_ab.py tests/agent/test_semantic_keyword_provider.py -q
```

Expected: all pass.

- [ ] **Step 2: Run full tests**

Run:

```powershell
uv run pytest -q
```

Expected: all pass.

- [ ] **Step 3: Check git status**

Run:

```powershell
git status --short
```

Expected:

- no cloud logs staged
- no model artifacts staged
- only intended source/docs changes committed

---

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-07-11-semantic-plan-remote-provider-implementation.md`.

Do not execute this plan until explicitly approved.
