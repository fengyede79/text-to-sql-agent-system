from __future__ import annotations

from collections.abc import AsyncIterator
from time import perf_counter
from typing import TYPE_CHECKING, Protocol, TypedDict

from app.agent.context import DataAgentContext, EmbeddingClient
from app.core.log import logger
from app.events import (
    EventEnvelope,
    RawGraphChunk,
    build_completed_event,
    build_result_event,
    normalize_graph_chunk,
)
from app.observability import build_query_event_record, build_query_lifecycle_record
from app.runtime.query_preflight import QueryPreflightDecider, build_default_preflight_decider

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
        preflight_decider: QueryPreflightDecider | None = None,
        shadow_observer: object | None = None,
        semantic_plan_provider: object | None = None,
    ) -> None:
        self.meta_mysql_repository = meta_mysql_repository
        self.embedding_client = embedding_client
        self.dw_mysql_repository = dw_mysql_repository
        self.column_qdrant_repository = column_qdrant_repository
        self.metric_qdrant_repository = metric_qdrant_repository
        self.value_es_repository = value_es_repository
        self.graph_runner = graph_runner
        self.preflight_decider = preflight_decider or build_default_preflight_decider()
        self.shadow_observer = shadow_observer
        self.semantic_plan_provider = semantic_plan_provider

    async def stream(self, query: str) -> AsyncIterator[EventEnvelope]:
        started = perf_counter()
        logger.bind(
            **build_query_lifecycle_record(
                layer="runtime",
                action="query_runtime_started",
                query_text=query,
                status="started",
            )
        ).info("query runtime started")

        preflight_decision = await self.preflight_decider.decide(query)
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
        logger.bind(**preflight_record).info("query preflight decision")

        await self._observe_shadow(query=query, preflight_decision=preflight_decision)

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

        state = QueryInputState(query=query)
        context = DataAgentContext(
            column_qdrant_repository=self.column_qdrant_repository,
            embedding_client=self.embedding_client,
            metric_qdrant_repository=self.metric_qdrant_repository,
            value_es_repository=self.value_es_repository,
            meta_mysql_repository=self.meta_mysql_repository,
            dw_mysql_repository=self.dw_mysql_repository,
            semantic_plan_provider=self.semantic_plan_provider,
        )
        graph_runner = self.graph_runner
        if graph_runner is None:
            graph_runner = self._default_graph_runner()
            self.graph_runner = graph_runner

        try:
            async for chunk in graph_runner.astream(
                input=state, context=context, stream_mode="custom"
            ):
                event = normalize_graph_chunk(chunk)
                logger.bind(
                    **build_query_event_record(
                        layer="runtime",
                        action="query_runtime_event_emitted",
                        query_text=query,
                        status="ok",
                        event=event,
                    )
                ).info("query runtime emitted event")
                yield event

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
        except Exception as exc:
            elapsed_ms = (perf_counter() - started) * 1000
            logger.bind(
                **build_query_lifecycle_record(
                    layer="runtime",
                    action="query_runtime_failed",
                    query_text=query,
                    status="error",
                    elapsed_ms=elapsed_ms,
                    error_message=str(exc),
                )
            ).error("query runtime failed")
            raise

    @staticmethod
    def _build_preflight_result_payload(preflight_decision):
        if preflight_decision["action"] == "ask_clarification":
            return {
                "kind": "clarification",
                "message": preflight_decision["message"],
                "questions": preflight_decision["clarification_questions"],
                "missing_slots": preflight_decision["missing_slots"],
                "reason": preflight_decision["reason"],
            }
        return {
            "kind": "message",
            "message": preflight_decision["message"],
            "reason": preflight_decision["reason"],
        }

    @staticmethod
    def _default_graph_runner() -> GraphRunner:
        from app.agent.graph import graph

        return graph

    async def _observe_shadow(self, *, query: str, preflight_decision: dict) -> None:
        if self.shadow_observer is None:
            return
        try:
            query_id = f"runtime-{int(perf_counter() * 1000000)}"
            await self.shadow_observer.observe(
                query_id=query_id,
                query=query,
                metadata={
                    "preflight_action": preflight_decision["action"],
                    "preflight_intent": preflight_decision["intent"],
                    "preflight_confidence": preflight_decision["confidence"],
                    "preflight_reason": preflight_decision["reason"],
                },
            )
        except Exception as exc:
            logger.bind(
                layer="runtime",
                action="semantic_plan_shadow_observer_failed",
                query_text=query,
                status="error",
                error_message=str(exc),
            ).warning("semantic plan shadow observer failed")
