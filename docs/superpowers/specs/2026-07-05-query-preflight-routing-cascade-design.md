# Query Preflight Routing Cascade Design

## Goal

Refine the query preflight layer so the system behaves more like an agent at the
front door, not only like a fixed Text2SQL workflow executor.

The preflight layer should decide whether a user message should:

- enter the SQL workflow
- ask for clarification
- receive a direct non-SQL message

The refined design keeps the existing graph stable, but makes the entry decision
more reliable through a clear three-layer cascade:

```text
rules -> local small semantic model -> larger fallback model
```

## Current Problem

The first preflight version added the right boundary, but one real interaction
showed that the routing policy is still not precise enough.

Example:

```text
你是谁？
```

This should be handled as a direct identity or capability message. Instead, the
local 0.5B model classified it as:

```text
action = run_query
intent = data_query
confidence = 1.0
```

That caused the message to enter the SQL workflow and show graph progress such
as `完成SQL结果`. The final answer can still look acceptable, but the route is
wrong. An agent-like system should choose the right next action before running a
heavy workflow.

## Design Principle

The cascade must not become a rules-only classifier.

Each layer has a narrow responsibility:

- rules handle cheap and obvious boundaries
- the local small model handles normal gray-area semantic routing
- the larger fallback model handles unreliable small-model decisions

The hard part is defining when a small-model decision is unreliable. This design
does that explicitly through validation and conflict checks.

## Layer 1: Rule Layer

The rule layer catches only clear, low-risk cases before any model call.

It should return early for:

- empty or whitespace-only input
- greetings, thanks, and farewells
- identity or capability questions
- clearly non-data requests
- very short underspecified data-like requests

Representative identity and capability inputs:

```text
你是谁？
你是干什么的？
你能做什么？
介绍一下你自己
who are you
what can you do
```

These should return `direct_message` with `intent = chitchat` or
`intent = guidance`.

Representative underspecified inputs:

```text
看一下
查一下
分析一下
帮我看看
```

These should return `ask_clarification`.

Everything else should continue to the local semantic model. The rule layer
should not try to fully understand business-language requests.

## Layer 2: Local Small Semantic Model

The local small semantic model remains the primary semantic router for gray-area
inputs.

Current local model:

```text
preflight-qwen2.5:0.5b
```

It should return strict JSON with:

- `action`
- `intent`
- `confidence`
- `message`
- `clarification_questions`
- `missing_slots`
- `normalized_query`
- `reason`

Allowed actions:

```text
run_query
ask_clarification
direct_message
```

Allowed intents:

```text
data_query
ambiguous_data_query
guidance
unsupported
chitchat
```

The local model is allowed to make the final decision only when its output is
valid, confident, and internally consistent.

The prompt for this model should be intentionally classifier-like. The model is
small, so the prompt should not ask it to reason like a general chat assistant.
It should make the routing task narrow, repetitive, and easy to verify.

The prompt should strengthen two kinds of routing vocabulary:

- positive business data-query signals
- negative non-query boundary signals

These vocabularies should be present in the prompt as knowledge words and
examples, while the program-side reliability checks still remain responsible for
deciding whether the model output can be trusted.

## Layer 3: Larger Fallback Model

The larger fallback model is not the default path.

It should be called only when the local small model decision is unreliable.

Fallback trigger conditions:

1. The local model call fails.
2. The local model output cannot be parsed as valid JSON.
3. Required fields are missing or have invalid values.
4. `confidence` is below the configured threshold.
5. `action` and `intent` are inconsistent.
6. The local model decision conflicts with strong query signals.
7. `ask_clarification` is returned without useful clarification content.

This makes the fallback policy concrete. The system does not call the large
model because the application is unsure in a vague sense. It calls the large
model because the small-model decision failed one of the reliability checks.

## Reliability Checks

### Structural Validity

The semantic output must be valid JSON and must include the required fields.

Invalid examples:

```json
{"action": "run_query"}
```

```text
I think this is probably a data query.
```

Both should trigger fallback.

Structural validity should be enforced with a program-side Pydantic model, not
only by prompt wording.

The prompt can ask the model to follow a schema, but the application must parse
and validate the response before trusting it. This keeps the route stable even
when the small local model produces malformed JSON, misses fields, or mixes
incompatible labels.

Representative schema shape:

```python
class PreflightDecisionModel(BaseModel):
    action: PreflightAction
    intent: PreflightIntent
    confidence: float = Field(ge=0, le=1)
    message: str | None = None
    clarification_questions: list[str] = Field(default_factory=list)
    missing_slots: list[str] = Field(default_factory=list)
    normalized_query: str
    reason: PreflightReason
```

The implementation should validate both the local small model output and the
larger fallback model output through the same schema. A response that cannot pass
this schema should not be treated as a valid preflight decision.

### Confidence Threshold

If `confidence < app_config.preflight.confidence_threshold`, the local decision
is not trusted.

The current threshold is:

```text
0.75
```

### Action And Intent Consistency

Valid combinations:

```text
run_query          -> data_query
ask_clarification  -> data_query / ambiguous_data_query
direct_message     -> chitchat / guidance / unsupported
```

Invalid examples:

```text
run_query + chitchat
direct_message + data_query
ask_clarification + unsupported
```

Invalid combinations should trigger fallback.

### Strong Signal Conflict

The system should maintain lightweight positive and negative signal sets.

These signals are not a full routing strategy. They only detect obvious
contradictions after the small model responds.

Positive data-query signals include words like:

```text
查
看
统计
分析
销售额
订单
门店
客户
商品
地区
同比
环比
趋势
最近
上个月
多少
排名
```

Negative non-query signals include identity, capability, greeting, and
out-of-domain markers like:

```text
你是谁
你能做什么
介绍一下你自己
你好
谢谢
写一首诗
讲个笑话
天气
新闻
who are you
what can you do
```

Conflict rules:

- if the local model says `run_query`, but the input has strong negative signals
  and no positive data-query signal, trigger fallback
- if the local model says `direct_message`, but the input has strong positive
  data-query signals and no negative signal, trigger fallback

This catches cases like `你是谁？ -> run_query` without turning rules into the
whole classifier.

### Clarification Quality

If the local model returns `ask_clarification`, it must provide at least one of:

- non-empty `message`
- non-empty `clarification_questions`
- non-empty `missing_slots`

If it asks for clarification but gives the user nothing actionable, trigger
fallback.

## Final Failure Behavior

If both the local small model and the larger fallback model fail, the system
should keep the stable workflow available.

Final failure behavior:

```text
default -> run_query
```

This protects the existing Text2SQL chain from preflight outages.

The exception is rule-layer early exits. If the rule layer already returns
`direct_message` or `ask_clarification`, no semantic fallback is needed.

## Prompt Optimization

The local model prompt should be optimized together with the Pydantic validation
layer. Prompting improves the chance of good output; schema validation decides
whether the output is acceptable.

The prompt should start by making the model's role narrow:

```text
You are not a chat assistant.
You are the preflight routing classifier for a Text2SQL Agent.
Your only job is to choose one route and output one JSON object.
Do not answer the user.
Do not output Markdown.
Do not output explanations.
```

The prompt should define `run_query` as a narrow action:

```text
Use run_query only when the user is asking about business data, metrics,
statistics, trends, rankings, time ranges, stores, products, customers, orders,
sales, regions, YoY, MoM, or similar operational data.

If the input does not express business data-query intent, do not use run_query.
```

The prompt should define identity and capability questions as hard negative
examples:

```text
Identity, capability, self-introduction, and system-introduction questions must
be direct_message. They must never be run_query.
```

Representative negative examples:

```text
你是谁？
你是干什么的？
你能做什么？
介绍一下你自己
who are you
what can you do
```

Representative positive data-query examples:

```text
帮我查上个月销售额
最近经营情况怎么样
统计华北地区销售额
各门店最近7天订单量排名
上个月销售额同比怎么样
```

Representative clarification examples:

```text
看一下
查一下
分析一下
帮我看看
```

The prompt should provide a fixed decision order:

```text
1. Greeting, identity, capability, or self-introduction -> direct_message.
2. Creative, general-knowledge, weather, news, or unsupported request -> direct_message.
3. Data-like but underspecified request -> ask_clarification.
4. Clear business data query -> run_query.
5. Still uncertain -> ask_clarification with low confidence.
```

The prompt should include only a compact schema equivalent. It should not inject
the full Pydantic JSON Schema into the 0.5B local model prompt, because that
would consume context and may make the small model less stable.

Pydantic remains the real acceptance contract. The prompt only shows the small
model the expected output shape.

The expected output should remain one JSON object:

```json
{
  "action": "run_query | ask_clarification | direct_message",
  "intent": "data_query | ambiguous_data_query | guidance | unsupported | chitchat",
  "confidence": 0.0,
  "message": null,
  "clarification_questions": [],
  "missing_slots": [],
  "normalized_query": "",
  "reason": "business_data_query"
}
```

The `reason` value should be constrained to a small set so downstream logs and
tests stay inspectable:

```text
identity_query
capability_query
greeting
non_data_request
unsupported_request
underspecified_query
business_data_query
ambiguous_data_query
invalid_or_uncertain
```

Few-shot examples should be short and route-focused. They should not include
long explanations, because the small model should learn a classification shape,
not a conversational answer style.

Prompt testing should not assert exact prompt wording. The prompt is an
implementation detail. Tests and manual verification should focus on blind
routing behavior: given representative inputs, what route does the full preflight
cascade choose?

When blind routing tests reveal badcases, the implementation should report them
instead of immediately changing the prompt again. Badcases are useful training
and evaluation material for the later fine-tuning path.

## Pydantic Validation Contract

The preflight router should treat model output as untrusted until it passes a
Pydantic validation contract.

This contract should enforce:

- all required fields exist
- `action` is one of the allowed route actions
- `intent` is one of the allowed intent labels
- `confidence` is a number between 0 and 1
- list fields are lists, not strings
- `reason` is one of the allowed reason codes
- action and intent are compatible
- clarification output includes useful clarification content

The Pydantic model should be the single source of truth for output acceptance.
The local model prompt may include the schema to improve compliance, but the
runtime should still validate every response.

Validation result handling:

```text
local output passes schema and reliability checks -> trust local decision
local output fails schema or reliability checks -> call larger fallback model
fallback output passes schema -> trust fallback decision
fallback output fails schema -> default run_query
```

This makes the system stable even when the local model remains imperfect. A
future fine-tuned model can improve pass rate and reduce fallback calls, but it
does not become the only source of correctness.

## Evolution Path

This design supports a gradual model-improvement path:

```text
prompted router -> validated router -> fine-tuned router
```

The current refinement should implement the prompted and validated router:

- stronger classifier prompt
- business and non-query knowledge words
- few-shot routing examples
- Pydantic schema validation
- large-model fallback on validation or reliability failure

Fine-tuning is a later enhancement. It can use collected routing examples and
misclassification cases to train a 0.5B to 2B router model with LoRA or QLoRA.
Even after fine-tuning, the Pydantic validation and fallback cascade should
remain in place.

## Runtime Behavior

The runtime behavior remains unchanged at the graph boundary:

```text
if action == run_query:
    run existing graph
else:
    emit result
    emit completed
```

The existing graph topology should not change.

The existing API and SSE envelope should not change.

## Observability

Preflight logs should make the cascade explainable.

Each decision should include:

- selected action
- intent
- confidence
- final reason
- layer that made the final decision
- whether fallback was called
- fallback trigger reason when applicable

Representative reasons:

```text
rule_identity_query
rule_underspecified_query
semantic_decision
fallback_low_confidence
fallback_invalid_json
fallback_action_intent_conflict
fallback_signal_conflict
fallback_clarification_quality
semantic_preflight_failed_default_allow
```

## Testing Strategy

Add focused tests for the cascade contract.

Rule-layer tests:

- `你是谁？` returns `direct_message`
- `你能做什么？` returns `direct_message`
- `看一下` returns `ask_clarification`
- `帮我写一首诗` returns `direct_message`
- `帮我查上个月销售额` continues to semantic routing or `run_query`

Small-model reliability tests:

- invalid JSON triggers fallback
- missing required fields trigger fallback
- low confidence triggers fallback
- `run_query + chitchat` triggers fallback
- `direct_message + data_query` triggers fallback
- `run_query` for `你是谁？` triggers fallback if rule layer is bypassed
- `direct_message` for `上个月华北销售额是多少？` triggers fallback
- `ask_clarification` without message/questions/missing slots triggers fallback

Runtime tests:

- `direct_message` skips the graph
- `ask_clarification` skips the graph
- `run_query` preserves the existing graph path
- fallback `direct_message` also skips the graph
- complete preflight failure defaults to graph execution

## Non-Goals

This refinement will not:

- redesign the LangGraph workflow
- add a new graph node
- replace the local small model with the larger model as default
- build a full intent taxonomy
- change frontend event transport
- add multi-turn memory
- solve all natural-language ambiguity with rules

## Acceptance Criteria

- identity and capability questions no longer enter the SQL workflow
- the local small model is used for gray-area routing
- the larger model is called only for explicit reliability failures
- fallback trigger reasons are testable
- normal business queries still enter the existing graph
- preflight failure still degrades to `run_query`
- prompt optimization has a dedicated section in the spec before planning starts
