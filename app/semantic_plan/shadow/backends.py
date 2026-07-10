from __future__ import annotations

import json
from typing import Any, Protocol


class ShadowBackend(Protocol):
    def predict(self, input_text: str) -> str:
        """Return raw SemanticPlan model text for an input query."""


class DisabledShadowBackend:
    def predict(self, input_text: str) -> str:
        raise RuntimeError("shadow disabled")


class FixtureShadowBackend:
    def __init__(self, raw_prediction: dict[str, Any] | str) -> None:
        self.raw_prediction = raw_prediction

    def predict(self, input_text: str) -> str:
        if isinstance(self.raw_prediction, str):
            return self.raw_prediction
        return json.dumps(self.raw_prediction, ensure_ascii=False)


class ModelShadowBackend:
    def __init__(
        self,
        *,
        base_model_path: str,
        adapter_path: str,
        max_new_tokens: int = 256,
    ) -> None:
        self.base_model_path = base_model_path
        self.adapter_path = adapter_path
        self.max_new_tokens = max_new_tokens
        self._model = None
        self._tokenizer = None

    def predict(self, input_text: str) -> str:
        raise RuntimeError(
            "shadow model backend unavailable in this implementation phase; "
            "wire Transformers/PEFT only after offline replay contract is stable"
        )
