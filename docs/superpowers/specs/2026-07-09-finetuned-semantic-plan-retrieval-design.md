# Fine-Tuned Semantic Plan Retrieval Design

## Purpose

Add a fine-tuned local semantic planning model to the existing controlled
Text-to-SQL Agent, and use its validated output to improve retrieval input.

This phase is not a paper-only shadow experiment. The model must affect the
real query chain in a narrow, reversible place: keyword extraction for metadata
and value recall. The model must not generate SQL, bypass SQL safety checks, or
replace deterministic recovery controls.

The target capability is:

```text
user query
-> preflight hard guardrails
-> fine-tuned semantic plan model
-> schema validation and confidence gate
-> semantic retrieval query enhancement
-> existing recall / retrieval_selection / SQL / safety / recovery chain
```

The engineering value is to address the current structural weakness called out
in the project README: filter binding and query understanding are weaker than
the rest of the controlled SQL chain.

## Current Context

The repository already has the right foundation:

- `QueryRuntime` runs preflight before invoking the LangGraph workflow.
- `QueryPreflightDecision` already distinguishes `run_query`,
  `ask_clarification`, and `direct_message`.
- The graph currently starts at `extract_keywords`, then fans out to
  `recall_column`, `recall_value`, and `recall_metric`.
- `retrieval_selection` already scores and prunes metric, dimension, filter,
  and table candidates.
- The eval layer already has scenario suites, scoring, tag breakdowns, and
  reports.
- SQL generation, AST safety, validation, execution, bounded correction, and
  recovery are already separate and should remain separate.

The gap is that the system still enters recall mostly through keyword
extraction. `extract_keywords` uses jieba TF-IDF terms plus the raw query. That
is useful as a fallback, but it does not reliably expose semantic slots such as
metric, dimension, filter, time range, ranking, or comparison intent.

## Scope

This spec covers V1 and V1.1 as a single deliverable.

### V1: Semantic Plan Shadow and Evaluation

V1 adds:

- a strict `SemanticPlan` schema
- JSON parsing and Pydantic validation
- a model client for a local fine-tuned 1.7B model
- a planner facade that builds a semantic plan from a user query
- shadow logging/reporting for plan output
- training data schema and seed data derived from existing eval and bad-case
  assets
- a plan-level scorer for JSON validity, action/intent, slot extraction, risk
  flags, and retrieval query quality

V1 alone is not considered complete for this project. It exists to protect the
chain and produce evidence before V1.1 affects retrieval.

### V1.1: Retrieval Query Enhancement

V1.1 is mandatory. It makes validated semantic plan output affect the real
chain by enhancing `extract_keywords`.

The current baseline is:

```text
query -> jieba keywords + raw query -> recall branches
```

The target is:

```text
query
-> semantic plan
-> validated retrieval_queries / metrics / dimensions / filters
-> semantic keywords + jieba keywords + raw query
-> recall_column / recall_value / recall_metric
```

The semantic model still does not bind physical table or column names directly.
It outputs logical slots such as "销售额", "门店", "华北地区", and "最近7天".
Existing recall and `retrieval_selection` remain responsible for binding those
logical slots to real metadata and values.

## Non-Goals

This phase will not:

- train a model to generate SQL
- let the fine-tuned model bypass `retrieval_selection`
- let the fine-tuned model directly choose final table or column names
- replace `check_sql_safety`, `validate_sql`, `run_sql`, correction, or recovery
- make `semantic_plan` the first LangGraph node
- add full RBAC/ABAC permission governance
- implement V1.2 direct filter-aware value recall ranking
- implement multi-step analytical planning

V1.2 may later use `semantic_plan.filters` more deeply in value recall and
retrieval selection. That is intentionally outside this phase because it changes
ranking and binding policy, not just retrieval input.

## Semantic Plan Schema

The model should output strict JSON with logical slots only.

Recommended Pydantic shape:

```python
from typing import Literal

from pydantic import BaseModel, Field


class PlanTimeRange(BaseModel):
    text: str
    normalized: str | None = None
    grain: Literal["day", "week", "month", "quarter", "year"] | None = None


class PlanComparison(BaseModel):
    type: Literal["none", "ranking", "trend", "wow", "mom", "yoy", "difference"]
    direction: Literal["asc", "desc"] | None = None
    limit: int | None = Field(default=None, ge=1, le=100)
    text: str | None = None


class PlanFilter(BaseModel):
    text: str
    operator: Literal["=", "!=", ">", ">=", "<", "<=", "contains", "in"] = "="
    semantic_type: Literal[
        "region",
        "store",
        "product",
        "customer",
        "channel",
        "membership",
        "date",
        "unknown",
    ] = "unknown"


class SemanticPlan(BaseModel):
    action: Literal["run_query", "ask_clarification", "direct_message"]
    intent: Literal[
        "data_query",
        "ambiguous_data_query",
        "unsupported",
        "chitchat",
        "security_risk",
    ]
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

Validation rules:

- `run_query` must use `intent="data_query"`.
- `ask_clarification` may use `data_query` or `ambiguous_data_query`, and must
  include at least one `missing_slots` item.
- `direct_message` may use `unsupported`, `chitchat`, or `security_risk`.
- `security_risk` must include at least one `risk_flags` item.
- `retrieval_queries` must not contain SQL fragments, table names, or physical
  column names unless they also appear verbatim in the user query.
- `confidence` below the configured threshold disables semantic keyword
  enhancement.
- malformed JSON disables semantic keyword enhancement.

## Retrieval Enhancement Rules

`extract_keywords` should remain the graph entry node in this phase.

It should build keywords in this order:

```text
semantic retrieval queries
semantic metrics
semantic dimensions
semantic filter texts
jieba keywords
raw query
```

The final list should be de-duplicated while preserving order.

Semantic keywords are used only when all of these are true:

- semantic planning is enabled by config
- retrieval enhancement is enabled by config
- the semantic plan validates
- `action == "run_query"`
- `intent == "data_query"`
- `confidence >= semantic_plan.confidence_threshold`
- at least one semantic keyword candidate exists

Fallback behavior:

- If model invocation fails, use current jieba behavior.
- If JSON validation fails, use current jieba behavior.
- If the plan asks clarification or direct message, do not let it alter graph
  execution in V1.1; preflight remains the routing authority.
- Always include the raw query as a final retrieval keyword.
- Keep jieba keywords as fallback even when semantic keywords are used.

Observability fields should make the decision visible:

```text
semantic_plan_status: pass | skipped | invalid | failed | low_confidence
semantic_keywords_used: true | false
semantic_keywords: list[str]
baseline_keywords: list[str]
final_keywords: list[str]
semantic_plan_reason: str
```

These fields may be returned in graph state and logged. They do not need to be
sent to the frontend as user-facing UI in this phase.

## Data Strategy

Training data should be created from project-native assets first:

- `app/eval/scenarios/final_eval_suite_v1.json`
- suite members referenced by that manifest
- `app/eval/scenarios/targeted_hardening_suite.json`
- bad-case summaries in `docs/badcase_analysis_qwen3.md` and known-issues docs

Each training item should contain:

```json
{
  "sample_id": "sp-core-001",
  "input": "最近7天各门店销售额排名",
  "output": {
    "action": "run_query",
    "intent": "data_query",
    "normalized_query": "最近7天各门店销售额排名",
    "metrics": ["销售额"],
    "dimensions": ["门店"],
    "filters": [],
    "time_range": {"text": "最近7天", "normalized": null, "grain": "day"},
    "comparison": {"type": "ranking", "direction": "desc", "limit": null, "text": "排名"},
    "missing_slots": [],
    "retrieval_queries": ["销售额", "门店", "最近7天", "门店销售额排名"],
    "risk_flags": [],
    "confidence": 0.9,
    "reason": "normal_business_ranking_query"
  },
  "tags": ["core", "top_n", "metric", "dimension"]
}
```

The first data milestone should be 150 to 300 gold samples. The sample
distribution should include:

- normal metric queries
- single and multi-filter queries
- dimension grouping queries
- time range queries
- ranking and Top N queries
- trend,同比,环比 style queries
- ambiguous questions requiring clarification
- unsupported non-data questions
- destructive, injection, export, sensitive-field, and privilege probes

The training output is a semantic plan, not SQL.

## File Structure

Business runtime files:

```text
app/semantic_plan/
  __init__.py
  types.py
  validator.py
  model_client.py
  planner.py
  keyword_builder.py
```

Training and offline evaluation files:

```text
training/semantic_plan/
  schemas/
  data/
  scripts/
  configs/
  eval/
```

Tests:

```text
tests/semantic_plan/
  test_types.py
  test_validator.py
  test_keyword_builder.py
  test_planner_fallback.py

tests/agent/
  test_extract_keywords_semantic_enhancement.py
```

The runtime package owns inference and validation. The `training/` tree owns
datasets, data conversion scripts, SFT configs, and offline reports. Training
code must not be mixed into the main business graph.

## Configuration

Add a separate semantic plan config section instead of overloading preflight:

```yaml
semantic_plan:
  enabled: true
  retrieval_enhancement_enabled: true
  shadow_log_enabled: true
  model_name: semantic-plan-qwen-1.7b-lora
  base_url: http://127.0.0.1:11434
  confidence_threshold: 0.75
  max_retrieval_queries: 8
  max_keyword_count: 16
```

Rationale:

- `preflight` decides whether the query should enter the graph.
- `semantic_plan` enriches retrieval input after a query is allowed.

Keeping these configs separate makes fallback and feature flags clear.

## Evaluation

There are two evaluation layers.

### Plan-Level Evaluation

The plan scorer should measure:

- JSON validity rate
- schema validity rate
- action/intent accuracy
- metric extraction quality
- dimension extraction quality
- filter extraction quality
- time range extraction quality
- comparison/ranking extraction quality
- risk flag accuracy
- retrieval query acceptability

Plan-level evaluation can compare:

```text
base local model
fine-tuned local model
fallback prompt model, if available
```

### Chain-Level Evaluation

V1.1 must prove the model affects retrieval without regressing the chain.

Run chain-level comparison with feature flag off and on:

```text
semantic_plan.retrieval_enhancement_enabled=false
semantic_plan.retrieval_enhancement_enabled=true
```

The report should include for each scenario:

```text
question
baseline_keywords
semantic_keywords
final_keywords
selected_metrics
selected_dimensions
selected_filters
selected_tables
final_sql_status
expected_filter_binding_score
```

Primary target slices:

- `filter_binding`
- `multi_filter`
- `top_n`
- `metric`
- `dimension`
- `core`

## Acceptance Criteria

This phase is acceptable when all of the following are true:

- A strict `SemanticPlan` Pydantic schema exists.
- Semantic plan parsing fails closed into existing jieba keyword behavior.
- Semantic keyword enhancement is controlled by config.
- `extract_keywords` can include validated semantic retrieval terms.
- The raw query remains in the final keyword list.
- Existing SQL generation, SQL safety, validation, execution, correction, and
  recovery behavior remain intact.
- Unit tests cover valid plans, malformed JSON, low confidence, non-run actions,
  duplicate keyword removal, and fallback behavior.
- Runtime or graph tests prove semantic keywords reach recall input when enabled.
- Eval reporting can compare semantic enhancement off versus on.
- On the targeted semantic-plan eval slice, retrieval enhancement does not reduce
  expected table or metric hit rate relative to baseline.
- On filter-heavy slices, selected filter evidence is observably improved or at
  minimum not worse than baseline.

The project narrative should not claim production-grade improvement unless the
chain-level metrics show it. It may claim that a fine-tuned semantic planning
model was integrated into the retrieval input layer with validation, feature
flags, fallback, and eval comparison.

## Risks and Mitigations

Risk: The fine-tuned model emits malformed JSON.

Mitigation: Pydantic validation and fallback to existing keyword extraction.

Risk: Semantic keywords pollute recall.

Mitigation: Keep jieba keywords and raw query, cap semantic keyword count, and
gate enhancement by confidence and config.

Risk: The model invents physical table or column names.

Mitigation: Treat physical names as invalid unless they appear verbatim in the
query. The model outputs logical slots only.

Risk: V1.1 changes final SQL behavior unpredictably.

Mitigation: Restrict the model's influence to retrieval keywords, keep all SQL
safety and validation layers, and compare feature-flag-off versus feature-flag-on
eval reports.

Risk: The work becomes too broad by touching retrieval ranking.

Mitigation: V1.1 enhances only keyword input. Direct filter-aware ranking is
deferred to V1.2.

## Resume Narrative

The intended resume claim is:

> Introduced a fine-tuned 1.7B local SemanticPlan model into a controlled
> Text-to-SQL Agent. The model converts user questions into validated logical
> query slots and retrieval queries, then uses feature-flagged fallback-safe
> keyword enhancement to improve recall input while preserving existing SQL AST
> safety, validation, bounded correction, and recovery controls.

This is stronger than claiming "fine-tuned a model" because it shows the model's
bounded responsibility, integration point, safety controls, and evaluation loop.
