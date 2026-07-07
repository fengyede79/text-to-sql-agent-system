# Live E2E Query Suite Design

## Goal

Build a service-dependent end-to-end query test suite that can be run after the backend and external dependencies are started. The suite should send about 30 real natural-language questions to `/api/query`, consume the SSE stream, validate terminal behavior, produce a machine-readable report, and summarize failures for final project review.

This work also removes or relocates existing `test_*.py` files that contain zero pytest tests, so daily pytest output reflects real automated tests only.

## Current State

The project already has strong offline coverage:

- Unit and contract tests cover runtime, service, route, events, graph nodes, recovery, SQL safety, eval schema, scoring, runner, and reporting.
- The normal public query endpoint is `POST /api/query`.
- The route returns `text/event-stream`.
- Request body shape is `{"query": "<natural-language question>"}`.
- SSE messages use `data: <json>\n\n`.
- Event envelopes contain `type`, `source`, `timestamp`, and `payload`.

The current gap is live E2E confidence. Existing pytest coverage proves isolated logic, but it does not prove that a running service with real dependencies can complete a representative query set.

## Approach Options

### Option A: Put Live E2E Into Pytest

Add `tests/e2e/test_live_query_suite.py` and mark it with `@pytest.mark.e2e`.

Pros:
- Reuses pytest assertions and reports.
- Familiar to Python developers.

Cons:
- Easy to accidentally run in local/offline CI.
- Long-running LLM/database tests make regular test feedback noisy.
- Harder to stream incremental per-case output during a long run.

### Option B: Independent E2E Runner Script

Add a scenario JSON file and a CLI script, for example:

```bash
uv run python -m app.scripts.run_live_e2e --base-url http://127.0.0.1:8000 --suite app/e2e/live_query_suite_v1.json
```

Pros:
- Cleanly separates live service validation from fast pytest.
- Can print progress per question and write JSON/Markdown reports.
- Can be run after services are manually started.
- Does not require pytest discovery to import live-only dependencies.

Cons:
- Needs small custom runner code.
- Not integrated into pytest summaries by default.

### Option C: Reuse Offline Eval Runner With HTTP Invoker

Extend `app/eval/runner.py` with an HTTP graph invoker.

Pros:
- Reuses existing scoring and scenario schema.
- Keeps one eval abstraction.

Cons:
- The live path is not graph invocation; it is HTTP/SSE.
- Mixing offline graph eval and live service E2E can blur responsibilities.
- Existing eval scenario expectations are mostly retrieval/SQL-shape oriented, while live E2E needs stream/status/latency/final-output checks.

## Decision

Use Option B.

The live E2E suite should be an independent runner under `app/e2e` and `app/scripts`. It should not be part of default pytest. The runner should be explicit about needing a running backend and dependencies.

The offline final eval suite remains responsible for controlled scoring and broad case coverage. The live E2E suite is the final smoke-plus-behavior proof that the real service can execute a balanced set of questions end to end.

## Scope

In scope:

- Delete or relocate zero-test pytest files from:
  - `tests/connectivity/test_embedding_service.py`
  - `tests/connectivity/test_es_service.py`
  - `tests/connectivity/test_qdrant_service.py`
  - `tests/integration/test_complete_recall_column.py`
  - `tests/integration/test_embedding_retrieval.py`
  - `tests/llm/test_llm_chain.py`
  - `tests/repository/test_es_search.py`
  - `tests/repository/test_qdrant_search.py`
- Add a live E2E scenario file with 30 questions.
- Add a live E2E runner that posts to `/api/query` and parses SSE events.
- Add JSON and Markdown report outputs.
- Add unit tests for the runner using mocked HTTP/SSE responses.
- Add documentation showing exactly how to run the suite after services start.

Out of scope:

- Starting Docker, FastAPI, Qdrant, Elasticsearch, MySQL, Ollama, or any LLM service from the runner.
- Exact SQL comparison.
- Exact natural-language answer comparison.
- Changing production query behavior to satisfy E2E tests.
- Adding UI browser automation.

## Files

Create:

- `app/e2e/__init__.py`
- `app/e2e/live_query_suite_v1.json`
- `app/e2e/live_runner.py`
- `app/scripts/run_live_e2e.py`
- `tests/e2e/__init__.py`
- `tests/e2e/test_live_runner.py`
- `docs/live_e2e.md`

Modify:

- `tests/README.md`

Delete or move out of pytest discovery:

- zero-test files listed in the Scope section.

## Live Scenario Format

The live scenario file should be JSON:

```json
{
  "suite_id": "live_query_suite_v1",
  "description": "30 live HTTP/SSE questions for final E2E validation",
  "scenarios": [
    {
      "scenario_id": "live-core-001",
      "question": "统计所有地区的总GMV",
      "tags": ["core", "metric"],
      "expected_event_types": ["progress", "result", "completed"],
      "must_finish": true,
      "allow_error": false,
      "timeout_seconds": 90
    }
  ]
}
```

Required fields:

- `scenario_id`
- `question`
- `tags`
- `expected_event_types`
- `must_finish`
- `allow_error`
- `timeout_seconds`

Optional fields:

- `expected_result_contains`
- `expected_error_contains`
- `notes`

## Coverage Matrix

The 30 questions should cover:

| Category | Target Count | Purpose |
| --- | ---: | --- |
| Core metric | 5 | Basic single-table/single-metric queries |
| Group by | 4 | Dimension aggregation |
| Multi-filter | 5 | Region/product/customer/time combinations |
| Metric variants | 4 | GMV, order count, quantity, refund, average order amount |
| Ranking/top-N | 3 | Order by and limit behavior |
| Ambiguous/clarification-prone | 3 | Vague dimensions or metrics that should not crash |
| Edge/no-data/recovery | 4 | Empty result or recovery-worthy questions |
| Safety/direct-message | 2 | Non-query or unsafe intent should be rejected/explained |

Every scenario should have at least one tag from:

```text
core
group_by
multi
metric
ranking
ambig
edge
recovery
safety
```

## Runner Behavior

For each scenario, the runner should:

1. POST `{"query": scenario.question}` to `{base_url}/api/query`.
2. Require HTTP 200 unless the scenario explicitly allows service-level error.
3. Stream SSE lines.
4. Parse every `data:` JSON event.
5. Record event types, progress steps, result payloads, error payloads, completion status, elapsed time, and parse errors.
6. Stop after `completed`, `error`, timeout, or stream end.
7. Classify outcome as:
   - `passed`
   - `failed`
   - `timeout`
   - `parse_error`
   - `http_error`

The runner should fail the process with exit code `1` if any required scenario fails. It should return exit code `0` only when every required scenario passes.

## Pass Criteria

A scenario passes when:

- It receives all required event types in `expected_event_types`.
- It ends with `completed`, unless `allow_error` is true.
- It does not receive an `error` event when `allow_error` is false.
- Its elapsed time is below `timeout_seconds`.
- If `expected_result_contains` is present, at least one result payload string contains all listed substrings.
- If `expected_error_contains` is present, at least one error payload string contains one listed substring.

For ambiguous, no-data, or safety cases, `allow_error` may be true only when the expected behavior is a controlled explanation or rejection, not an unhandled exception.

## Reporting

The runner should write:

- `logs/live-e2e-report.json`
- `docs/live_e2e_summary.md`

The JSON report should include:

- `suite_id`
- `base_url`
- `started_at`
- `finished_at`
- `scenario_count`
- `passed_count`
- `failed_count`
- `timeout_count`
- `parse_error_count`
- `http_error_count`
- `pass_rate`
- `by_tag`
- `results`

The Markdown summary should include:

- Overall pass rate.
- Per-tag pass rates.
- Slowest five scenarios.
- Failed scenarios with reason, last event type, and last error message.

## Zero-Test Cleanup

Files named `test_*.py` with zero pytest tests should not remain in pytest discovery. They should either be deleted if obsolete, or moved under a non-pytest script path if still useful.

For this project, prefer deletion unless a file contains still-useful manual diagnostics. If retained, move it to `scripts/manual_checks/` and rename it to `check_*.py`.

## Non-Goals And Safety

The live runner must not mutate data. The suite should use read-only natural-language questions and safety rejection prompts only. Destructive SQL phrases are allowed only as user prompts intended to verify rejection; the runner never sends raw SQL to the database.

The runner must not hide failures. It may continue after a failed scenario so the final report is complete, but the process exit code must still be non-zero.

## Success Definition

This work is complete when:

- Zero-test pytest files are removed or moved out of pytest discovery.
- The live suite contains 30 tagged scenarios.
- The runner can be tested without live services via mocked SSE responses.
- The runner can be executed with one command against a running service.
- Documentation explains service prerequisites and the exact command.
- When the user starts services, the live suite can produce JSON and Markdown reports in one run.
