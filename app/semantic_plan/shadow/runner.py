from __future__ import annotations

import json
import time

from app.semantic_plan.shadow.backends import ShadowBackend
from app.semantic_plan.shadow.types import (
    ShadowInferenceResult,
    ShadowRuntimeConfig,
    ShadowSemanticPlanRecord,
)
from app.semantic_plan.types import SemanticPlan


class SemanticPlanShadowRunner:
    def __init__(self, *, config: ShadowRuntimeConfig, backend: ShadowBackend) -> None:
        self.config = config
        self.backend = backend

    def run(self, *, query_id: str, input_text: str) -> ShadowSemanticPlanRecord:
        started = time.perf_counter()
        try:
            if not self.config.enabled:
                raise RuntimeError("shadow disabled")
            raw_prediction = self.backend.predict(input_text)
            parsed = json.loads(raw_prediction)
            plan = SemanticPlan.model_validate(parsed)
            result = ShadowInferenceResult(
                raw_prediction=raw_prediction,
                parse_valid=True,
                schema_valid=True,
                semantic_plan=plan.model_dump(mode="json"),
                error=None,
                latency_ms=self._elapsed_ms(started),
            )
        except json.JSONDecodeError as exc:
            result = ShadowInferenceResult(
                raw_prediction=getattr(exc, "doc", "") or "",
                parse_valid=False,
                schema_valid=False,
                semantic_plan=None,
                error=f"json parse failed: {exc}",
                latency_ms=self._elapsed_ms(started),
            )
        except Exception as exc:
            result = ShadowInferenceResult(
                raw_prediction="",
                parse_valid=False,
                schema_valid=False,
                semantic_plan=None,
                error=str(exc),
                latency_ms=self._elapsed_ms(started),
            )
        return ShadowSemanticPlanRecord.from_result(
            query_id=query_id,
            input=input_text,
            run_name=self.config.run_name,
            result=result,
        )

    @staticmethod
    def _elapsed_ms(started: float) -> int:
        return max(0, int((time.perf_counter() - started) * 1000))
