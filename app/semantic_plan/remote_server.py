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
        except ValueError as exc:
            message = str(exc)
            if message.startswith("semantic_plan_contract_rejected:"):
                reason = message.split(":", 1)[1].strip()
                return {
                    "plan": None,
                    "usable": False,
                    "error": {
                        "type": "contract_rejected",
                        "reason": reason,
                        "raw_keys": [],
                    },
                }
            if message.startswith("semantic_plan_validation_failed:"):
                return {
                    "plan": None,
                    "usable": False,
                    "error": {
                        "type": "validation_failed",
                        "reason": message.split(":", 1)[1].strip()[:500],
                        "raw_keys": [],
                    },
                }
            raise HTTPException(status_code=500, detail=message) from exc
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        return {"plan": plan.model_dump(), "usable": True}

    return app


def _build_provider_from_args(args: argparse.Namespace) -> Any:
    from app.semantic_plan.model_provider import HFLoRASemanticPlanProvider

    return HFLoRASemanticPlanProvider(
        base_model_path=args.base_model_path,
        adapter_path=args.adapter_path,
        max_new_tokens=args.max_new_tokens,
        device=args.device,
    )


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
