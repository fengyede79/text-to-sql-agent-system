# Phase 01 Query Runtime Refactor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Introduce a `QueryRuntime` boundary, thin `QueryService`, and simplify FastAPI dependency assembly while keeping `/api/query` behavior unchanged.

**Architecture:** The refactor keeps FastAPI `Depends` and the existing LangGraph workflow, but moves query-specific runtime assembly into `app/runtime`. `QueryService` becomes a thin application-layer adapter over `QueryRuntime`, and API dependencies resolve high-level services instead of wiring a bag of repositories directly into the route path.

**Tech Stack:** Python 3.14, FastAPI, LangGraph, SQLAlchemy async sessions, Qdrant, Elasticsearch, `pytest`, `uv`

---

## File Structure

### Create

- `app/runtime/__init__.py`
  - runtime package export surface
- `app/runtime/query_runtime.py`
  - owns state/context creation and graph execution
- `app/runtime/builders.py`
  - assembles repositories and `QueryRuntime` from sessions and initialized managers
- `tests/runtime/test_query_runtime.py`
  - unit tests for runtime state/context assembly and graph delegation
- `tests/runtime/test_builders.py`
  - unit tests for runtime builder behavior
- `tests/services/test_query_service.py`
  - unit tests for SSE adaptation and error conversion
- `tests/api/test_query_route.py`
  - HTTP-level regression test proving `/api/query` contract still works

### Modify

- `pyproject.toml`
  - add `pytest` to dev dependencies
- `app/services/query_service.py`
  - replace direct graph execution with `QueryRuntime`
- `app/api/dependencies.py`
  - provide `QueryRuntime` and `QueryService` through runtime builders
- `app/agent/graph.py`
  - remove local debug execution logic and keep only graph-definition concerns

## Task 1: Add `QueryRuntime` And Test Scaffolding

**Files:**
- Modify: `pyproject.toml`
- Create: `app/runtime/__init__.py`
- Create: `app/runtime/query_runtime.py`
- Test: `tests/runtime/test_query_runtime.py`

- [ ] **Step 1: Write the failing runtime test**

```python
import pytest

from app.runtime.query_runtime import QueryRuntime


class FakeGraphRunner:
    def __init__(self):
        self.calls = []

    async def astream(self, *, input, context, stream_mode):
        self.calls.append(
            {
                "input": input,
                "context": context,
                "stream_mode": stream_mode,
            }
        )
        yield {"type": "progress", "step": "extract_keywords", "status": "running"}
        yield {"type": "result", "data": {"sql": "select 1"}}


@pytest.mark.asyncio
async def test_query_runtime_builds_state_and_context_then_streams_graph_events():
    graph_runner = FakeGraphRunner()
    runtime = QueryRuntime(
        meta_mysql_repository=object(),
        embedding_client=object(),
        dw_mysql_repository=object(),
        column_qdrant_repository=object(),
        metric_qdrant_repository=object(),
        value_es_repository=object(),
        graph_runner=graph_runner,
    )

    chunks = [chunk async for chunk in runtime.stream("统计华北地区销售额")]

    assert chunks == [
        {"type": "progress", "step": "extract_keywords", "status": "running"},
        {"type": "result", "data": {"sql": "select 1"}},
    ]
    assert graph_runner.calls[0]["input"]["query"] == "统计华北地区销售额"
    assert graph_runner.calls[0]["context"]["meta_mysql_repository"] is runtime.meta_mysql_repository
    assert graph_runner.calls[0]["context"]["dw_mysql_repository"] is runtime.dw_mysql_repository
    assert graph_runner.calls[0]["stream_mode"] == "custom"
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/runtime/test_query_runtime.py::test_query_runtime_builds_state_and_context_then_streams_graph_events -v`

Expected: FAIL with `ModuleNotFoundError: No module named 'app.runtime'`

- [ ] **Step 3: Add test tooling and implement the minimal runtime package**

`pyproject.toml`

```toml
[dependency-groups]
dev = [
    "pre-commit>=4.3.0",
    "pytest>=8.3.5",
    "ruff>=0.11.0",
]
```

`app/runtime/__init__.py`

```python
"""Query runtime package."""

from app.runtime.query_runtime import QueryRuntime

__all__ = ["QueryRuntime"]
```

`app/runtime/query_runtime.py`

```python
"""Query runtime assembly and execution."""

from app.agent.context import DataAgentContext
from app.agent.graph import graph
from app.agent.state import DataAgentState
from app.clients.embedding_client_manager import EmbeddingClientManager
from app.repositories.es.value_es_repository import ValueESRepository
from app.repositories.mysql.dw.dw_mysql_repository import DWMySQLRepository
from app.repositories.mysql.meta.meta_mysql_repository import MetaMySQLRepository
from app.repositories.qdrant.column_qdrant_repository import ColumnQdrantRepository
from app.repositories.qdrant.metric_qdrant_repository import MetricQdrantRepository


class QueryRuntime:
    """Owns the runtime dependencies for one query execution flow."""

    def __init__(
        self,
        meta_mysql_repository: MetaMySQLRepository,
        embedding_client: EmbeddingClientManager,
        dw_mysql_repository: DWMySQLRepository,
        column_qdrant_repository: ColumnQdrantRepository,
        metric_qdrant_repository: MetricQdrantRepository,
        value_es_repository: ValueESRepository,
        graph_runner=graph,
    ):
        self.meta_mysql_repository = meta_mysql_repository
        self.embedding_client = embedding_client
        self.dw_mysql_repository = dw_mysql_repository
        self.column_qdrant_repository = column_qdrant_repository
        self.metric_qdrant_repository = metric_qdrant_repository
        self.value_es_repository = value_es_repository
        self.graph_runner = graph_runner

    def build_state(self, query: str) -> DataAgentState:
        return DataAgentState(query=query)

    def build_context(self) -> DataAgentContext:
        return DataAgentContext(
            column_qdrant_repository=self.column_qdrant_repository,
            embedding_client=self.embedding_client,
            metric_qdrant_repository=self.metric_qdrant_repository,
            value_es_repository=self.value_es_repository,
            meta_mysql_repository=self.meta_mysql_repository,
            dw_mysql_repository=self.dw_mysql_repository,
        )

    async def stream(self, query: str):
        state = self.build_state(query)
        context = self.build_context()
        async for chunk in self.graph_runner.astream(
            input=state,
            context=context,
            stream_mode="custom",
        ):
            yield chunk
```

- [ ] **Step 4: Run the runtime test to verify it passes**

Run: `uv run pytest tests/runtime/test_query_runtime.py::test_query_runtime_builds_state_and_context_then_streams_graph_events -v`

Expected: PASS

- [ ] **Step 5: Checkpoint**

Current workspace has no `.git` directory, so do not create a commit here. Record progress by confirming Task 1 passes before moving to Task 2.

## Task 2: Thin `QueryService` To A Runtime Adapter

**Files:**
- Modify: `app/services/query_service.py`
- Test: `tests/services/test_query_service.py`

- [ ] **Step 1: Write the failing service tests**

```python
import pytest

from app.services.query_service import QueryService


class FakeRuntime:
    async def stream(self, query: str):
        assert query == "统计华北地区销售额"
        yield {"type": "progress", "step": "extract_keywords", "status": "running"}
        yield {"type": "result", "data": {"sql": "select 1"}}


class FailingRuntime:
    async def stream(self, query: str):
        raise RuntimeError("graph failed")
        yield


@pytest.mark.asyncio
async def test_query_service_wraps_runtime_events_as_sse():
    service = QueryService(runtime=FakeRuntime())

    chunks = [chunk async for chunk in service.query("统计华北地区销售额")]

    assert chunks == [
        'data: {"type": "progress", "step": "extract_keywords", "status": "running"}\n\n',
        'data: {"type": "result", "data": {"sql": "select 1"}}\n\n',
    ]


@pytest.mark.asyncio
async def test_query_service_converts_runtime_errors_to_sse_error_events():
    service = QueryService(runtime=FailingRuntime())

    chunks = [chunk async for chunk in service.query("统计华北地区销售额")]

    assert chunks == ['data: {"type": "error", "message": "graph failed"}\n\n']
```

- [ ] **Step 2: Run the service tests to verify they fail**

Run: `uv run pytest tests/services/test_query_service.py -v`

Expected: FAIL because `QueryService` does not accept `runtime=...`

- [ ] **Step 3: Replace direct graph execution in `QueryService`**

`app/services/query_service.py`

```python
"""Query application service."""

import json

from app.runtime.query_runtime import QueryRuntime


class QueryService:
    """Thin application-layer adapter over QueryRuntime."""

    def __init__(self, runtime: QueryRuntime):
        self.runtime = runtime

    async def query(self, query: str):
        try:
            async for chunk in self.runtime.stream(query):
                yield f"data: {json.dumps(chunk, ensure_ascii=False, default=str)}\n\n"
        except Exception as exc:
            error = {"type": "error", "message": str(exc)}
            yield f"data: {json.dumps(error, ensure_ascii=False, default=str)}\n\n"
```

- [ ] **Step 4: Run the service tests to verify they pass**

Run: `uv run pytest tests/services/test_query_service.py -v`

Expected: PASS

- [ ] **Step 5: Checkpoint**

Run: `uv run pytest tests/runtime/test_query_runtime.py tests/services/test_query_service.py -v`

Expected: all tests PASS

## Task 3: Add Runtime Builders And Simplify API Dependencies

**Files:**
- Create: `app/runtime/builders.py`
- Modify: `app/api/dependencies.py`
- Test: `tests/runtime/test_builders.py`

- [ ] **Step 1: Write the failing builder tests**

```python
from app.runtime.builders import build_query_runtime, build_query_service
from app.runtime.query_runtime import QueryRuntime
from app.services.query_service import QueryService


def test_build_query_runtime_returns_runtime_with_same_dependencies():
    meta_repository = object()
    embedding_client = object()
    dw_repository = object()
    column_repository = object()
    metric_repository = object()
    value_repository = object()

    runtime = build_query_runtime(
        meta_mysql_repository=meta_repository,
        embedding_client=embedding_client,
        dw_mysql_repository=dw_repository,
        column_qdrant_repository=column_repository,
        metric_qdrant_repository=metric_repository,
        value_es_repository=value_repository,
    )

    assert isinstance(runtime, QueryRuntime)
    assert runtime.meta_mysql_repository is meta_repository
    assert runtime.embedding_client is embedding_client
    assert runtime.dw_mysql_repository is dw_repository
    assert runtime.column_qdrant_repository is column_repository
    assert runtime.metric_qdrant_repository is metric_repository
    assert runtime.value_es_repository is value_repository


def test_build_query_service_wraps_runtime():
    runtime = object()

    service = build_query_service(runtime)

    assert isinstance(service, QueryService)
    assert service.runtime is runtime
```

- [ ] **Step 2: Run the builder tests to verify they fail**

Run: `uv run pytest tests/runtime/test_builders.py -v`

Expected: FAIL with `ModuleNotFoundError` for `app.runtime.builders`

- [ ] **Step 3: Implement builders and switch FastAPI dependencies to use them**

`app/runtime/builders.py`

```python
"""Factory helpers for query runtime assembly."""

from app.clients.embedding_client_manager import EmbeddingClientManager
from app.repositories.es.value_es_repository import ValueESRepository
from app.repositories.mysql.dw.dw_mysql_repository import DWMySQLRepository
from app.repositories.mysql.meta.meta_mysql_repository import MetaMySQLRepository
from app.repositories.qdrant.column_qdrant_repository import ColumnQdrantRepository
from app.repositories.qdrant.metric_qdrant_repository import MetricQdrantRepository
from app.runtime.query_runtime import QueryRuntime
from app.services.query_service import QueryService


def build_query_runtime(
    meta_mysql_repository: MetaMySQLRepository,
    embedding_client: EmbeddingClientManager,
    dw_mysql_repository: DWMySQLRepository,
    column_qdrant_repository: ColumnQdrantRepository,
    metric_qdrant_repository: MetricQdrantRepository,
    value_es_repository: ValueESRepository,
) -> QueryRuntime:
    return QueryRuntime(
        meta_mysql_repository=meta_mysql_repository,
        embedding_client=embedding_client,
        dw_mysql_repository=dw_mysql_repository,
        column_qdrant_repository=column_qdrant_repository,
        metric_qdrant_repository=metric_qdrant_repository,
        value_es_repository=value_es_repository,
    )


def build_query_service(runtime: QueryRuntime) -> QueryService:
    return QueryService(runtime=runtime)
```

`app/api/dependencies.py`

```python
from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.embedding_client_manager import EmbeddingClientManager, embedding_client_manager
from app.clients.es_client_manager import es_client_manager
from app.clients.mysql_client_manager import (
    dw_mysql_client_manager,
    meta_mysql_client_manager,
)
from app.clients.qdrant_client_manager import qdrant_client_manager
from app.repositories.es.value_es_repository import ValueESRepository
from app.repositories.mysql.dw.dw_mysql_repository import DWMySQLRepository
from app.repositories.mysql.meta.meta_mysql_repository import MetaMySQLRepository
from app.repositories.qdrant.column_qdrant_repository import ColumnQdrantRepository
from app.repositories.qdrant.metric_qdrant_repository import MetricQdrantRepository
from app.runtime.builders import build_query_runtime, build_query_service
from app.runtime.query_runtime import QueryRuntime
from app.services.query_service import QueryService


async def get_meta_session():
    async with meta_mysql_client_manager.session_factory() as meta_session:
        yield meta_session


async def get_dw_session():
    async with dw_mysql_client_manager.session_factory() as dw_session:
        yield dw_session


async def get_meta_mysql_repository(
    session: Annotated[AsyncSession, Depends(get_meta_session)],
) -> MetaMySQLRepository:
    return MetaMySQLRepository(session)


async def get_dw_mysql_repository(
    session: Annotated[AsyncSession, Depends(get_dw_session)],
) -> DWMySQLRepository:
    return DWMySQLRepository(session)


async def get_embedding_client() -> EmbeddingClientManager:
    return embedding_client_manager


async def get_column_qdrant_repository() -> ColumnQdrantRepository:
    return ColumnQdrantRepository(qdrant_client_manager.client)


async def get_metric_qdrant_repository() -> MetricQdrantRepository:
    return MetricQdrantRepository(qdrant_client_manager.client)


async def get_value_es_repository() -> ValueESRepository:
    return ValueESRepository(es_client_manager.client)


async def get_query_runtime(
    meta_mysql_repository: Annotated[
        MetaMySQLRepository, Depends(get_meta_mysql_repository)
    ],
    embedding_client: Annotated[EmbeddingClientManager, Depends(get_embedding_client)],
    dw_mysql_repository: Annotated[DWMySQLRepository, Depends(get_dw_mysql_repository)],
    column_qdrant_repository: Annotated[
        ColumnQdrantRepository, Depends(get_column_qdrant_repository)
    ],
    metric_qdrant_repository: Annotated[
        MetricQdrantRepository, Depends(get_metric_qdrant_repository)
    ],
    value_es_repository: Annotated[ValueESRepository, Depends(get_value_es_repository)],
) -> QueryRuntime:
    return build_query_runtime(
        meta_mysql_repository=meta_mysql_repository,
        embedding_client=embedding_client,
        dw_mysql_repository=dw_mysql_repository,
        column_qdrant_repository=column_qdrant_repository,
        metric_qdrant_repository=metric_qdrant_repository,
        value_es_repository=value_es_repository,
    )


async def get_query_service(
    runtime: Annotated[QueryRuntime, Depends(get_query_runtime)],
) -> QueryService:
    return build_query_service(runtime)
```

- [ ] **Step 4: Run the builder tests to verify they pass**

Run: `uv run pytest tests/runtime/test_builders.py -v`

Expected: PASS

- [ ] **Step 5: Run focused regression tests**

Run: `uv run pytest tests/runtime/test_query_runtime.py tests/services/test_query_service.py tests/runtime/test_builders.py -v`

Expected: all tests PASS

## Task 4: Clean `graph.py` And Keep API Compatibility

**Files:**
- Modify: `app/agent/graph.py`
- Test: `tests/api/test_query_route.py`

- [ ] **Step 1: Write the failing route regression test**

```python
from fastapi.testclient import TestClient

from main import app
from app.api.dependencies import get_query_service


class FakeQueryService:
    async def query(self, query: str):
        assert query == "统计华北地区销售额"
        yield 'data: {"type": "result", "data": {"sql": "select 1"}}\n\n'


def test_query_route_keeps_streaming_contract():
    app.dependency_overrides[get_query_service] = lambda: FakeQueryService()

    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/query",
                json={"query": "统计华北地区销售额"},
            )

        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        assert 'data: {"type": "result", "data": {"sql": "select 1"}}' in response.text
    finally:
        app.dependency_overrides.clear()
```

- [ ] **Step 2: Run the route regression test**

Run: `uv run pytest tests/api/test_query_route.py -v`

Expected: PASS or FAIL only if the runtime refactor accidentally changed route behavior

- [ ] **Step 3: Remove local debug execution from `app/agent/graph.py`**

`app/agent/graph.py`

```python
"""Data agent graph definition."""

from langgraph.constants import END, START
from langgraph.graph import StateGraph

from app.agent.context import DataAgentContext
from app.agent.nodes.add_extra_context import add_extra_context
from app.agent.nodes.correct_sql import correct_sql
from app.agent.nodes.extract_keywords import extract_keywords
from app.agent.nodes.filter_metric import filter_metric
from app.agent.nodes.filter_table import filter_table
from app.agent.nodes.generate_sql import generate_sql
from app.agent.nodes.merge_retrieved_info import merge_retrieved_info
from app.agent.nodes.recall_column import recall_column
from app.agent.nodes.recall_metric import recall_metric
from app.agent.nodes.recall_value import recall_value
from app.agent.nodes.run_sql import run_sql
from app.agent.nodes.validate_sql import validate_sql
from app.agent.state import DataAgentState

graph_builder = StateGraph(state_schema=DataAgentState, context_schema=DataAgentContext)

graph_builder.add_node("extract_keywords", extract_keywords)
graph_builder.add_node("recall_column", recall_column)
graph_builder.add_node("recall_value", recall_value)
graph_builder.add_node("recall_metric", recall_metric)
graph_builder.add_node("merge_retrieved_info", merge_retrieved_info)
graph_builder.add_node("filter_metric", filter_metric)
graph_builder.add_node("filter_table", filter_table)
graph_builder.add_node("add_extra_context", add_extra_context)
graph_builder.add_node("generate_sql", generate_sql)
graph_builder.add_node("validate_sql", validate_sql)
graph_builder.add_node("correct_sql", correct_sql)
graph_builder.add_node("run_sql", run_sql)

graph_builder.add_edge(START, "extract_keywords")
graph_builder.add_edge("extract_keywords", "recall_column")
graph_builder.add_edge("extract_keywords", "recall_value")
graph_builder.add_edge("extract_keywords", "recall_metric")
graph_builder.add_edge("recall_column", "merge_retrieved_info")
graph_builder.add_edge("recall_value", "merge_retrieved_info")
graph_builder.add_edge("recall_metric", "merge_retrieved_info")
graph_builder.add_edge("merge_retrieved_info", "filter_table")
graph_builder.add_edge("merge_retrieved_info", "filter_metric")
graph_builder.add_edge("filter_table", "add_extra_context")
graph_builder.add_edge("filter_metric", "add_extra_context")
graph_builder.add_edge("add_extra_context", "generate_sql")
graph_builder.add_edge("generate_sql", "validate_sql")
graph_builder.add_conditional_edges(
    source="validate_sql",
    path=lambda state: "run_sql" if state["error"] is None else "correct_sql",
    path_map={"run_sql": "run_sql", "correct_sql": "correct_sql"},
)
graph_builder.add_edge("correct_sql", "run_sql")
graph_builder.add_edge("run_sql", END)

graph = graph_builder.compile()
```

- [ ] **Step 4: Run route and import regressions**

Run: `uv run pytest tests/api/test_query_route.py -v`

Expected: PASS

Run: `uv run python -c "from app.agent.graph import graph; print(type(graph).__name__)"`

Expected: prints a compiled graph type name such as `CompiledStateGraph`

- [ ] **Step 5: Final verification checkpoint**

Run: `uv run pytest tests/runtime/test_query_runtime.py tests/services/test_query_service.py tests/runtime/test_builders.py tests/api/test_query_route.py -v`

Expected: all tests PASS

Run: `uv run python -m compileall app main.py`

Expected: compile completes without syntax errors

## Self-Review Notes

- Spec coverage:
  - `QueryRuntime` boundary is implemented by Task 1.
  - thin `QueryService` is implemented by Task 2.
  - simplified `Depends` and builder layer are implemented by Task 3.
  - graph cleanup and route compatibility are implemented by Task 4.
- Placeholder scan:
  - no `TODO`, `TBD`, or deferred implementation placeholders remain.
- Type consistency:
  - `QueryRuntime.stream(query: str)` is the single runtime execution API used by builders, service, and tests.
