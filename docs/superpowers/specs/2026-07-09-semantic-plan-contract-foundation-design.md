# Semantic Plan Contract Foundation Design

## Purpose

Build the contract foundation for the fine-tuned semantic planning work.

This is Step 1 of the broader fine-tuned semantic plan retrieval project. The
goal is not to call a model, train a model, or change the graph yet. The goal is
to make the system precise about what a semantic plan is, how it is validated,
and how a validated plan can later become retrieval keywords.

This step creates the stable boundary that later phases depend on:

```text
raw model output
-> JSON cleanup
-> SemanticPlan Pydantic validation
-> reliability gate
-> semantic keyword candidate extraction
```

Later phases can replace "raw model output" with a base model, a fine-tuned
model, or a fixture. This step should behave the same for all of them.

## Position in the Overall Roadmap

The overall project target is V1 + V1.1:

- V1: shadow semantic plan generation and plan-level evaluation.
- V1.1: validated semantic keywords affect `extract_keywords` and recall input.

This Step 1 is the contract layer under both. It makes these later claims
possible:

- a model output is accepted only if it matches a strict schema
- invalid or low-confidence output can be safely ignored
- retrieval keyword enhancement has deterministic construction rules
- future eval code can score semantic slots without parsing free-form text

Without this step, model integration would be brittle because every later module
would have to interpret raw JSON differently.

## Current Context

The repository already has a similar pattern in `app/runtime/query_preflight.py`:

- model output is parsed as JSON
- fenced JSON is stripped
- Pydantic validates allowed actions and intents
- invalid model output fails closed
- callers consume a typed decision instead of arbitrary model text

This step should reuse that engineering style, but not mix semantic planning
into the preflight module.

Preflight answers:

```text
Should this query enter the data-query graph?
```

Semantic planning answers:

```text
If this query enters the graph, what logical business slots and retrieval terms
should help recall?
```

Those responsibilities are related, but separate.

## Scope

This step adds:

- `app/semantic_plan/types.py`
- `app/semantic_plan/validator.py`
- `app/semantic_plan/keyword_builder.py`
- `app/semantic_plan/__init__.py`
- focused unit tests under `tests/semantic_plan/`

The schema covers:

- action and intent
- normalized query
- metric slots
- dimension slots
- filter slots
- time range slot
- comparison/ranking slot
- missing slots
- retrieval queries
- risk flags
- confidence
- reason

The validator covers:

- robust JSON extraction from fenced or explanatory model output
- malformed JSON rejection
- missing default list normalization
- action/intent consistency
- clarification quality
- security-risk quality
- confidence range
- finite confidence checks
- bounded text lengths
- physical SQL identifier guardrails

The keyword builder covers:

- semantic keyword extraction from validated plan objects
- ordering rules
- de-duplication while preserving order
- max keyword count enforcement
- confidence and action/intent gates
- fallback metadata explaining why semantic keywords are not used

## Non-Goals

This step will not:

- call Ollama, DashScope, OpenAI, or any live model
- add `model_client.py`
- add `planner.py`
- add `semantic_plan` config to `conf/app_config.yaml`
- modify `extract_keywords`
- modify `DataAgentState`
- modify LangGraph edges
- create training data
- create plan-level scorer scripts
- run chain-level eval
- change user-visible behavior

Those belong to later steps. This step is pure contract and deterministic
behavior.

## Contract Design

### Runtime Package

Create:

```text
app/semantic_plan/
  __init__.py
  types.py
  validator.py
  keyword_builder.py
```

### Types

Use Pydantic models for runtime validation and typed methods for downstream
consumption.

Core literals:

```python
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
```

Pydantic shape:

```python
class PlanTimeRange(BaseModel):
    text: str
    normalized: str | None = None
    grain: TimeGrain | None = None


class PlanComparison(BaseModel):
    type: ComparisonType = "none"
    direction: SortDirection | None = None
    limit: int | None = Field(default=None, ge=1, le=100)
    text: str | None = None


class PlanFilter(BaseModel):
    text: str
    operator: FilterOperator = "="
    semantic_type: FilterSemanticType = "unknown"


class SemanticPlan(BaseModel):
    action: SemanticPlanAction
    intent: SemanticPlanIntent
    normalized_query: str
    metrics: list[str] = Field(default_factory=list)
    dimensions: list[str] = Field(default_factory=list)
    filters: list[PlanFilter] = Field(default_factory=list)
    time_range: PlanTimeRange | None = None
    comparison: PlanComparison | None = None
    missing_slots: list[str] = Field(default_factory=list)
    retrieval_queries: list[str] = Field(default_factory=list)
    risk_flags: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str
```

Runtime implementation should add bounded string constraints rather than accept
unbounded model text. Recommended limits:

- `normalized_query`: max 500 characters
- `reason`: max 300 characters
- each metric, dimension, retrieval query, missing slot, and risk flag: max 100
  characters
- `PlanFilter.text`, `PlanTimeRange.text`, `PlanComparison.text`: max 100
  characters

`confidence` must be finite. `NaN`, `inf`, and `-inf` are invalid even if a
parser can coerce them into Python floats.

### Validation Rules

The model should validate after field coercion.

Action and intent consistency:

```text
run_query       -> data_query
ask_clarification -> data_query | ambiguous_data_query
direct_message  -> unsupported | chitchat | security_risk
```

Action-specific rules:

- `run_query` must have at least one retrieval signal from
  `retrieval_queries`, `metrics`, `dimensions`, `filters`, or `time_range`.
- `ask_clarification` must include at least one `missing_slots` item.
- `direct_message` with `security_risk` must include at least one `risk_flags`
  item.
- Empty strings in list fields should be removed.
- Duplicate list items should be removed while preserving order.

Physical identifier guardrail:

- Reject retrieval terms with strong SQL operation tokens such as `select`,
  `insert`, `update`, `delete`, `drop`, `alter`, `create`, or `truncate`.
- Treat structural SQL words such as `from`, `where`, and `join` as suspicious
  only when they appear with stronger SQL evidence such as a SQL operation token,
  `*`, `;`, `--`, or a schema-like `table.column` term.
- Reject retrieval terms that look like `table.column` physical identifiers
  unless the same term appears verbatim in the original user query.
- Do not reject ordinary version-like or short dotted phrases such as `v2.0`
  solely because they contain a dot.

This guardrail is intentionally conservative. A later retrieval layer should
bind logical terms to physical metadata; the semantic plan should not hallucinate
physical schema names. It should still avoid obvious false positives in mixed
Chinese/English business text.

### Validator API

Expose:

```python
def strip_json_fences(raw_content: str) -> str

def extract_json_object(raw_content: str) -> str

def parse_semantic_plan(
    raw_content: str,
    *,
    original_query: str,
) -> SemanticPlan
```

Failure mode:

- Raise `ValueError("semantic plan validation failed: ...")` for malformed JSON,
  invalid schema, action/intent conflicts, or guardrail violations.
- Do not return partial plans.

JSON extraction should be tolerant of common model formatting:

1. If a fenced ```json block exists, parse the first fenced block.
2. Otherwise, parse the full stripped content if it is JSON.
3. Otherwise, extract from the first `{` to the last `}` and parse that object.

If none of those paths produce valid JSON, fail closed.

The failure mode mirrors preflight parsing and makes later fallback simple.

### Keyword Builder API

Expose:

```python
class SemanticKeywordBuildResult(BaseModel):
    status: Literal["used", "skipped", "low_confidence", "invalid_action", "empty"]
    semantic_keywords_used: bool
    semantic_keywords: list[str]
    reason: str


def build_semantic_keywords(
    plan: SemanticPlan,
    *,
    confidence_threshold: float,
    max_keywords: int,
) -> SemanticKeywordBuildResult
```

Keyword order:

```text
retrieval_queries
metrics
dimensions
filter.text values
time_range.text
comparison.text
```

The builder should:

- use only `run_query` + `data_query`
- require `confidence >= confidence_threshold`
- require `max_keywords >= 1`
- remove blanks
- de-duplicate while preserving order
- cap output at `max_keywords`
- avoid mutating the input plan

This builder does not merge with jieba keywords yet. Merging into
`extract_keywords` belongs to the V1.1 implementation step.

## Testing Strategy

Unit tests should prove the contract is stable before any model exists.

Test categories:

- valid full business query plan parses
- fenced JSON parses
- missing optional lists become empty lists
- blank list items are removed
- duplicate list items are removed
- invalid JSON raises `ValueError`
- invalid confidence raises `ValueError`
- `NaN`, `inf`, and `-inf` confidence values raise `ValueError`
- overlong `reason` raises `ValueError`
- invalid action/intent pair raises `ValueError`
- `ask_clarification` without missing slots raises `ValueError`
- `security_risk` without risk flags raises `ValueError`
- run query with no retrieval signal raises `ValueError`
- SQL fragments in retrieval queries raise `ValueError`
- hallucinated `table.column` retrieval term raises `ValueError`
- verbatim physical-looking user input can pass the physical-term guardrail
- `v2.0` style retrieval terms do not trigger the physical identifier guardrail
- a lone English word such as `where` does not trigger the SQL fragment guardrail
- keyword builder uses expected order
- keyword builder rejects low confidence
- keyword builder rejects non-run actions
- keyword builder caps max keywords
- keyword builder rejects `max_keywords < 1`

The tests should not require live MySQL, Qdrant, Elasticsearch, Ollama, LLM
APIs, FastAPI, or LangGraph execution.

## Acceptance Criteria

This step is acceptable when:

- `app.semantic_plan` exists as an importable package.
- `SemanticPlan` and nested types validate the contract above.
- `parse_semantic_plan()` accepts strict JSON and fenced JSON.
- invalid model-like output fails closed with `ValueError`.
- `build_semantic_keywords()` returns deterministic keyword candidates.
- all Step 1 tests pass locally with `uv run pytest tests/semantic_plan -q`.
- no graph, runtime, config, eval, or model-client behavior is changed.

## Review Questions for the User

After implementation, the user should be able to explain:

- why `SemanticPlan` is separate from `QueryPreflightDecision`
- why the plan outputs logical slots instead of physical table/column names
- why invalid model output fails closed
- how semantic keyword ordering is chosen
- why Step 1 intentionally does not call a model
- how this contract enables both shadow evaluation and V1.1 retrieval
  enhancement
