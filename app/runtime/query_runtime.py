from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Protocol, TypedDict

from app.agent.context import DataAgentContext, EmbeddingClient
from app.events import EventEnvelope, RawGraphChunk, build_completed_event, normalize_graph_chunk

if TYPE_CHECKING:
    from app.repositories.es.value_es_repository import ValueESRepository
    from app.repositories.mysql.dw.dw_mysql_repository import DWMySQLRepository
    from app.repositories.mysql.meta.meta_mysql_repository import MetaMySQLRepository
    from app.repositories.qdrant.column_qdrant_repository import (
        ColumnQdrantRepository,
    )
    from app.repositories.qdrant.metric_qdrant_repository import (
        MetricQdrantRepository,
    )


class QueryInputState(TypedDict):
    query: str


class GraphRunner(Protocol):
    async def astream(
        self, *, input: QueryInputState, context: DataAgentContext, stream_mode: str
    ) -> AsyncIterator[RawGraphChunk]: ...


class QueryRuntime:
    def __init__(
        self,
        meta_mysql_repository: MetaMySQLRepository,
        embedding_client: EmbeddingClient,
        dw_mysql_repository: DWMySQLRepository,
        column_qdrant_repository: ColumnQdrantRepository,
        metric_qdrant_repository: MetricQdrantRepository,
        value_es_repository: ValueESRepository,
        graph_runner: GraphRunner | None = None,
    ) -> None:
        self.meta_mysql_repository = meta_mysql_repository
        self.embedding_client = embedding_client
        self.dw_mysql_repository = dw_mysql_repository
        self.column_qdrant_repository = column_qdrant_repository
        self.metric_qdrant_repository = metric_qdrant_repository
        self.value_es_repository = value_es_repository
        self.graph_runner = graph_runner

    async def stream(self, query: str) -> AsyncIterator[EventEnvelope]:
        state = QueryInputState(query=query)
        context = DataAgentContext(
            column_qdrant_repository=self.column_qdrant_repository,
            embedding_client=self.embedding_client,
            metric_qdrant_repository=self.metric_qdrant_repository,
            value_es_repository=self.value_es_repository,
            meta_mysql_repository=self.meta_mysql_repository,
            dw_mysql_repository=self.dw_mysql_repository,
        )
        graph_runner = self.graph_runner
        if graph_runner is None:
            graph_runner = self._default_graph_runner()
            self.graph_runner = graph_runner

        async for chunk in graph_runner.astream(
            input=state, context=context, stream_mode="custom"
        ):
            yield normalize_graph_chunk(chunk)

        yield build_completed_event()

    @staticmethod
    def _default_graph_runner() -> GraphRunner:
        from app.agent.graph import graph

        return graph
