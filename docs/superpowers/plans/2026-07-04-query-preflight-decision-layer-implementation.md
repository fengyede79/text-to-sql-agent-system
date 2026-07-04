# Query Preflight Decision Layer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a conservative preflight decision layer before graph execution, using a cascading strategy: rules for obvious cases, a local lightweight model for normal semantic routing, a remote larger model only as fallback, and existing graph execution as the final safety fallback.

**Architecture:** Keep `/api/query`, `QueryService`, the event envelope, and the LangGraph graph unchanged. Add runtime-local preflight deciders in `app/runtime/query_preflight.py`: a rule decider, a local GGUF semantic decider, a remote fallback decider, and a hybrid decider that runs `rules -> local small model -> remote large model fallback -> default run_query`. `QueryRuntime.stream()` evaluates the hybrid decision before resolving the graph runner.

**Tech Stack:** Python 3.14, TypedDict, Protocol, `llama-cpp-python` for the local small model, LangChain `init_chat_model` only for fallback, JSON parsing, pytest, existing SSE event envelope helpers

---

## Strategy

The preflight strategy is not "rules are the whole policy."

The policy is a degradation chain:

```text
1. Rule layer
   - handles only obvious cheap cases
   - empty input -> ask_clarification
   - greeting / thanks / goodbye -> direct_message
   - clearly vague short input -> ask_clarification
   - clearly non-data request -> direct_message

2. Local small semantic model
   - decides normal ambiguous business-language cases
   - outputs strict JSON
   - runs locally from a GGUF model file
   - does not call a remote API
   - preferred path for most preflight decisions that rules cannot safely classify

3. Remote large semantic fallback model
   - called only when the small model fails parsing, errors, or returns confidence below threshold
   - prevents weak small-model decisions from becoming hard blockers

4. Operational fallback
   - if semantic classification fails end-to-end, default to run_query
   - this protects the existing stable workflow from preflight outages
```

The entry rule is:

```text
Only clear rule hits may skip semantic classification.
Everything else goes to semantic classification.
If semantic classification is unavailable, default to run_query.
```

This keeps the first version agent-like without making the front door heavier than the core query workflow.

---

## File Structure

### Create

- `app/runtime/query_preflight.py`
  - Owns preflight types, rule decider, local small-model decider, remote fallback decider, hybrid cascade decider, JSON parsing, model factory, and default decider builder.
- `prompts/query_preflight_decision.prompt`
  - Strict JSON prompt for small and fallback semantic preflight models.
- `tests/runtime/test_query_preflight.py`
  - Locks rule decisions, semantic parsing, fallback behavior, and hybrid cascade order.

### Modify

- `conf/app_config.yaml`
  - Adds local preflight model path, fallback model, and threshold settings.
- `app/conf/app_config.py`
  - Adds typed `PreflightConfig`.
- `pyproject.toml`
  - Adds `llama-cpp-python` for local GGUF inference.
- `app/runtime/query_runtime.py`
  - Accepts an optional preflight decider, evaluates it before graph runner resolution, emits early-exit result events, and logs preflight decisions.
- `app/runtime/__init__.py`
  - Exposes preflight types lazily for tests and callers.
- `tests/runtime/test_query_runtime.py`
  - Adds injected-decider runtime tests for pass-through and early-exit behavior.

### Do Not Modify

- `app/agent/graph.py`
- `app/services/query_service.py`
- `app/api/routers/query_router.py`
- `app/events/query_events.py`
- frontend event protocol files

---

## Task 1: Add Preflight Config

**Files:**
- Modify: `conf/app_config.yaml`
- Modify: `app/conf/app_config.py`
- Modify: `pyproject.toml`
- Create: `tests/runtime/test_query_preflight.py`

- [ ] **Step 1: Write the failing config test**

Create `tests/runtime/test_query_preflight.py` with:

```python
from app.conf.app_config import app_config


def test_app_config_exposes_preflight_model_settings():
    assert app_config.preflight.enable_semantic is True
    assert app_config.preflight.local_model_path.endswith(
        "docker/models/preflight/qwen2.5-0.5b-instruct-gguf/qwen2.5-0.5b-instruct-q4_k_m.gguf"
    )
    assert app_config.preflight.fallback_model_name == "qwen-plus"
    assert app_config.preflight.confidence_threshold == 0.75
    assert app_config.preflight.local_context_size == 2048
```

- [ ] **Step 2: Run the config test to verify it fails**

Run:

```bash
uv run pytest tests/runtime/test_query_preflight.py::test_app_config_exposes_preflight_model_settings -q
```

Expected: FAIL because `AppConfig` has no `preflight` field.

- [ ] **Step 3: Add typed preflight config**

In `app/conf/app_config.py`, add:

```python
@dataclass
class PreflightConfig:
    """Preflight semantic routing configuration."""

    enable_semantic: bool
    local_model_path: str
    local_context_size: int
    fallback_model_name: str
    confidence_threshold: float
```

Then extend `AppConfig`:

```python
@dataclass
class AppConfig:
    """项目级总配置入口"""

    logging: LoggingConfig
    db_meta: DBConfig
    db_dw: DBConfig
    qdrant: QdrantConfig
    embedding: EmbeddingConfig
    es: ESConfig
    llm: LLMConfig
    preflight: PreflightConfig
```

In `conf/app_config.yaml`, add:

```yaml
preflight:
  enable_semantic: true
  local_model_path: docker/models/preflight/qwen2.5-0.5b-instruct-gguf/qwen2.5-0.5b-instruct-q4_k_m.gguf
  local_context_size: 2048
  fallback_model_name: qwen-plus
  confidence_threshold: 0.75
```

The local preflight model does not use `llm.api_key` or `llm.base_url`.
Only the fallback model reuses the existing remote LLM configuration.

In `pyproject.toml`, add:

```toml
"llama-cpp-python>=0.3.0",
```

- [ ] **Step 4: Run the config test**

Run:

```bash
uv run pytest tests/runtime/test_query_preflight.py::test_app_config_exposes_preflight_model_settings -q
```

Expected: PASS.

- [ ] **Step 5: Commit config**

```bash
git add conf/app_config.yaml app/conf/app_config.py pyproject.toml tests/runtime/test_query_preflight.py
git commit -m "feat: add preflight model config"
```

---

## Task 2: Prepare The Local Small Preflight Model

**Files:**
- Create: `docker/models/preflight/qwen2.5-0.5b-instruct-gguf/qwen2.5-0.5b-instruct-q4_k_m.gguf`

- [ ] **Step 1: Check whether the local model already exists**

Run:

```bash
Test-Path docker/models/preflight/qwen2.5-0.5b-instruct-gguf/qwen2.5-0.5b-instruct-q4_k_m.gguf
```

Expected: `False` on a fresh checkout unless the model has already been downloaded manually.

- [ ] **Step 2: Download the GGUF small model**

Run:

```bash
uv run hf download Qwen/Qwen2.5-0.5B-Instruct-GGUF qwen2.5-0.5b-instruct-q4_k_m.gguf --local-dir docker/models/preflight/qwen2.5-0.5b-instruct-gguf
```

Expected: the command downloads the GGUF file into `docker/models/preflight/qwen2.5-0.5b-instruct-gguf/`.

If this command fails with a Hugging Face metadata or network error, retry after upgrading `huggingface-hub` or download the same file manually from the Hugging Face model page and place it at the configured path.

- [ ] **Step 3: Verify the model file exists**

Run:

```bash
Test-Path docker/models/preflight/qwen2.5-0.5b-instruct-gguf/qwen2.5-0.5b-instruct-q4_k_m.gguf
```

Expected: `True`.

- [ ] **Step 4: Do not commit the model file**

The GGUF model file should remain a local artifact.
Do not add it to git.

---

## Task 3: Add Rule Decider And Strict Semantic Prompt

**Files:**
- Create: `app/runtime/query_preflight.py`
- Create: `prompts/query_preflight_decision.prompt`
- Modify: `tests/runtime/test_query_preflight.py`

- [ ] **Step 1: Write failing rule and prompt tests**

Append to `tests/runtime/test_query_preflight.py`:

```python
import asyncio
from pathlib import Path

from app.runtime.query_preflight import RuleBasedQueryPreflightDecider


def test_rule_decider_handles_only_clear_hard_cases():
    decider = RuleBasedQueryPreflightDecider()

    assert asyncio.run(decider.decide("   "))["action"] == "ask_clarification"
    assert asyncio.run(decider.decide("你好"))["action"] == "direct_message"
    assert asyncio.run(decider.decide("看一下"))["action"] == "ask_clarification"
    assert asyncio.run(decider.decide("帮我写一首诗"))["action"] == "direct_message"

    default_decision = asyncio.run(decider.decide("最近感觉销售不太好，帮我看看哪里有问题"))
    assert default_decision["action"] == "run_query"
    assert default_decision["reason"] == "default_allow_semantic_check"


def test_preflight_prompt_requires_strict_json():
    prompt = Path("prompts/query_preflight_decision.prompt").read_text(encoding="utf-8")

    assert "Return strict JSON only" in prompt
    assert "run_query" in prompt
    assert "ask_clarification" in prompt
    assert "direct_message" in prompt
```

- [ ] **Step 2: Run the tests to verify they fail**

Run:

```bash
uv run pytest tests/runtime/test_query_preflight.py::test_rule_decider_handles_only_clear_hard_cases tests/runtime/test_query_preflight.py::test_preflight_prompt_requires_strict_json -q
```

Expected: FAIL because the module and prompt do not exist.

- [ ] **Step 3: Implement rule decider and prompt**

Create `prompts/query_preflight_decision.prompt`:

```text
You are a preflight router for a business data query agent.

Return strict JSON only. Do not wrap the JSON in markdown.

Choose one action:
- run_query: the user appears to ask a business/data question that can enter the Text2SQL workflow.
- ask_clarification: the user likely wants data analysis, but the request is missing key information.
- direct_message: the user is chatting, asking for unsupported work, or not asking a data question.

Use these intents:
- data_query
- ambiguous_data_query
- guidance
- unsupported
- chitchat

The JSON schema is:
{
  "action": "run_query | ask_clarification | direct_message",
  "intent": "data_query | ambiguous_data_query | guidance | unsupported | chitchat",
  "confidence": 0.0,
  "message": null,
  "clarification_questions": [],
  "missing_slots": [],
  "normalized_query": "",
  "reason": ""
}

If action is ask_clarification, include a concise Chinese message and 1-3 Chinese clarification questions.
If action is direct_message, include a concise Chinese message that redirects the user toward business data queries.
If action is run_query, message must be null and clarification_questions must be [].

Prefer ask_clarification over run_query when the request lacks a metric, subject, time range, or analysis dimension.
Prefer run_query when the request is a plausible business data question even if it is not perfectly specified.

User query:
{query}
```

Create `app/runtime/query_preflight.py` with the type contract and rule decider:

```python
from __future__ import annotations

from typing import Any, Literal, Protocol, TypedDict


QueryPreflightAction = Literal["run_query", "ask_clarification", "direct_message"]
QueryPreflightIntent = Literal[
    "data_query",
    "ambiguous_data_query",
    "guidance",
    "unsupported",
    "chitchat",
]


class QueryPreflightDecision(TypedDict):
    action: QueryPreflightAction
    intent: QueryPreflightIntent
    confidence: float
    message: str | None
    clarification_questions: list[str]
    missing_slots: list[str]
    normalized_query: str
    reason: str


class QueryPreflightDecider(Protocol):
    async def decide(self, query: str) -> QueryPreflightDecision: ...


def build_run_query_decision(*, normalized_query: str, reason: str) -> QueryPreflightDecision:
    return QueryPreflightDecision(
        action="run_query",
        intent="data_query",
        confidence=0.6,
        message=None,
        clarification_questions=[],
        missing_slots=[],
        normalized_query=normalized_query,
        reason=reason,
    )


class RuleBasedQueryPreflightDecider:
    """Cheap hard-case filter before semantic routing."""

    _GREETINGS = {"hi", "hello", "hey", "你好", "您好", "谢谢", "谢了", "thanks", "thank you", "再见"}
    _VAGUE_QUERIES = {"看一下", "查一下", "分析一下", "帮我看看", "看看", "查查"}
    _NON_DATA_MARKERS = {"写一首诗", "讲个笑话", "写代码", "生成图片", "天气", "新闻", "poem", "joke", "weather"}

    async def decide(self, query: str) -> QueryPreflightDecision:
        normalized_query = " ".join(query.strip().split())
        lowered = normalized_query.lower()

        if not normalized_query:
            return QueryPreflightDecision(
                action="ask_clarification",
                intent="ambiguous_data_query",
                confidence=1.0,
                message="可以的。请先输入你想查询的经营数据问题。",
                clarification_questions=["你想看哪个指标或业务问题？"],
                missing_slots=["query"],
                normalized_query=normalized_query,
                reason="empty_query",
            )

        if lowered in self._GREETINGS:
            return QueryPreflightDecision(
                action="direct_message",
                intent="chitchat",
                confidence=0.95,
                message="你好，我可以帮你做经营数据查询。你可以问：最近7天各门店销售额是多少？",
                clarification_questions=[],
                missing_slots=[],
                normalized_query=normalized_query,
                reason="chitchat",
            )

        if lowered in self._VAGUE_QUERIES:
            return QueryPreflightDecision(
                action="ask_clarification",
                intent="ambiguous_data_query",
                confidence=0.9,
                message="可以的。为了查得更准一点，请补充你想看的指标、时间范围和分析维度。",
                clarification_questions=["想看哪个指标？", "时间范围是什么？", "需要按哪个维度查看？"],
                missing_slots=["metric", "time_range", "dimension"],
                normalized_query=normalized_query,
                reason="query_too_short_or_underspecified",
            )

        if any(marker in lowered for marker in self._NON_DATA_MARKERS):
            return QueryPreflightDecision(
                action="direct_message",
                intent="unsupported",
                confidence=0.85,
                message="我主要可以帮你做经营数据查询。你可以问：最近7天各门店销售额是多少？",
                clarification_questions=[],
                missing_slots=[],
                normalized_query=normalized_query,
                reason="non_data_query",
            )

        return build_run_query_decision(
            normalized_query=normalized_query,
            reason="default_allow_semantic_check",
        )
```

- [ ] **Step 4: Run the tests**

Run:

```bash
uv run pytest tests/runtime/test_query_preflight.py::test_rule_decider_handles_only_clear_hard_cases tests/runtime/test_query_preflight.py::test_preflight_prompt_requires_strict_json -q
```

Expected: PASS.

- [ ] **Step 5: Commit rule layer and prompt**

```bash
git add app/runtime/query_preflight.py prompts/query_preflight_decision.prompt tests/runtime/test_query_preflight.py
git commit -m "feat: add query preflight rule layer"
```

---

## Task 4: Add Semantic Decider With Local Small-Model And Remote Large-Model Fallback

**Files:**
- Modify: `app/runtime/query_preflight.py`
- Modify: `tests/runtime/test_query_preflight.py`

- [ ] **Step 1: Write failing semantic decider tests**

Append to `tests/runtime/test_query_preflight.py`:

```python
import asyncio
import json
from dataclasses import dataclass

from app.runtime.query_preflight import (
    SemanticQueryPreflightDecider,
    _render_prompt,
    parse_preflight_decision,
)


@dataclass
class FakeLLMResponse:
    content: str


class FakeAsyncLLM:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    async def ainvoke(self, prompt: str):
        self.calls.append(prompt)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return FakeLLMResponse(content=response)


def _decision_json(**overrides):
    payload = {
        "action": "ask_clarification",
        "intent": "ambiguous_data_query",
        "confidence": 0.84,
        "message": "你想看哪个指标？",
        "clarification_questions": ["你想看哪个指标？"],
        "missing_slots": ["metric"],
        "normalized_query": "最近经营情况怎么样",
        "reason": "missing_metric",
    }
    payload.update(overrides)
    return json.dumps(payload, ensure_ascii=False)


def test_preflight_prompt_rendering_preserves_json_schema_braces():
    rendered = _render_prompt(
        'schema: {"action": "run_query"}\nUser query:\n{query}',
        query="最近经营情况怎么样",
    )

    assert '{"action": "run_query"}' in rendered
    assert "最近经营情况怎么样" in rendered


def test_parse_preflight_decision_accepts_json_fenced_model_output():
    decision = parse_preflight_decision(
        "```json\n" + _decision_json(action="run_query") + "\n```",
        original_query="最近经营情况怎么样",
    )

    assert decision["action"] == "run_query"
    assert decision["message"] is None


def test_semantic_decider_uses_small_model_when_confident():
    small_llm = FakeAsyncLLM([_decision_json(confidence=0.84)])
    fallback_llm = FakeAsyncLLM([_decision_json(confidence=0.9, action="run_query")])
    decider = SemanticQueryPreflightDecider(
        small_llm=small_llm,
        fallback_llm=fallback_llm,
        confidence_threshold=0.75,
    )

    decision = asyncio.run(decider.decide("最近经营情况怎么样"))

    assert decision["action"] == "ask_clarification"
    assert decision["confidence"] == 0.84
    assert len(small_llm.calls) == 1
    assert fallback_llm.calls == []


def test_semantic_decider_uses_fallback_model_for_low_confidence():
    small_llm = FakeAsyncLLM([_decision_json(confidence=0.51, reason="weak_guess")])
    fallback_llm = FakeAsyncLLM([_decision_json(confidence=0.88, action="run_query", reason="fallback_confident")])
    decider = SemanticQueryPreflightDecider(
        small_llm=small_llm,
        fallback_llm=fallback_llm,
        confidence_threshold=0.75,
    )

    decision = asyncio.run(decider.decide("最近经营情况怎么样"))

    assert decision["action"] == "run_query"
    assert decision["reason"] == "fallback_confident"
    assert len(small_llm.calls) == 1
    assert len(fallback_llm.calls) == 1


def test_semantic_decider_defaults_to_run_query_when_both_models_fail():
    small_llm = FakeAsyncLLM([ValueError("small unavailable")])
    fallback_llm = FakeAsyncLLM([ValueError("fallback unavailable")])
    decider = SemanticQueryPreflightDecider(
        small_llm=small_llm,
        fallback_llm=fallback_llm,
        confidence_threshold=0.75,
    )

    decision = asyncio.run(decider.decide("最近经营情况怎么样"))

    assert decision["action"] == "run_query"
    assert decision["reason"] == "semantic_preflight_failed_default_allow"
```

- [ ] **Step 2: Run semantic tests to verify they fail**

Run:

```bash
uv run pytest tests/runtime/test_query_preflight.py::test_preflight_prompt_rendering_preserves_json_schema_braces tests/runtime/test_query_preflight.py::test_parse_preflight_decision_accepts_json_fenced_model_output tests/runtime/test_query_preflight.py::test_semantic_decider_uses_small_model_when_confident tests/runtime/test_query_preflight.py::test_semantic_decider_uses_fallback_model_for_low_confidence tests/runtime/test_query_preflight.py::test_semantic_decider_defaults_to_run_query_when_both_models_fail -q
```

Expected: FAIL because `SemanticQueryPreflightDecider`, `_render_prompt`, and `parse_preflight_decision` do not exist.

- [ ] **Step 3: Implement semantic decider**

Append to `app/runtime/query_preflight.py`:

```python
import json
from pathlib import Path

from app.conf.app_config import app_config


def _extract_content(response: Any) -> str:
    content = getattr(response, "content", response)
    return str(content)


def _load_preflight_prompt() -> str:
    project_root = Path(__file__).parents[2]
    return (project_root / "prompts" / "query_preflight_decision.prompt").read_text(
        encoding="utf-8"
    )


def _render_prompt(prompt_template: str, *, query: str) -> str:
    return prompt_template.replace("{query}", query)


def _strip_json_fences(raw_content: str) -> str:
    content = raw_content.strip()
    if content.startswith("```json"):
        content = content.removeprefix("```json").strip()
    elif content.startswith("```"):
        content = content.removeprefix("```").strip()
    if content.endswith("```"):
        content = content.removesuffix("```").strip()
    return content


def parse_preflight_decision(raw_content: str, *, original_query: str) -> QueryPreflightDecision:
    payload = json.loads(_strip_json_fences(raw_content))
    action = payload.get("action")
    intent = payload.get("intent")
    confidence = float(payload.get("confidence", 0.0))

    if action not in {"run_query", "ask_clarification", "direct_message"}:
        raise ValueError(f"invalid preflight action: {action}")
    if intent not in {"data_query", "ambiguous_data_query", "guidance", "unsupported", "chitchat"}:
        raise ValueError(f"invalid preflight intent: {intent}")

    message = payload.get("message")
    clarification_questions = payload.get("clarification_questions") or []
    missing_slots = payload.get("missing_slots") or []

    if action == "run_query":
        message = None
        clarification_questions = []
        missing_slots = []

    return QueryPreflightDecision(
        action=action,
        intent=intent,
        confidence=confidence,
        message=message,
        clarification_questions=list(clarification_questions),
        missing_slots=list(missing_slots),
        normalized_query=str(payload.get("normalized_query") or original_query),
        reason=str(payload.get("reason") or "semantic_decision"),
    )


class SemanticQueryPreflightDecider:
    """Semantic router that uses a small model first and a larger model only as fallback."""

    def __init__(self, *, small_llm: Any, fallback_llm: Any, confidence_threshold: float) -> None:
        self.small_llm = small_llm
        self.fallback_llm = fallback_llm
        self.confidence_threshold = confidence_threshold
        self.prompt_template = _load_preflight_prompt()

    async def decide(self, query: str) -> QueryPreflightDecision:
        small_decision = await self._try_model(self.small_llm, query=query)
        if small_decision is not None and small_decision["confidence"] >= self.confidence_threshold:
            return small_decision

        fallback_decision = await self._try_model(self.fallback_llm, query=query)
        if fallback_decision is not None:
            return fallback_decision

        normalized_query = " ".join(query.strip().split())
        return build_run_query_decision(
            normalized_query=normalized_query,
            reason="semantic_preflight_failed_default_allow",
        )

    async def _try_model(self, model: Any, *, query: str) -> QueryPreflightDecision | None:
        try:
            prompt = _render_prompt(self.prompt_template, query=query)
            response = await model.ainvoke(prompt)
            return parse_preflight_decision(_extract_content(response), original_query=query)
        except Exception:
            return None
```

- [ ] **Step 4: Run semantic tests**

Run:

```bash
uv run pytest tests/runtime/test_query_preflight.py::test_preflight_prompt_rendering_preserves_json_schema_braces tests/runtime/test_query_preflight.py::test_parse_preflight_decision_accepts_json_fenced_model_output tests/runtime/test_query_preflight.py::test_semantic_decider_uses_small_model_when_confident tests/runtime/test_query_preflight.py::test_semantic_decider_uses_fallback_model_for_low_confidence tests/runtime/test_query_preflight.py::test_semantic_decider_defaults_to_run_query_when_both_models_fail -q
```

Expected: PASS.

- [ ] **Step 5: Commit semantic decider**

```bash
git add app/runtime/query_preflight.py tests/runtime/test_query_preflight.py
git commit -m "feat: add semantic query preflight decider"
```

---

## Task 5: Add Hybrid Cascade And Default Model Factory

**Files:**
- Modify: `app/runtime/query_preflight.py`
- Modify: `tests/runtime/test_query_preflight.py`

- [ ] **Step 1: Write failing hybrid tests**

Append to `tests/runtime/test_query_preflight.py`:

```python
from unittest.mock import patch

from app.runtime.query_preflight import (
    HybridQueryPreflightDecider,
    QueryPreflightDecision,
    build_default_preflight_decider,
)


class FixedAsyncDecider:
    def __init__(self, decision: QueryPreflightDecision):
        self.decision = decision
        self.calls = []

    async def decide(self, query: str) -> QueryPreflightDecision:
        self.calls.append(query)
        return self.decision


def test_hybrid_skips_semantic_when_rule_has_hard_decision():
    rule_decider = FixedAsyncDecider(
        {
            "action": "direct_message",
            "intent": "chitchat",
            "confidence": 0.95,
            "message": "你好",
            "clarification_questions": [],
            "missing_slots": [],
            "normalized_query": "你好",
            "reason": "chitchat",
        }
    )
    semantic_decider = FixedAsyncDecider(
        {
            "action": "run_query",
            "intent": "data_query",
            "confidence": 0.8,
            "message": None,
            "clarification_questions": [],
            "missing_slots": [],
            "normalized_query": "你好",
            "reason": "semantic",
        }
    )
    hybrid = HybridQueryPreflightDecider(rule_decider=rule_decider, semantic_decider=semantic_decider)

    decision = asyncio.run(hybrid.decide("你好"))

    assert decision["reason"] == "chitchat"
    assert rule_decider.calls == ["你好"]
    assert semantic_decider.calls == []


def test_hybrid_uses_semantic_when_rule_default_allows():
    rule_decider = FixedAsyncDecider(
        {
            "action": "run_query",
            "intent": "data_query",
            "confidence": 0.6,
            "message": None,
            "clarification_questions": [],
            "missing_slots": [],
            "normalized_query": "最近经营情况怎么样",
            "reason": "default_allow_semantic_check",
        }
    )
    semantic_decider = FixedAsyncDecider(
        {
            "action": "ask_clarification",
            "intent": "ambiguous_data_query",
            "confidence": 0.82,
            "message": "你想看哪个指标？",
            "clarification_questions": ["你想看哪个指标？"],
            "missing_slots": ["metric"],
            "normalized_query": "最近经营情况怎么样",
            "reason": "missing_metric",
        }
    )
    hybrid = HybridQueryPreflightDecider(rule_decider=rule_decider, semantic_decider=semantic_decider)

    decision = asyncio.run(hybrid.decide("最近经营情况怎么样"))

    assert decision["action"] == "ask_clarification"
    assert decision["reason"] == "missing_metric"
    assert semantic_decider.calls == ["最近经营情况怎么样"]


def test_default_preflight_decider_can_be_built_from_config():
    with patch("app.runtime.query_preflight.LocalLlamaCppPreflightModel") as local_model, patch(
        "app.runtime.query_preflight._build_fallback_chat_model"
    ) as fallback_model:
        local_model.return_value = object()
        fallback_model.return_value = object()
        decider = build_default_preflight_decider()

    assert isinstance(decider, HybridQueryPreflightDecider)
```

- [ ] **Step 2: Run hybrid tests to verify they fail**

Run:

```bash
uv run pytest tests/runtime/test_query_preflight.py::test_hybrid_skips_semantic_when_rule_has_hard_decision tests/runtime/test_query_preflight.py::test_hybrid_uses_semantic_when_rule_default_allows tests/runtime/test_query_preflight.py::test_default_preflight_decider_can_be_built_from_config -q
```

Expected: FAIL because hybrid decider and default builder do not exist.

- [ ] **Step 3: Implement hybrid cascade and model factory**

Append to `app/runtime/query_preflight.py`:

```python
from pathlib import Path

from langchain.chat_models import init_chat_model
from llama_cpp import Llama


class LocalLlamaCppPreflightModel:
    """Tiny local model wrapper that exposes the same async call shape as chat models."""

    def __init__(self, *, model_path: str, context_size: int) -> None:
        project_root = Path(__file__).parents[2]
        resolved_path = project_root / model_path
        self.model = Llama(
            model_path=str(resolved_path),
            n_ctx=context_size,
            verbose=False,
        )

    async def ainvoke(self, prompt: str):
        output = self.model(
            prompt,
            max_tokens=256,
            temperature=0,
            stop=["\n\nUser query:"],
        )
        return output["choices"][0]["text"]


class HybridQueryPreflightDecider:
    """Runs rules first, then semantic routing only when rules default-allow."""

    def __init__(
        self,
        *,
        rule_decider: QueryPreflightDecider,
        semantic_decider: QueryPreflightDecider | None,
    ) -> None:
        self.rule_decider = rule_decider
        self.semantic_decider = semantic_decider

    async def decide(self, query: str) -> QueryPreflightDecision:
        rule_decision = await self.rule_decider.decide(query)
        if rule_decision["reason"] != "default_allow_semantic_check":
            return rule_decision
        if self.semantic_decider is None:
            return rule_decision
        return await self.semantic_decider.decide(query)


def _build_fallback_chat_model(model_name: str):
    return init_chat_model(
        model=model_name,
        model_provider="openai",
        base_url=app_config.llm.base_url,
        api_key=app_config.llm.api_key,
        temperature=0,
    )


def build_default_preflight_decider() -> QueryPreflightDecider:
    rule_decider = RuleBasedQueryPreflightDecider()
    if not app_config.preflight.enable_semantic:
        return HybridQueryPreflightDecider(
            rule_decider=rule_decider,
            semantic_decider=None,
        )

    semantic_decider = SemanticQueryPreflightDecider(
        small_llm=LocalLlamaCppPreflightModel(
            model_path=app_config.preflight.local_model_path,
            context_size=app_config.preflight.local_context_size,
        ),
        fallback_llm=_build_fallback_chat_model(app_config.preflight.fallback_model_name),
        confidence_threshold=app_config.preflight.confidence_threshold,
    )
    return HybridQueryPreflightDecider(
        rule_decider=rule_decider,
        semantic_decider=semantic_decider,
    )
```

- [ ] **Step 4: Run hybrid tests**

Run:

```bash
uv run pytest tests/runtime/test_query_preflight.py::test_hybrid_skips_semantic_when_rule_has_hard_decision tests/runtime/test_query_preflight.py::test_hybrid_uses_semantic_when_rule_default_allows tests/runtime/test_query_preflight.py::test_default_preflight_decider_can_be_built_from_config -q
```

Expected: PASS.

- [ ] **Step 5: Commit hybrid cascade**

```bash
git add app/runtime/query_preflight.py tests/runtime/test_query_preflight.py
git commit -m "feat: add hybrid query preflight cascade"
```

---

## Task 6: Inject Hybrid Preflight Into QueryRuntime

**Files:**
- Modify: `app/runtime/query_runtime.py`
- Modify: `tests/runtime/test_query_runtime.py`

- [ ] **Step 1: Write failing runtime tests**

Append to `tests/runtime/test_query_runtime.py`:

```python
class FakePreflightDecider:
    def __init__(self, decision):
        self.decision = decision
        self.calls = []

    async def decide(self, query: str):
        self.calls.append(query)
        return self.decision


def test_query_runtime_preflight_run_query_preserves_graph_execution():
    fake_runner = FakeGraphRunner(
        chunks=[{"type": "progress", "step": "extract_keywords", "status": "running"}]
    )
    preflight_decider = FakePreflightDecider(
        {
            "action": "run_query",
            "intent": "data_query",
            "confidence": 0.6,
            "message": None,
            "clarification_questions": [],
            "missing_slots": [],
            "normalized_query": "sales by region",
            "reason": "default_allow",
        }
    )
    runtime = QueryRuntime(
        meta_mysql_repository=object(),
        embedding_client=object(),
        dw_mysql_repository=object(),
        column_qdrant_repository=object(),
        metric_qdrant_repository=object(),
        value_es_repository=object(),
        graph_runner=fake_runner,
        preflight_decider=preflight_decider,
    )

    async def collect():
        return [chunk async for chunk in runtime.stream("sales by region")]

    chunks = asyncio.run(collect())

    assert preflight_decider.calls == ["sales by region"]
    assert len(fake_runner.calls) == 1
    assert chunks[0]["type"] == "progress"
    assert chunks[-1]["type"] == "completed"
```

- [ ] **Step 2: Run the runtime pass-through test to verify it fails**

Run:

```bash
uv run pytest tests/runtime/test_query_runtime.py::test_query_runtime_preflight_run_query_preserves_graph_execution -q
```

Expected: FAIL with unexpected `preflight_decider` argument.

- [ ] **Step 3: Add runtime injection and logging**

Modify imports in `app/runtime/query_runtime.py`:

```python
from app.runtime.query_preflight import QueryPreflightDecider, build_default_preflight_decider
```

Modify `QueryRuntime.__init__` signature:

```python
        graph_runner: GraphRunner | None = None,
        preflight_decider: QueryPreflightDecider | None = None,
    ) -> None:
```

Set:

```python
        self.preflight_decider = preflight_decider or build_default_preflight_decider()
```

Near the top of `stream()`, after the initial `query_runtime_started` log:

```python
        preflight_decision = await self.preflight_decider.decide(query)
        preflight_record = build_query_lifecycle_record(
            layer="runtime",
            action="query_preflight_decision",
            query_text=query,
            status="ok",
        )
        preflight_record.update(
            {
                "preflight_action": preflight_decision["action"],
                "preflight_intent": preflight_decision["intent"],
                "preflight_confidence": preflight_decision["confidence"],
                "preflight_reason": preflight_decision["reason"],
            }
        )
        logger.bind(**preflight_record).info("query preflight decision")
```

- [ ] **Step 4: Run runtime tests**

Run:

```bash
uv run pytest tests/runtime/test_query_runtime.py::test_query_runtime_preflight_run_query_preserves_graph_execution -q
```

Expected: PASS.

- [ ] **Step 5: Commit runtime injection**

```bash
git add app/runtime/query_runtime.py tests/runtime/test_query_runtime.py
git commit -m "feat: inject hybrid query preflight into runtime"
```

---

## Task 7: Add Runtime Early Exit Events

**Files:**
- Modify: `app/runtime/query_runtime.py`
- Modify: `tests/runtime/test_query_runtime.py`

- [ ] **Step 1: Write failing early-exit tests**

Append to `tests/runtime/test_query_runtime.py`:

```python
def test_query_runtime_preflight_clarification_skips_graph_and_completes():
    fake_runner = FakeGraphRunner(
        chunks=[{"type": "progress", "step": "should_not_run", "status": "running"}]
    )
    preflight_decider = FakePreflightDecider(
        {
            "action": "ask_clarification",
            "intent": "ambiguous_data_query",
            "confidence": 0.9,
            "message": "你想看哪个指标？",
            "clarification_questions": ["你想看哪个指标？"],
            "missing_slots": ["metric"],
            "normalized_query": "最近经营情况怎么样",
            "reason": "missing_metric",
        }
    )
    runtime = QueryRuntime(
        meta_mysql_repository=object(),
        embedding_client=object(),
        dw_mysql_repository=object(),
        column_qdrant_repository=object(),
        metric_qdrant_repository=object(),
        value_es_repository=object(),
        graph_runner=fake_runner,
        preflight_decider=preflight_decider,
    )

    async def collect():
        return [chunk async for chunk in runtime.stream("最近经营情况怎么样")]

    chunks = asyncio.run(collect())

    assert fake_runner.calls == []
    assert [chunk["type"] for chunk in chunks] == ["result", "completed"]
    assert chunks[0]["payload"]["data"] == {
        "kind": "clarification",
        "message": "你想看哪个指标？",
        "questions": ["你想看哪个指标？"],
        "missing_slots": ["metric"],
        "reason": "missing_metric",
    }


def test_query_runtime_preflight_direct_message_skips_graph_and_completes():
    fake_runner = FakeGraphRunner(
        chunks=[{"type": "progress", "step": "should_not_run", "status": "running"}]
    )
    preflight_decider = FakePreflightDecider(
        {
            "action": "direct_message",
            "intent": "chitchat",
            "confidence": 0.95,
            "message": "我主要可以帮你做经营数据查询。",
            "clarification_questions": [],
            "missing_slots": [],
            "normalized_query": "你好",
            "reason": "chitchat",
        }
    )
    runtime = QueryRuntime(
        meta_mysql_repository=object(),
        embedding_client=object(),
        dw_mysql_repository=object(),
        column_qdrant_repository=object(),
        metric_qdrant_repository=object(),
        value_es_repository=object(),
        graph_runner=fake_runner,
        preflight_decider=preflight_decider,
    )

    async def collect():
        return [chunk async for chunk in runtime.stream("你好")]

    chunks = asyncio.run(collect())

    assert fake_runner.calls == []
    assert [chunk["type"] for chunk in chunks] == ["result", "completed"]
    assert chunks[0]["payload"]["data"] == {
        "kind": "message",
        "message": "我主要可以帮你做经营数据查询。",
        "reason": "chitchat",
    }
```

- [ ] **Step 2: Run early-exit tests to verify they fail**

Run:

```bash
uv run pytest tests/runtime/test_query_runtime.py::test_query_runtime_preflight_clarification_skips_graph_and_completes tests/runtime/test_query_runtime.py::test_query_runtime_preflight_direct_message_skips_graph_and_completes -q
```

Expected: FAIL because non-`run_query` decisions still enter the graph.

- [ ] **Step 3: Implement early-exit payloads**

Modify imports in `app/runtime/query_runtime.py`:

```python
from app.events import (
    EventEnvelope,
    RawGraphChunk,
    build_completed_event,
    build_result_event,
    normalize_graph_chunk,
)
```

Add helper:

```python
    @staticmethod
    def _build_preflight_result_payload(preflight_decision):
        if preflight_decision["action"] == "ask_clarification":
            return {
                "kind": "clarification",
                "message": preflight_decision["message"],
                "questions": preflight_decision["clarification_questions"],
                "missing_slots": preflight_decision["missing_slots"],
                "reason": preflight_decision["reason"],
            }
        return {
            "kind": "message",
            "message": preflight_decision["message"],
            "reason": preflight_decision["reason"],
        }
```

After preflight logging:

```python
        if preflight_decision["action"] in {"ask_clarification", "direct_message"}:
            result_event = build_result_event(
                data=self._build_preflight_result_payload(preflight_decision)
            )
            logger.bind(
                **build_query_event_record(
                    layer="runtime",
                    action="query_preflight_event_emitted",
                    query_text=query,
                    status="ok",
                    event=result_event,
                )
            ).info("query preflight emitted event")
            yield result_event

            completed_event = build_completed_event()
            logger.bind(
                **build_query_event_record(
                    layer="runtime",
                    action="query_runtime_completed",
                    query_text=query,
                    status="ok",
                    event=completed_event,
                    elapsed_ms=(perf_counter() - started) * 1000,
                )
            ).info("query runtime completed")
            yield completed_event
            return
```

Confirm graph runner resolution remains below this early-exit branch.

- [ ] **Step 4: Run early-exit tests**

Run:

```bash
uv run pytest tests/runtime/test_query_runtime.py::test_query_runtime_preflight_clarification_skips_graph_and_completes tests/runtime/test_query_runtime.py::test_query_runtime_preflight_direct_message_skips_graph_and_completes -q
```

Expected: PASS.

- [ ] **Step 5: Commit early exits**

```bash
git add app/runtime/query_runtime.py tests/runtime/test_query_runtime.py
git commit -m "feat: add query preflight early exits"
```

---

## Task 8: Export Types And Verify Guardrails

**Files:**
- Modify: `app/runtime/__init__.py`
- Modify if needed: `tests/runtime/test_query_runtime.py`
- Modify if needed: `tests/services/test_query_service.py`
- Modify if needed: `tests/api/test_query_route.py`
- Modify if needed: `tests/api/test_query_route_errors.py`

- [ ] **Step 1: Add lazy exports**

Modify `app/runtime/__init__.py`:

```python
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
```

Extend `__getattr__`:

```python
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
```

- [ ] **Step 2: Run preflight and runtime tests**

Run:

```bash
uv run pytest tests/runtime/test_query_preflight.py tests/runtime/test_query_runtime.py -q
```

Expected: PASS.

- [ ] **Step 3: Run service and API stream guardrails**

Run:

```bash
uv run pytest tests/services/test_query_service.py tests/api/test_query_route.py tests/api/test_query_route_errors.py -q
```

Expected: PASS.

- [ ] **Step 4: Run event and observability guardrails**

Run:

```bash
uv run pytest tests/events/test_query_events.py tests/observability/test_query_observability.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit exports and guardrail adjustments**

If files changed in this task:

```bash
git add app/runtime/__init__.py tests/runtime/test_query_runtime.py tests/services/test_query_service.py tests/api/test_query_route.py tests/api/test_query_route_errors.py tests/events/test_query_events.py tests/observability/test_query_observability.py
git commit -m "test: verify hybrid query preflight guardrails"
```

If only `app/runtime/__init__.py` changed:

```bash
git add app/runtime/__init__.py
git commit -m "feat: export query preflight runtime types"
```

---

## Self-Review Notes

- Spec coverage:
  - rule layer remains cheap and limited to clear hard cases
  - small model performs the normal semantic decision
  - large model is called only on low confidence, parse failure, or small-model error
  - complete semantic failure defaults to `run_query`
  - graph, route, service, and event envelope remain unchanged
- Completeness scan:
  - every task includes concrete files, tests, commands, expected failures, implementation snippets, and expected passes
- Type consistency:
  - all deciders expose async `decide(query) -> QueryPreflightDecision`
  - `missing_slots` is present in semantic decisions and clarification payloads
  - early-exit payloads use existing `result` and `completed` events
- Scope discipline:
  - this plan does not add frontend rendering work
  - this plan does not introduce multi-turn memory
  - this plan does not call the large model unless the small semantic decision is weak or unavailable
