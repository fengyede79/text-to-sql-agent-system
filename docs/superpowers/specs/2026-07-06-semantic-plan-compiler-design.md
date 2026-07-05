# Semantic Plan Compiler Design

## Purpose

Add a semantic planning layer before SQL generation.

This layer is not a general planner brain. It is a deterministic, inspectable
intermediate compiler layer that turns the user's question plus retrieval
evidence into a structured plan that SQL generation must follow.

The main goal is to make SQL generation more constrained, debuggable, and
recoverable:

```text
retrieval_selection
-> filter_table / filter_metric
-> build_semantic_plan
-> validate_semantic_plan
-> build_sql_context
-> generate_sql
```

Today SQL generation receives selected schema and retrieval context mostly as
text. That makes key user intents easy to lose:

- "商品" may become `product_id` instead of a human-readable product name.
- "前 5 个" may lose stable `ORDER BY + LIMIT` semantics.
- filter values may not bind to concrete fields.
- metric choices may not carry evidence or aggregation intent.
- downstream failures are hard to localize because there is no explicit plan to
  compare against the generated SQL.

`semantic_plan` fixes this by creating a contract between retrieval and SQL
generation.

## Scope

This design covers V1 through V2 boundaries.

### V1: Build Semantic Plan + Basic Checks

V1 must:

- build a structured `semantic_plan`
- bind metrics, fields, values, tables, and time expressions to retrieval
  evidence where possible
- distinguish business dimensions from physical SQL fields
- distinguish `group_by_fields` from `display_fields`
- generate hard constraints for SQL generation
- run basic plan checks before SQL generation
- block SQL generation when the plan is clearly incomplete or unsafe to use

V1 must not:

- run multi-step SQL plans
- do complex automatic plan repair
- infer ambiguous business definitions
- silently invent missing metric or field bindings
- replace SQL AST safety checks
- replace SQL validation or execution

### V1.5: Stronger Checks + Deterministic Repair

V1.5 can add deterministic repairs for clear, local defects:

- inject missing `limit` when the user clearly asked for Top N and N is parsed
- infer sort direction for "最高/最多/最大" or "最低/最少/最小"
- prefer a name/display field over an ID field when the dimension has an
  obvious human-readable column candidate
- add stable key fields to `group_by_fields` when display fields alone are not
  stable

V1.5 still must not guess unclear business definitions.

### V2: Recovery-Aware Plan Repair

V2 adds a bounded repair decision layer before SQL generation or during recovery.

It may choose one of:

```text
auto_repair_plan
ask_clarification
fallback_recovery
```

V2 should repair only when the missing or wrong slot is strongly implied by the
question and supported by evidence. If the issue depends on business meaning,
such as "销售额" having multiple valid metrics or "有效订单" needing a
definition, it should ask for clarification instead of inventing an answer.

V2 must not become a multi-step analytical planner.

## Non-Goals

This phase will not:

- implement V3 multi-step analytical planning
- run multiple SQL queries for one user request
- merge multiple query result sets
- introduce long-chain ReAct loops
- store long-term conversational memory
- let a model bypass retrieval evidence
- let semantic planning replace SQL safety validation
- make generated SQL trusted without AST and database validation

## Industry Pattern

The standard mature pattern for Text-to-SQL and BI agent systems is:

```text
user query
-> intent / slot extraction
-> schema linking
-> logical or semantic plan
-> SQL generation
-> SQL validation / execution
```

The important engineering idea is that natural language should not flow directly
into SQL generation as unconstrained prompt text. It should first become a
checked intermediate representation.

In this project, `semantic_plan` is that intermediate representation.

## Graph Integration

Current critical path:

```text
retrieval_selection
-> filter_table / filter_metric
-> add_extra_context
-> generate_sql
```

Target V1 path:

```text
retrieval_selection
-> filter_table / filter_metric
-> build_semantic_plan
-> validate_semantic_plan
-> build_sql_context
-> generate_sql
```

`add_extra_context` should either be replaced by `build_sql_context` or narrowed
so it consumes `semantic_plan` instead of assembling broad prompt context from
retrieval results.

SQL generation should receive:

- `semantic_plan`
- plan evidence package
- filtered `table_infos`
- filtered `metric_infos`
- database/date context

It should not rely only on free-form `retrieval_prompt_context`.

## Semantic Plan Shape

Recommended state field:

```python
semantic_plan: dict[str, Any]
semantic_plan_status: str
semantic_plan_errors: list[dict[str, Any]]
semantic_plan_warnings: list[dict[str, Any]]
semantic_plan_repair_history: list[dict[str, Any]]
sql_prompt_context: str
```

Recommended Pydantic shape:

```python
class EvidenceRef(BaseModel):
    source: Literal["metric", "column", "value", "table", "rule", "date_parser"]
    entity_id: str | None = None
    entity_name: str | None = None
    score: float | None = None
    reason: str


class FieldBinding(BaseModel):
    business_name: str
    table_name: str
    column_name: str
    role: Literal["metric_source", "dimension", "display", "group_key", "filter", "time"]
    evidence_refs: list[EvidenceRef]


class ValueBinding(BaseModel):
    raw_value: str
    normalized_value: str
    table_name: str
    column_name: str
    operator: str
    evidence_refs: list[EvidenceRef]


class PlannedMetric(BaseModel):
    business_name: str
    metric_name: str | None = None
    expression_hint: str | None = None
    aggregation: str | None = None
    field_bindings: list[FieldBinding]
    evidence_refs: list[EvidenceRef]


class PlannedOrderBy(BaseModel):
    target: str
    direction: Literal["asc", "desc"]
    evidence_refs: list[EvidenceRef]


class PlannedTimeRange(BaseModel):
    field_binding: FieldBinding
    start: str
    end: str
    grain: str | None = None
    evidence_refs: list[EvidenceRef]


class SemanticPlan(BaseModel):
    intent_type: Literal["aggregate_query", "detail_query", "ranking_query", "comparison_query", "unknown"]
    metrics: list[PlannedMetric]
    business_dimensions: list[str]
    group_by_fields: list[FieldBinding]
    display_fields: list[FieldBinding]
    filters: list[ValueBinding]
    time_range: PlannedTimeRange | None
    order_by: list[PlannedOrderBy]
    limit: int | None
    table_candidates: list[str]
    field_bindings: list[FieldBinding]
    value_bindings: list[ValueBinding]
    evidence_refs: list[EvidenceRef]
    unresolved_slots: list[str]
    hard_constraints: list[str]
    confidence: float
```

## Example

User query:

```text
2025 年 Q1 华东销售额最高的前 5 个商品
```

Expected plan shape:

```yaml
intent_type: ranking_query
metrics:
  - business_name: 销售额
    metric_name: sales_amount
    aggregation: sum
    expression_hint: SUM(fact_order.order_amount)
business_dimensions:
  - 商品
group_by_fields:
  - table_name: dim_product
    column_name: product_id
    role: group_key
  - table_name: dim_product
    column_name: product_name
    role: display
display_fields:
  - table_name: dim_product
    column_name: product_name
    role: display
filters:
  - table_name: dim_region
    column_name: region_name
    operator: =
    normalized_value: 华东
time_range:
  field_binding:
    table_name: fact_order
    column_name: order_date
    role: time
  start: "2025-01-01"
  end: "2025-03-31"
order_by:
  - target: sales_amount
    direction: desc
limit: 5
hard_constraints:
  - must_return_human_readable_product_name
  - must_apply_region_filter
  - must_apply_time_filter
  - must_sort_before_limit
  - must_group_by_stable_product_key
unresolved_slots: []
```

The important distinction is that `business_dimensions` can say "商品", while
SQL-facing fields must include both stable grouping keys and readable display
fields. Returning only `product_id` is therefore detectable before SQL
generation.

## Build Strategy

V1 should be a hybrid of deterministic extraction and model-assisted completion.

### Deterministic Inputs

Use existing state:

- `query`
- `keywords`
- `retrieval_selection_result`
- `table_infos`
- `metric_infos`
- `date_info`
- `db_info`

The builder should deterministically seed:

- selected metrics from `selected_metrics`
- value filters from `selected_filters`
- table candidates from `selected_tables`
- field candidates from `selected_dimensions`
- time range from date parsing/date context where available
- Top N limit from direct query parsing where available

### Model-Assisted Completion

The model may help decide:

- whether a business dimension implies a human-readable display field
- whether a selected column should be display, group key, filter, or time
- whether a query is ranking, aggregate, detail, comparison, or unknown
- whether evidence is insufficient and should produce unresolved slots

The model must output strict JSON validated by Pydantic. If the output fails
validation, the system should treat the plan as invalid and route to
clarification or recovery rather than continuing silently.

## Basic Plan Checks

V1 validation should include at least:

- Top N query must have `order_by` and `limit`.
- "最高/最低/最多/最少/最大/最小" must imply a sort direction.
- Business entities such as 商品, 门店, 客户, 区域 should bind to concrete fields.
- Human-facing dimensions should have readable `display_fields` when available.
- ID-only display is invalid when a corresponding name/display field candidate
  is available.
- Metrics must have either a known metric candidate or an aggregation expression
  over whitelisted fields.
- Filter values must bind to a concrete field or appear in `unresolved_slots`.
- Time expressions must bind to a time field and concrete range, or appear in
  `unresolved_slots`.
- SQL-required fields must exist in `table_infos`.
- `group_by_fields` must include stable keys when display fields may be
  non-unique.
- Every critical plan element must include at least one `evidence_ref` or an
  explicit deterministic rule reference.

## Validation Outcomes

`validate_semantic_plan` should produce one of:

```text
pass
needs_clarification
insufficient_evidence
repairable
failed
```

V1 should use:

- `pass`: continue to `build_sql_context`
- `needs_clarification`: emit a clarification message
- `insufficient_evidence`: route to controlled recovery/re-retrieval if
  available, otherwise emit a useful explanation
- `failed`: stop before SQL generation with structured error state

V1 may mark `repairable` but does not need to repair it. V1.5 and V2 decide how
to act on `repairable`.

## V2 Repair Boundaries

V2 may repair:

- missing `limit` when the user explicitly asked for Top N
- missing sort direction when the query contains clear ranking language
- display field chosen as ID when a matching name field exists
- missing stable group key when a display field is present
- missing hard constraint when the plan already contains the required slot

V2 must ask clarification for:

- multiple plausible metrics for the same business word
- undefined business terms such as 新客, 有效订单, 复购, 活跃
- multiple plausible time fields without evidence
- multiple plausible region/customer/product hierarchies
- filter values that match multiple fields with similar confidence

V2 may trigger fallback recovery when:

- retrieval evidence is missing for a required slot
- table candidates do not contain fields required by the plan
- model output repeatedly fails schema validation
- repaired plan still fails basic checks

## SQL Context Generation

`build_sql_context` should compile a narrow SQL-generation context from
`semantic_plan`.

It should include:

- required output columns
- required group-by fields
- metric expressions or metric hints
- required filters
- required time range
- required ordering and limit
- join/table candidates
- hard constraints
- evidence summary

It should exclude:

- dropped candidates
- broad unused schema context
- unrelated value examples
- unselected metrics
- unselected dimensions

This makes SQL prompt input smaller and harder to misinterpret.

## Error Handling

The plan layer should fail closed.

- If the plan is invalid, do not call `generate_sql`.
- If evidence is missing, do not invent bindings.
- If the model emits malformed JSON, mark the plan invalid.
- If basic checks fail, record structured errors.
- If recovery exists, provide the failed plan and errors to recovery.
- If recovery is unavailable, ask a targeted clarification or provide a clear
  explanation.

## Observability

The system should expose:

- `semantic_plan`
- `semantic_plan_status`
- `semantic_plan_errors`
- `semantic_plan_warnings`
- `semantic_plan_repair_history`
- `sql_prompt_context`

Logs/events should make it clear whether a failure happened in:

- retrieval selection
- semantic plan building
- semantic plan validation
- SQL generation
- SQL safety
- SQL execution
- recovery

This is necessary so failures such as "商品 returned as product_id" can be
localized to plan building, plan validation, or SQL generation.

## Testing Strategy

Unit tests should cover:

- Top N query produces `order_by + limit`.
- Product ranking query includes readable `product_name` display field.
- Product ranking query includes stable product key in `group_by_fields`.
- Region value binds to a concrete region field.
- Time expression binds to a concrete date field and range.
- Unknown metric produces `unresolved_slots` or clarification.
- Ambiguous metric produces `needs_clarification`.
- ID-only display fails when name field exists.
- Missing evidence fails before SQL generation.
- Pydantic rejects malformed model output.

Graph tests should cover:

- valid plan proceeds to SQL context generation.
- invalid plan does not call `generate_sql`.
- clarification plan emits a direct clarification result.
- insufficient evidence can route to controlled recovery when available.

Regression tests should include the known case:

```text
查询华东地区 2025 年第一季度销售额最高的前 5 个商品
```

Expected behavior:

- plan includes product display name
- plan includes stable product grouping key
- plan includes region filter
- plan includes Q1 time range
- plan includes descending order by sales metric
- plan includes limit 5

## Acceptance Criteria

This phase is acceptable when:

- SQL generation consumes `semantic_plan` or `sql_prompt_context` built from it.
- The plan is Pydantic-validated.
- Basic checks run before SQL generation.
- Invalid plans do not silently continue to SQL generation.
- Display intent is preserved for human-readable entities.
- Top N and ranking intent are represented explicitly.
- Field/value/metric bindings include evidence references.
- V2 boundaries are explicit: deterministic repair, clarification, or recovery;
  no multi-step analytical planner.

