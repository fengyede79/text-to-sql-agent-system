"""Thin application-layer adapter that emits SSE messages from QueryRuntime."""

from __future__ import annotations

import json

from app.runtime import QueryRuntime


class QueryService:
    """Thin application-layer adapter over QueryRuntime."""

    def __init__(self, runtime: QueryRuntime) -> None:
        self.runtime = runtime

    async def query(self, query: str):
        """Stream SSE-formatted messages for one query execution."""

        try:
            async for chunk in self.runtime.stream(query):
                yield f"data: {json.dumps(chunk, ensure_ascii=False, default=str)}\n\n"
        except Exception as exc:
            error = {"type": "error", "message": str(exc)}
            yield f"data: {json.dumps(error, ensure_ascii=False, default=str)}\n\n"
