"""Semantic Plan compatibility normalizer.

Normalizes compact or alternate-format model output into canonical
SemanticPlan-compatible dicts. Does not import torch/transformers/peft.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel


class SemanticPlanCompatibilityResult(BaseModel):
    status: Literal["normalized", "already_canonical", "rejected"]
    plan: dict[str, Any] | None
    reason: str
    raw_keys: list[str]


_KEY_MAP = {
    "a": "action",
    "cmd": "action",
    "i": "intent",
    "q": "normalized_query",
    "nq": "normalized_query",
    "m": "metrics",
    "d": "dimensions",
    "f": "filters",
    "t": "time_range",
    "tr": "time_range",
    "c": "comparison",
    "cmp": "comparison",
    "ms": "missing_slots",
    "rq": "retrieval_queries",
    "r": "retrieval_queries",
    "rf": "risk_flags",
    "conf": "confidence",
    "p": "confidence",
    "why": "reason",
    "e": "reason",
}

_CANONICAL_KEYS = {
    "action",
    "intent",
    "normalized_query",
    "metrics",
    "dimensions",
    "filters",
    "time_range",
    "comparison",
    "missing_slots",
    "retrieval_queries",
    "risk_flags",
    "confidence",
    "reason",
}


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _normalize_filters(value: Any) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for item in _as_list(value):
        if isinstance(item, dict):
            result.append(
                {
                    "text": str(item.get("text") or item.get("value") or item.get("name") or "").strip(),
                    "operator": item.get("operator") or item.get("op") or "=",
                    "semantic_type": item.get("semantic_type") or item.get("type") or "unknown",
                }
            )
        else:
            text = str(item).strip()
            if text:
                result.append({"text": text, "operator": "=", "semantic_type": "unknown"})
    return [item for item in result if item["text"]]


def normalize_semantic_plan_payload(
    payload: dict[str, Any],
    *,
    query: str,
) -> SemanticPlanCompatibilityResult:
    raw_keys = sorted(str(key) for key in payload.keys())

    if _CANONICAL_KEYS.issubset(payload.keys()):
        return SemanticPlanCompatibilityResult(
            status="already_canonical",
            plan=dict(payload),
            reason="canonical_payload",
            raw_keys=raw_keys,
        )

    normalized: dict[str, Any] = {}
    changed = False
    for key, value in payload.items():
        target = _KEY_MAP.get(str(key), str(key))
        changed = changed or target != key
        if target in _CANONICAL_KEYS and target not in normalized:
            normalized[target] = value

    if "action" not in normalized:
        return SemanticPlanCompatibilityResult(status="rejected", plan=None, reason="missing_action", raw_keys=raw_keys)
    if "intent" not in normalized:
        return SemanticPlanCompatibilityResult(status="rejected", plan=None, reason="missing_intent", raw_keys=raw_keys)

    normalized.setdefault("normalized_query", query)
    normalized["metrics"] = [str(item).strip() for item in _as_list(normalized.get("metrics")) if str(item).strip()]
    normalized["dimensions"] = [str(item).strip() for item in _as_list(normalized.get("dimensions")) if str(item).strip()]
    normalized["filters"] = _normalize_filters(normalized.get("filters"))
    normalized.setdefault("time_range", None)
    normalized.setdefault("comparison", {"type": "none", "direction": None, "limit": None, "text": ""})
    normalized["missing_slots"] = [str(item).strip() for item in _as_list(normalized.get("missing_slots")) if str(item).strip()]
    normalized["retrieval_queries"] = [
        str(item).strip() for item in _as_list(normalized.get("retrieval_queries")) if str(item).strip()
    ]
    normalized["risk_flags"] = [str(item).strip() for item in _as_list(normalized.get("risk_flags")) if str(item).strip()]
    normalized.setdefault("confidence", 0.0)
    normalized.setdefault("reason", "compatibility_default")

    if normalized["action"] == "ask_clarification" and not normalized["missing_slots"]:
        return SemanticPlanCompatibilityResult(
            status="rejected",
            plan=None,
            reason="clarification_missing_slots",
            raw_keys=raw_keys,
        )
    if normalized["intent"] == "security_risk" and not normalized["risk_flags"]:
        return SemanticPlanCompatibilityResult(
            status="rejected",
            plan=None,
            reason="security_risk_missing_flags",
            raw_keys=raw_keys,
        )
    if (
        normalized["action"] == "run_query"
        and not normalized["retrieval_queries"]
        and (
            normalized["metrics"]
            or normalized["dimensions"]
            or normalized["filters"]
            or normalized["time_range"] is not None
            or normalized["normalized_query"]
        )
    ):
        normalized["retrieval_queries"] = [normalized["normalized_query"]]

    return SemanticPlanCompatibilityResult(
        status="normalized" if changed else "already_canonical",
        plan=normalized,
        reason="compact_keys_mapped" if changed else "canonical_payload",
        raw_keys=raw_keys,
    )
