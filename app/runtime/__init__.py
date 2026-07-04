from __future__ import annotations

__all__ = [
    "EmbeddingClient",
    "QueryInputState",
    "QueryRuntime",
    "HybridQueryPreflightDecider",
    "QueryPreflightDecision",
    "QueryPreflightDecider",
    "RuleBasedQueryPreflightDecider",
    "SemanticQueryPreflightDecider",
]


def __getattr__(name: str):
    if name == "EmbeddingClient":
        from app.agent.context import EmbeddingClient

        return EmbeddingClient
    if name in {
        "HybridQueryPreflightDecider",
        "QueryPreflightDecision",
        "QueryPreflightDecider",
        "RuleBasedQueryPreflightDecider",
        "SemanticQueryPreflightDecider",
    }:
        from app.runtime.query_preflight import (
            HybridQueryPreflightDecider,
            QueryPreflightDecider,
            QueryPreflightDecision,
            RuleBasedQueryPreflightDecider,
            SemanticQueryPreflightDecider,
        )

        exports = {
            "HybridQueryPreflightDecider": HybridQueryPreflightDecider,
            "QueryPreflightDecision": QueryPreflightDecision,
            "QueryPreflightDecider": QueryPreflightDecider,
            "RuleBasedQueryPreflightDecider": RuleBasedQueryPreflightDecider,
            "SemanticQueryPreflightDecider": SemanticQueryPreflightDecider,
        }
        return exports[name]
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
