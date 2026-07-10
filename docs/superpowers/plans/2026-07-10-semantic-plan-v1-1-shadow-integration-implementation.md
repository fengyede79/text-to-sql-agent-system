# Semantic Plan V1.1 Shadow Integration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a safe shadow-mode path for the Semantic Plan V1.1 adapter so it can be evaluated beside the existing query runtime without affecting retrieval, SQL generation, execution, or user-visible answers.

**Architecture:** The implementation introduces a dedicated `app.semantic_plan.shadow` package with an inference interface, a disabled/no-op test backend, artifact discovery, JSONL logging, and offline replay tooling. The runtime path may call the shadow runner only after preflight through a guarded observer interface; initially, all tests and replay use offline/no-op or fixture backends, and model-backed inference remains explicitly configured.

**Tech Stack:** Python, pytest, Pydantic `SemanticPlan`, JSONL, existing `app.semantic_plan` modules, optional Transformers/PEFT/PyTorch for model-backed inference, existing eval scenario files.

## Global Constraints

- Do not replace `extract_keywords`.
- Do not change SQL generation prompts.
- Do not change query graph routing.
- Do not change safety policy.
- Do not normalize invalid model output into passing output.
- Do not expand `SemanticPlan` schema.
- Do not send shadow output to users.
- Do not use the adapter for production decisions.
- Shadow output must be observational only.
- Existing safety logic remains authoritative because V1.1 security risk flag accuracy is weak.
- Large cloud artifacts must remain local and must not be pushed to public GitHub.

---

## File Structure

### Create

- `app/semantic_plan/shadow/__init__.py`
  - Public exports for shadow data types and runner.
- `app/semantic_plan/shadow/types.py`
  - Pydantic or dataclass contracts for `ShadowSemanticPlanRecord`, `ShadowInferenceResult`, and `ShadowRuntimeConfig`.
- `app/semantic_plan/shadow/runner.py`
  - Safe runner that catches all model/parse/schema errors and returns structured shadow records.
- `app/semantic_plan/shadow/backends.py`
  - Backend protocol plus `DisabledShadowBackend`, `FixtureShadowBackend`, and optional `ModelShadowBackend` skeleton.
- `app/semantic_plan/shadow/logging.py`
  - JSONL writer and summary collector.
- `app/semantic_plan/shadow/replay.py`
  - Offline replay entrypoint over JSONL records or eval scenario files.
- `tests/semantic_plan/test_shadow_types.py`
  - Contract tests for record shape and serialization.
- `tests/semantic_plan/test_shadow_runner.py`
  - Tests for no-op behavior, error containment, parse/schema validation, and latency fields.
- `tests/semantic_plan/test_shadow_logging.py`
  - Tests for JSONL shadow output.
- `tests/semantic_plan/test_shadow_replay.py`
  - Tests for offline replay summary.
- `docs/semantic_plan_v1_1_shadow_handoff.md`
  - Short operational handoff after implementation.

### Modify

- `.gitignore`
  - Ignore local cloud result archives, extracted checkpoints, and large adapter artifacts.
- Optional later task only:
  - Runtime observer insertion point in the existing query path, guarded behind disabled config. This is not part of the first local implementation unless separately approved.

---

## Task 1: Protect Local Cloud Artifacts

**Files:**
- Modify: `.gitignore`
- Test: no pytest required; verify with `git status --short`.

**Interfaces:**
- Consumes: local cloud result files under `training/semantic_plan/artifacts/cloud_results/`.
- Produces: git ignore coverage for large private artifacts.

- [ ] **Step 1: Add ignore rules**

Append these rules to `.gitignore` if they are not already present:

```gitignore
# Semantic Plan cloud training artifacts
training/semantic_plan/artifacts/cloud_results/
training/semantic_plan/artifacts/runs/**/checkpoint-*/
training/semantic_plan/artifacts/runs/**/exports/adapter/*.safetensors
semantic-plan-sft-*-results.tar.gz
```

- [ ] **Step 2: Verify artifacts are ignored**

Run:

```powershell
git status --short -- training/semantic_plan/artifacts/cloud_results semantic-plan-sft-v1-1-results.tar.gz
```

Expected:

```text
<no output for cloud result archive or extracted cloud result directory>
```

- [ ] **Step 3: Commit ignore rule only**

Run:

```powershell
git add .gitignore
git commit -m "chore: ignore semantic plan cloud artifacts"
```

Do not commit the downloaded adapter archive or extracted files.

---

## Task 2: Define Shadow Data Contracts

**Files:**
- Create: `app/semantic_plan/shadow/__init__.py`
- Create: `app/semantic_plan/shadow/types.py`
- Test: `tests/semantic_plan/test_shadow_types.py`

**Interfaces:**
- Produces:
  - `ShadowRuntimeConfig`
  - `ShadowInferenceResult`
  - `ShadowSemanticPlanRecord`

- [ ] **Step 1: Write failing tests**

Create `tests/semantic_plan/test_shadow_types.py`:

```python
from __future__ import annotations

from app.semantic_plan.shadow.types import (
    ShadowInferenceResult,
    ShadowRuntimeConfig,
    ShadowSemanticPlanRecord,
)


def test_shadow_runtime_config_defaults_to_disabled() -> None:
    cfg = ShadowRuntimeConfig()
    assert cfg.enabled is False
    assert cfg.run_name == "semantic-plan-sft-v1-1"
    assert cfg.fail_closed is True


def test_shadow_record_serializes_valid_result() -> None:
    result = ShadowInferenceResult(
        raw_prediction='{"action":"run_query"}',
        parse_valid=False,
        schema_valid=False,
        semantic_plan=None,
        error="schema validation failed",
        latency_ms=12,
    )
    record = ShadowSemanticPlanRecord.from_result(
        query_id="q-1",
        input="最近7天销售额",
        run_name="semantic-plan-sft-v1-1",
        result=result,
    )
    dumped = record.model_dump()
    assert dumped["query_id"] == "q-1"
    assert dumped["run_name"] == "semantic-plan-sft-v1-1"
    assert dumped["parse_valid"] is False
    assert dumped["schema_valid"] is False
    assert dumped["latency_ms"] == 12
    assert dumped["created_at"]
```

- [ ] **Step 2: Run tests and verify failure**

Run:

```powershell
uv run pytest tests/semantic_plan/test_shadow_types.py -q
```

Expected:

```text
ModuleNotFoundError: No module named 'app.semantic_plan.shadow'
```

- [ ] **Step 3: Implement package exports**

Create `app/semantic_plan/shadow/__init__.py`:

```python
"""Shadow-mode Semantic Plan inference utilities."""

from app.semantic_plan.shadow.types import (
    ShadowInferenceResult,
    ShadowRuntimeConfig,
    ShadowSemanticPlanRecord,
)

__all__ = [
    "ShadowInferenceResult",
    "ShadowRuntimeConfig",
    "ShadowSemanticPlanRecord",
]
```

- [ ] **Step 4: Implement types**

Create `app/semantic_plan/shadow/types.py`:

```python
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field


class ShadowRuntimeConfig(BaseModel):
    enabled: bool = False
    run_name: str = "semantic-plan-sft-v1-1"
    base_model_path: Path | None = None
    adapter_path: Path | None = None
    output_dir: Path = Path("training/semantic_plan/artifacts/shadow")
    max_new_tokens: int = 256
    timeout_ms: int = 3000
    fail_closed: bool = True


class ShadowInferenceResult(BaseModel):
    raw_prediction: str
    parse_valid: bool
    schema_valid: bool
    semantic_plan: dict[str, Any] | None
    error: str | None
    latency_ms: int


class ShadowSemanticPlanRecord(BaseModel):
    query_id: str
    input: str
    run_name: str
    raw_prediction: str
    parse_valid: bool
    schema_valid: bool
    semantic_plan: dict[str, Any] | None
    error: str | None
    latency_ms: int = Field(ge=0)
    created_at: str

    @classmethod
    def from_result(
        cls,
        *,
        query_id: str,
        input: str,
        run_name: str,
        result: ShadowInferenceResult,
    ) -> "ShadowSemanticPlanRecord":
        return cls(
            query_id=query_id,
            input=input,
            run_name=run_name,
            raw_prediction=result.raw_prediction,
            parse_valid=result.parse_valid,
            schema_valid=result.schema_valid,
            semantic_plan=result.semantic_plan,
            error=result.error,
            latency_ms=result.latency_ms,
            created_at=datetime.now(timezone.utc).isoformat(),
        )
```

- [ ] **Step 5: Run tests**

Run:

```powershell
uv run pytest tests/semantic_plan/test_shadow_types.py -q
```

Expected:

```text
2 passed
```

- [ ] **Step 6: Commit**

Run:

```powershell
git add app/semantic_plan/shadow tests/semantic_plan/test_shadow_types.py
git commit -m "feat: add semantic plan shadow data contracts"
```

---

## Task 3: Implement Safe Shadow Backends and Runner

**Files:**
- Create: `app/semantic_plan/shadow/backends.py`
- Create: `app/semantic_plan/shadow/runner.py`
- Test: `tests/semantic_plan/test_shadow_runner.py`

**Interfaces:**
- Consumes:
  - `ShadowRuntimeConfig`
  - `ShadowInferenceResult`
  - `app.semantic_plan.types.SemanticPlan`
- Produces:
  - `ShadowBackend`
  - `DisabledShadowBackend`
  - `FixtureShadowBackend`
  - `SemanticPlanShadowRunner`

- [ ] **Step 1: Write failing tests**

Create `tests/semantic_plan/test_shadow_runner.py`:

```python
from __future__ import annotations

from app.semantic_plan.shadow.backends import DisabledShadowBackend, FixtureShadowBackend
from app.semantic_plan.shadow.runner import SemanticPlanShadowRunner
from app.semantic_plan.shadow.types import ShadowRuntimeConfig


VALID_PLAN = {
    "action": "run_query",
    "intent": "data_query",
    "normalized_query": "最近7天销售额",
    "metrics": ["销售额"],
    "dimensions": [],
    "filters": [],
    "time_range": {"text": "最近7天", "normalized": None, "grain": "day"},
    "comparison": {
        "type": "none",
        "target": None,
        "direction": None,
        "limit": None,
        "text": "",
    },
    "missing_slots": [],
    "retrieval_queries": ["销售额", "最近7天"],
    "risk_flags": [],
    "confidence": 0.9,
    "reason": "fixture",
}


def test_disabled_backend_returns_non_fatal_record() -> None:
    runner = SemanticPlanShadowRunner(
        config=ShadowRuntimeConfig(enabled=False),
        backend=DisabledShadowBackend(),
    )
    record = runner.run(query_id="q-1", input_text="最近7天销售额")
    assert record.parse_valid is False
    assert record.schema_valid is False
    assert record.error == "shadow disabled"


def test_fixture_backend_validates_schema() -> None:
    runner = SemanticPlanShadowRunner(
        config=ShadowRuntimeConfig(enabled=True),
        backend=FixtureShadowBackend(raw_prediction=VALID_PLAN),
    )
    record = runner.run(query_id="q-2", input_text="最近7天销售额")
    assert record.parse_valid is True
    assert record.schema_valid is True
    assert record.semantic_plan is not None
    assert record.semantic_plan["metrics"] == ["销售额"]


def test_runner_contains_backend_exceptions() -> None:
    class BrokenBackend:
        def predict(self, input_text: str) -> str:
            raise RuntimeError("boom")

    runner = SemanticPlanShadowRunner(
        config=ShadowRuntimeConfig(enabled=True),
        backend=BrokenBackend(),
    )
    record = runner.run(query_id="q-3", input_text="最近7天销售额")
    assert record.parse_valid is False
    assert record.schema_valid is False
    assert "boom" in record.error
```

- [ ] **Step 2: Run tests and verify failure**

Run:

```powershell
uv run pytest tests/semantic_plan/test_shadow_runner.py -q
```

Expected:

```text
ModuleNotFoundError or ImportError for runner/backends
```

- [ ] **Step 3: Implement backends**

Create `app/semantic_plan/shadow/backends.py`:

```python
from __future__ import annotations

import json
from typing import Any, Protocol


class ShadowBackend(Protocol):
    def predict(self, input_text: str) -> str:
        """Return raw SemanticPlan model text for an input query."""


class DisabledShadowBackend:
    def predict(self, input_text: str) -> str:
        raise RuntimeError("shadow disabled")


class FixtureShadowBackend:
    def __init__(self, raw_prediction: dict[str, Any] | str) -> None:
        self.raw_prediction = raw_prediction

    def predict(self, input_text: str) -> str:
        if isinstance(self.raw_prediction, str):
            return self.raw_prediction
        return json.dumps(self.raw_prediction, ensure_ascii=False)
```

- [ ] **Step 4: Implement runner**

Create `app/semantic_plan/shadow/runner.py`:

```python
from __future__ import annotations

import json
import time

from app.semantic_plan.shadow.backends import ShadowBackend
from app.semantic_plan.shadow.types import (
    ShadowInferenceResult,
    ShadowRuntimeConfig,
    ShadowSemanticPlanRecord,
)
from app.semantic_plan.types import SemanticPlan


class SemanticPlanShadowRunner:
    def __init__(self, *, config: ShadowRuntimeConfig, backend: ShadowBackend) -> None:
        self.config = config
        self.backend = backend

    def run(self, *, query_id: str, input_text: str) -> ShadowSemanticPlanRecord:
        started = time.perf_counter()
        try:
            if not self.config.enabled:
                raise RuntimeError("shadow disabled")
            raw_prediction = self.backend.predict(input_text)
            parsed = json.loads(raw_prediction)
            plan = SemanticPlan.model_validate(parsed)
            result = ShadowInferenceResult(
                raw_prediction=raw_prediction,
                parse_valid=True,
                schema_valid=True,
                semantic_plan=plan.model_dump(mode="json"),
                error=None,
                latency_ms=self._elapsed_ms(started),
            )
        except json.JSONDecodeError as exc:
            result = ShadowInferenceResult(
                raw_prediction=getattr(exc, "doc", "") or "",
                parse_valid=False,
                schema_valid=False,
                semantic_plan=None,
                error=f"json parse failed: {exc}",
                latency_ms=self._elapsed_ms(started),
            )
        except Exception as exc:
            result = ShadowInferenceResult(
                raw_prediction="",
                parse_valid=False,
                schema_valid=False,
                semantic_plan=None,
                error=str(exc),
                latency_ms=self._elapsed_ms(started),
            )
        return ShadowSemanticPlanRecord.from_result(
            query_id=query_id,
            input=input_text,
            run_name=self.config.run_name,
            result=result,
        )

    @staticmethod
    def _elapsed_ms(started: float) -> int:
        return max(0, int((time.perf_counter() - started) * 1000))
```

- [ ] **Step 5: Run tests**

Run:

```powershell
uv run pytest tests/semantic_plan/test_shadow_runner.py tests/semantic_plan/test_shadow_types.py -q
```

Expected:

```text
5 passed
```

- [ ] **Step 6: Commit**

Run:

```powershell
git add app/semantic_plan/shadow tests/semantic_plan/test_shadow_runner.py tests/semantic_plan/test_shadow_types.py
git commit -m "feat: add safe semantic plan shadow runner"
```

---

## Task 4: Add Shadow Logging

**Files:**
- Create: `app/semantic_plan/shadow/logging.py`
- Test: `tests/semantic_plan/test_shadow_logging.py`

**Interfaces:**
- Consumes:
  - `ShadowSemanticPlanRecord`
- Produces:
  - `append_shadow_record(path: Path, record: ShadowSemanticPlanRecord) -> None`
  - `summarize_shadow_records(records: list[ShadowSemanticPlanRecord]) -> dict`

- [ ] **Step 1: Write failing tests**

Create `tests/semantic_plan/test_shadow_logging.py`:

```python
from __future__ import annotations

import json

from app.semantic_plan.shadow.logging import append_shadow_record, summarize_shadow_records
from app.semantic_plan.shadow.types import ShadowInferenceResult, ShadowSemanticPlanRecord


def make_record(parse_valid: bool, schema_valid: bool) -> ShadowSemanticPlanRecord:
    return ShadowSemanticPlanRecord.from_result(
        query_id="q-1",
        input="最近7天销售额",
        run_name="semantic-plan-sft-v1-1",
        result=ShadowInferenceResult(
            raw_prediction="{}",
            parse_valid=parse_valid,
            schema_valid=schema_valid,
            semantic_plan=None,
            error=None if schema_valid else "failed",
            latency_ms=10,
        ),
    )


def test_append_shadow_record_writes_jsonl(tmp_path) -> None:
    path = tmp_path / "shadow.jsonl"
    append_shadow_record(path, make_record(True, True))
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 1
    assert rows[0]["run_name"] == "semantic-plan-sft-v1-1"


def test_summarize_shadow_records() -> None:
    summary = summarize_shadow_records([
        make_record(True, True),
        make_record(False, False),
    ])
    assert summary["count"] == 2
    assert summary["parse_valid_rate"] == 0.5
    assert summary["schema_valid_rate"] == 0.5
    assert summary["latency_ms"]["max"] == 10
```

- [ ] **Step 2: Run tests and verify failure**

Run:

```powershell
uv run pytest tests/semantic_plan/test_shadow_logging.py -q
```

Expected:

```text
ModuleNotFoundError or ImportError for logging
```

- [ ] **Step 3: Implement logging module**

Create `app/semantic_plan/shadow/logging.py`:

```python
from __future__ import annotations

import json
from pathlib import Path

from app.semantic_plan.shadow.types import ShadowSemanticPlanRecord


def append_shadow_record(path: Path, record: ShadowSemanticPlanRecord) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record.model_dump(), ensure_ascii=False) + "\n")


def summarize_shadow_records(records: list[ShadowSemanticPlanRecord]) -> dict:
    count = len(records)
    if count == 0:
        return {
            "count": 0,
            "parse_valid_rate": 0.0,
            "schema_valid_rate": 0.0,
            "latency_ms": {"min": 0, "max": 0, "avg": 0.0},
        }
    latencies = [record.latency_ms for record in records]
    return {
        "count": count,
        "parse_valid_rate": sum(1 for r in records if r.parse_valid) / count,
        "schema_valid_rate": sum(1 for r in records if r.schema_valid) / count,
        "latency_ms": {
            "min": min(latencies),
            "max": max(latencies),
            "avg": sum(latencies) / count,
        },
    }
```

- [ ] **Step 4: Run tests**

Run:

```powershell
uv run pytest tests/semantic_plan/test_shadow_logging.py -q
```

Expected:

```text
2 passed
```

- [ ] **Step 5: Commit**

Run:

```powershell
git add app/semantic_plan/shadow/logging.py tests/semantic_plan/test_shadow_logging.py
git commit -m "feat: add semantic plan shadow logging"
```

---

## Task 5: Add Offline Replay CLI

**Files:**
- Create: `app/semantic_plan/shadow/replay.py`
- Test: `tests/semantic_plan/test_shadow_replay.py`

**Interfaces:**
- Consumes:
  - input JSONL with `sample_id` and `input`
  - `SemanticPlanShadowRunner`
- Produces:
  - replay JSONL
  - replay summary JSON

- [ ] **Step 1: Write failing tests**

Create `tests/semantic_plan/test_shadow_replay.py`:

```python
from __future__ import annotations

import json

from app.semantic_plan.shadow.backends import FixtureShadowBackend
from app.semantic_plan.shadow.replay import replay_jsonl
from app.semantic_plan.shadow.runner import SemanticPlanShadowRunner
from app.semantic_plan.shadow.types import ShadowRuntimeConfig


VALID_PLAN = {
    "action": "run_query",
    "intent": "data_query",
    "normalized_query": "最近7天销售额",
    "metrics": ["销售额"],
    "dimensions": [],
    "filters": [],
    "time_range": {"text": "最近7天", "normalized": None, "grain": "day"},
    "comparison": {
        "type": "none",
        "target": None,
        "direction": None,
        "limit": None,
        "text": "",
    },
    "missing_slots": [],
    "retrieval_queries": ["销售额", "最近7天"],
    "risk_flags": [],
    "confidence": 0.9,
    "reason": "fixture",
}


def test_replay_jsonl_writes_records_and_summary(tmp_path) -> None:
    input_path = tmp_path / "input.jsonl"
    output_path = tmp_path / "shadow.jsonl"
    summary_path = tmp_path / "summary.json"
    input_path.write_text(
        json.dumps({"sample_id": "s1", "input": "最近7天销售额"}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    runner = SemanticPlanShadowRunner(
        config=ShadowRuntimeConfig(enabled=True),
        backend=FixtureShadowBackend(VALID_PLAN),
    )
    summary = replay_jsonl(
        input_path=input_path,
        output_path=output_path,
        summary_path=summary_path,
        runner=runner,
    )
    assert summary["count"] == 1
    assert summary["schema_valid_rate"] == 1.0
    assert output_path.exists()
    assert summary_path.exists()
```

- [ ] **Step 2: Run tests and verify failure**

Run:

```powershell
uv run pytest tests/semantic_plan/test_shadow_replay.py -q
```

Expected:

```text
ModuleNotFoundError or ImportError for replay
```

- [ ] **Step 3: Implement replay**

Create `app/semantic_plan/shadow/replay.py`:

```python
from __future__ import annotations

import json
from pathlib import Path

from app.semantic_plan.shadow.logging import append_shadow_record, summarize_shadow_records
from app.semantic_plan.shadow.runner import SemanticPlanShadowRunner
from app.semantic_plan.shadow.types import ShadowSemanticPlanRecord


def _load_jsonl(path: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def replay_jsonl(
    *,
    input_path: Path,
    output_path: Path,
    summary_path: Path,
    runner: SemanticPlanShadowRunner,
) -> dict:
    records: list[ShadowSemanticPlanRecord] = []
    if output_path.exists():
        output_path.unlink()
    for index, row in enumerate(_load_jsonl(input_path), start=1):
        query_id = row.get("sample_id") or row.get("id") or f"row-{index}"
        input_text = row["input"]
        record = runner.run(query_id=query_id, input_text=input_text)
        append_shadow_record(output_path, record)
        records.append(record)
    summary = summarize_shadow_records(records)
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return summary
```

- [ ] **Step 4: Run tests**

Run:

```powershell
uv run pytest tests/semantic_plan/test_shadow_replay.py tests/semantic_plan/test_shadow_logging.py tests/semantic_plan/test_shadow_runner.py tests/semantic_plan/test_shadow_types.py -q
```

Expected:

```text
all shadow tests passed
```

- [ ] **Step 5: Commit**

Run:

```powershell
git add app/semantic_plan/shadow/replay.py tests/semantic_plan/test_shadow_replay.py
git commit -m "feat: add semantic plan shadow replay"
```

---

## Task 6: Add Model Backend Skeleton Behind Optional Dependencies

**Files:**
- Modify: `app/semantic_plan/shadow/backends.py`
- Test: `tests/semantic_plan/test_shadow_runner.py`

**Interfaces:**
- Produces:
  - `ModelShadowBackend`

- [ ] **Step 1: Add test for missing optional deps**

Append to `tests/semantic_plan/test_shadow_runner.py`:

```python
def test_model_backend_reports_missing_dependencies_without_import_time_failure() -> None:
    from app.semantic_plan.shadow.backends import ModelShadowBackend

    backend = ModelShadowBackend(
        base_model_path="missing-base",
        adapter_path="missing-adapter",
        max_new_tokens=16,
    )
    try:
        backend.predict("最近7天销售额")
    except RuntimeError as exc:
        assert "shadow model backend unavailable" in str(exc) or "not found" in str(exc)
```

- [ ] **Step 2: Implement skeleton**

Append to `app/semantic_plan/shadow/backends.py`:

```python
class ModelShadowBackend:
    def __init__(
        self,
        *,
        base_model_path: str,
        adapter_path: str,
        max_new_tokens: int = 256,
    ) -> None:
        self.base_model_path = base_model_path
        self.adapter_path = adapter_path
        self.max_new_tokens = max_new_tokens
        self._model = None
        self._tokenizer = None

    def predict(self, input_text: str) -> str:
        raise RuntimeError(
            "shadow model backend unavailable in this implementation phase; "
            "wire Transformers/PEFT only after offline replay contract is stable"
        )
```

This task intentionally does not load PyTorch. The model-backed implementation should be a separate approved plan after replay contracts pass.

- [ ] **Step 3: Run tests**

Run:

```powershell
uv run pytest tests/semantic_plan/test_shadow_runner.py -q
```

Expected:

```text
4 passed
```

- [ ] **Step 4: Commit**

Run:

```powershell
git add app/semantic_plan/shadow/backends.py tests/semantic_plan/test_shadow_runner.py
git commit -m "feat: add semantic plan shadow model backend placeholder"
```

---

## Task 7: Write Handoff and Run Full Verification

**Files:**
- Create: `docs/semantic_plan_v1_1_shadow_handoff.md`

**Interfaces:**
- Consumes:
  - V1.1 cloud results
  - shadow package tests
- Produces:
  - Local handoff summary and verification evidence.

- [ ] **Step 1: Create handoff doc**

Create `docs/semantic_plan_v1_1_shadow_handoff.md`:

```markdown
# Semantic Plan V1.1 Shadow Handoff

## Candidate Adapter

- Run name: semantic-plan-sft-v1-1
- Local archive: training/semantic_plan/artifacts/cloud_results/semantic-plan-sft-v1-1-results.tar.gz
- Local extracted directory: training/semantic_plan/artifacts/cloud_results/semantic-plan-sft-v1-1-results/

## Offline Metrics

| Split | Parse Valid | Schema Valid | Overall |
|---|---:|---:|---:|
| dev_v2 | 0.95 | 0.95 | 0.8478 |
| test_v2 | 0.94 | 0.94 | 0.8280 |

## Known Weak Slices

- risk flag exact accuracy remains low.
- yoy and wow comparison slices need V1.2 hardening.
- single-filter and ambiguity slices need monitoring.
- retrieval_queries field score is lower than overall and must be compared with existing keyword extraction.

## Integration Status

Status: shadow-only candidate.

Not approved for direct runtime decision-making.
```

- [ ] **Step 2: Run focused tests**

Run:

```powershell
uv run pytest tests/semantic_plan/test_shadow_types.py tests/semantic_plan/test_shadow_runner.py tests/semantic_plan/test_shadow_logging.py tests/semantic_plan/test_shadow_replay.py -q
```

Expected:

```text
all shadow tests passed
```

- [ ] **Step 3: Run broader semantic-plan tests**

Run:

```powershell
uv run pytest tests/semantic_plan -q
```

Expected:

```text
passed
```

- [ ] **Step 4: Commit handoff**

Run:

```powershell
git add docs/semantic_plan_v1_1_shadow_handoff.md
git commit -m "docs: add semantic plan v1.1 shadow handoff"
```

---

## Self-Review

Spec coverage:

- Shadow-only runtime boundary is covered in Global Constraints and Tasks 2-5.
- Artifact protection is covered in Task 1.
- Local replay and logging are covered in Tasks 4-5.
- Model-backed inference is deliberately isolated in Task 6 and remains non-operational until separately approved.
- Weak slice monitoring is documented in the spec and handoff.

Placeholder scan:

- No placeholder markers are intentionally left in the plan.
- No task says to add generic validation without exact checks.

Type consistency:

- `ShadowRuntimeConfig`, `ShadowInferenceResult`, and `ShadowSemanticPlanRecord` are defined before use.
- `SemanticPlanShadowRunner` consistently consumes `ShadowBackend` and produces `ShadowSemanticPlanRecord`.
- Replay consumes JSONL rows with `sample_id` and `input`, matching current semantic-plan data shape.

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-07-10-semantic-plan-v1-1-shadow-integration-implementation.md`. Two execution options:

1. Subagent-Driven (recommended) - one fresh subagent per task, review between tasks, lower risk for runtime-boundary work.
2. Inline Execution - execute tasks in this session with checkpoints after each task.

Which approach?
