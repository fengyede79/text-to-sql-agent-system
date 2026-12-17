from __future__ import annotations

from collections.abc import AsyncIterator
from time import perf_counter
from typing import TYPE_CHECKING, Any, Protocol, TypedDict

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
from app.observability.metrics import metrics_collector
from app.runtime.query_cache import QueryCache
from app.runtime.query_preflight import QueryPreflightDecider, build_default_preflight_decider
from app.runtime.query_rewriter import rewrite_query_with_history
from app.runtime.session_store import SessionStore, SessionTurn
from app.security.rbac import RBACPolicyEngine, UserContext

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
        session_store: SessionStore | None = None,
        query_cache: QueryCache | None = None,
        rbac_policy_engine: RBACPolicyEngine | None = None,
        max_history_turns: int = 6,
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
        self.session_store = session_store
        self.query_cache = query_cache
        self.rbac_policy_engine = rbac_policy_engine
        self.max_history_turns = max_history_turns

    async def stream(
        self,
        query: str,
        *,
        session_id: str | None = None,
        user_context: UserContext | None = None,
    ) -> AsyncIterator[EventEnvelope]:
        started = perf_counter()
        metrics_collector.inc("queries_total")

        # Step 1: Multi-turn context resolution (clarification closure & BI follow-ups)
        history: list[SessionTurn] = []
        effective_query = query
        if session_id and self.session_store is not None:
            history = self.session_store.get_history(session_id, limit=self.max_history_turns)
            rewrite_res = rewrite_query_with_history(query, history)
            effective_query = rewrite_res.effective_query
            if rewrite_res.rewritten:
                logger.bind(
                    layer="runtime",
                    action="query_rewritten_with_history",
                    session_id=session_id,
                    rewrite_mode=rewrite_res.rewrite_mode,
                    raw_query=query,
                    effective_query=effective_query,
                ).info("query rewritten from session history")

        logger.bind(
            **build_query_lifecycle_record(
                layer="runtime",
                action="query_runtime_started",
                query_text=effective_query,
                status="started",
            )
        ).info("query runtime started")

        # Step 2: Role-scoped semantic/exact cache lookup
        scope_key = user_context.scope_key if user_context is not None else "default"
        if self.query_cache is not None:
            cached_payload = self.query_cache.get(effective_query, scope_key=scope_key)
            if cached_payload is not None:
                metrics_collector.inc("cache_hits")
                cached_result = dict(cached_payload)
                cached_result["cache_hit"] = True
                result_event = build_result_event(data=cached_result)
                yield result_event
                completed_event = build_completed_event()
                elapsed_ms = (perf_counter() - started) * 1000
                metrics_collector.observe_latency("query_total", elapsed_ms)
                self._record_session_turn(
                    session_id=session_id,
                    history=history,
                    raw_query=query,
                    effective_query=effective_query,
                    action="run_query",
                    result_payload=cached_result,
                )
                yield completed_event
                return

        # Step 3: Preflight semantic & security routing
        preflight_decision = await self.preflight_decider.decide(effective_query)
        preflight_record = build_query_lifecycle_record(
            layer="runtime",
            action="query_preflight_decision",
            query_text=effective_query,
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

        await self._observe_shadow(query=effective_query, preflight_decision=preflight_decision)

        if preflight_decision["action"] in {"ask_clarification", "direct_message"}:
            if preflight_decision["reason"].startswith("security_"):
                metrics_collector.inc("security_blocks")
            result_payload = self._build_preflight_result_payload(preflight_decision)
            result_event = build_result_event(data=result_payload)
            logger.bind(
                **build_query_event_record(
                    layer="runtime",
                    action="query_preflight_event_emitted",
                    query_text=effective_query,
                    status="ok",
                    event=result_event,
                )
            ).info("query preflight emitted event")
            yield result_event

            self._record_session_turn(
                session_id=session_id,
                history=history,
                raw_query=query,
                effective_query=effective_query,
                action=preflight_decision["action"],
                clarification_questions=preflight_decision.get("clarification_questions", []),
                missing_slots=preflight_decision.get("missing_slots", []),
                summary=preflight_decision.get("message"),
            )

            completed_event = build_completed_event()
            elapsed_ms = (perf_counter() - started) * 1000
            metrics_collector.observe_latency("query_total", elapsed_ms)
            logger.bind(
                **build_query_event_record(
                    layer="runtime",
                    action="query_runtime_completed",
                    query_text=effective_query,
                    status="ok",
                    event=completed_event,
                    elapsed_ms=elapsed_ms,
                )
            ).info("query runtime completed")
            yield completed_event
            return

        # Step 4: LangGraph execution
        state = QueryInputState(query=effective_query)
        context = DataAgentContext(
            column_qdrant_repository=self.column_qdrant_repository,
            embedding_client=self.embedding_client,
            metric_qdrant_repository=self.metric_qdrant_repository,
            value_es_repository=self.value_es_repository,
            meta_mysql_repository=self.meta_mysql_repository,
            dw_mysql_repository=self.dw_mysql_repository,
            semantic_plan_provider=self.semantic_plan_provider,
            user_context=user_context,
            rbac_policy_engine=self.rbac_policy_engine,
        )
        graph_runner = self.graph_runner
        if graph_runner is None:
            graph_runner = self._default_graph_runner()
            self.graph_runner = graph_runner

        last_result_payload: Any = None
        try:
            async for chunk in graph_runner.astream(
                input=state, context=context, stream_mode="custom"
            ):
                event = normalize_graph_chunk(chunk)
                if event.get("type") == "result":
                    last_result_payload = (event.get("payload") or {}).get("data")
                logger.bind(
                    **build_query_event_record(
                        layer="runtime",
                        action="query_runtime_event_emitted",
                        query_text=effective_query,
                        status="ok",
                        event=event,
                    )
                ).info("query runtime emitted event")
                yield event

            # Populate cache for successful structured query results
            if (
                self.query_cache is not None
                and isinstance(last_result_payload, dict)
                and last_result_payload.get("kind") == "query_result"
            ):
                self.query_cache.set(
                    effective_query,
                    last_result_payload,
                    scope_key=scope_key,
                )

            self._record_session_turn(
                session_id=session_id,
                history=history,
                raw_query=query,
                effective_query=effective_query,
                action="run_query",
                result_payload=last_result_payload,
            )

            completed_event = build_completed_event()
            elapsed_ms = (perf_counter() - started) * 1000
            metrics_collector.inc("queries_succeeded")
            metrics_collector.observe_latency("query_total", elapsed_ms)
            logger.bind(
                **build_query_event_record(
                    layer="runtime",
                    action="query_runtime_completed",
                    query_text=effective_query,
                    status="ok",
                    event=completed_event,
                    elapsed_ms=elapsed_ms,
                )
            ).info("query runtime completed")
            yield completed_event
        except Exception as exc:
            elapsed_ms = (perf_counter() - started) * 1000
            metrics_collector.inc("queries_failed")
            metrics_collector.observe_latency("query_total", elapsed_ms)
            logger.bind(
                **build_query_lifecycle_record(
                    layer="runtime",
                    action="query_runtime_failed",
                    query_text=effective_query,
                    status="error",
                    elapsed_ms=elapsed_ms,
                    error_message=str(exc),
                )
            ).error("query runtime failed")
            raise

    def _record_session_turn(
        self,
        *,
        session_id: str | None,
        history: list[SessionTurn],
        raw_query: str,
        effective_query: str,
        action: str,
        clarification_questions: list[str] | None = None,
        missing_slots: list[str] | None = None,
        result_payload: Any = None,
        summary: str | None = None,
    ) -> None:
        if not session_id or self.session_store is None:
            return
        next_turn_id = (history[-1].turn_id + 1) if history else 1
        final_sql = None
        row_count = 0
        derived_summary = summary
        if isinstance(result_payload, dict):
            final_sql = result_payload.get("sql")
            rows = result_payload.get("rows")
            if isinstance(rows, list):
                row_count = len(rows)
            if not derived_summary:
                derived_summary = result_payload.get("summary")
        elif isinstance(result_payload, list):
            row_count = len(result_payload)

        self.session_store.append_turn(
            session_id,
            SessionTurn(
                turn_id=next_turn_id,
                raw_query=raw_query,
                effective_query=effective_query,
                action=action,
                clarification_questions=list(clarification_questions or []),
                missing_slots=list(missing_slots or []),
                final_sql=final_sql,
                row_count=row_count,
                summary=derived_summary,
            ),
        )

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
