# Semantic Plan Contract Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the deterministic `app.semantic_plan` contract layer: schema, parser, validation, semantic keyword builder, and focused tests.

**Architecture:** Add a small runtime package that mirrors the existing preflight parser style but keeps semantic planning separate from query routing. The package exposes typed Pydantic models, a fail-closed JSON parser, and a deterministic keyword builder that later phases can use before touching `extract_keywords`.

**Tech Stack:** Python 3.11, Pydantic v2, pytest, existing `uv` test runner.

## Global Constraints

- Do not call any live model or external service.
- Do not modify `extract_keywords`, `DataAgentState`, `QueryRuntime`, LangGraph edges, or app config in this step.
- Do not create training data or eval scripts in this step.
- Semantic plans output logical slots only; do not accept hallucinated physical `table.column` terms unless they appear verbatim in the original query.
- Invalid semantic plan output must fail closed with `ValueError`.
- JSON extraction must tolerate fenced JSON and common explanatory model text, but still fail closed when no JSON object can be parsed.
- Confidence must be finite and within `[0.0, 1.0]`; `NaN`, `inf`, and `-inf` are invalid.
- Model-controlled text fields must have explicit length bounds.
- `build_semantic_keywords()` must reject `max_keywords < 1`.
- Keep behavior deterministic and covered by unit tests under `tests/semantic_plan/`.

---

## File Structure

Create:

- `app/semantic_plan/__init__.py`: package exports for Step 1 public APIs.
- `app/semantic_plan/types.py`: literals, Pydantic models, model validators, and keyword build result type.
- `app/semantic_plan/validator.py`: robust JSON extraction and `parse_semantic_plan()`.
- `app/semantic_plan/keyword_builder.py`: deterministic semantic keyword extraction.
- `tests/semantic_plan/__init__.py`: test package marker.
- `tests/semantic_plan/test_validator.py`: parser and schema validation tests.
- `tests/semantic_plan/test_keyword_builder.py`: semantic keyword builder tests.

No existing runtime graph files should be changed in this step.

---

### Task 1: Add SemanticPlan Types and Validation Rules

**Files:**
- Create: `app/semantic_plan/types.py`
- Create: `app/semantic_plan/__init__.py`
- Create: `tests/semantic_plan/__init__.py`
- Create: `tests/semantic_plan/test_validator.py`

**Interfaces:**
- Produces: `SemanticPlan`, `PlanFilter`, `PlanTimeRange`, `PlanComparison`, `SemanticKeywordBuildResult`
- Produces: model validation errors consumed by `parse_semantic_plan()` in Task 2

- [ ] **Step 1: Write failing schema tests**

Create `tests/semantic_plan/__init__.py` as an empty file.

Create `tests/semantic_plan/test_validator.py`:

```python
import json

import pytest
from pydantic import ValidationError

from app.semantic_plan.types import SemanticPlan


def _valid_payload(**overrides):
    payload = {
        "action": "run_query",
        "intent": "data_query",
        "normalized_query": "最近7天各门店销售额排名",
        "metrics": ["销售额"],
        "dimensions": ["门店"],
        "filters": [{"text": "华北地区", "semantic_type": "region"}],
        "time_range": {"text": "最近7天", "grain": "day"},
        "comparison": {
            "type": "ranking",
            "direction": "desc",
            "limit": 10,
            "text": "排名",
        },
        "missing_slots": [],
        "retrieval_queries": ["销售额", "门店", "华北地区", "最近7天"],
        "risk_flags": [],
        "confidence": 0.91,
        "reason": "normal_business_query",
    }
    payload.update(overrides)
    return payload


def test_semantic_plan_accepts_valid_business_query():
    plan = SemanticPlan.model_validate(_valid_payload())

    assert plan.action == "run_query"
    assert plan.intent == "data_query"
    assert plan.metrics == ["销售额"]
    assert plan.dimensions == ["门店"]
    assert plan.filters[0].text == "华北地区"


def test_semantic_plan_coerces_none_lists_to_empty_lists():
    plan = SemanticPlan.model_validate(
        _valid_payload(metrics=None, dimensions=None, filters=None, retrieval_queries=None)
    )

    assert plan.metrics == []
    assert plan.dimensions == []
    assert plan.filters == []
    assert plan.retrieval_queries == []


def test_semantic_plan_strips_blank_and_duplicate_list_values():
    plan = SemanticPlan.model_validate(
        _valid_payload(
            metrics=["销售额", "", "销售额", "  "],
            dimensions=["门店", "门店"],
            retrieval_queries=["销售额", "门店", "销售额"],
        )
    )

    assert plan.metrics == ["销售额"]
    assert plan.dimensions == ["门店"]
    assert plan.retrieval_queries == ["销售额", "门店"]


def test_semantic_plan_rejects_action_intent_conflict():
    with pytest.raises(ValidationError, match="action and intent are inconsistent"):
        SemanticPlan.model_validate(_valid_payload(action="run_query", intent="chitchat"))


def test_semantic_plan_rejects_clarification_without_missing_slots():
    with pytest.raises(ValidationError, match="clarification plan has no missing slots"):
        SemanticPlan.model_validate(
            _valid_payload(
                action="ask_clarification",
                intent="ambiguous_data_query",
                metrics=[],
                dimensions=[],
                filters=[],
                time_range=None,
                comparison=None,
                retrieval_queries=[],
                missing_slots=[],
            )
        )


def test_semantic_plan_rejects_security_risk_without_flags():
    with pytest.raises(ValidationError, match="security risk plan has no risk flags"):
        SemanticPlan.model_validate(
            _valid_payload(
                action="direct_message",
                intent="security_risk",
                metrics=[],
                dimensions=[],
                filters=[],
                time_range=None,
                comparison=None,
                retrieval_queries=[],
                risk_flags=[],
            )
        )


def test_semantic_plan_rejects_run_query_without_retrieval_signal():
    with pytest.raises(ValidationError, match="run query plan has no retrieval signal"):
        SemanticPlan.model_validate(
            _valid_payload(
                metrics=[],
                dimensions=[],
                filters=[],
                time_range=None,
                comparison=None,
                retrieval_queries=[],
            )
        )


def test_semantic_plan_rejects_invalid_confidence():
    with pytest.raises(ValidationError):
        SemanticPlan.model_validate(_valid_payload(confidence=1.5))


def test_semantic_plan_rejects_non_finite_confidence():
    for value in [float("nan"), float("inf"), float("-inf")]:
        with pytest.raises(ValidationError, match="confidence must be finite"):
            SemanticPlan.model_validate(_valid_payload(confidence=value))


def test_semantic_plan_rejects_overlong_reason():
    with pytest.raises(ValidationError):
        SemanticPlan.model_validate(_valid_payload(reason="x" * 301))
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```powershell
uv run pytest tests/semantic_plan/test_validator.py -q
```

Expected: FAIL because `app.semantic_plan.types` does not exist.

- [ ] **Step 3: Implement semantic plan types**

Create `app/semantic_plan/types.py`:

```python
from __future__ import annotations

from typing import Literal

import math

from pydantic import BaseModel, Field, field_validator, model_validator


SemanticPlanAction = Literal["run_query", "ask_clarification", "direct_message"]
SemanticPlanIntent = Literal[
    "data_query",
    "ambiguous_data_query",
    "unsupported",
    "chitchat",
    "security_risk",
]
ComparisonType = Literal["none", "ranking", "trend", "wow", "mom", "yoy", "difference"]
SortDirection = Literal["asc", "desc"]
TimeGrain = Literal["day", "week", "month", "quarter", "year"]
FilterOperator = Literal["=", "!=", ">", ">=", "<", "<=", "contains", "in"]
FilterSemanticType = Literal[
    "region",
    "store",
    "product",
    "customer",
    "channel",
    "membership",
    "date",
    "unknown",
]


MAX_QUERY_LENGTH = 500
MAX_REASON_LENGTH = 300
MAX_ITEM_LENGTH = 100


def _normalize_text_items(value):
    if value is None:
        return []
    result: list[str] = []
    seen: set[str] = set()
    for item in value:
        text = str(item).strip()
        if not text or text in seen:
            continue
        seen.add(text)
        result.append(text)
    return result


class PlanTimeRange(BaseModel):
    text: str = Field(max_length=MAX_ITEM_LENGTH)
    normalized: str | None = Field(default=None, max_length=MAX_ITEM_LENGTH)
    grain: TimeGrain | None = None


class PlanComparison(BaseModel):
    type: ComparisonType = "none"
    direction: SortDirection | None = None
    limit: int | None = Field(default=None, ge=1, le=100)
    text: str | None = Field(default=None, max_length=MAX_ITEM_LENGTH)


class PlanFilter(BaseModel):
    text: str = Field(max_length=MAX_ITEM_LENGTH)
    operator: FilterOperator = "="
    semantic_type: FilterSemanticType = "unknown"


class SemanticPlan(BaseModel):
    action: SemanticPlanAction
    intent: SemanticPlanIntent
    normalized_query: str = Field(max_length=MAX_QUERY_LENGTH)
    metrics: list[str] = Field(default_factory=list)
    dimensions: list[str] = Field(default_factory=list)
    filters: list[PlanFilter] = Field(default_factory=list)
    time_range: PlanTimeRange | None = None
    comparison: PlanComparison | None = None
    missing_slots: list[str] = Field(default_factory=list)
    retrieval_queries: list[str] = Field(default_factory=list)
    risk_flags: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str = Field(max_length=MAX_REASON_LENGTH)

    @field_validator("metrics", "dimensions", "missing_slots", "retrieval_queries", "risk_flags", mode="before")
    @classmethod
    def _coerce_text_lists(cls, value):
        return _normalize_text_items(value)

    @field_validator("metrics", "dimensions", "missing_slots", "retrieval_queries", "risk_flags")
    @classmethod
    def _validate_text_item_lengths(cls, value):
        for item in value:
            if len(item) > MAX_ITEM_LENGTH:
                raise ValueError("semantic plan text item is too long")
        return value

    @field_validator("confidence")
    @classmethod
    def _validate_finite_confidence(cls, value):
        if not math.isfinite(value):
            raise ValueError("confidence must be finite")
        return value

    @field_validator("filters", mode="before")
    @classmethod
    def _coerce_filters(cls, value):
        if value is None:
            return []
        return value

    @model_validator(mode="after")
    def _validate_semantic_contract(self):
        allowed = {
            "run_query": {"data_query"},
            "ask_clarification": {"data_query", "ambiguous_data_query"},
            "direct_message": {"unsupported", "chitchat", "security_risk"},
        }
        if self.intent not in allowed[self.action]:
            raise ValueError("action and intent are inconsistent")
        if self.action == "ask_clarification" and not self.missing_slots:
            raise ValueError("clarification plan has no missing slots")
        if self.intent == "security_risk" and not self.risk_flags:
            raise ValueError("security risk plan has no risk flags")
        if self.action == "run_query" and not self.has_retrieval_signal():
            raise ValueError("run query plan has no retrieval signal")
        return self

    def has_retrieval_signal(self) -> bool:
        return any(
            [
                self.retrieval_queries,
                self.metrics,
                self.dimensions,
                self.filters,
                self.time_range is not None,
            ]
        )


class SemanticKeywordBuildResult(BaseModel):
    status: Literal["used", "skipped", "low_confidence", "invalid_action", "empty"]
    semantic_keywords_used: bool
    semantic_keywords: list[str] = Field(default_factory=list)
    reason: str
```

Create `app/semantic_plan/__init__.py`:

```python
from app.semantic_plan.types import (
    PlanComparison,
    PlanFilter,
    PlanTimeRange,
    SemanticKeywordBuildResult,
    SemanticPlan,
)

__all__ = [
    "PlanComparison",
    "PlanFilter",
    "PlanTimeRange",
    "SemanticKeywordBuildResult",
    "SemanticPlan",
]
```

- [ ] **Step 4: Run schema tests**

Run:

```powershell
uv run pytest tests/semantic_plan/test_validator.py -q
```

Expected: PASS for the schema tests added in Task 1.

- [ ] **Step 5: Commit**

Run:

```powershell
git add app/semantic_plan/__init__.py app/semantic_plan/types.py tests/semantic_plan/__init__.py tests/semantic_plan/test_validator.py
git commit -m "feat: add semantic plan contract types"
```

---

### Task 2: Add Fail-Closed Semantic Plan Parser

**Files:**
- Create: `app/semantic_plan/validator.py`
- Modify: `app/semantic_plan/__init__.py`
- Modify: `tests/semantic_plan/test_validator.py`

**Interfaces:**
- Consumes: `SemanticPlan`
- Produces: `strip_json_fences(raw_content: str) -> str`
- Produces: `extract_json_object(raw_content: str) -> str`
- Produces: `parse_semantic_plan(raw_content: str, *, original_query: str) -> SemanticPlan`

- [ ] **Step 1: Add failing parser tests**

Append to `tests/semantic_plan/test_validator.py`:

```python
from app.semantic_plan.validator import extract_json_object, parse_semantic_plan, strip_json_fences


def test_strip_json_fences_handles_json_code_block():
    raw = '```json\n{"action": "run_query"}\n```'

    assert strip_json_fences(raw) == '{"action": "run_query"}'


def test_extract_json_object_prefers_first_fenced_json_block():
    raw = 'Here is the plan:\n```json\n{"action": "run_query"}\n```\nHope this helps.'

    assert extract_json_object(raw) == '{"action": "run_query"}'


def test_extract_json_object_falls_back_to_first_brace_and_last_brace():
    raw = 'Here is the plan: {"action": "run_query"} Hope this helps.'

    assert extract_json_object(raw) == '{"action": "run_query"}'


def test_parse_semantic_plan_accepts_json_fenced_model_output():
    payload = _valid_payload(normalized_query="")
    raw = "```json\n" + json.dumps(payload, ensure_ascii=False) + "\n```"

    plan = parse_semantic_plan(raw, original_query="最近7天各门店销售额排名")

    assert plan.normalized_query == "最近7天各门店销售额排名"
    assert plan.metrics == ["销售额"]


def test_parse_semantic_plan_rejects_malformed_json():
    with pytest.raises(ValueError, match="semantic plan validation failed"):
        parse_semantic_plan("{bad json", original_query="最近7天销售额")


def test_parse_semantic_plan_rejects_invalid_schema():
    payload = _valid_payload(action="run_query", intent="chitchat")

    with pytest.raises(ValueError, match="semantic plan validation failed"):
        parse_semantic_plan(json.dumps(payload, ensure_ascii=False), original_query="hello")
```

- [ ] **Step 2: Run parser tests to verify they fail**

Run:

```powershell
uv run pytest tests/semantic_plan/test_validator.py -q
```

Expected: FAIL because `app.semantic_plan.validator` does not exist.

- [ ] **Step 3: Implement parser**

Create `app/semantic_plan/validator.py`:

```python
from __future__ import annotations

import json
import re

from pydantic import ValidationError

from app.semantic_plan.types import SemanticPlan


FENCED_JSON_PATTERN = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)


def strip_json_fences(raw_content: str) -> str:
    content = raw_content.strip()
    if content.startswith("```json"):
        content = content.removeprefix("```json").strip()
    elif content.startswith("```"):
        content = content.removeprefix("```").strip()
    if content.endswith("```"):
        content = content.removesuffix("```").strip()
    return content


def extract_json_object(raw_content: str) -> str:
    content = raw_content.strip()
    fenced = FENCED_JSON_PATTERN.search(content)
    if fenced is not None:
        return fenced.group(1).strip()
    if content.startswith("{") and content.endswith("}"):
        return content
    start = content.find("{")
    end = content.rfind("}")
    if start != -1 and end != -1 and start < end:
        return content[start : end + 1].strip()
    return strip_json_fences(content)


def parse_semantic_plan(raw_content: str, *, original_query: str) -> SemanticPlan:
    try:
        payload = json.loads(extract_json_object(raw_content))
        if not payload.get("normalized_query"):
            payload["normalized_query"] = original_query
        if not payload.get("reason"):
            payload["reason"] = "semantic_plan"
        return SemanticPlan.model_validate(payload)
    except (json.JSONDecodeError, ValidationError, ValueError, TypeError) as exc:
        raise ValueError(f"semantic plan validation failed: {exc}") from exc
```

Modify `app/semantic_plan/__init__.py`:

```python
from app.semantic_plan.types import (
    PlanComparison,
    PlanFilter,
    PlanTimeRange,
    SemanticKeywordBuildResult,
    SemanticPlan,
)
from app.semantic_plan.validator import extract_json_object, parse_semantic_plan, strip_json_fences

__all__ = [
    "PlanComparison",
    "PlanFilter",
    "PlanTimeRange",
    "SemanticKeywordBuildResult",
    "SemanticPlan",
    "extract_json_object",
    "parse_semantic_plan",
    "strip_json_fences",
]
```

- [ ] **Step 4: Run parser tests**

Run:

```powershell
uv run pytest tests/semantic_plan/test_validator.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

Run:

```powershell
git add app/semantic_plan/__init__.py app/semantic_plan/validator.py tests/semantic_plan/test_validator.py
git commit -m "feat: add semantic plan parser"
```

---

### Task 3: Add Physical Identifier and SQL Fragment Guardrails

**Files:**
- Modify: `app/semantic_plan/validator.py`
- Modify: `tests/semantic_plan/test_validator.py`

**Interfaces:**
- Consumes: `parse_semantic_plan(raw_content, original_query=...)`
- Produces: guardrail rejection before returning `SemanticPlan`

- [ ] **Step 1: Add failing guardrail tests**

Append to `tests/semantic_plan/test_validator.py`:

```python
def test_parse_semantic_plan_rejects_sql_fragment_retrieval_query():
    payload = _valid_payload(retrieval_queries=["SELECT * FROM fact_order"])

    with pytest.raises(ValueError, match="semantic plan validation failed"):
        parse_semantic_plan(json.dumps(payload, ensure_ascii=False), original_query="最近7天销售额")


def test_parse_semantic_plan_rejects_hallucinated_physical_identifier():
    payload = _valid_payload(retrieval_queries=["fact_order.order_amount"])

    with pytest.raises(ValueError, match="semantic plan validation failed"):
        parse_semantic_plan(json.dumps(payload, ensure_ascii=False), original_query="最近7天销售额")


def test_parse_semantic_plan_allows_verbatim_physical_looking_user_input():
    payload = _valid_payload(retrieval_queries=["fact_order.order_amount"])

    plan = parse_semantic_plan(
        json.dumps(payload, ensure_ascii=False),
        original_query="fact_order.order_amount 最近7天求和",
    )

    assert plan.retrieval_queries == ["fact_order.order_amount"]


def test_parse_semantic_plan_allows_version_like_retrieval_query():
    payload = _valid_payload(retrieval_queries=["v2.0"])

    plan = parse_semantic_plan(json.dumps(payload, ensure_ascii=False), original_query="v2.0版本销售额")

    assert plan.retrieval_queries == ["v2.0"]


def test_parse_semantic_plan_allows_lone_where_word():
    payload = _valid_payload(retrieval_queries=["where"])

    plan = parse_semantic_plan(json.dumps(payload, ensure_ascii=False), original_query="where 门店销售额")

    assert plan.retrieval_queries == ["where"]
```

- [ ] **Step 2: Run guardrail tests to verify they fail**

Run:

```powershell
uv run pytest tests/semantic_plan/test_validator.py -q
```

Expected: FAIL because parser does not yet reject SQL fragments or physical identifiers.

- [ ] **Step 3: Implement guardrails**

Modify `app/semantic_plan/validator.py`:

```python
from __future__ import annotations

import json
import re

from pydantic import ValidationError

from app.semantic_plan.types import SemanticPlan


FENCED_JSON_PATTERN = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)
STRONG_SQL_PATTERN = re.compile(
    r"\b(select|insert|update|delete|drop|alter|create|truncate)\b",
    re.IGNORECASE,
)
WEAK_SQL_PATTERN = re.compile(r"\b(from|where|join)\b", re.IGNORECASE)
SQL_STRUCTURE_PATTERN = re.compile(r"(\*|;|--)")
PHYSICAL_IDENTIFIER_PATTERN = re.compile(r"\b[a-zA-Z_][a-zA-Z0-9_]*\.[a-zA-Z_][a-zA-Z0-9_]*\b")


def strip_json_fences(raw_content: str) -> str:
    content = raw_content.strip()
    if content.startswith("```json"):
        content = content.removeprefix("```json").strip()
    elif content.startswith("```"):
        content = content.removeprefix("```").strip()
    if content.endswith("```"):
        content = content.removesuffix("```").strip()
    return content


def extract_json_object(raw_content: str) -> str:
    content = raw_content.strip()
    fenced = FENCED_JSON_PATTERN.search(content)
    if fenced is not None:
        return fenced.group(1).strip()
    if content.startswith("{") and content.endswith("}"):
        return content
    start = content.find("{")
    end = content.rfind("}")
    if start != -1 and end != -1 and start < end:
        return content[start : end + 1].strip()
    return strip_json_fences(content)


def _contains_sql_fragment(term: str) -> bool:
    if STRONG_SQL_PATTERN.search(term):
        return True
    return bool(
        WEAK_SQL_PATTERN.search(term)
        and (SQL_STRUCTURE_PATTERN.search(term) or PHYSICAL_IDENTIFIER_PATTERN.search(term))
    )


def _validate_retrieval_terms(plan: SemanticPlan, *, original_query: str) -> None:
    for term in plan.retrieval_queries:
        if _contains_sql_fragment(term):
            raise ValueError(f"retrieval query contains SQL fragment: {term}")
        if PHYSICAL_IDENTIFIER_PATTERN.search(term) and term not in original_query:
            raise ValueError(f"retrieval query contains hallucinated physical identifier: {term}")


def parse_semantic_plan(raw_content: str, *, original_query: str) -> SemanticPlan:
    try:
        payload = json.loads(extract_json_object(raw_content))
        if not payload.get("normalized_query"):
            payload["normalized_query"] = original_query
        if not payload.get("reason"):
            payload["reason"] = "semantic_plan"
        plan = SemanticPlan.model_validate(payload)
        _validate_retrieval_terms(plan, original_query=original_query)
        return plan
    except (json.JSONDecodeError, ValidationError, ValueError, TypeError) as exc:
        raise ValueError(f"semantic plan validation failed: {exc}") from exc
```

- [ ] **Step 4: Run validator tests**

Run:

```powershell
uv run pytest tests/semantic_plan/test_validator.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

Run:

```powershell
git add app/semantic_plan/validator.py tests/semantic_plan/test_validator.py
git commit -m "feat: guard semantic retrieval terms"
```

---

### Task 4: Add Deterministic Semantic Keyword Builder

**Files:**
- Create: `app/semantic_plan/keyword_builder.py`
- Modify: `app/semantic_plan/__init__.py`
- Create: `tests/semantic_plan/test_keyword_builder.py`

**Interfaces:**
- Consumes: `SemanticPlan`
- Produces: `build_semantic_keywords(plan, confidence_threshold: float, max_keywords: int) -> SemanticKeywordBuildResult`

- [ ] **Step 1: Write failing keyword builder tests**

Create `tests/semantic_plan/test_keyword_builder.py`:

```python
from app.semantic_plan.keyword_builder import build_semantic_keywords
from app.semantic_plan.types import SemanticPlan


def _plan(**overrides):
    payload = {
        "action": "run_query",
        "intent": "data_query",
        "normalized_query": "最近7天华北地区各门店销售额排名",
        "metrics": ["销售额"],
        "dimensions": ["门店"],
        "filters": [{"text": "华北地区", "semantic_type": "region"}],
        "time_range": {"text": "最近7天", "grain": "day"},
        "comparison": {"type": "ranking", "direction": "desc", "limit": 10, "text": "排名"},
        "missing_slots": [],
        "retrieval_queries": ["门店销售额排名", "销售额"],
        "risk_flags": [],
        "confidence": 0.91,
        "reason": "normal_business_query",
    }
    payload.update(overrides)
    return SemanticPlan.model_validate(payload)


def test_build_semantic_keywords_uses_expected_order_and_dedupes():
    result = build_semantic_keywords(_plan(), confidence_threshold=0.75, max_keywords=16)

    assert result.semantic_keywords_used is True
    assert result.status == "used"
    assert result.semantic_keywords == [
        "门店销售额排名",
        "销售额",
        "门店",
        "华北地区",
        "最近7天",
        "排名",
    ]


def test_build_semantic_keywords_rejects_low_confidence():
    result = build_semantic_keywords(
        _plan(confidence=0.5),
        confidence_threshold=0.75,
        max_keywords=16,
    )

    assert result.semantic_keywords_used is False
    assert result.status == "low_confidence"
    assert result.semantic_keywords == []


def test_build_semantic_keywords_rejects_non_run_action():
    result = build_semantic_keywords(
        _plan(
            action="ask_clarification",
            intent="ambiguous_data_query",
            metrics=[],
            dimensions=[],
            filters=[],
            time_range=None,
            comparison=None,
            retrieval_queries=[],
            missing_slots=["metric"],
        ),
        confidence_threshold=0.75,
        max_keywords=16,
    )

    assert result.semantic_keywords_used is False
    assert result.status == "invalid_action"


def test_build_semantic_keywords_caps_max_keywords():
    result = build_semantic_keywords(
        _plan(
            retrieval_queries=["a", "b", "c", "d"],
            metrics=["e"],
            dimensions=["f"],
        ),
        confidence_threshold=0.75,
        max_keywords=3,
    )

    assert result.semantic_keywords == ["a", "b", "c"]


def test_build_semantic_keywords_reports_empty_candidates():
    result = build_semantic_keywords(
        _plan(
            retrieval_queries=[" "],
            metrics=[],
            dimensions=[],
            filters=[],
            time_range={"text": " "},
            comparison={"type": "none", "text": " "},
        ),
        confidence_threshold=0.75,
        max_keywords=16,
    )

    assert result.semantic_keywords_used is False
    assert result.status == "empty"


def test_build_semantic_keywords_rejects_invalid_max_keywords():
    import pytest

    with pytest.raises(ValueError, match="max_keywords must be at least 1"):
        build_semantic_keywords(_plan(), confidence_threshold=0.75, max_keywords=0)
```

- [ ] **Step 2: Run keyword builder tests to verify they fail**

Run:

```powershell
uv run pytest tests/semantic_plan/test_keyword_builder.py -q
```

Expected: FAIL because `app.semantic_plan.keyword_builder` does not exist.

- [ ] **Step 3: Implement keyword builder**

Create `app/semantic_plan/keyword_builder.py`:

```python
from __future__ import annotations

from app.semantic_plan.types import SemanticKeywordBuildResult, SemanticPlan


def _append_unique(values: list[str], seen: set[str], candidate: str | None) -> None:
    if candidate is None:
        return
    text = str(candidate).strip()
    if not text or text in seen:
        return
    seen.add(text)
    values.append(text)


def build_semantic_keywords(
    plan: SemanticPlan,
    *,
    confidence_threshold: float,
    max_keywords: int,
) -> SemanticKeywordBuildResult:
    if max_keywords < 1:
        raise ValueError("max_keywords must be at least 1")

    if plan.action != "run_query" or plan.intent != "data_query":
        return SemanticKeywordBuildResult(
            status="invalid_action",
            semantic_keywords_used=False,
            semantic_keywords=[],
            reason="semantic_plan_not_runnable",
        )

    if plan.confidence < confidence_threshold:
        return SemanticKeywordBuildResult(
            status="low_confidence",
            semantic_keywords_used=False,
            semantic_keywords=[],
            reason="semantic_plan_low_confidence",
        )

    keywords: list[str] = []
    seen: set[str] = set()

    for value in plan.retrieval_queries:
        _append_unique(keywords, seen, value)
    for value in plan.metrics:
        _append_unique(keywords, seen, value)
    for value in plan.dimensions:
        _append_unique(keywords, seen, value)
    for item in plan.filters:
        _append_unique(keywords, seen, item.text)
    if plan.time_range is not None:
        _append_unique(keywords, seen, plan.time_range.text)
    if plan.comparison is not None:
        _append_unique(keywords, seen, plan.comparison.text)

    keywords = keywords[:max_keywords]
    if not keywords:
        return SemanticKeywordBuildResult(
            status="empty",
            semantic_keywords_used=False,
            semantic_keywords=[],
            reason="semantic_plan_no_keyword_candidates",
        )

    return SemanticKeywordBuildResult(
        status="used",
        semantic_keywords_used=True,
        semantic_keywords=keywords,
        reason="semantic_keywords_built",
    )
```

Modify `app/semantic_plan/__init__.py`:

```python
from app.semantic_plan.keyword_builder import build_semantic_keywords
from app.semantic_plan.types import (
    PlanComparison,
    PlanFilter,
    PlanTimeRange,
    SemanticKeywordBuildResult,
    SemanticPlan,
)
from app.semantic_plan.validator import extract_json_object, parse_semantic_plan, strip_json_fences

__all__ = [
    "PlanComparison",
    "PlanFilter",
    "PlanTimeRange",
    "SemanticKeywordBuildResult",
    "SemanticPlan",
    "build_semantic_keywords",
    "extract_json_object",
    "parse_semantic_plan",
    "strip_json_fences",
]
```

- [ ] **Step 4: Run keyword builder tests**

Run:

```powershell
uv run pytest tests/semantic_plan/test_keyword_builder.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

Run:

```powershell
git add app/semantic_plan/__init__.py app/semantic_plan/keyword_builder.py tests/semantic_plan/test_keyword_builder.py
git commit -m "feat: build semantic retrieval keywords"
```

---

### Task 5: Run Contract Regression and Document the Step Boundary

**Files:**
- Modify: `README.md` only if the project owner wants a short roadmap note; otherwise no docs change is required in this task.

**Interfaces:**
- Consumes: all Step 1 public APIs
- Produces: verified Step 1 boundary before model-client work begins

- [ ] **Step 1: Run focused semantic plan tests**

Run:

```powershell
uv run pytest tests/semantic_plan -q
```

Expected: all semantic plan tests PASS.

- [ ] **Step 2: Run adjacent runtime tests**

Run:

```powershell
uv run pytest tests/runtime/test_query_preflight.py tests/agent/test_recall_signal_plumbing.py -q
```

Expected: PASS. These tests should prove Step 1 did not disturb existing preflight or recall plumbing.

- [ ] **Step 3: Inspect changed files**

Run:

```powershell
git status --short
git diff -- app/semantic_plan tests/semantic_plan
```

Expected: only `app/semantic_plan/` and `tests/semantic_plan/` are changed, unless the user explicitly approved a short README note.

- [ ] **Step 4: Commit final verification note if needed**

If no files changed after Task 4, do not create an empty commit.

If a README note was added, run:

```powershell
git add README.md
git commit -m "docs: note semantic plan contract foundation"
```

---

## Self-Review Checklist

Before marking Step 1 complete:

- [ ] `app.semantic_plan` imports without side effects.
- [ ] No live model client exists yet.
- [ ] No graph, runtime, config, or eval runner was modified.
- [ ] Invalid JSON and invalid schema fail with `ValueError`.
- [ ] Keyword builder does not mutate the plan.
- [ ] Keyword builder output order matches the design.
- [ ] Existing preflight behavior remains independent from semantic planning.
- [ ] The user can explain why this step is a contract foundation, not model integration.
