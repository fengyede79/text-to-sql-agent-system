"""Factory helpers for assembling query runtime services."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.agent.context import EmbeddingClient
    from app.repositories.es.value_es_repository import ValueESRepository
    from app.repositories.mysql.dw.dw_mysql_repository import DWMySQLRepository
    from app.repositories.mysql.meta.meta_mysql_repository import MetaMySQLRepository
    from app.repositories.qdrant.column_qdrant_repository import ColumnQdrantRepository
    from app.repositories.qdrant.metric_qdrant_repository import (
        MetricQdrantRepository,
    )
    from app.runtime.query_runtime import QueryRuntime
    from app.services.query_service import QueryService


def build_query_runtime(
    meta_mysql_repository: MetaMySQLRepository,
    embedding_client: EmbeddingClient,
    dw_mysql_repository: DWMySQLRepository,
    column_qdrant_repository: ColumnQdrantRepository,
    metric_qdrant_repository: MetricQdrantRepository,
    value_es_repository: ValueESRepository,
) -> QueryRuntime:
    from app.runtime.query_runtime import QueryRuntime

    return QueryRuntime(
        meta_mysql_repository=meta_mysql_repository,
        embedding_client=embedding_client,
        dw_mysql_repository=dw_mysql_repository,
        column_qdrant_repository=column_qdrant_repository,
        metric_qdrant_repository=metric_qdrant_repository,
        value_es_repository=value_es_repository,
    )


def build_query_service(runtime: QueryRuntime) -> QueryService:
    from app.services.query_service import QueryService

    return QueryService(runtime=runtime)
