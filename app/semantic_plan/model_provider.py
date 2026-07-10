"""Semantic Plan model provider — factory and concrete providers.

disabled  → returns None (extract_keywords falls back to legacy)
fixture   → returns a fixed SemanticPlan for testing
model     → HFLoRASemanticPlanProvider with lazy HF/PEFT loading
"""

from __future__ import annotations

import json
from typing import Any

from app.semantic_plan.compatibility import normalize_semantic_plan_payload
from app.semantic_plan.types import SemanticPlan

SFT_SYSTEM_PROMPT = (
    "你是一个电商数据分析助手。根据用户的自然语言问题，输出一个结构化的 SemanticPlan JSON 对象。\n\n"
    "规则：\n"
    "- 只输出 JSON，不要输出其他内容\n"
    "- 使用逻辑业务名称，不要使用物理表名或列名\n"
    "- retrieval_queries 中不要包含 SQL 或物理标识符\n"
    "- action 和 intent 必须匹配\n"
    "- confidence 必须是 0 到 1 之间的有限数字"
)


VALID_FIXTURE_PLAN = {
    "action": "run_query",
    "intent": "data_query",
    "normalized_query": "fixture",
    "metrics": ["fixture"],
    "dimensions": [],
    "filters": [],
    "time_range": {"text": "", "normalized": None, "grain": None},
    "comparison": {"type": "none", "direction": None, "limit": None, "text": ""},
    "missing_slots": [],
    "retrieval_queries": ["fixture"],
    "risk_flags": [],
    "confidence": 0.9,
    "reason": "fixture_provider",
}


class FixtureSemanticPlanProvider:
    """Test-only provider returning a fixed SemanticPlan."""

    def __init__(self, plan: dict[str, Any] | None = None) -> None:
        self.plan = SemanticPlan.model_validate(plan or VALID_FIXTURE_PLAN)

    async def get_plan(self, *, query: str) -> SemanticPlan:
        return self.plan


class HFLoRASemanticPlanProvider:
    """HuggingFace LoRA-backed SemanticPlan provider with lazy model loading.

    Model artifacts are loaded on first ``get_plan`` call to avoid importing
    torch/transformers/peft at module import time.  This keeps local tests
    lightweight (no GPU required).
    """

    def __init__(
        self,
        *,
        base_model_path: str,
        adapter_path: str,
        max_new_tokens: int,
        device: str,
    ) -> None:
        self.base_model_path = base_model_path
        self.adapter_path = adapter_path
        self.max_new_tokens = max_new_tokens
        self.device = device
        self._tokenizer: Any | None = None
        self._model: Any | None = None

    # ------------------------------------------------------------------
    # Lazy model loading
    # ------------------------------------------------------------------

    def _ensure_loaded(self) -> None:
        if self._tokenizer is not None and self._model is not None:
            return

        from transformers import AutoModelForCausalLM, AutoTokenizer
        from peft import PeftModel

        self._tokenizer = AutoTokenizer.from_pretrained(self.adapter_path, trust_remote_code=True)
        base_model = AutoModelForCausalLM.from_pretrained(self.base_model_path, trust_remote_code=True)
        self._model = PeftModel.from_pretrained(base_model, self.adapter_path)

        if self.device == "auto":
            import torch

            self._device = "cuda" if torch.cuda.is_available() else "cpu"
        else:
            self._device = self.device

        self._model.to(self._device)
        self._model.eval()

    # ------------------------------------------------------------------
    # Inference
    # ------------------------------------------------------------------

    async def get_plan(self, *, query: str) -> SemanticPlan:
        self._ensure_loaded()

        prompt = self._build_prompt(query)
        inputs = self._tokenizer(prompt, return_tensors="pt").to(self._device)

        import torch

        with torch.no_grad():
            outputs = self._model.generate(
                **inputs,
                max_new_tokens=self.max_new_tokens,
                do_sample=False,
            )

        generated_tokens = outputs[0][inputs["input_ids"].shape[1]:]
        raw_text = self._tokenizer.decode(generated_tokens, skip_special_tokens=True)

        plan_dict = self._extract_json(raw_text)
        return self._validate_plan_payload(plan_dict, query=query)

    def _validate_plan_payload(self, payload: dict[str, Any], *, query: str) -> SemanticPlan:
        compatibility = normalize_semantic_plan_payload(payload, query=query)
        if compatibility.plan is None:
            raise ValueError(f"semantic_plan_contract_rejected: {compatibility.reason}")
        try:
            return SemanticPlan.model_validate(compatibility.plan)
        except Exception as exc:
            raise ValueError(f"semantic_plan_validation_failed: {exc}") from exc

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _build_prompt(query: str) -> str:
        return (
            f"<|im_start|>system\n{SFT_SYSTEM_PROMPT}<|im_end|>\n"
            f"<|im_start|>user\n{query}<|im_end|>\n"
            "<|im_start|>assistant\n"
        )

    @staticmethod
    def _extract_json(text: str) -> dict[str, Any]:
        """Extract the first JSON object from *text*."""
        text = text.strip()
        # Try direct parse first
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass
        # Fall back to finding first { ... } block
        start = text.find("{")
        if start == -1:
            raise ValueError(f"no JSON object found in model output: {text[:200]}")
        depth = 0
        for i in range(start, len(text)):
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
                if depth == 0:
                    return json.loads(text[start : i + 1])
        raise ValueError(f"unterminated JSON object in model output: {text[:200]}")


class RemoteSemanticPlanProvider:
    """HTTP-based SemanticPlan provider that calls a remote inference server."""

    def __init__(
        self,
        *,
        remote_url: str,
        timeout_seconds: float,
        transport: Any | None = None,
    ) -> None:
        self.remote_url = remote_url
        self.timeout_seconds = timeout_seconds
        self._transport = transport

    async def get_plan(self, *, query: str) -> SemanticPlan:
        import httpx

        async with httpx.AsyncClient(
            timeout=self.timeout_seconds,
            transport=self._transport,
        ) as client:
            response = await client.post(self.remote_url, json={"query": query})

        if response.status_code != 200:
            raise RuntimeError(
                f"remote semantic plan request failed: {response.status_code} {response.text[:200]}"
            )

        payload = response.json()
        if payload.get("usable") is False:
            error = payload.get("error") or {}
            error_type = error.get("type", "unknown")
            reason = error.get("reason", "unknown")
            raise RuntimeError(f"remote semantic plan unusable: {error_type}: {reason}")
        plan_payload = payload.get("plan", payload)
        return SemanticPlan.model_validate(plan_payload)


def build_semantic_plan_provider(config) -> object | None:
    """Build a SemanticPlanProvider based on SemanticPlanRuntimeConfig.

    Returns ``None`` when provider_mode is ``"disabled"`` so that
    ``extract_keywords`` receives no provider and falls back to legacy.
    """
    if config.provider_mode == "disabled":
        return None
    if config.provider_mode == "fixture":
        return FixtureSemanticPlanProvider()
    if config.provider_mode == "model":
        if not config.base_model_path or not config.adapter_path:
            raise ValueError(
                "base_model_path and adapter_path are required for model provider"
            )
        return HFLoRASemanticPlanProvider(
            base_model_path=config.base_model_path,
            adapter_path=config.adapter_path,
            max_new_tokens=config.max_new_tokens,
            device=config.device,
        )
    if config.provider_mode == "remote":
        if not config.remote_url:
            raise ValueError("remote_url is required for remote provider")
        return RemoteSemanticPlanProvider(
            remote_url=config.remote_url,
            timeout_seconds=config.remote_timeout_seconds,
        )
    return None
