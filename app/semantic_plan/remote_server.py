"""Semantic Plan Remote Inference Server.

FastAPI app that wraps HFLoRASemanticPlanProvider and exposes it over HTTP.
Designed to run on DSW/GPU while local runs the full A/B eval.

Usage (DSW):
    python -m app.semantic_plan.remote_server \
        --base-model-path /path/to/base \
        --adapter-path /path/to/adapter
"""

from __future__ import annotations

import argparse
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel


class SemanticPlanRequest(BaseModel):
    query: str


def create_app(provider: Any) -> FastAPI:
    """Create a FastAPI app with health and semantic-plan endpoints."""
    app = FastAPI(title="Semantic Plan Remote Provider")

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/semantic-plan")
    async def semantic_plan(request: SemanticPlanRequest) -> dict[str, Any]:
        if provider is None:
            raise HTTPException(status_code=503, detail="provider unavailable")
        try:
            plan = await provider.get_plan(query=request.query)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        return {"plan": plan.model_dump()}

    return app


def _build_provider_from_args(args: argparse.Namespace) -> Any:
    from app.conf.app_config import SemanticPlanRuntimeConfig
    from app.semantic_plan.model_provider import build_semantic_plan_provider

    config = SemanticPlanRuntimeConfig(
        mode="assist",
        confidence_threshold=0.7,
        max_keywords=12,
        fallback_to_legacy=True,
        provider_mode="model",
        base_model_path=args.base_model_path,
        adapter_path=args.adapter_path,
        remote_url=None,
        remote_timeout_seconds=20,
        max_new_tokens=args.max_new_tokens,
        device=args.device,
    )
    return build_semantic_plan_provider(config)


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve SemanticPlan V1.1 model over HTTP.")
    parser.add_argument("--base-model-path", required=True)
    parser.add_argument("--adapter-path", required=True)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=7860)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--max-new-tokens", type=int, default=256)
    args = parser.parse_args()

    import uvicorn

    provider = _build_provider_from_args(args)
    app = create_app(provider)
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
