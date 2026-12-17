"""
Shared runtime context for the data agent graph.

This module defines the external dependencies passed through LangGraph runtime
context for a single query execution. These objects are reused by graph nodes
but are not part of the mutable graph state merged between nodes.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol, TypedDict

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


class EmbeddingClient(Protocol):
    client: Any | None

    def init(self) -> None: ...

    async def embed_query(self, text: str) -> list[float]: ...


class DataAgentContext(TypedDict, total=False):
    """Dependencies available to graph nodes through LangGraph runtime context."""

    # Qdrant repository used to retrieve candidate columns by vector similarity.
    column_qdrant_repository: ColumnQdrantRepository
    # Embedding client used by recall nodes to initialize on demand and embed text.
    embedding_client: EmbeddingClient
    # Qdrant repository used to retrieve candidate metrics by vector similarity.
    metric_qdrant_repository: MetricQdrantRepository
    # Elasticsearch repository used to search real field values by full text.
    value_es_repository: ValueESRepository
    # Metadata repository used to enrich recalled entities with schema details.
    meta_mysql_repository: MetaMySQLRepository
    # Data warehouse repository used to load execution-environment information.
    dw_mysql_repository: DWMySQLRepository
    # Semantic Plan provider for assist-mode keyword extraction (optional).
    semantic_plan_provider: Any
    # Optional RBAC user context & policy engine for enterprise access control.
    user_context: Any
    rbac_policy_engine: Any
