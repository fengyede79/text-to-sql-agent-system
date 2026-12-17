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
    from app.runtime.query_cache import QueryCache
    from app.runtime.query_runtime import QueryRuntime
    from app.runtime.session_store import SessionStore
    from app.security.rbac import RBACPolicyEngine
    from app.services.query_service import QueryService


_shared_session_store: SessionStore | None = None
_shared_query_cache: QueryCache | None = None
_shared_rbac_engine: RBACPolicyEngine | None = None


def get_shared_session_store() -> SessionStore | None:
    global _shared_session_store
    from app.conf.app_config import app_config
    from app.runtime.session_store import build_session_store

    if not app_config.session.enabled:
        return None
    if _shared_session_store is None:
        _shared_session_store = build_session_store(
            backend=app_config.session.backend,
            sqlite_path=app_config.session.sqlite_path,
        )
    return _shared_session_store


def get_shared_query_cache() -> QueryCache | None:
    global _shared_query_cache
    from app.conf.app_config import app_config
    from app.runtime.query_cache import QueryCache

    if not app_config.cache.enabled:
        return None
    if _shared_query_cache is None:
        _shared_query_cache = QueryCache(
            enabled=app_config.cache.enabled,
            ttl_seconds=app_config.cache.ttl_seconds,
            max_entries=app_config.cache.max_entries,
            similarity_threshold=app_config.cache.similarity_threshold,
        )
    return _shared_query_cache


def get_shared_rbac_engine() -> RBACPolicyEngine:
    global _shared_rbac_engine
    from app.conf.app_config import app_config
    from app.security.rbac import RBACPolicyEngine

    if _shared_rbac_engine is None:
        _shared_rbac_engine = RBACPolicyEngine(enabled=app_config.rbac.enabled)
    return _shared_rbac_engine


def build_query_runtime(
    meta_mysql_repository: MetaMySQLRepository,
    embedding_client: EmbeddingClient,
    dw_mysql_repository: DWMySQLRepository,
    column_qdrant_repository: ColumnQdrantRepository,
    metric_qdrant_repository: MetricQdrantRepository,
    value_es_repository: ValueESRepository,
) -> QueryRuntime:
    from app.conf.app_config import app_config
    from app.runtime.query_runtime import QueryRuntime

    return QueryRuntime(
        meta_mysql_repository=meta_mysql_repository,
        embedding_client=embedding_client,
        dw_mysql_repository=dw_mysql_repository,
        column_qdrant_repository=column_qdrant_repository,
        metric_qdrant_repository=metric_qdrant_repository,
        value_es_repository=value_es_repository,
        shadow_observer=build_semantic_plan_shadow_observer(
            app_config.semantic_plan_shadow
        ),
        semantic_plan_provider=build_semantic_plan_provider(
            app_config.semantic_plan_runtime
        ),
        session_store=get_shared_session_store(),
        query_cache=get_shared_query_cache(),
        rbac_policy_engine=get_shared_rbac_engine(),
        max_history_turns=app_config.session.max_history_turns,
    )


def build_query_service(runtime: QueryRuntime) -> QueryService:
    from app.services.query_service import QueryService

    return QueryService(runtime=runtime)


def build_semantic_plan_shadow_observer(config) -> object:
    """Build a shadow observer based on SemanticPlanShadowConfig."""
    from app.semantic_plan.shadow.runtime_observer import (
        DisabledShadowRuntimeObserver,
        FileShadowRuntimeObserver,
    )

    if not config.enabled or config.mode == "disabled":
        return DisabledShadowRuntimeObserver()

    if config.mode == "fixture":
        from app.semantic_plan.shadow.backends import FixtureShadowBackend
        from app.semantic_plan.shadow.runner import SemanticPlanShadowRunner
        from app.semantic_plan.shadow.types import ShadowRuntimeConfig

        fixture_plan = {
            "action": "run_query",
            "intent": "data_query",
            "normalized_query": "fixture",
            "metrics": ["fixture"],
            "dimensions": [],
            "filters": [],
            "time_range": {"text": "", "normalized": None, "grain": None},
            "comparison": {"type": "none", "direction": None, "limit": None, "text": ""},
            "missing_slots": [],
            "retrieval_queries": ["fixture"],
            "risk_flags": [],
            "confidence": 0.5,
            "reason": "fixture_mode",
        }
        runner = SemanticPlanShadowRunner(
            config=ShadowRuntimeConfig(enabled=True, run_name=config.run_name),
            backend=FixtureShadowBackend(fixture_plan),
        )
        return FileShadowRuntimeObserver(
            runner=runner,
            output_dir=config.output_dir,
            run_name=config.run_name,
        )

    return DisabledShadowRuntimeObserver()


def build_semantic_plan_provider(config) -> object | None:
    """Delegate to app.semantic_plan.model_provider.build_semantic_plan_provider."""
    from app.semantic_plan.model_provider import build_semantic_plan_provider as _build

    return _build(config)
