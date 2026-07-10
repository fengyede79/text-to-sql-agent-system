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
    from app.conf.app_config import app_config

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
    )


def build_query_service(runtime: QueryRuntime) -> QueryService:
    from app.services.query_service import QueryService

    return QueryService(runtime=runtime)


def build_semantic_plan_shadow_observer(config) -> object:
    """Build a shadow observer based on SemanticPlanShadowConfig.

    Modes:
    - disabled (or enabled=False): DisabledShadowRuntimeObserver
    - fixture: FileShadowRuntimeObserver with FixtureShadowBackend
    - model: DisabledShadowRuntimeObserver (until model backend is approved)
    """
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

    # model mode or unknown mode: return disabled until approved
    return DisabledShadowRuntimeObserver()


def build_semantic_plan_provider(config) -> object:
    """Build a SemanticPlanProvider for main-chain assist mode.

    The real HF/PEFT provider is intentionally not wired in this phase.
    Until then both legacy and assist receive a disabled provider, so assist
    can exercise the injection path while still falling back to legacy.
    """
    from app.agent.semantic_keyword_provider import DisabledSemanticPlanProvider

    return DisabledSemanticPlanProvider()
