# Query Preflight Decision Layer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a conservative preflight decision layer before graph execution so obvious vague, conversational, or unsupported inputs can receive polite non-graph responses while normal data queries continue through the existing workflow unchanged.

**Architecture:** Keep `/api/query`, `QueryService`, the event envelope, and the LangGraph graph unchanged. Add a small runtime-local decider interface in `app/runtime/query_preflight.py`, inject it into `QueryRuntime`, and let `QueryRuntime.stream()` either run the current graph or emit a `result` plus `completed` event for preflight early exits.

**Tech Stack:** Python 3.14, TypedDict, Protocol, pytest, existing SSE event envelope helpers

---

## File Structure

### Create

- `app/runtime/query_preflight.py`
  - Owns preflight action and intent types, the decision payload, the decider protocol, and the first deterministic rule-based decider.
- `tests/runtime/test_query_preflight.py`
  - Locks the rule policy for empty, greeting, vague, unsupported, and normal business inputs.

### Modify

- `app/runtime/query_runtime.py`
  - Accepts an optional preflight decider, evaluates it before resolving the graph runner, emits early-exit result events, and logs the preflight decision.
- `app/runtime/__init__.py`
  - Exposes the preflight types lazily only if needed by tests or callers.
- `tests/runtime/test_query_runtime.py`
  - Adds injected-decider runtime tests for `run_query`, `ask_clarification`, and `direct_message` behavior.

### Do Not Modify

- `app/agent/graph.py`
- `app/services/query_service.py`
- `app/api/routers/query_router.py`
- `app/events/query_events.py`
- frontend event protocol files

The point of this phase is to protect the stable graph and transport boundary.

---

## Task 1: Add The Preflight Decision Contract And Rule Policy

**Files:**
- Create: `tests/runtime/test_query_preflight.py`
- Create: `app/runtime/query_preflight.py`

- [ ] **Step 1: Write the failing preflight policy tests**

Create `tests/runtime/test_query_preflight.py` with:

```python
from app.runtime.query_preflight import RuleBasedQueryPreflightDecider


def test_preflight_asks_clarification_for_empty_input():
    decision = RuleBasedQueryPreflightDecider().decide("   ")

    assert decision["action"] == "ask_clarification"
    assert decision["intent"] == "ambiguous_data_query"
    assert decision["reason"] == "empty_query"
    assert decision["message"] is not None
    assert decision["clarification_questions"]


def test_preflight_direct_message_for_greeting():
    decision = RuleBasedQueryPreflightDecider().decide("你好")

    assert decision["action"] == "direct_message"
    assert decision["intent"] == "chitchat"
    assert decision["reason"] == "chitchat"
    assert "经营数据查询" in (decision["message"] or "")
    assert decision["clarification_questions"] == []


def test_preflight_asks_clarification_for_short_vague_query():
    decision = RuleBasedQueryPreflightDecider().decide("看一下")

    assert decision["action"] == "ask_clarification"
    assert decision["intent"] == "ambiguous_data_query"
    assert decision["reason"] == "query_too_short_or_underspecified"
    assert "指标" in (decision["message"] or "")


def test_preflight_direct_message_for_clear_non_data_request():
    decision = RuleBasedQueryPreflightDecider().decide("帮我写一首诗")

    assert decision["action"] == "direct_message"
    assert decision["intent"] == "unsupported"
    assert decision["reason"] == "non_data_query"


def test_preflight_runs_normal_business_query():
    decision = RuleBasedQueryPreflightDecider().decide("最近7天各门店销售额是多少")

    assert decision["action"] == "run_query"
    assert decision["intent"] == "data_query"
    assert decision["message"] is None
    assert decision["clarification_questions"] == []
    assert decision["normalized_query"] == "最近7天各门店销售额是多少"
```

- [ ] **Step 2: Run the preflight policy tests to verify they fail**

Run:

```bash
uv run pytest tests/runtime/test_query_preflight.py -q
```

Expected: FAIL with `ModuleNotFoundError: No module named 'app.runtime.query_preflight'`.

- [ ] **Step 3: Implement the preflight module**

Create `app/runtime/query_preflight.py` with:

```python
from __future__ import annotations

from typing import Literal, Protocol, TypedDict


QueryPreflightAction = Literal["run_query", "ask_clarification", "direct_message"]
QueryPreflightIntent = Literal[
    "data_query",
    "ambiguous_data_query",
    "guidance",
    "unsupported",
    "chitchat",
]


class QueryPreflightDecision(TypedDict):
    action: QueryPreflightAction
    intent: QueryPreflightIntent
    confidence: float
    message: str | None
    clarification_questions: list[str]
    normalized_query: str
    reason: str


class QueryPreflightDecider(Protocol):
    def decide(self, query: str) -> QueryPreflightDecision: ...


class RuleBasedQueryPreflightDecider:
    """Conservative front-door policy for obvious non-graph cases."""

    _GREETINGS = {
        "hi",
        "hello",
        "hey",
        "你好",
        "您好",
        "早上好",
        "下午好",
        "晚上好",
        "谢谢",
        "谢了",
        "thanks",
        "thank you",
        "拜拜",
        "再见",
    }
    _VAGUE_QUERIES = {
        "看一下",
        "查一下",
        "分析一下",
        "帮我看看",
        "看看",
        "查查",
        "分析",
        "take a look",
        "check it",
        "analyze it",
    }
    _NON_DATA_MARKERS = {
        "写一首诗",
        "讲个笑话",
        "写代码",
        "生成图片",
        "翻译",
        "天气",
        "新闻",
        "poem",
        "joke",
        "weather",
        "translate",
    }

    def decide(self, query: str) -> QueryPreflightDecision:
        normalized_query = " ".join(query.strip().split())
        lowered = normalized_query.lower()

        if not normalized_query:
            return self._clarification(
                normalized_query=normalized_query,
                reason="empty_query",
                confidence=1.0,
            )

        if lowered in self._GREETINGS:
            return self._direct_message(
                normalized_query=normalized_query,
                intent="chitchat",
                reason="chitchat",
                confidence=0.95,
            )

        if lowered in self._VAGUE_QUERIES:
            return self._clarification(
                normalized_query=normalized_query,
                reason="query_too_short_or_underspecified",
                confidence=0.9,
            )

        if any(marker in lowered for marker in self._NON_DATA_MARKERS):
            return self._direct_message(
                normalized_query=normalized_query,
                intent="unsupported",
                reason="non_data_query",
                confidence=0.85,
            )

        return QueryPreflightDecision(
            action="run_query",
            intent="data_query",
            confidence=0.6,
            message=None,
            clarification_questions=[],
            normalized_query=normalized_query,
            reason="default_allow",
        )

    @staticmethod
    def _clarification(
        *,
        normalized_query: str,
        reason: str,
        confidence: float,
    ) -> QueryPreflightDecision:
        return QueryPreflightDecision(
            action="ask_clarification",
            intent="ambiguous_data_query",
            confidence=confidence,
            message="可以的。为了查得更准一点，请补充你想看的指标、时间范围和分析维度。",
            clarification_questions=[
                "想看哪个指标？",
                "时间范围是什么？",
                "需要按哪个维度查看？",
            ],
            normalized_query=normalized_query,
            reason=reason,
        )

    @staticmethod
    def _direct_message(
        *,
        normalized_query: str,
        intent: Literal["unsupported", "chitchat"],
        reason: str,
        confidence: float,
    ) -> QueryPreflightDecision:
        return QueryPreflightDecision(
            action="direct_message",
            intent=intent,
            confidence=confidence,
            message="我主要可以帮你做经营数据查询。你可以问：最近7天各门店销售额是多少？",
            clarification_questions=[],
            normalized_query=normalized_query,
            reason=reason,
        )
```

- [ ] **Step 4: Run the preflight policy tests**

Run:

```bash
uv run pytest tests/runtime/test_query_preflight.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit the preflight policy contract**

```bash
git add app/runtime/query_preflight.py tests/runtime/test_query_preflight.py
git commit -m "feat: add query preflight policy"
```

---

## Task 2: Inject Preflight Into QueryRuntime Without Changing Graph Behavior

**Files:**
- Modify: `app/runtime/query_runtime.py`
- Modify: `tests/runtime/test_query_runtime.py`

- [ ] **Step 1: Write the failing runtime pass-through test**

Append to `tests/runtime/test_query_runtime.py`:

```python
class FakePreflightDecider:
    def __init__(self, decision):
        self.decision = decision
        self.calls = []

    def decide(self, query: str):
        self.calls.append(query)
        return self.decision


def test_query_runtime_preflight_run_query_preserves_graph_execution():
    fake_runner = FakeGraphRunner(
        chunks=[{"type": "progress", "step": "extract_keywords", "status": "running"}]
    )
    preflight_decider = FakePreflightDecider(
        {
            "action": "run_query",
            "intent": "data_query",
            "confidence": 0.6,
            "message": None,
            "clarification_questions": [],
            "normalized_query": "sales by region",
            "reason": "default_allow",
        }
    )
    runtime = QueryRuntime(
        meta_mysql_repository=object(),
        embedding_client=object(),
        dw_mysql_repository=object(),
        column_qdrant_repository=object(),
        metric_qdrant_repository=object(),
        value_es_repository=object(),
        graph_runner=fake_runner,
        preflight_decider=preflight_decider,
    )

    async def collect():
        return [chunk async for chunk in runtime.stream("sales by region")]

    chunks = asyncio.run(collect())

    assert preflight_decider.calls == ["sales by region"]
    assert len(fake_runner.calls) == 1
    assert chunks[0]["type"] == "progress"
    assert chunks[-1]["type"] == "completed"
```

- [ ] **Step 2: Run the pass-through test to verify it fails**

Run:

```bash
uv run pytest tests/runtime/test_query_runtime.py::test_query_runtime_preflight_run_query_preserves_graph_execution -q
```

Expected: FAIL with `TypeError: QueryRuntime.__init__() got an unexpected keyword argument 'preflight_decider'`.

- [ ] **Step 3: Add preflight injection to `QueryRuntime`**

Modify imports in `app/runtime/query_runtime.py`:

```python
from app.runtime.query_preflight import (
    QueryPreflightDecider,
    RuleBasedQueryPreflightDecider,
)
```

Modify `QueryRuntime.__init__` signature:

```python
        graph_runner: GraphRunner | None = None,
        preflight_decider: QueryPreflightDecider | None = None,
    ) -> None:
```

Set the field inside `__init__`:

```python
        self.preflight_decider = preflight_decider or RuleBasedQueryPreflightDecider()
```

Do not change the existing graph execution branch yet except to call the decider near the start of `stream()`:

```python
        preflight_decision = self.preflight_decider.decide(query)
        preflight_record = build_query_lifecycle_record(
            layer="runtime",
            action="query_preflight_decision",
            query_text=query,
            status="ok",
        )
        preflight_record.update(
            {
                "preflight_action": preflight_decision["action"],
                "preflight_intent": preflight_decision["intent"],
                "preflight_confidence": preflight_decision["confidence"],
                "preflight_reason": preflight_decision["reason"],
            }
        )
        logger.bind(
            **preflight_record
        ).info("query preflight decision")
```

Leave early-exit behavior for Task 3.

- [ ] **Step 4: Run the pass-through test**

Run:

```bash
uv run pytest tests/runtime/test_query_runtime.py::test_query_runtime_preflight_run_query_preserves_graph_execution -q
```

Expected: PASS.

- [ ] **Step 5: Run existing runtime tests**

Run:

```bash
uv run pytest tests/runtime/test_query_runtime.py -q
```

Expected: PASS. If the logging test fails because it now observes one extra `query_preflight_decision` bind call, update that test to assert the new preflight log between `query_runtime_started` and `query_runtime_event_emitted`.

- [ ] **Step 6: Commit runtime preflight injection**

```bash
git add app/runtime/query_runtime.py tests/runtime/test_query_runtime.py
git commit -m "feat: inject query preflight into runtime"
```

---

## Task 3: Emit Clarification Early-Exit Events

**Files:**
- Modify: `app/runtime/query_runtime.py`
- Modify: `tests/runtime/test_query_runtime.py`

- [ ] **Step 1: Write the failing clarification early-exit test**

Append to `tests/runtime/test_query_runtime.py`:

```python
def test_query_runtime_preflight_clarification_skips_graph_and_completes():
    fake_runner = FakeGraphRunner(
        chunks=[{"type": "progress", "step": "should_not_run", "status": "running"}]
    )
    preflight_decider = FakePreflightDecider(
        {
            "action": "ask_clarification",
            "intent": "ambiguous_data_query",
            "confidence": 0.9,
            "message": "可以的。为了查得更准一点，请补充你想看的指标、时间范围和分析维度。",
            "clarification_questions": [
                "想看哪个指标？",
                "时间范围是什么？",
                "需要按哪个维度查看？",
            ],
            "normalized_query": "看一下",
            "reason": "query_too_short_or_underspecified",
        }
    )
    runtime = QueryRuntime(
        meta_mysql_repository=object(),
        embedding_client=object(),
        dw_mysql_repository=object(),
        column_qdrant_repository=object(),
        metric_qdrant_repository=object(),
        value_es_repository=object(),
        graph_runner=fake_runner,
        preflight_decider=preflight_decider,
    )

    async def collect():
        return [chunk async for chunk in runtime.stream("看一下")]

    chunks = asyncio.run(collect())

    assert fake_runner.calls == []
    assert [chunk["type"] for chunk in chunks] == ["result", "completed"]
    assert chunks[0]["payload"]["data"] == {
        "kind": "clarification",
        "message": "可以的。为了查得更准一点，请补充你想看的指标、时间范围和分析维度。",
        "questions": [
            "想看哪个指标？",
            "时间范围是什么？",
            "需要按哪个维度查看？",
        ],
        "reason": "query_too_short_or_underspecified",
    }
```

- [ ] **Step 2: Run the clarification test to verify it fails**

Run:

```bash
uv run pytest tests/runtime/test_query_runtime.py::test_query_runtime_preflight_clarification_skips_graph_and_completes -q
```

Expected: FAIL because `ask_clarification` still enters the graph.

- [ ] **Step 3: Implement clarification early exit**

Modify imports in `app/runtime/query_runtime.py`:

```python
from app.events import (
    EventEnvelope,
    RawGraphChunk,
    build_completed_event,
    build_result_event,
    normalize_graph_chunk,
)
```

Add this helper method to `QueryRuntime`:

```python
    @staticmethod
    def _build_preflight_result_payload(preflight_decision):
        if preflight_decision["action"] == "ask_clarification":
            return {
                "kind": "clarification",
                "message": preflight_decision["message"],
                "questions": preflight_decision["clarification_questions"],
                "reason": preflight_decision["reason"],
            }
        return {
            "kind": "message",
            "message": preflight_decision["message"],
            "reason": preflight_decision["reason"],
        }
```

After logging `preflight_decision` in `stream()`, add:

```python
        if preflight_decision["action"] == "ask_clarification":
            result_event = build_result_event(
                data=self._build_preflight_result_payload(preflight_decision)
            )
            logger.bind(
                **build_query_event_record(
                    layer="runtime",
                    action="query_preflight_event_emitted",
                    query_text=query,
                    status="ok",
                    event=result_event,
                )
            ).info("query preflight emitted clarification event")
            yield result_event

            completed_event = build_completed_event()
            logger.bind(
                **build_query_event_record(
                    layer="runtime",
                    action="query_runtime_completed",
                    query_text=query,
                    status="ok",
                    event=completed_event,
                    elapsed_ms=(perf_counter() - started) * 1000,
                )
            ).info("query runtime completed")
            yield completed_event
            return
```

Keep the existing graph branch below this block unchanged.

- [ ] **Step 4: Run the clarification test**

Run:

```bash
uv run pytest tests/runtime/test_query_runtime.py::test_query_runtime_preflight_clarification_skips_graph_and_completes -q
```

Expected: PASS.

- [ ] **Step 5: Commit clarification early exit**

```bash
git add app/runtime/query_runtime.py tests/runtime/test_query_runtime.py
git commit -m "feat: add preflight clarification response"
```

---

## Task 4: Emit Direct Message Early-Exit Events And Delay Default Graph Resolution

**Files:**
- Modify: `app/runtime/query_runtime.py`
- Modify: `tests/runtime/test_query_runtime.py`

- [ ] **Step 1: Write the failing direct-message test**

Append to `tests/runtime/test_query_runtime.py`:

```python
def test_query_runtime_preflight_direct_message_skips_graph_and_completes():
    fake_runner = FakeGraphRunner(
        chunks=[{"type": "progress", "step": "should_not_run", "status": "running"}]
    )
    preflight_decider = FakePreflightDecider(
        {
            "action": "direct_message",
            "intent": "chitchat",
            "confidence": 0.95,
            "message": "我主要可以帮你做经营数据查询。你可以问：最近7天各门店销售额是多少？",
            "clarification_questions": [],
            "normalized_query": "你好",
            "reason": "chitchat",
        }
    )
    runtime = QueryRuntime(
        meta_mysql_repository=object(),
        embedding_client=object(),
        dw_mysql_repository=object(),
        column_qdrant_repository=object(),
        metric_qdrant_repository=object(),
        value_es_repository=object(),
        graph_runner=fake_runner,
        preflight_decider=preflight_decider,
    )

    async def collect():
        return [chunk async for chunk in runtime.stream("你好")]

    chunks = asyncio.run(collect())

    assert fake_runner.calls == []
    assert [chunk["type"] for chunk in chunks] == ["result", "completed"]
    assert chunks[0]["payload"]["data"] == {
        "kind": "message",
        "message": "我主要可以帮你做经营数据查询。你可以问：最近7天各门店销售额是多少？",
        "reason": "chitchat",
    }
```

Append a default-resolution test:

```python
def test_query_runtime_preflight_skip_does_not_resolve_default_graph_runner():
    preflight_decider = FakePreflightDecider(
        {
            "action": "direct_message",
            "intent": "chitchat",
            "confidence": 0.95,
            "message": "我主要可以帮你做经营数据查询。你可以问：最近7天各门店销售额是多少？",
            "clarification_questions": [],
            "normalized_query": "你好",
            "reason": "chitchat",
        }
    )
    runtime = QueryRuntime(
        meta_mysql_repository=object(),
        embedding_client=object(),
        dw_mysql_repository=object(),
        column_qdrant_repository=object(),
        metric_qdrant_repository=object(),
        value_es_repository=object(),
        preflight_decider=preflight_decider,
    )

    async def collect():
        with patch.object(QueryRuntime, "_default_graph_runner") as default_graph_runner:
            chunks = [chunk async for chunk in runtime.stream("你好")]
            default_graph_runner.assert_not_called()
            return chunks

    chunks = asyncio.run(collect())

    assert [chunk["type"] for chunk in chunks] == ["result", "completed"]
```

- [ ] **Step 2: Run the direct-message tests to verify they fail**

Run:

```bash
uv run pytest tests/runtime/test_query_runtime.py::test_query_runtime_preflight_direct_message_skips_graph_and_completes tests/runtime/test_query_runtime.py::test_query_runtime_preflight_skip_does_not_resolve_default_graph_runner -q
```

Expected: FAIL because `direct_message` still enters the graph or default graph resolution happens before the preflight skip returns.

- [ ] **Step 3: Generalize the early-exit branch**

Replace the `ask_clarification` specific branch in `QueryRuntime.stream()` with:

```python
        if preflight_decision["action"] in {"ask_clarification", "direct_message"}:
            result_event = build_result_event(
                data=self._build_preflight_result_payload(preflight_decision)
            )
            logger.bind(
                **build_query_event_record(
                    layer="runtime",
                    action="query_preflight_event_emitted",
                    query_text=query,
                    status="ok",
                    event=result_event,
                )
            ).info("query preflight emitted event")
            yield result_event

            completed_event = build_completed_event()
            logger.bind(
                **build_query_event_record(
                    layer="runtime",
                    action="query_runtime_completed",
                    query_text=query,
                    status="ok",
                    event=completed_event,
                    elapsed_ms=(perf_counter() - started) * 1000,
                )
            ).info("query runtime completed")
            yield completed_event
            return
```

Confirm the graph runner resolution remains below this branch:

```python
        graph_runner = self.graph_runner
        if graph_runner is None:
            graph_runner = self._default_graph_runner()
            self.graph_runner = graph_runner
```

- [ ] **Step 4: Run the direct-message tests**

Run:

```bash
uv run pytest tests/runtime/test_query_runtime.py::test_query_runtime_preflight_direct_message_skips_graph_and_completes tests/runtime/test_query_runtime.py::test_query_runtime_preflight_skip_does_not_resolve_default_graph_runner -q
```

Expected: PASS.

- [ ] **Step 5: Commit direct-message early exit**

```bash
git add app/runtime/query_runtime.py tests/runtime/test_query_runtime.py
git commit -m "feat: add preflight direct message response"
```

---

## Task 5: Export Runtime Preflight Types And Lock Observability

**Files:**
- Modify: `app/runtime/__init__.py`
- Modify: `tests/runtime/test_query_runtime.py`

- [ ] **Step 1: Write the failing lazy-export test**

Append to `tests/runtime/test_query_preflight.py`:

```python
def test_runtime_package_lazily_exports_preflight_decider_types():
    import app.runtime as runtime

    assert runtime.RuleBasedQueryPreflightDecider is RuleBasedQueryPreflightDecider
```

- [ ] **Step 2: Write or update the runtime observability test**

Append to `tests/runtime/test_query_runtime.py`:

```python
def test_query_runtime_logs_preflight_decision_before_graph_events():
    runtime = QueryRuntime(
        meta_mysql_repository=object(),
        embedding_client=object(),
        dw_mysql_repository=object(),
        column_qdrant_repository=object(),
        metric_qdrant_repository=object(),
        value_es_repository=object(),
        graph_runner=FakeGraphRunner(
            chunks=[{"type": "progress", "step": "extract_keywords", "status": "running"}]
        ),
        preflight_decider=FakePreflightDecider(
            {
                "action": "run_query",
                "intent": "data_query",
                "confidence": 0.6,
                "message": None,
                "clarification_questions": [],
                "normalized_query": "sales by region",
                "reason": "default_allow",
            }
        ),
    )

    async def collect():
        with patch("app.runtime.query_runtime.logger") as logger_mock:
            chunks = [chunk async for chunk in runtime.stream("sales by region")]
            return chunks, logger_mock

    chunks, logger_mock = asyncio.run(collect())

    assert chunks[0]["type"] == "progress"
    bind_payloads = [call.kwargs for call in logger_mock.bind.call_args_list]
    preflight_payload = next(
        payload
        for payload in bind_payloads
        if payload["action"] == "query_preflight_decision"
    )
    assert preflight_payload["layer"] == "runtime"
    assert preflight_payload["query_text"] == "sales by region"
    assert preflight_payload["status"] == "ok"
    assert preflight_payload["preflight_action"] == "run_query"
    assert preflight_payload["preflight_intent"] == "data_query"
    assert preflight_payload["preflight_confidence"] == 0.6
    assert preflight_payload["preflight_reason"] == "default_allow"
```

If `test_query_runtime_logs_normalized_event_emission` already checks fixed logger call positions, update that existing test to search `bind_payloads` by `action` instead of hard-coded indexes.

- [ ] **Step 3: Run the export and observability tests to verify failures**

Run:

```bash
uv run pytest tests/runtime/test_query_preflight.py::test_runtime_package_lazily_exports_preflight_decider_types tests/runtime/test_query_runtime.py::test_query_runtime_logs_preflight_decision_before_graph_events -q
```

Expected: FAIL because `app.runtime` does not export the preflight decider yet, and logging assertions may not include all preflight fields.

- [ ] **Step 4: Add lazy exports**

Modify `app/runtime/__init__.py`:

```python
__all__ = [
    "EmbeddingClient",
    "QueryInputState",
    "QueryRuntime",
    "QueryPreflightDecision",
    "QueryPreflightDecider",
    "RuleBasedQueryPreflightDecider",
]
```

Extend `__getattr__`:

```python
    if name in {
        "QueryPreflightDecision",
        "QueryPreflightDecider",
        "RuleBasedQueryPreflightDecider",
    }:
        from app.runtime.query_preflight import (
            QueryPreflightDecider,
            QueryPreflightDecision,
            RuleBasedQueryPreflightDecider,
        )

        exports = {
            "QueryPreflightDecision": QueryPreflightDecision,
            "QueryPreflightDecider": QueryPreflightDecider,
            "RuleBasedQueryPreflightDecider": RuleBasedQueryPreflightDecider,
        }
        return exports[name]
```

Keep `__dir__` unchanged because it already returns `sorted(__all__)`.

- [ ] **Step 5: Run the export and observability tests**

Run:

```bash
uv run pytest tests/runtime/test_query_preflight.py::test_runtime_package_lazily_exports_preflight_decider_types tests/runtime/test_query_runtime.py::test_query_runtime_logs_preflight_decision_before_graph_events -q
```

Expected: PASS.

- [ ] **Step 6: Commit exports and observability guardrails**

```bash
git add app/runtime/__init__.py tests/runtime/test_query_preflight.py tests/runtime/test_query_runtime.py
git commit -m "test: lock query preflight observability"
```

---

## Task 6: Run The Focused Verification Suite

**Files:**
- Modify if needed: `tests/runtime/test_query_runtime.py`
- Modify if needed: `tests/services/test_query_service.py`
- Modify if needed: `tests/api/test_query_route.py`
- Modify if needed: `tests/api/test_query_route_errors.py`

- [ ] **Step 1: Run preflight and runtime tests**

Run:

```bash
uv run pytest tests/runtime/test_query_preflight.py tests/runtime/test_query_runtime.py -q
```

Expected: PASS.

- [ ] **Step 2: Run service and API stream guardrails**

Run:

```bash
uv run pytest tests/services/test_query_service.py tests/api/test_query_route.py tests/api/test_query_route_errors.py -q
```

Expected: PASS.

If these fail because fake runtime events now include preflight result payloads in a specific test, update only that test fixture or assertion so it continues to assert the public SSE envelope:

```python
assert message.startswith("data: ")
assert '"type": "result"' in message or '"type": "completed"' in message
```

Do not weaken route or service tests that assert error handling or stream formatting.

- [ ] **Step 3: Run observability and event protocol guardrails**

Run:

```bash
uv run pytest tests/events/test_query_events.py tests/observability/test_query_observability.py -q
```

Expected: PASS.

- [ ] **Step 4: Run the lightweight backend regression set**

Run:

```bash
uv run pytest tests/runtime/test_query_preflight.py tests/runtime/test_query_runtime.py tests/services/test_query_service.py tests/api/test_query_route.py tests/api/test_query_route_errors.py tests/events/test_query_events.py tests/observability/test_query_observability.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit final guardrail adjustments if any were needed**

If Step 2 or Step 3 required test-only compatibility edits, commit them:

```bash
git add tests/runtime/test_query_runtime.py tests/services/test_query_service.py tests/api/test_query_route.py tests/api/test_query_route_errors.py tests/events/test_query_events.py tests/observability/test_query_observability.py
git commit -m "test: verify query preflight guardrails"
```

If no files changed in this task, do not create an empty commit.

---

## Self-Review Notes

- Spec coverage:
  - preflight decision before graph execution: Tasks 2 through 4
  - no graph rewrite: all tasks explicitly avoid `app/agent/graph.py`
  - no event protocol change: Tasks 3 and 4 use existing `build_result_event` and `build_completed_event`
  - rule-based first version: Task 1
  - optional decider injection for future LLM version: Task 2
  - delayed graph resolution for early exits: Task 4
  - observability of decisions: Task 5
- Completeness scan:
  - no vague deferred-work markers remain
  - every task includes concrete file paths, test code, commands, expected failures, implementation snippets, and expected passes
- Type consistency:
  - `QueryPreflightDecision` uses stable keys: `action`, `intent`, `confidence`, `message`, `clarification_questions`, `normalized_query`, `reason`
  - runtime tests use the same action values as the preflight module: `run_query`, `ask_clarification`, `direct_message`
  - emitted payload `kind` values are `clarification` and `message`, matching the design
- Scope discipline:
  - the plan does not add an LLM classifier
  - the plan does not add frontend rendering work
  - the plan does not introduce multi-turn memory
  - uncertain queries continue to default to the existing graph
