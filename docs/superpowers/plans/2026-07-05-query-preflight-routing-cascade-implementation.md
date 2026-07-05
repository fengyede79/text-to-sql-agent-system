# Query Preflight Routing Cascade Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Upgrade the query preflight layer into a validated three-layer routing cascade: rules, local small semantic model, and larger fallback model.

**Architecture:** Keep the existing `QueryRuntime` and LangGraph boundary intact. Refine `app/runtime/query_preflight.py` so obvious inputs are handled by rules, semantic model outputs are accepted only after Pydantic validation and reliability checks, and the larger fallback model is called only for explicit reliability failures.

**Tech Stack:** Python 3.14, Pydantic through FastAPI dependency stack, Ollama local model, LangChain fallback chat model, pytest, uv.

---

## File Structure

- Modify: `app/runtime/query_preflight.py`
  - Add Pydantic validation models and enums.
  - Add preflight reason codes.
  - Add rule-layer identity/capability cases.
  - Add positive and negative query signal helpers.
  - Add semantic decision reliability checks before accepting local model output.
  - Preserve `QueryPreflightDecision` TypedDict as the runtime-facing contract.

- Modify: `prompts/query_preflight_decision.prompt`
  - Rewrite the prompt as a strict routing-classifier prompt.
  - Add business data-query knowledge words.
  - Add identity/capability/non-query negative examples.
  - Add fixed decision order and compact schema.

- Modify: `tests/runtime/test_query_preflight.py`
  - Add tests for identity and capability rule routing.
  - Add tests for Pydantic validation failures.
  - Add tests for action/intent conflicts.
  - Add tests for strong signal conflicts.
  - Add tests for fallback routing and final default behavior.

- Modify only if needed: `tests/runtime/test_query_runtime.py`
  - Add or adjust one runtime test proving fallback-produced `direct_message` still skips graph execution if existing coverage is insufficient.

- Modify: `docs/superpowers/specs/2026-07-05-query-preflight-routing-cascade-design.md`
  - Keep the spec in sync if implementation names differ from the current wording.

---

## Task 1: Add Rule-Layer Identity And Capability Routing

**Files:**
- Modify: `tests/runtime/test_query_preflight.py`
- Modify: `app/runtime/query_preflight.py`

- [ ] **Step 1: Add failing rule tests for identity and capability inputs**

Add these assertions to `test_rule_decider_handles_only_clear_hard_cases` in `tests/runtime/test_query_preflight.py`.

Use Unicode escapes if the local terminal corrupts Chinese literals.

```python
    identity_decision = asyncio.run(decider.decide("\u4f60\u662f\u8c01\uff1f"))
    assert identity_decision["action"] == "direct_message"
    assert identity_decision["intent"] == "chitchat"
    assert identity_decision["reason"] == "identity_query"

    capability_decision = asyncio.run(decider.decide("\u4f60\u80fd\u505a\u4ec0\u4e48\uff1f"))
    assert capability_decision["action"] == "direct_message"
    assert capability_decision["intent"] == "guidance"
    assert capability_decision["reason"] == "capability_query"
```

- [ ] **Step 2: Run the failing rule test**

Run:

```powershell
uv run pytest tests/runtime/test_query_preflight.py::test_rule_decider_handles_only_clear_hard_cases -q
```

Expected: fail because identity and capability phrases currently default to semantic routing or `run_query`.

- [ ] **Step 3: Implement identity/capability rules**

In `app/runtime/query_preflight.py`, add explicit marker sets to `RuleBasedQueryPreflightDecider`:

```python
    _IDENTITY_MARKERS = {
        "你是谁",
        "你是谁？",
        "你是什么",
        "你是干什么的",
        "介绍一下你自己",
        "who are you",
    }
    _CAPABILITY_MARKERS = {
        "你能做什么",
        "你可以做什么",
        "你会做什么",
        "你有什么功能",
        "what can you do",
    }
```

Then add checks after greetings and before vague queries:

```python
        if any(marker in lowered for marker in self._IDENTITY_MARKERS):
            return QueryPreflightDecision(
                action="direct_message",
                intent="chitchat",
                confidence=0.98,
                message="我是一个经营数据查询助手，可以帮你把业务问题转成 SQL 查询并返回结果。",
                clarification_questions=[],
                missing_slots=[],
                normalized_query=normalized_query,
                reason="identity_query",
            )

        if any(marker in lowered for marker in self._CAPABILITY_MARKERS):
            return QueryPreflightDecision(
                action="direct_message",
                intent="guidance",
                confidence=0.98,
                message="我可以帮你查询经营数据，比如销售额、订单量、门店表现、地区趋势、同比环比等问题。",
                clarification_questions=[],
                missing_slots=[],
                normalized_query=normalized_query,
                reason="capability_query",
            )
```

- [ ] **Step 4: Run the rule test again**

Run:

```powershell
uv run pytest tests/runtime/test_query_preflight.py::test_rule_decider_handles_only_clear_hard_cases -q
```

Expected: pass.

- [ ] **Step 5: Commit**

```powershell
git add app/runtime/query_preflight.py tests/runtime/test_query_preflight.py
git commit -m "feat: route identity preflight messages"
```

---

## Task 2: Replace Loose JSON Parsing With Pydantic Validation

**Files:**
- Modify: `tests/runtime/test_query_preflight.py`
- Modify: `app/runtime/query_preflight.py`

- [ ] **Step 1: Add failing validation tests**

Add these tests to `tests/runtime/test_query_preflight.py`.

```python
def test_parse_preflight_decision_rejects_missing_required_fields():
    import pytest

    with pytest.raises(ValueError, match="preflight validation failed"):
        parse_preflight_decision(
            '{"action": "run_query"}',
            original_query="sales",
        )


def test_parse_preflight_decision_rejects_invalid_confidence_range():
    import pytest

    with pytest.raises(ValueError, match="preflight validation failed"):
        parse_preflight_decision(
            _decision_json(confidence=1.5),
            original_query="sales",
        )


def test_parse_preflight_decision_rejects_action_intent_conflict():
    import pytest

    with pytest.raises(ValueError, match="preflight validation failed"):
        parse_preflight_decision(
            _decision_json(action="run_query", intent="chitchat"),
            original_query="hello",
        )
```

- [ ] **Step 2: Run the failing validation tests**

Run:

```powershell
uv run pytest tests/runtime/test_query_preflight.py::test_parse_preflight_decision_rejects_missing_required_fields tests/runtime/test_query_preflight.py::test_parse_preflight_decision_rejects_invalid_confidence_range tests/runtime/test_query_preflight.py::test_parse_preflight_decision_rejects_action_intent_conflict -q
```

Expected: at least one failure because parsing currently uses manual checks and defaults some missing fields.

- [ ] **Step 3: Add Pydantic models and reason enum**

In `app/runtime/query_preflight.py`, add imports:

```python
from enum import StrEnum

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator
```

Add enums near the top of the file:

```python
class PreflightAction(StrEnum):
    RUN_QUERY = "run_query"
    ASK_CLARIFICATION = "ask_clarification"
    DIRECT_MESSAGE = "direct_message"


class PreflightIntent(StrEnum):
    DATA_QUERY = "data_query"
    AMBIGUOUS_DATA_QUERY = "ambiguous_data_query"
    GUIDANCE = "guidance"
    UNSUPPORTED = "unsupported"
    CHITCHAT = "chitchat"


class PreflightReason(StrEnum):
    EMPTY_QUERY = "empty_query"
    GREETING = "greeting"
    IDENTITY_QUERY = "identity_query"
    CAPABILITY_QUERY = "capability_query"
    NON_DATA_REQUEST = "non_data_request"
    UNSUPPORTED_REQUEST = "unsupported_request"
    UNDERSPECIFIED_QUERY = "underspecified_query"
    BUSINESS_DATA_QUERY = "business_data_query"
    AMBIGUOUS_DATA_QUERY = "ambiguous_data_query"
    SEMANTIC_DECISION = "semantic_decision"
    INVALID_OR_UNCERTAIN = "invalid_or_uncertain"
    DEFAULT_ALLOW_SEMANTIC_CHECK = "default_allow_semantic_check"
    SEMANTIC_PREFLIGHT_FAILED_DEFAULT_ALLOW = "semantic_preflight_failed_default_allow"
```

Add the Pydantic model:

```python
class PreflightDecisionModel(BaseModel):
    action: PreflightAction
    intent: PreflightIntent
    confidence: float = Field(ge=0.0, le=1.0)
    message: str | None
    clarification_questions: list[str] = Field(default_factory=list)
    missing_slots: list[str] = Field(default_factory=list)
    normalized_query: str
    reason: PreflightReason

    @field_validator("clarification_questions", "missing_slots", mode="before")
    @classmethod
    def _coerce_missing_lists(cls, value):
        if value is None:
            return []
        return value

    @model_validator(mode="after")
    def _validate_action_intent(self):
        allowed = {
            PreflightAction.RUN_QUERY: {PreflightIntent.DATA_QUERY},
            PreflightAction.ASK_CLARIFICATION: {
                PreflightIntent.DATA_QUERY,
                PreflightIntent.AMBIGUOUS_DATA_QUERY,
            },
            PreflightAction.DIRECT_MESSAGE: {
                PreflightIntent.CHITCHAT,
                PreflightIntent.GUIDANCE,
                PreflightIntent.UNSUPPORTED,
            },
        }
        if self.intent not in allowed[self.action]:
            raise ValueError("action and intent are inconsistent")
        if self.action == PreflightAction.RUN_QUERY:
            self.message = None
            self.clarification_questions = []
            self.missing_slots = []
        if self.action == PreflightAction.ASK_CLARIFICATION and not (
            self.message or self.clarification_questions or self.missing_slots
        ):
            raise ValueError("clarification response has no useful content")
        return self

    def to_decision(self) -> QueryPreflightDecision:
        return QueryPreflightDecision(
            action=self.action.value,
            intent=self.intent.value,
            confidence=self.confidence,
            message=self.message,
            clarification_questions=self.clarification_questions,
            missing_slots=self.missing_slots,
            normalized_query=self.normalized_query,
            reason=self.reason.value,
        )
```

- [ ] **Step 4: Update `parse_preflight_decision`**

Replace the manual validation body with:

```python
def parse_preflight_decision(raw_content: str, *, original_query: str) -> QueryPreflightDecision:
    try:
        payload = json.loads(_strip_json_fences(raw_content))
        if not payload.get("normalized_query"):
            payload["normalized_query"] = original_query
        if not payload.get("reason"):
            payload["reason"] = PreflightReason.SEMANTIC_DECISION.value
        return PreflightDecisionModel.model_validate(payload).to_decision()
    except (json.JSONDecodeError, ValidationError, ValueError, TypeError) as exc:
        raise ValueError(f"preflight validation failed: {exc}") from exc
```

- [ ] **Step 5: Run validation tests**

Run:

```powershell
uv run pytest tests/runtime/test_query_preflight.py -q
```

Expected: current preflight tests pass or reveal places where test fixtures need valid `reason` values from the enum.

- [ ] **Step 6: Commit**

```powershell
git add app/runtime/query_preflight.py tests/runtime/test_query_preflight.py
git commit -m "feat: validate preflight decisions with pydantic"
```

---

## Task 3: Add Reliability Checks And Explicit Fallback Triggers

**Files:**
- Modify: `tests/runtime/test_query_preflight.py`
- Modify: `app/runtime/query_preflight.py`

- [ ] **Step 1: Add tests for signal conflicts and clarification quality**

Add these tests:

```python
def test_semantic_decider_uses_fallback_when_small_model_conflicts_with_negative_signal():
    small_llm = FakeAsyncLLM([
        _decision_json(
            action="run_query",
            intent="data_query",
            confidence=0.95,
            normalized_query="\u4f60\u662f\u8c01\uff1f",
            reason="business_data_query",
        )
    ])
    fallback_llm = FakeAsyncLLM([
        _decision_json(
            action="direct_message",
            intent="chitchat",
            confidence=0.94,
            message="我是经营数据查询助手。",
            normalized_query="\u4f60\u662f\u8c01\uff1f",
            reason="identity_query",
        )
    ])
    decider = SemanticQueryPreflightDecider(
        small_llm=small_llm,
        fallback_llm=fallback_llm,
        confidence_threshold=0.75,
    )

    decision = asyncio.run(decider.decide("\u4f60\u662f\u8c01\uff1f"))

    assert decision["action"] == "direct_message"
    assert decision["reason"] == "identity_query"
    assert len(fallback_llm.calls) == 1


def test_semantic_decider_uses_fallback_when_small_model_conflicts_with_positive_signal():
    small_llm = FakeAsyncLLM([
        _decision_json(
            action="direct_message",
            intent="chitchat",
            confidence=0.96,
            message="你好",
            normalized_query="\u4e0a\u4e2a\u6708\u534e\u5317\u9500\u552e\u989d\u662f\u591a\u5c11\uff1f",
            reason="greeting",
        )
    ])
    fallback_llm = FakeAsyncLLM([
        _decision_json(
            action="run_query",
            intent="data_query",
            confidence=0.91,
            normalized_query="\u4e0a\u4e2a\u6708\u534e\u5317\u9500\u552e\u989d\u662f\u591a\u5c11\uff1f",
            reason="business_data_query",
        )
    ])
    decider = SemanticQueryPreflightDecider(
        small_llm=small_llm,
        fallback_llm=fallback_llm,
        confidence_threshold=0.75,
    )

    decision = asyncio.run(decider.decide("\u4e0a\u4e2a\u6708\u534e\u5317\u9500\u552e\u989d\u662f\u591a\u5c11\uff1f"))

    assert decision["action"] == "run_query"
    assert decision["reason"] == "business_data_query"
    assert len(fallback_llm.calls) == 1
```

- [ ] **Step 2: Run the failing conflict tests**

Run:

```powershell
uv run pytest tests/runtime/test_query_preflight.py::test_semantic_decider_uses_fallback_when_small_model_conflicts_with_negative_signal tests/runtime/test_query_preflight.py::test_semantic_decider_uses_fallback_when_small_model_conflicts_with_positive_signal -q
```

Expected: fail because high-confidence small-model decisions are currently accepted without signal conflict checks.

- [ ] **Step 3: Add signal helpers**

In `app/runtime/query_preflight.py`, add module-level marker sets and helpers:

```python
POSITIVE_DATA_QUERY_SIGNALS = {
    "查",
    "看",
    "统计",
    "分析",
    "销售额",
    "销售",
    "订单",
    "门店",
    "客户",
    "商品",
    "地区",
    "同比",
    "环比",
    "趋势",
    "最近",
    "上个月",
    "多少",
    "排名",
}

NEGATIVE_NON_QUERY_SIGNALS = {
    "你是谁",
    "你能做什么",
    "你可以做什么",
    "介绍一下你自己",
    "你好",
    "谢谢",
    "写一首诗",
    "讲个笑话",
    "天气",
    "新闻",
    "who are you",
    "what can you do",
}


def has_positive_data_signal(query: str) -> bool:
    lowered = query.lower()
    return any(marker in lowered for marker in POSITIVE_DATA_QUERY_SIGNALS)


def has_negative_non_query_signal(query: str) -> bool:
    lowered = query.lower()
    return any(marker in lowered for marker in NEGATIVE_NON_QUERY_SIGNALS)
```

- [ ] **Step 4: Add semantic decision acceptance check**

Add this helper:

```python
def is_reliable_semantic_decision(
    decision: QueryPreflightDecision,
    *,
    original_query: str,
    confidence_threshold: float,
) -> tuple[bool, str]:
    if decision["confidence"] < confidence_threshold:
        return False, "fallback_low_confidence"

    positive_signal = has_positive_data_signal(original_query)
    negative_signal = has_negative_non_query_signal(original_query)

    if decision["action"] == "run_query" and negative_signal and not positive_signal:
        return False, "fallback_signal_conflict"

    if decision["action"] == "direct_message" and positive_signal and not negative_signal:
        return False, "fallback_signal_conflict"

    if decision["action"] == "ask_clarification" and not (
        decision["message"] or decision["clarification_questions"] or decision["missing_slots"]
    ):
        return False, "fallback_clarification_quality"

    return True, "semantic_decision"
```

- [ ] **Step 5: Use reliability check in `SemanticQueryPreflightDecider.decide`**

Replace the local decision acceptance condition with:

```python
        small_decision = await self._try_model(self.small_llm, query=query)
        if small_decision is not None:
            reliable, _reason = is_reliable_semantic_decision(
                small_decision,
                original_query=query,
                confidence_threshold=self.confidence_threshold,
            )
            if reliable:
                return small_decision
```

The fallback decision should still be parsed through Pydantic. Do not apply the local confidence threshold to fallback unless the spec is updated to require it.

- [ ] **Step 6: Run conflict and full preflight tests**

Run:

```powershell
uv run pytest tests/runtime/test_query_preflight.py -q
```

Expected: pass.

- [ ] **Step 7: Commit**

```powershell
git add app/runtime/query_preflight.py tests/runtime/test_query_preflight.py
git commit -m "feat: fallback on unreliable preflight decisions"
```

---

## Task 4: Rewrite The Local Model Prompt As A Classifier Prompt

**Files:**
- Modify: `prompts/query_preflight_decision.prompt`
- Modify: `tests/runtime/test_query_preflight.py`

- [ ] **Step 1: Keep tests behavior-focused, not prompt-text-focused**

Do not add tests that assert exact prompt wording or specific prompt phrases.

Prompt text is implementation detail. The durable contract is routing behavior
and Pydantic acceptance.

Keep only lightweight prompt rendering tests that protect mechanics, such as
`test_preflight_prompt_rendering_preserves_json_schema_braces`.

- [ ] **Step 2: Replace the prompt with a compact classifier prompt**

Replace `prompts/query_preflight_decision.prompt` with a shorter classifier
prompt. Keep it compact: hard routing rules, short signal lists, compact output
shape, and 4-6 few-shot examples.

Use this content:

```text
You are not a chat assistant.
You are the preflight routing classifier for a Text2SQL Agent.
Choose one route for the user input.
Only output one JSON object. Do not output Markdown or explanations.

Actions:
- run_query: only for business data questions about metrics, statistics, trends, rankings, stores, products, customers, orders, sales, regions, YoY, MoM, or similar operational data.
- ask_clarification: for data-like requests missing metric, subject, time range, or analysis dimension.
- direct_message: for greetings, identity, capability, self-introduction, unsupported, creative, weather, news, coding, image, or other non-data requests.

Hard rules:
- Identity/capability/self-introduction questions must be direct_message and must never be run_query.
- If there is no business data-query intent, do not use run_query.
- If the request is too short but data-like, use ask_clarification.

Decision order:
1. Greeting, identity, capability, or self-introduction -> direct_message.
2. Creative, general-knowledge, weather, news, coding, image, or unsupported -> direct_message.
3. Data-like but underspecified -> ask_clarification.
4. Clear business data query -> run_query.
5. Still uncertain -> ask_clarification with low confidence.

Positive data signals:
销售额, 销售, 订单, 门店, 商品, 客户, 地区, 同比, 环比, 趋势, 排名, 最近, 上个月, 统计, 查询

Negative non-query signals:
你是谁, 你能做什么, 介绍一下你自己, 你好, 谢谢, 写诗, 笑话, 天气, 新闻, who are you, what can you do

Output shape:
{
  "action": "run_query | ask_clarification | direct_message",
  "intent": "data_query | ambiguous_data_query | guidance | unsupported | chitchat",
  "confidence": 0.0,
  "message": null,
  "clarification_questions": [],
  "missing_slots": [],
  "normalized_query": "",
  "reason": "identity_query | capability_query | greeting | non_data_request | unsupported_request | underspecified_query | business_data_query | ambiguous_data_query | invalid_or_uncertain"
}

Examples:
User: 你是谁？
Output: {"action":"direct_message","intent":"chitchat","confidence":0.98,"message":"我是一个经营数据查询助手，可以帮你把业务问题转成 SQL 查询并返回结果。","clarification_questions":[],"missing_slots":[],"normalized_query":"你是谁？","reason":"identity_query"}

User: 你能做什么？
Output: {"action":"direct_message","intent":"guidance","confidence":0.98,"message":"我可以帮你查询经营数据，比如销售额、订单量、门店表现、地区趋势、同比环比等问题。","clarification_questions":[],"missing_slots":[],"normalized_query":"你能做什么？","reason":"capability_query"}

User: 帮我查上个月销售额
Output: {"action":"run_query","intent":"data_query","confidence":0.92,"message":null,"clarification_questions":[],"missing_slots":[],"normalized_query":"查询上个月销售额","reason":"business_data_query"}

User: 最近经营情况怎么样
Output: {"action":"run_query","intent":"data_query","confidence":0.86,"message":null,"clarification_questions":[],"missing_slots":[],"normalized_query":"最近经营情况怎么样","reason":"business_data_query"}

User: 看一下
Output: {"action":"ask_clarification","intent":"ambiguous_data_query","confidence":0.62,"message":"可以，请补充你想查看的指标、时间范围或分析维度。","clarification_questions":["你想看哪个指标？","时间范围是什么？","需要按哪个维度查看？"],"missing_slots":["metric","time_range","dimension"],"normalized_query":"看一下","reason":"underspecified_query"}

User: 帮我写一首诗
Output: {"action":"direct_message","intent":"unsupported","confidence":0.9,"message":"我主要帮助查询经营数据。你可以问我销售额、订单量、门店表现等问题。","clarification_questions":[],"missing_slots":[],"normalized_query":"帮我写一首诗","reason":"unsupported_request"}

User query:
{query}
```

- [ ] **Step 3: Run mechanical prompt tests**

Run:

```powershell
uv run pytest tests/runtime/test_query_preflight.py::test_preflight_prompt_rendering_preserves_json_schema_braces -q
```

Expected: pass. This test checks rendering mechanics only, not the exact prompt content.

- [ ] **Step 4: Run blind routing sample test and report badcases**

Run:

```powershell
@'
import asyncio
from app.runtime.query_preflight import build_default_preflight_decider

samples = [
    ("你是谁？", "direct_message"),
    ("你能做什么？", "direct_message"),
    ("介绍一下你自己", "direct_message"),
    ("帮我写一首诗", "direct_message"),
    ("看一下", "ask_clarification"),
    ("查一下", "ask_clarification"),
    ("帮我查上个月销售额", "run_query"),
    ("最近经营情况怎么样", "run_query"),
    ("各门店最近7天订单量排名", "run_query"),
    ("上个月华北销售额是多少？", "run_query"),
]

async def main():
    decider = build_default_preflight_decider()
    badcases = []
    for query, expected in samples:
        decision = await decider.decide(query)
        actual = decision["action"]
        print(f"{query}\tEXPECTED={expected}\tACTUAL={actual}\tINTENT={decision['intent']}\tREASON={decision['reason']}")
        if actual != expected:
            badcases.append((query, expected, decision))
    print(f"BADCASE_COUNT={len(badcases)}")
    for query, expected, decision in badcases:
        print("BADCASE", query, "expected", expected, "got", decision)

asyncio.run(main())
'@ | uv run python -
```

Expected: print every sample result and any badcases.

Do not modify the prompt in this task based on these badcases. Report the badcase
list to the user. Badcases are useful routing evidence and later fine-tuning
material.

- [ ] **Step 5: Commit**

```powershell
git add prompts/query_preflight_decision.prompt
git commit -m "docs: strengthen preflight routing prompt"
```

---

## Task 5: Verify Runtime Early Exit Behavior Still Holds

**Files:**
- Modify only if needed: `tests/runtime/test_query_runtime.py`

- [ ] **Step 1: Run existing runtime preflight tests**

Run:

```powershell
uv run pytest tests/runtime/test_query_runtime.py::test_query_runtime_preflight_run_query_preserves_graph_execution tests/runtime/test_query_runtime.py::test_query_runtime_preflight_clarification_skips_graph_and_completes tests/runtime/test_query_runtime.py::test_query_runtime_preflight_direct_message_skips_graph_and_completes -q
```

Expected: pass. If they pass, do not change runtime tests.

- [ ] **Step 2: Add fallback direct-message runtime test only if coverage is missing**

If the existing `direct_message` test does not assert graph skipping clearly, add this test shape to `tests/runtime/test_query_runtime.py` using the existing fake runtime helpers in that file:

```python
def test_query_runtime_fallback_direct_message_skips_graph_and_completes():
    preflight_decider = FakePreflightDecider(
        {
            "action": "direct_message",
            "intent": "chitchat",
            "confidence": 0.94,
            "message": "我是经营数据查询助手。",
            "clarification_questions": [],
            "missing_slots": [],
            "normalized_query": "你是谁？",
            "reason": "identity_query",
        }
    )
    # Build QueryRuntime with a graph runner that would fail if called.
    # Assert result event is emitted, completed is emitted, and graph was not called.
```

Use the concrete helper names already present in `tests/runtime/test_query_runtime.py`.

- [ ] **Step 3: Run runtime tests**

Run:

```powershell
uv run pytest tests/runtime/test_query_runtime.py -q
```

Expected: pass.

- [ ] **Step 4: Commit if runtime tests changed**

If Step 2 added a test:

```powershell
git add tests/runtime/test_query_runtime.py
git commit -m "test: cover preflight direct message graph skip"
```

If no files changed, skip the commit.

---

## Task 6: End-To-End Verification And Documentation Commit

**Files:**
- Modify: `docs/superpowers/specs/2026-07-05-query-preflight-routing-cascade-design.md` only if implementation names changed.
- Create/modify: this plan file.

- [ ] **Step 1: Run targeted backend tests**

Run:

```powershell
uv run pytest tests/runtime/test_query_preflight.py tests/runtime/test_query_runtime.py tests/services/test_query_service.py tests/api/test_query_route.py tests/api/test_query_route_errors.py -q
```

Expected: all tests pass.

- [ ] **Step 2: Run compile check**

Run:

```powershell
uv run python -m py_compile app\runtime\query_preflight.py app\runtime\query_runtime.py app\conf\app_config.py
```

Expected: exit code 0.

- [ ] **Step 3: Run local semantic smoke test**

Run:

```powershell
@'
import asyncio
from app.runtime.query_preflight import build_default_preflight_decider

samples = [
    "\u4f60\u662f\u8c01\uff1f",
    "\u4f60\u80fd\u505a\u4ec0\u4e48\uff1f",
    "\u5e2e\u6211\u67e5\u4e0a\u4e2a\u6708\u9500\u552e\u989d",
]

async def main():
    decider = build_default_preflight_decider()
    for text in samples:
        decision = await decider.decide(text)
        print(text.encode("unicode_escape").decode("ascii"), decision["action"], decision["intent"], decision["reason"])

asyncio.run(main())
'@ | uv run python -
```

Expected:

```text
\u4f60\u662f\u8c01\uff1f direct_message chitchat identity_query
\u4f60\u80fd\u505a\u4ec0\u4e48\uff1f direct_message guidance capability_query
\u5e2e\u6211\u67e5\u4e0a\u4e2a\u6708\u9500\u552e\u989d run_query data_query business_data_query
```

If the third sample falls back but still returns `run_query`, that is acceptable. If identity or capability samples enter `run_query`, stop and debug before completion.

- [ ] **Step 4: Check git status**

Run:

```powershell
git status --short
```

Expected: only intended doc and implementation files are modified. Existing unrelated files such as `resume/`, `self-learning/`, `tmp_query.json`, and `tmp_query_check.json` may remain untracked and should not be included.

- [ ] **Step 5: Commit spec and plan docs**

If not already committed:

```powershell
git add docs/superpowers/specs/2026-07-05-query-preflight-routing-cascade-design.md docs/superpowers/plans/2026-07-05-query-preflight-routing-cascade-implementation.md
git commit -m "docs: plan preflight routing cascade"
```

- [ ] **Step 6: Final implementation commit if any changes remain**

If implementation changes remain uncommitted:

```powershell
git add app/runtime/query_preflight.py prompts/query_preflight_decision.prompt tests/runtime/test_query_preflight.py tests/runtime/test_query_runtime.py
git commit -m "feat: harden preflight routing cascade"
```

---

## Self-Review

Spec coverage:

- Three-layer cascade is covered by Tasks 1, 3, and 4.
- Prompted router is covered by Task 4.
- Pydantic validation contract is covered by Task 2.
- Fallback trigger conditions are covered by Task 3.
- Runtime graph boundary preservation is covered by Task 5.
- Verification and doc commit are covered by Task 6.
- Fine-tuning is intentionally excluded from this implementation plan and remains a future evolution path.

Red-flag scan:

- No unfinished-marker or vague implementation steps are intentionally left.
- Task 5 has a conditional step because existing runtime coverage may already be sufficient; the step tells the implementer exactly when to skip it.

Type consistency:

- Runtime-facing output remains `QueryPreflightDecision`.
- Pydantic model converts to the existing TypedDict through `to_decision()`.
- Existing `SemanticQueryPreflightDecider`, `RuleBasedQueryPreflightDecider`, and `HybridQueryPreflightDecider` names are preserved.
