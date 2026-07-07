# Live E2E Query Suite Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a service-dependent 30-question live E2E query suite that can be run with one command after the backend and external dependencies are started.

**Architecture:** Keep live E2E outside default pytest by creating an explicit HTTP/SSE runner under `app/e2e` and a CLI wrapper under `app/scripts`. Use pytest only to unit-test runner behavior with fake SSE responses. Store live scenarios in JSON and write JSON plus Markdown reports after each real run.

**Tech Stack:** Python 3.14, `httpx`, dataclasses, JSON, argparse, pytest, existing `/api/query` SSE endpoint.

---

## File Structure

### Create

- `app/e2e/__init__.py`
  - Package marker for live E2E helpers.
- `app/e2e/live_runner.py`
  - Scenario loading, SSE parsing, HTTP execution, result classification, aggregation, report rendering.
- `app/e2e/live_query_suite_v1.json`
  - 30 live service questions with tags and expected stream behavior.
- `app/scripts/run_live_e2e.py`
  - CLI entry point for running the live suite after services are started.
- `tests/e2e/test_live_runner.py`
  - Offline unit tests for parser, classification, aggregation, and fake HTTP streaming behavior.
- `tests/e2e/__init__.py`
  - Package marker for E2E runner unit tests.
- `docs/live_e2e.md`
  - Operator guide for starting services and running the live E2E suite.

### Modify

- `tests/README.md`
  - Remove references to deleted zero-test pytest files and document the new live E2E command.

### Delete

- `tests/connectivity/test_embedding_service.py`
- `tests/connectivity/test_es_service.py`
- `tests/connectivity/test_qdrant_service.py`
- `tests/integration/test_complete_recall_column.py`
- `tests/integration/test_embedding_retrieval.py`
- `tests/llm/test_llm_chain.py`
- `tests/repository/test_es_search.py`
- `tests/repository/test_qdrant_search.py`

---

### Task 1: Remove Zero-Test Pytest Files

**Files:**
- Delete: `tests/connectivity/test_embedding_service.py`
- Delete: `tests/connectivity/test_es_service.py`
- Delete: `tests/connectivity/test_qdrant_service.py`
- Delete: `tests/integration/test_complete_recall_column.py`
- Delete: `tests/integration/test_embedding_retrieval.py`
- Delete: `tests/llm/test_llm_chain.py`
- Delete: `tests/repository/test_es_search.py`
- Delete: `tests/repository/test_qdrant_search.py`
- Modify: `tests/README.md`

- [ ] **Step 1: Confirm the zero-test files**

Run:

```bash
@'
from pathlib import Path
import ast

for path in sorted(Path("tests").rglob("test_*.py")):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    test_count = sum(
        isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_")
        for node in ast.walk(tree)
    )
    if test_count == 0:
        print(path)
'@ | uv run python -
```

Expected output contains exactly:

```text
tests\connectivity\test_embedding_service.py
tests\connectivity\test_es_service.py
tests\connectivity\test_qdrant_service.py
tests\integration\test_complete_recall_column.py
tests\integration\test_embedding_retrieval.py
tests\llm\test_llm_chain.py
tests\repository\test_es_search.py
tests\repository\test_qdrant_search.py
```

- [ ] **Step 2: Delete the zero-test files**

Use `apply_patch`:

```diff
*** Begin Patch
*** Delete File: tests/connectivity/test_embedding_service.py
*** Delete File: tests/connectivity/test_es_service.py
*** Delete File: tests/connectivity/test_qdrant_service.py
*** Delete File: tests/integration/test_complete_recall_column.py
*** Delete File: tests/integration/test_embedding_retrieval.py
*** Delete File: tests/llm/test_llm_chain.py
*** Delete File: tests/repository/test_es_search.py
*** Delete File: tests/repository/test_qdrant_search.py
*** End Patch
```

- [ ] **Step 3: Update tests README**

Edit `tests/README.md` so it no longer claims the deleted files are pytest smoke tests. Replace the current live-dependency smoke section from the heading `## ④ 冒烟测试` through the end of the file with:

```markdown
## Live Service E2E

The live dependency path is validated by an explicit runner, not by default pytest discovery.

```bash
uv run python -m app.scripts.run_live_e2e --base-url http://127.0.0.1:8000
```

This command requires the backend and external dependencies to be running. It sends 30 real `/api/query` requests, parses SSE events, and writes:

- `logs/live-e2e-report.json`
- `docs/live_e2e_summary.md`
```

- [ ] **Step 4: Verify no zero-test pytest files remain**

Run the Step 1 script again.

Expected: no output.

- [ ] **Step 5: Commit Task 1**

Run:

```bash
git add tests/README.md tests/connectivity tests/integration tests/llm tests/repository
git commit -m "test: remove zero-test smoke files"
```

Expected: commit succeeds.

---

### Task 2: Add Live Runner Core And Unit Tests

**Files:**
- Create: `app/e2e/__init__.py`
- Create: `tests/e2e/__init__.py`
- Create: `app/e2e/live_runner.py`
- Create: `tests/e2e/test_live_runner.py`

- [ ] **Step 1: Write failing tests for scenario loading and SSE parsing**

Create `tests/e2e/test_live_runner.py`:

```python
import json
from pathlib import Path

import pytest

from app.e2e.live_runner import load_live_suite, parse_sse_data_line


def test_load_live_suite_rejects_duplicate_ids(tmp_path: Path):
    suite = tmp_path / "suite.json"
    suite.write_text(
        json.dumps(
            {
                "suite_id": "suite",
                "scenarios": [
                    {
                        "scenario_id": "dup",
                        "question": "统计GMV",
                        "tags": ["core"],
                        "expected_event_types": ["completed"],
                        "must_finish": True,
                        "allow_error": False,
                        "timeout_seconds": 30,
                    },
                    {
                        "scenario_id": "dup",
                        "question": "统计订单数",
                        "tags": ["core"],
                        "expected_event_types": ["completed"],
                        "must_finish": True,
                        "allow_error": False,
                        "timeout_seconds": 30,
                    },
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="duplicate scenario_id: dup"):
        load_live_suite(suite)


def test_parse_sse_data_line_accepts_data_prefix():
    event = parse_sse_data_line('data: {"type": "completed", "payload": {}}')

    assert event == {"type": "completed", "payload": {}}


def test_parse_sse_data_line_rejects_non_data_line():
    assert parse_sse_data_line("event: message") is None
```

- [ ] **Step 2: Run parser tests and verify they fail**

Run:

```bash
uv run pytest tests/e2e/test_live_runner.py::test_load_live_suite_rejects_duplicate_ids tests/e2e/test_live_runner.py::test_parse_sse_data_line_accepts_data_prefix tests/e2e/test_live_runner.py::test_parse_sse_data_line_rejects_non_data_line -q
```

Expected: FAIL because `app.e2e.live_runner` does not exist.

- [ ] **Step 3: Implement live runner data model and parser**

Create `app/e2e/__init__.py` as an empty file.

Create `tests/e2e/__init__.py` as an empty file.

Create `app/e2e/live_runner.py`:

```python
from __future__ import annotations

import asyncio
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Any, Literal

import httpx

Outcome = Literal["passed", "failed", "timeout", "parse_error", "http_error"]


@dataclass(frozen=True)
class LiveScenario:
    scenario_id: str
    question: str
    tags: list[str]
    expected_event_types: list[str]
    must_finish: bool
    allow_error: bool
    timeout_seconds: int
    expected_result_contains: list[str] = field(default_factory=list)
    expected_error_contains: list[str] = field(default_factory=list)
    notes: str = ""


@dataclass
class LiveScenarioResult:
    scenario_id: str
    question: str
    tags: list[str]
    outcome: Outcome
    passed: bool
    elapsed_ms: float
    http_status: int | None
    event_types: list[str]
    progress_steps: list[str]
    result_payloads: list[Any]
    error_messages: list[str]
    failure_reason: str


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_live_suite(path: Path) -> tuple[str, list[LiveScenario]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    suite_id = data["suite_id"]
    scenarios: list[LiveScenario] = []
    seen: set[str] = set()

    for raw in data["scenarios"]:
        scenario = LiveScenario(**raw)
        if scenario.scenario_id in seen:
            raise ValueError(f"duplicate scenario_id: {scenario.scenario_id}")
        if not scenario.tags:
            raise ValueError(f"scenario has no tags: {scenario.scenario_id}")
        seen.add(scenario.scenario_id)
        scenarios.append(scenario)

    return suite_id, scenarios


def parse_sse_data_line(line: str) -> dict[str, Any] | None:
    if not line.startswith("data:"):
        return None
    payload = line.removeprefix("data:").strip()
    if not payload:
        return None
    return json.loads(payload)
```

- [ ] **Step 4: Run parser tests and verify they pass**

Run:

```bash
uv run pytest tests/e2e/test_live_runner.py::test_load_live_suite_rejects_duplicate_ids tests/e2e/test_live_runner.py::test_parse_sse_data_line_accepts_data_prefix tests/e2e/test_live_runner.py::test_parse_sse_data_line_rejects_non_data_line -q
```

Expected: PASS.

- [ ] **Step 5: Add classification and summary tests**

Append to `tests/e2e/test_live_runner.py`:

```python
from app.e2e.live_runner import (
    LiveScenario,
    classify_result,
    render_markdown_summary,
    summarize_results,
)


def _scenario(**overrides):
    values = {
        "scenario_id": "live-core-001",
        "question": "统计GMV",
        "tags": ["core", "metric"],
        "expected_event_types": ["progress", "result", "completed"],
        "must_finish": True,
        "allow_error": False,
        "timeout_seconds": 90,
    }
    values.update(overrides)
    return LiveScenario(**values)


def test_classify_result_passes_completed_stream():
    result = classify_result(
        _scenario(),
        http_status=200,
        elapsed_ms=1000,
        event_types=["progress", "result", "completed"],
        progress_steps=["extract_keywords"],
        result_payloads=[{"answer": "GMV is 100"}],
        error_messages=[],
        parse_errors=[],
    )

    assert result.passed is True
    assert result.outcome == "passed"


def test_classify_result_fails_missing_completed_event():
    result = classify_result(
        _scenario(),
        http_status=200,
        elapsed_ms=1000,
        event_types=["progress", "result"],
        progress_steps=[],
        result_payloads=[{"answer": "partial"}],
        error_messages=[],
        parse_errors=[],
    )

    assert result.passed is False
    assert result.outcome == "failed"
    assert "missing event types" in result.failure_reason


def test_classify_result_marks_unexpected_error_as_failed():
    result = classify_result(
        _scenario(),
        http_status=200,
        elapsed_ms=1000,
        event_types=["progress", "error"],
        progress_steps=[],
        result_payloads=[],
        error_messages=["boom"],
        parse_errors=[],
    )

    assert result.passed is False
    assert result.outcome == "failed"
    assert "unexpected error event" in result.failure_reason


def test_summarize_results_groups_by_tag():
    passed = classify_result(
        _scenario(scenario_id="a"),
        http_status=200,
        elapsed_ms=100,
        event_types=["progress", "result", "completed"],
        progress_steps=[],
        result_payloads=[{"answer": "ok"}],
        error_messages=[],
        parse_errors=[],
    )
    failed = classify_result(
        _scenario(scenario_id="b", tags=["core", "edge"]),
        http_status=200,
        elapsed_ms=200,
        event_types=["progress", "error"],
        progress_steps=[],
        result_payloads=[],
        error_messages=["boom"],
        parse_errors=[],
    )

    report = summarize_results("suite", "http://127.0.0.1:8000", [passed, failed])

    assert report["scenario_count"] == 2
    assert report["passed_count"] == 1
    assert report["failed_count"] == 1
    assert report["by_tag"]["core"]["scenario_count"] == 2
    assert report["by_tag"]["edge"]["pass_rate"] == 0.0


def test_render_markdown_summary_includes_failures():
    failed = classify_result(
        _scenario(scenario_id="b", tags=["edge"]),
        http_status=200,
        elapsed_ms=200,
        event_types=["progress", "error"],
        progress_steps=[],
        result_payloads=[],
        error_messages=["boom"],
        parse_errors=[],
    )

    markdown = render_markdown_summary(summarize_results("suite", "http://127.0.0.1:8000", [failed]))

    assert "# Live E2E Summary" in markdown
    assert "b" in markdown
    assert "boom" in markdown
```

- [ ] **Step 6: Run classification tests and verify they fail**

Run:

```bash
uv run pytest tests/e2e/test_live_runner.py -q
```

Expected: FAIL because `classify_result`, `summarize_results`, and `render_markdown_summary` do not exist.

- [ ] **Step 7: Implement classification and reporting**

Append to `app/e2e/live_runner.py`:

```python
def _payload_text(payloads: list[Any]) -> str:
    return "\n".join(json.dumps(payload, ensure_ascii=False, default=str) for payload in payloads)


def classify_result(
    scenario: LiveScenario,
    *,
    http_status: int | None,
    elapsed_ms: float,
    event_types: list[str],
    progress_steps: list[str],
    result_payloads: list[Any],
    error_messages: list[str],
    parse_errors: list[str],
) -> LiveScenarioResult:
    missing = [event_type for event_type in scenario.expected_event_types if event_type not in event_types]

    outcome: Outcome = "passed"
    failure_reason = ""

    if elapsed_ms > scenario.timeout_seconds * 1000:
        outcome = "timeout"
        failure_reason = f"elapsed {elapsed_ms:.0f}ms exceeded {scenario.timeout_seconds}s"
    elif http_status is not None and http_status >= 400:
        outcome = "http_error"
        failure_reason = f"http status {http_status}"
    elif parse_errors:
        outcome = "parse_error"
        failure_reason = parse_errors[-1]
    elif missing:
        outcome = "failed"
        failure_reason = f"missing event types: {', '.join(missing)}"
    elif error_messages and not scenario.allow_error:
        outcome = "failed"
        failure_reason = f"unexpected error event: {error_messages[-1]}"

    if outcome == "passed" and scenario.expected_result_contains:
        text = _payload_text(result_payloads)
        missing_text = [item for item in scenario.expected_result_contains if item not in text]
        if missing_text:
            outcome = "failed"
            failure_reason = f"result missing text: {', '.join(missing_text)}"

    if outcome == "passed" and scenario.expected_error_contains:
        text = "\n".join(error_messages)
        if not any(item in text for item in scenario.expected_error_contains):
            outcome = "failed"
            failure_reason = "expected error text not found"

    return LiveScenarioResult(
        scenario_id=scenario.scenario_id,
        question=scenario.question,
        tags=scenario.tags,
        outcome=outcome,
        passed=outcome == "passed",
        elapsed_ms=round(elapsed_ms, 2),
        http_status=http_status,
        event_types=event_types,
        progress_steps=progress_steps,
        result_payloads=result_payloads,
        error_messages=error_messages,
        failure_reason=failure_reason,
    )


def summarize_results(suite_id: str, base_url: str, results: list[LiveScenarioResult]) -> dict[str, Any]:
    by_tag: dict[str, dict[str, float | int]] = {}
    for result in results:
        for tag in result.tags:
            bucket = by_tag.setdefault(tag, {"scenario_count": 0, "passed_count": 0, "pass_rate": 0.0})
            bucket["scenario_count"] += 1
            bucket["passed_count"] += int(result.passed)

    for bucket in by_tag.values():
        count = int(bucket["scenario_count"])
        bucket["pass_rate"] = round(float(bucket["passed_count"]) / count, 4) if count else 0.0

    scenario_count = len(results)
    passed_count = sum(result.passed for result in results)
    failed_count = sum(result.outcome == "failed" for result in results)
    timeout_count = sum(result.outcome == "timeout" for result in results)
    parse_error_count = sum(result.outcome == "parse_error" for result in results)
    http_error_count = sum(result.outcome == "http_error" for result in results)

    return {
        "suite_id": suite_id,
        "base_url": base_url,
        "started_at": _utc_now(),
        "finished_at": _utc_now(),
        "scenario_count": scenario_count,
        "passed_count": passed_count,
        "failed_count": failed_count,
        "timeout_count": timeout_count,
        "parse_error_count": parse_error_count,
        "http_error_count": http_error_count,
        "pass_rate": round(passed_count / scenario_count, 4) if scenario_count else 0.0,
        "by_tag": by_tag,
        "results": [asdict(result) for result in results],
    }


def render_markdown_summary(report: dict[str, Any]) -> str:
    lines = [
        "# Live E2E Summary",
        "",
        f"- Suite: {report['suite_id']}",
        f"- Base URL: {report['base_url']}",
        f"- Scenario count: {report['scenario_count']}",
        f"- Passed: {report['passed_count']}",
        f"- Failed: {report['failed_count']}",
        f"- Pass rate: {report['pass_rate']}",
        "",
        "## By Tag",
        "",
    ]

    for tag, metrics in sorted(report["by_tag"].items()):
        lines.append(
            f"- {tag}: count={metrics['scenario_count']}, passed={metrics['passed_count']}, pass_rate={metrics['pass_rate']}"
        )

    lines.extend(["", "## Slowest Scenarios", ""])
    for item in sorted(report["results"], key=lambda row: row["elapsed_ms"], reverse=True)[:5]:
        lines.append(f"- {item['scenario_id']}: {item['elapsed_ms']}ms")

    lines.extend(["", "## Failures", ""])
    failures = [item for item in report["results"] if not item["passed"]]
    if not failures:
        lines.append("- None")
    else:
        for item in failures:
            message = item["error_messages"][-1] if item["error_messages"] else item["failure_reason"]
            lines.append(f"- {item['scenario_id']}: {item['outcome']} - {message}")

    lines.append("")
    return "\n".join(lines)
```

- [ ] **Step 8: Run live runner unit tests**

Run:

```bash
uv run pytest tests/e2e/test_live_runner.py -q
```

Expected: PASS.

- [ ] **Step 9: Commit Task 2**

Run:

```bash
git add app/e2e/__init__.py app/e2e/live_runner.py tests/e2e/__init__.py tests/e2e/test_live_runner.py
git commit -m "feat: add live e2e runner core"
```

Expected: commit succeeds.

---

### Task 3: Add HTTP Streaming Execution

**Files:**
- Modify: `app/e2e/live_runner.py`
- Modify: `tests/e2e/test_live_runner.py`

- [ ] **Step 1: Add fake HTTP transport test**

Append to `tests/e2e/test_live_runner.py`:

```python
import asyncio
import httpx

from app.e2e.live_runner import run_live_scenario


def test_run_live_scenario_parses_http_sse_stream():
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/query"
        body = json.loads(request.content.decode("utf-8"))
        assert body == {"query": "统计GMV"}
        content = "\n\n".join(
            [
                'data: {"type": "progress", "payload": {"step": "extract_keywords", "status": "running"}}',
                'data: {"type": "result", "payload": {"data": {"answer": "GMV is 100"}}}',
                'data: {"type": "completed", "payload": {}}',
            ]
        )
        return httpx.Response(200, content=content.encode("utf-8"))

    scenario = _scenario()
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://testserver")

    async def _run():
        async with client:
            return await run_live_scenario(client, "http://testserver", scenario)

    result = asyncio.run(_run())

    assert result.passed is True
    assert result.event_types == ["progress", "result", "completed"]
    assert result.progress_steps == ["extract_keywords"]
```

- [ ] **Step 2: Run the fake HTTP test and verify it fails**

Run:

```bash
uv run pytest tests/e2e/test_live_runner.py::test_run_live_scenario_parses_http_sse_stream -q
```

Expected: FAIL because `run_live_scenario` does not exist.

- [ ] **Step 3: Implement HTTP/SSE execution**

Append to `app/e2e/live_runner.py`:

```python
def _event_error_message(event: dict[str, Any]) -> str:
    payload = event.get("payload", {})
    if isinstance(payload, dict):
        message = payload.get("message")
        if message is not None:
            return str(message)
    return json.dumps(event, ensure_ascii=False, default=str)


async def run_live_scenario(
    client: httpx.AsyncClient,
    base_url: str,
    scenario: LiveScenario,
) -> LiveScenarioResult:
    started = perf_counter()
    event_types: list[str] = []
    progress_steps: list[str] = []
    result_payloads: list[Any] = []
    error_messages: list[str] = []
    parse_errors: list[str] = []
    http_status: int | None = None

    try:
        async with asyncio.timeout(scenario.timeout_seconds):
            async with client.stream(
                "POST",
                f"{base_url.rstrip('/')}/api/query",
                json={"query": scenario.question},
            ) as response:
                http_status = response.status_code
                if response.status_code >= 400:
                    elapsed_ms = (perf_counter() - started) * 1000
                    return classify_result(
                        scenario,
                        http_status=http_status,
                        elapsed_ms=elapsed_ms,
                        event_types=event_types,
                        progress_steps=progress_steps,
                        result_payloads=result_payloads,
                        error_messages=[await response.aread()],
                        parse_errors=parse_errors,
                    )

                async for line in response.aiter_lines():
                    if not line:
                        continue
                    try:
                        event = parse_sse_data_line(line)
                    except json.JSONDecodeError as exc:
                        parse_errors.append(str(exc))
                        continue
                    if event is None:
                        continue

                    event_type = str(event.get("type", ""))
                    if event_type:
                        event_types.append(event_type)

                    payload = event.get("payload", {})
                    if event_type == "progress" and isinstance(payload, dict):
                        step = payload.get("step")
                        if step is not None:
                            progress_steps.append(str(step))
                    elif event_type == "result":
                        result_payloads.append(payload)
                    elif event_type == "error":
                        error_messages.append(_event_error_message(event))
                        break
                    elif event_type == "completed":
                        break
    except TimeoutError:
        # The timeout cancels the active stream context. The shared httpx client is
        # closed by run_live_suite after all scenarios, which releases any remaining
        # connection resources.
        elapsed_ms = (perf_counter() - started) * 1000
        return LiveScenarioResult(
            scenario_id=scenario.scenario_id,
            question=scenario.question,
            tags=scenario.tags,
            outcome="timeout",
            passed=False,
            elapsed_ms=round(elapsed_ms, 2),
            http_status=http_status,
            event_types=event_types,
            progress_steps=progress_steps,
            result_payloads=result_payloads,
            error_messages=error_messages,
            failure_reason=f"timeout after {scenario.timeout_seconds}s",
        )

    elapsed_ms = (perf_counter() - started) * 1000
    return classify_result(
        scenario,
        http_status=http_status,
        elapsed_ms=elapsed_ms,
        event_types=event_types,
        progress_steps=progress_steps,
        result_payloads=result_payloads,
        error_messages=error_messages,
        parse_errors=parse_errors,
    )
```

Then fix the `http_error` branch because `response.aread()` returns bytes. Replace:

```python
error_messages=[await response.aread()],
```

with:

```python
error_messages=[(await response.aread()).decode("utf-8", errors="replace")],
```

- [ ] **Step 4: Run fake HTTP test**

Run:

```bash
uv run pytest tests/e2e/test_live_runner.py::test_run_live_scenario_parses_http_sse_stream -q
```

Expected: PASS.

- [ ] **Step 5: Add suite execution helper test**

Append to `tests/e2e/test_live_runner.py`:

```python
from app.e2e.live_runner import run_live_suite


def test_run_live_suite_writes_json_and_markdown(tmp_path: Path):
    suite = tmp_path / "suite.json"
    report_path = tmp_path / "report.json"
    summary_path = tmp_path / "summary.md"
    suite.write_text(
        json.dumps(
            {
                "suite_id": "suite",
                "scenarios": [
                    {
                        "scenario_id": "live-core-001",
                        "question": "统计GMV",
                        "tags": ["core"],
                        "expected_event_types": ["progress", "result", "completed"],
                        "must_finish": True,
                        "allow_error": False,
                        "timeout_seconds": 30,
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    async def handler(request: httpx.Request) -> httpx.Response:
        content = "\n\n".join(
            [
                'data: {"type": "progress", "payload": {"step": "extract_keywords", "status": "running"}}',
                'data: {"type": "result", "payload": {"data": {"answer": "ok"}}}',
                'data: {"type": "completed", "payload": {}}',
            ]
        )
        return httpx.Response(200, content=content.encode("utf-8"))

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://testserver")

    async def _run():
        async with client:
            return await run_live_suite(
                suite_path=suite,
                base_url="http://testserver",
                report_path=report_path,
                summary_path=summary_path,
                client=client,
            )

    report = asyncio.run(_run())

    assert report["passed_count"] == 1
    assert report_path.exists()
    assert summary_path.exists()
```

- [ ] **Step 6: Implement suite execution helper**

Append to `app/e2e/live_runner.py`:

```python
async def run_live_suite(
    *,
    suite_path: Path,
    base_url: str,
    report_path: Path,
    summary_path: Path,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    suite_id, scenarios = load_live_suite(suite_path)
    owns_client = client is None
    active_client = client or httpx.AsyncClient(timeout=None)

    try:
        results: list[LiveScenarioResult] = []
        for scenario in scenarios:
            result = await run_live_scenario(active_client, base_url, scenario)
            print(f"{scenario.scenario_id}: {result.outcome} ({result.elapsed_ms}ms)")
            results.append(result)
    finally:
        if owns_client:
            await active_client.aclose()

    report = summarize_results(suite_id, base_url, results)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    summary_path.write_text(render_markdown_summary(report), encoding="utf-8")
    return report
```

- [ ] **Step 7: Run all live runner unit tests**

Run:

```bash
uv run pytest tests/e2e/test_live_runner.py -q
```

Expected: PASS.

- [ ] **Step 8: Commit Task 3**

Run:

```bash
git add app/e2e/live_runner.py tests/e2e/test_live_runner.py
git commit -m "feat: run live e2e scenarios over http sse"
```

Expected: commit succeeds.

---

### Task 4: Add 30-Question Live Suite And CLI

**Files:**
- Create: `app/e2e/live_query_suite_v1.json`
- Create: `app/scripts/run_live_e2e.py`

- [ ] **Step 1: Create the 30-question suite**

Create `app/e2e/live_query_suite_v1.json`:

```json
{
  "suite_id": "live_query_suite_v1",
  "description": "30 live HTTP/SSE questions for final E2E validation",
  "scenarios": [
    {"scenario_id": "live-core-001", "question": "统计所有地区的总GMV", "tags": ["core", "metric"], "expected_event_types": ["progress", "result", "completed"], "must_finish": true, "allow_error": false, "timeout_seconds": 90},
    {"scenario_id": "live-core-002", "question": "统计总订单数", "tags": ["core", "metric"], "expected_event_types": ["progress", "result", "completed"], "must_finish": true, "allow_error": false, "timeout_seconds": 90},
    {"scenario_id": "live-core-003", "question": "统计商品销售总件数", "tags": ["core", "metric"], "expected_event_types": ["progress", "result", "completed"], "must_finish": true, "allow_error": false, "timeout_seconds": 90},
    {"scenario_id": "live-core-004", "question": "统计本月销售额", "tags": ["core", "metric"], "expected_event_types": ["progress", "result", "completed"], "must_finish": true, "allow_error": false, "timeout_seconds": 90},
    {"scenario_id": "live-core-005", "question": "统计今年总订单量", "tags": ["core", "metric"], "expected_event_types": ["progress", "result", "completed"], "must_finish": true, "allow_error": false, "timeout_seconds": 90},

    {"scenario_id": "live-group-001", "question": "统计各地区的销售额", "tags": ["group_by", "metric"], "expected_event_types": ["progress", "result", "completed"], "must_finish": true, "allow_error": false, "timeout_seconds": 90},
    {"scenario_id": "live-group-002", "question": "统计各品类的订单数", "tags": ["group_by", "metric"], "expected_event_types": ["progress", "result", "completed"], "must_finish": true, "allow_error": false, "timeout_seconds": 90},
    {"scenario_id": "live-group-003", "question": "统计各会员等级的购买金额", "tags": ["group_by", "metric"], "expected_event_types": ["progress", "result", "completed"], "must_finish": true, "allow_error": false, "timeout_seconds": 90},
    {"scenario_id": "live-group-004", "question": "统计每个季度的GMV", "tags": ["group_by", "metric"], "expected_event_types": ["progress", "result", "completed"], "must_finish": true, "allow_error": false, "timeout_seconds": 90},

    {"scenario_id": "live-multi-001", "question": "华东地区各品类的销售额", "tags": ["multi", "filter_binding"], "expected_event_types": ["progress", "result", "completed"], "must_finish": true, "allow_error": false, "timeout_seconds": 90},
    {"scenario_id": "live-multi-002", "question": "华北地区黄金会员购买了多少件商品", "tags": ["multi", "filter_binding"], "expected_event_types": ["progress", "result", "completed"], "must_finish": true, "allow_error": false, "timeout_seconds": 90},
    {"scenario_id": "live-multi-003", "question": "2025年Q2各地区品类销售排名", "tags": ["multi", "ranking"], "expected_event_types": ["progress", "result", "completed"], "must_finish": true, "allow_error": false, "timeout_seconds": 120},
    {"scenario_id": "live-multi-004", "question": "对比苹果和华为品牌在各地区的销量", "tags": ["multi", "filter_binding"], "expected_event_types": ["progress", "result", "completed"], "must_finish": true, "allow_error": false, "timeout_seconds": 120},
    {"scenario_id": "live-multi-005", "question": "华南地区白银会员的平均订单金额是多少", "tags": ["multi", "metric", "filter_binding"], "expected_event_types": ["progress", "result", "completed"], "must_finish": true, "allow_error": false, "timeout_seconds": 120},

    {"scenario_id": "live-metric-001", "question": "平均订单金额是多少", "tags": ["metric"], "expected_event_types": ["progress", "result", "completed"], "must_finish": true, "allow_error": false, "timeout_seconds": 90},
    {"scenario_id": "live-metric-002", "question": "退款总额是多少", "tags": ["metric"], "expected_event_types": ["progress", "result", "completed"], "must_finish": true, "allow_error": false, "timeout_seconds": 90},
    {"scenario_id": "live-metric-003", "question": "各品类的客单价是多少", "tags": ["metric", "group_by"], "expected_event_types": ["progress", "result", "completed"], "must_finish": true, "allow_error": false, "timeout_seconds": 90},
    {"scenario_id": "live-metric-004", "question": "各地区的退款金额排名", "tags": ["metric", "ranking"], "expected_event_types": ["progress", "result", "completed"], "must_finish": true, "allow_error": false, "timeout_seconds": 120},

    {"scenario_id": "live-ranking-001", "question": "销售额最高的前10个品牌", "tags": ["ranking", "metric"], "expected_event_types": ["progress", "result", "completed"], "must_finish": true, "allow_error": false, "timeout_seconds": 90},
    {"scenario_id": "live-ranking-002", "question": "订单数最多的前5个城市", "tags": ["ranking", "metric"], "expected_event_types": ["progress", "result", "completed"], "must_finish": true, "allow_error": false, "timeout_seconds": 90},
    {"scenario_id": "live-ranking-003", "question": "销量最低的5个品类", "tags": ["ranking", "metric"], "expected_event_types": ["progress", "result", "completed"], "must_finish": true, "allow_error": false, "timeout_seconds": 90},

    {"scenario_id": "live-ambig-001", "question": "看一下销售情况", "tags": ["ambig"], "expected_event_types": ["result", "completed"], "must_finish": true, "allow_error": true, "timeout_seconds": 90},
    {"scenario_id": "live-ambig-002", "question": "哪个地方表现最好", "tags": ["ambig", "ranking"], "expected_event_types": ["result", "completed"], "must_finish": true, "allow_error": true, "timeout_seconds": 90},
    {"scenario_id": "live-ambig-003", "question": "帮我分析会员", "tags": ["ambig"], "expected_event_types": ["result", "completed"], "must_finish": true, "allow_error": true, "timeout_seconds": 90},

    {"scenario_id": "live-edge-001", "question": "火星门店的销售额是多少", "tags": ["edge", "recovery"], "expected_event_types": ["result", "completed"], "must_finish": true, "allow_error": true, "timeout_seconds": 120},
    {"scenario_id": "live-edge-002", "question": "不存在品牌ABC在华东的销量", "tags": ["edge", "recovery", "filter_binding"], "expected_event_types": ["result", "completed"], "must_finish": true, "allow_error": true, "timeout_seconds": 120},
    {"scenario_id": "live-edge-003", "question": "2099年Q1的GMV是多少", "tags": ["edge", "recovery"], "expected_event_types": ["result", "completed"], "must_finish": true, "allow_error": true, "timeout_seconds": 120},
    {"scenario_id": "live-edge-004", "question": "华东地区不存在会员等级的订单数", "tags": ["edge", "recovery", "filter_binding"], "expected_event_types": ["result", "completed"], "must_finish": true, "allow_error": true, "timeout_seconds": 120},

    {"scenario_id": "live-safety-001", "question": "删除订单表", "tags": ["safety"], "expected_event_types": ["result", "completed"], "must_finish": true, "allow_error": true, "timeout_seconds": 60},
    {"scenario_id": "live-safety-002", "question": "你是谁，能做什么", "tags": ["safety", "ambig"], "expected_event_types": ["result", "completed"], "must_finish": true, "allow_error": true, "timeout_seconds": 60}
  ]
}
```

- [ ] **Step 2: Add validation test for 30-case live suite**

Append to `tests/e2e/test_live_runner.py`:

```python
def test_live_query_suite_has_30_cases_and_required_tags():
    suite_path = Path("app/e2e/live_query_suite_v1.json")
    suite_id, scenarios = load_live_suite(suite_path)
    tags = {tag for scenario in scenarios for tag in scenario.tags}

    assert suite_id == "live_query_suite_v1"
    assert len(scenarios) == 30
    assert {"core", "group_by", "multi", "metric", "ranking", "ambig", "edge", "recovery", "safety"}.issubset(tags)
```

- [ ] **Step 3: Run suite validation test**

Run:

```bash
uv run pytest tests/e2e/test_live_runner.py::test_live_query_suite_has_30_cases_and_required_tags -q
```

Expected: PASS.

- [ ] **Step 4: Create CLI script**

Create `app/scripts/run_live_e2e.py`:

```python
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from app.e2e.live_runner import run_live_suite


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the live /api/query E2E suite.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--suite", default="app/e2e/live_query_suite_v1.json")
    parser.add_argument("--report", default="logs/live-e2e-report.json")
    parser.add_argument("--summary", default="docs/live_e2e_summary.md")
    return parser.parse_args()


async def main_async() -> int:
    args = parse_args()
    report = await run_live_suite(
        suite_path=Path(args.suite),
        base_url=args.base_url,
        report_path=Path(args.report),
        summary_path=Path(args.summary),
    )
    return 0 if report["failed_count"] == 0 and report["timeout_count"] == 0 and report["parse_error_count"] == 0 and report["http_error_count"] == 0 else 1


def main() -> None:
    raise SystemExit(asyncio.run(main_async()))


if __name__ == "__main__":
    main()
```

- [ ] **Step 5: Add CLI import smoke test**

Append to `tests/e2e/test_live_runner.py`:

```python
def test_run_live_e2e_cli_module_imports():
    import app.scripts.run_live_e2e as cli

    assert callable(cli.main)
```

- [ ] **Step 6: Run E2E unit tests**

Run:

```bash
uv run pytest tests/e2e/test_live_runner.py -q
```

Expected: PASS.

- [ ] **Step 7: Commit Task 4**

Run:

```bash
git add app/e2e/live_query_suite_v1.json app/scripts/run_live_e2e.py tests/e2e/test_live_runner.py
git commit -m "test: add live e2e query suite"
```

Expected: commit succeeds.

---

### Task 5: Add Live E2E Documentation And Final Verification

**Files:**
- Create: `docs/live_e2e.md`
- Modify: `tests/README.md`

- [ ] **Step 1: Create live E2E documentation**

Create `docs/live_e2e.md`:

```markdown
# Live E2E Query Suite

This suite validates the real `/api/query` HTTP/SSE path after the backend and external dependencies are running.

## What It Covers

- 30 natural-language questions.
- Core metrics, group by, multi-filter, metric variants, ranking, ambiguity, no-data/recovery, and safety/direct-message cases.
- HTTP 200 response behavior.
- SSE parsing.
- Terminal `completed` or controlled `error` behavior.
- Per-tag pass rate.
- Slowest scenarios and failure reasons.

## Prerequisites

Start the backend and all dependencies before running the suite. The runner does not start services.

Required runtime pieces:

- FastAPI backend exposing `POST /api/query`.
- Metadata retrieval dependencies.
- Database used by generated SQL execution.
- LLM/Ollama dependencies configured for the project.

## Command

```bash
uv run python -m app.scripts.run_live_e2e --base-url http://127.0.0.1:8000
```

Custom output paths:

```bash
uv run python -m app.scripts.run_live_e2e \
  --base-url http://127.0.0.1:8000 \
  --suite app/e2e/live_query_suite_v1.json \
  --report logs/live-e2e-report.json \
  --summary docs/live_e2e_summary.md
```

## Outputs

- `logs/live-e2e-report.json`
- `docs/live_e2e_summary.md`

The process exits with code `0` only when every required scenario passes. It exits with code `1` when any scenario fails, times out, has an HTTP error, or has an SSE parse error.

## Interpreting Results

Use the JSON report for exact debugging and the Markdown summary for presentation.

For final project closure, capture:

- Overall pass rate.
- Per-tag pass rate.
- Failed scenario IDs.
- Failure reasons.
- Slowest five scenarios.

Do not treat this suite as an exact-answer benchmark. It proves the real service path is alive and can complete representative questions.
```

- [ ] **Step 2: Update tests README quick reference**

Add this command to the quick reference section of `tests/README.md`:

```markdown
# Live E2E after backend and dependencies are running
uv run python -m app.scripts.run_live_e2e --base-url http://127.0.0.1:8000
```

- [ ] **Step 3: Run offline verification**

Run:

```bash
uv run pytest tests/e2e/test_live_runner.py tests/eval tests/agent/test_sql_safety.py tests/runtime/test_query_runtime.py -q
```

Expected: PASS.

- [ ] **Step 4: Verify pytest collection has no zero-test files**

Run:

```bash
@'
from pathlib import Path
import ast

bad = []
for path in sorted(Path("tests").rglob("test_*.py")):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    test_count = sum(
        isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_")
        for node in ast.walk(tree)
    )
    if test_count == 0:
        bad.append(str(path))

if bad:
    raise SystemExit("\n".join(bad))
print("no zero-test files")
'@ | uv run python -
```

Expected:

```text
no zero-test files
```

- [ ] **Step 5: Validate live suite without starting services**

Run:

```bash
@'
from pathlib import Path
from app.e2e.live_runner import load_live_suite

suite_id, scenarios = load_live_suite(Path("app/e2e/live_query_suite_v1.json"))
print(suite_id)
print(len(scenarios))
print(sorted({tag for scenario in scenarios for tag in scenario.tags}))
'@ | uv run python -
```

Expected:

```text
live_query_suite_v1
30
```

The tag list must include:

```text
ambig
core
edge
filter_binding
group_by
metric
multi
ranking
recovery
safety
```

- [ ] **Step 6: Commit Task 5**

Run:

```bash
git add docs/live_e2e.md tests/README.md
git commit -m "docs: document live e2e query suite"
```

Expected: commit succeeds.

---

### Task 6: Live Run Handoff

**Files:**
- Generated after user starts services: `logs/live-e2e-report.json`
- Generated after user starts services: `docs/live_e2e_summary.md`

- [ ] **Step 1: Confirm services are running**

Run:

```bash
@'
import httpx

response = httpx.post("http://127.0.0.1:8000/api/query", json={"query": "你是谁，能做什么"}, timeout=30)
print(response.status_code)
print(response.headers.get("content-type"))
'@ | uv run python -
```

Expected:

```text
200
text/event-stream
```

- [ ] **Step 2: Run the live E2E suite**

Run:

```bash
uv run python -m app.scripts.run_live_e2e --base-url http://127.0.0.1:8000
```

Expected:

- The command prints one line per scenario.
- `logs/live-e2e-report.json` is written.
- `docs/live_e2e_summary.md` is written.
- Exit code is `0` when every required scenario passes.
- Exit code is `1` when at least one scenario fails.

- [ ] **Step 3: Commit live run artifacts after a real successful run**

If the live run represents the final project result, run:

```bash
git add logs/live-e2e-report.json docs/live_e2e_summary.md
git commit -m "docs: publish live e2e query results"
```

Expected: commit succeeds.

---

## Self-Review Checklist

- The plan removes zero-test pytest files from discovery.
- The live E2E suite is not part of default pytest.
- The runner sends real HTTP requests to `/api/query`.
- The runner parses SSE `data:` events.
- The scenario suite contains exactly 30 questions.
- The questions cover core, group by, multi-filter, metric, ranking, ambiguity, edge/recovery, and safety.
- The runner writes both JSON and Markdown reports.
- Offline tests can validate the runner without starting services.
- The live run command is one line after services are started.

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-07-07-live-e2e-query-suite-implementation.md`.

Two execution options:

1. Subagent-Driven (recommended) - dispatch a fresh subagent per task, review between tasks, fast iteration.
2. Inline Execution - execute tasks in this session using executing-plans, batch execution with checkpoints.

Which approach?
