from __future__ import annotations

__all__ = ["EmbeddingClient", "QueryInputState", "QueryRuntime"]


def __getattr__(name: str):
    if name == "EmbeddingClient":
        from app.agent.context import EmbeddingClient

        return EmbeddingClient
    if name in {"QueryInputState", "QueryRuntime"}:
        from app.runtime.query_runtime import QueryInputState, QueryRuntime

        exports = {
            "QueryInputState": QueryInputState,
            "QueryRuntime": QueryRuntime,
        }
        return exports[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(__all__)
