"""Thin application-layer adapter that emits SSE messages from QueryRuntime."""

from __future__ import annotations

import json
from time import perf_counter
from typing import Any

from app.core.log import logger
from app.events import build_error_event
from app.observability import build_query_event_record, build_query_lifecycle_record
from app.runtime import QueryRuntime


class QueryService:
    """Thin application-layer adapter over QueryRuntime."""

    def __init__(self, runtime: QueryRuntime) -> None:
        self.runtime = runtime

    async def query(
        self,
        query: str,
        *,
        session_id: str | None = None,
        user_context: Any | None = None,
    ):
        """Stream SSE-formatted messages for one query execution."""

        started = perf_counter()
        logger.bind(
            **build_query_lifecycle_record(
                layer="service",
                action="query_service_started",
                query_text=query,
                status="started",
            )
        ).info("query service started")

        stream_kwargs: dict[str, Any] = {}
        if session_id is not None:
            stream_kwargs["session_id"] = session_id
        if user_context is not None:
            stream_kwargs["user_context"] = user_context

        try:
            async for event in self.runtime.stream(query, **stream_kwargs):
                logger.bind(
                    **build_query_event_record(
                        layer="service",
                        action="query_service_event_forwarded",
                        query_text=query,
                        status="ok",
                        event=event,
                    )
                ).info("query service forwarded event")
                yield f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"

            elapsed_ms = (perf_counter() - started) * 1000
            logger.bind(
                **build_query_lifecycle_record(
                    layer="service",
                    action="query_service_completed",
                    query_text=query,
                    status="ok",
                    elapsed_ms=elapsed_ms,
                    terminal_state="completed",
                )
            ).info("query service completed")
        except Exception as exc:
            error_event = build_error_event(message=str(exc))
            elapsed_ms = (perf_counter() - started) * 1000
            logger.bind(
                **build_query_event_record(
                    layer="service",
                    action="query_service_failed",
                    query_text=query,
                    status="error",
                    event=error_event,
                    elapsed_ms=elapsed_ms,
                )
            ).error("query service failed")
            yield f"data: {json.dumps(error_event, ensure_ascii=False, default=str)}\n\n"
