from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field


class ShadowRuntimeConfig(BaseModel):
    enabled: bool = False
    run_name: str = "semantic-plan-sft-v1-1"
    base_model_path: Path | None = None
    adapter_path: Path | None = None
    output_dir: Path = Path("training/semantic_plan/artifacts/shadow")
    max_new_tokens: int = 256
    timeout_ms: int = 3000
    fail_closed: bool = True


class ShadowInferenceResult(BaseModel):
    raw_prediction: str
    parse_valid: bool
    schema_valid: bool
    semantic_plan: dict[str, Any] | None
    error: str | None
    latency_ms: int


class ShadowSemanticPlanRecord(BaseModel):
    query_id: str
    input: str
    run_name: str
    raw_prediction: str
    parse_valid: bool
    schema_valid: bool
    semantic_plan: dict[str, Any] | None
    error: str | None
    latency_ms: int = Field(ge=0)
    created_at: str

    @classmethod
    def from_result(
        cls,
        *,
        query_id: str,
        input: str,
        run_name: str,
        result: ShadowInferenceResult,
    ) -> "ShadowSemanticPlanRecord":
        return cls(
            query_id=query_id,
            input=input,
            run_name=run_name,
            raw_prediction=result.raw_prediction,
            parse_valid=result.parse_valid,
            schema_valid=result.schema_valid,
            semantic_plan=result.semantic_plan,
            error=result.error,
            latency_ms=result.latency_ms,
            created_at=datetime.now(timezone.utc).isoformat(),
        )
