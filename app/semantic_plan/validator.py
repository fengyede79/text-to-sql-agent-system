from __future__ import annotations

import json
import re

from pydantic import ValidationError

from app.semantic_plan.types import SemanticPlan


# Match strings that begin with a SQL statement verb — clearly SQL fragments.
# Single keywords like "from" or "where" embedded in natural text are NOT matched
# to avoid false positives on English brand names or mixed-language queries.
SQL_STATEMENT_PATTERN = re.compile(
    r"^\s*(select|insert|update|delete|drop|alter|create|truncate)\b",
    re.IGNORECASE,
)
# Match table.column style physical identifiers.
# Both sides must start with a letter or underscore to avoid false positives
# on version strings like "v2.0" or decimal numbers.
PHYSICAL_IDENTIFIER_PATTERN = re.compile(
    r"\b[a-zA-Z_]\w*\.[a-zA-Z_]\w*\b"
)


def strip_json_fences(raw_content: str) -> str:
    """Strip markdown JSON fences from raw content.

    Returns the inner text with fences removed. For extracting a parsed
    JSON object directly, use :func:`extract_json_object` instead.
    """
    content = raw_content.strip()

    # Try to extract content inside ```json ... ``` first
    fence_start = content.find("```json")
    if fence_start == -1:
        fence_start = content.find("```")
    if fence_start != -1:
        # Find the opening fence end
        fence_open_end = content.find("\n", fence_start)
        if fence_open_end == -1:
            fence_open_end = len(content)
        # Find closing ```
        fence_close = content.find("```", fence_open_end + 1)
        if fence_close != -1:
            content = content[fence_open_end + 1 : fence_close].strip()
        else:
            # No closing fence — take everything after the opening fence line
            content = content[fence_open_end + 1 :].strip()

    # Fallback: extract first { ... } block if json.loads would fail
    try:
        json.loads(content)
        return content
    except json.JSONDecodeError:
        first_brace = content.find("{")
        last_brace = content.rfind("}")
        if first_brace != -1 and last_brace > first_brace:
            candidate = content[first_brace : last_brace + 1]
            try:
                json.loads(candidate)
                return candidate
            except json.JSONDecodeError:
                pass
    return content


def extract_json_object(raw_content: str) -> str:
    """Extract the first JSON object string from raw model output.

    Handles fenced blocks, surrounding prose, and bare JSON.
    Returns a string that can be passed to ``json.loads()``.
    Raises ``ValueError`` if no valid JSON object can be found.
    """
    stripped = strip_json_fences(raw_content)
    try:
        json.loads(stripped)
        return stripped
    except json.JSONDecodeError:
        pass
    # Fallback: find first { ... } block
    first_brace = stripped.find("{")
    last_brace = stripped.rfind("}")
    if first_brace != -1 and last_brace > first_brace:
        candidate = stripped[first_brace : last_brace + 1]
        try:
            json.loads(candidate)
            return candidate
        except json.JSONDecodeError:
            pass
    raise ValueError("no JSON object found in content")


def _validate_retrieval_terms(plan: SemanticPlan, *, original_query: str) -> None:
    for term in plan.retrieval_queries:
        if SQL_STATEMENT_PATTERN.search(term):
            raise ValueError(f"retrieval query contains SQL fragment: {term}")
        if (
            PHYSICAL_IDENTIFIER_PATTERN.search(term)
            and term not in original_query
        ):
            raise ValueError(
                f"retrieval query contains hallucinated physical identifier: {term}"
            )


def parse_semantic_plan(raw_content: str, *, original_query: str) -> SemanticPlan:
    try:
        payload = json.loads(extract_json_object(raw_content))
        if not isinstance(payload, dict):
            raise TypeError("semantic plan payload must be a JSON object")
        if not payload.get("normalized_query"):
            payload["normalized_query"] = original_query
        if not payload.get("reason"):
            payload["reason"] = "semantic_plan"
        plan = SemanticPlan.model_validate(payload)
        _validate_retrieval_terms(plan, original_query=original_query)
        return plan
    except (json.JSONDecodeError, ValidationError, ValueError, TypeError) as exc:
        raise ValueError(f"semantic plan validation failed: {exc}") from exc
