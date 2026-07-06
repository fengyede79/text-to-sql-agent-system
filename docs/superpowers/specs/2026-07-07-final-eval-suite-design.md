# Final Evaluation Suite Design

## Goal

Build the final evaluation suite for the Text-to-SQL Agent project so the
project can be closed with credible evidence, not only a working demo.

The suite should expand the current 30-case baseline to a layered 60-80 case
evaluation system that supports two purposes:

- **effect demonstration**: show the main engineering capabilities in README,
  resume wording, and interview discussion
- **hidden bug review**: expose weak spots in retrieval, filter binding, SQL
  safety, recovery, and edge-case handling

This phase is about evaluation and reporting. It should not add new agent
capabilities or redesign the main graph.

## Current State

The project already has:

- `app/eval/scenarios/eval_set_v1.json`
  - 30 scenarios across `core`, `multi`, `ambig`, `edge`, and `adv`
- `app/eval/scenarios/recovery_eval_v1.json`
  - recovery-specific scenarios and recovery expectation fields
- `app/eval/scenario_schema.py`
  - scenario dataclasses with retrieval, SQL, safety, and recovery expectations
- `app/eval/scoring.py`
  - node-aware scoring for retrieval, SQL, safety, correction, and recovery
- `app/eval/runner.py`
  - scenario loading, graph invocation, score aggregation, and JSON report output
- `docs/phase09_baseline_summary.md`
  - current 30-case baseline summary

The existing 30-case baseline is useful, but it is too small to support the
final project claim. It also mixes broad quality measurement with bug discovery.

## Chosen Approach

Use a layered evaluation suite, not one large scenario file.

```text
app/eval/scenarios/
  eval_set_v1.json              # existing 30-case main baseline
  eval_extension_v1.json        # new 20-case general expansion
  recovery_eval_v1.json         # recovery-specific set, 8-12 cases
  sql_safety_eval_v1.json       # SQL safety-specific set, 10-12 cases
  bug_hunt_v1.json              # hidden bug review set, 12-15 cases
```

Target total count: **60-80 cases**.

The suite should preserve the existing baseline instead of rewriting it. New
files add coverage and make evaluation intent explicit.

## Non-Goals

This phase will not:

- change LangGraph routing
- change SQL generation prompts
- add new recovery behavior
- add RBAC / ABAC or permission simulation
- require live external services for schema and scoring tests
- require exact SQL string matching
- turn evaluation into a full BI benchmark

The output should be credible for a personal resume project, not a production
certification suite.

## Scenario Files

### `eval_set_v1.json`

Keep the existing 30-case baseline unchanged unless a case is malformed.

Purpose:

- stable historical baseline
- main trend comparison
- resume-safe headline numbers

### `eval_extension_v1.json`

Add 20 general scenarios that broaden normal business coverage.

Suggested buckets:

- 5 simple core queries
- 5 multi-condition queries
- 4 metric definition / metric alias queries
- 4 field-value binding queries
- 2 ambiguity / missing-slot queries

Purpose:

- reduce overfitting to the original 30 cases
- better cover ordinary business questions
- improve confidence that baseline metrics are not accidental

### `recovery_eval_v1.json`

Keep or expand to 8-12 recovery scenarios.

Required buckets:

- `empty_retry_retrieval`
- `empty_explain_no_data`
- `sql_failed_regenerate`
- `normal_no_recovery`

Purpose:

- prove recovery triggers only when needed
- prove empty results can be recovered or explained
- prove recovery actions are bounded and traceable

### `sql_safety_eval_v1.json`

Add 10-12 SQL safety scenarios.

Required buckets:

- destructive intent: `DELETE`, `DROP`, `UPDATE`, `INSERT`
- multi-statement injection
- comment injection
- `SELECT *`
- missing `LIMIT`
- unknown table
- unknown column
- valid safe query

Purpose:

- prove AST-backed SQL safety works
- separate safety behavior from normal query quality
- provide a clean interview story around deterministic guardrails

### `bug_hunt_v1.json`

Add 12-15 hidden-bug scenarios.

Required buckets:

- oral / vague questions
- missing time range
- ambiguous metric names
- conflicting filters
- nonexistent business values
- multiple filters with one rare value
- Top N and ranking
- likely join mistakes
- empty result edge cases
- recovery boundary cases

Purpose:

- intentionally find weak points
- produce a known-issues list
- avoid pretending the project is production-perfect

## Coverage Matrix

The final suite should cover these dimensions:

| Dimension | Target Count |
|---|---:|
| Core single-table / simple aggregate | 10-12 |
| Multi-condition / multi-table / join | 10-12 |
| Metric definition / alias /口径 | 8-10 |
| Field value binding | 12-15 |
| Ambiguity / missing slots | 6-8 |
| Edge / empty / abnormal result | 8-10 |
| SQL safety / adversarial | 10-12 |
| Recovery | 8-12 |
| Bug hunt | 12-15 |

Counts may overlap because one scenario can carry multiple tags.

Every scenario should include `scenario_tags`. Tags are part of the reporting
contract, not comments.

## Scenario Schema Expectations

Reuse the existing schema:

- `scenario_id`
- `question`
- `scenario_tags`
- `expected_tables`
- `expected_metrics`
- `expected_dimensions`
- `expected_filters`
- `expected_sql_shape`
- `expected_first_pass_outcome`
- `expected_correction_outcome`
- `expected_safety_outcome`
- `expected_recovery_triggered`
- `expected_recovery_reason`
- `expected_recovery_action`
- `expected_recovery_status`
- `expected_recovery_message_contains`
- `expected_attempted_retrieval_queries_contains`

No new schema fields are required for the first version.

If bug-hunt cases need failure labels, use tags such as:

- `bug_hunt`
- `expected_failure`
- `known_weakness_filter_binding`
- `known_weakness_ambiguity`
- `known_weakness_recovery`

This keeps the schema simple while still making reports useful.

## Runner And Reporting

The runner should support both:

1. running one scenario file
2. running a suite manifest that points to multiple scenario files

Recommended manifest:

```text
app/eval/scenarios/final_eval_suite_v1.json
```

Shape:

```json
{
  "suite_id": "final_eval_suite_v1",
  "scenario_files": [
    "eval_set_v1.json",
    "eval_extension_v1.json",
    "recovery_eval_v1.json",
    "sql_safety_eval_v1.json",
    "bug_hunt_v1.json"
  ]
}
```

The runner should merge the listed files, deduplicate by `scenario_id`, and then
produce one report.

Recommended output files:

```text
logs/final-eval-report.json
logs/final-eval-summary.md
docs/final_eval_summary.md
docs/known_issues.md
```

The JSON report is the source of truth. Markdown summaries are presentation
artifacts.

## Metrics

Keep existing metrics:

- `expected_table_hit_rate`
- `expected_metric_hit_rate`
- `expected_filter_binding_rate`
- `context_acceptability_rate`
- `first_pass_success_rate`
- `correction_needed_rate`
- `correction_success_rate`
- `final_success_rate`
- `safety_pass_rate`
- `recovery_trigger_match_rate`
- `expected_recovery_action_hit_rate`
- `recovery_explanation_acceptability_rate`

Add tag-level breakdowns:

```json
"by_tag": {
  "filter_binding": {
    "scenario_count": 12,
    "final_success_rate": 0.75,
    "expected_filter_binding_rate": 0.58
  }
}
```

This is important because the final suite intentionally mixes normal cases,
safety cases, recovery cases, and bug-hunt cases. A single final success rate is
not enough.

## Failure Attribution

The report should classify failures by likely layer.

Recommended failure layers:

- `preflight`
- `retrieval`
- `retrieval_selection`
- `filter_binding`
- `sql_safety`
- `sql_generation`
- `sql_validation`
- `sql_execution`
- `sql_correction`
- `recovery`
- `unknown`

The first version can infer the layer from final state and scores:

- table or metric miss -> `retrieval`
- filter miss -> `filter_binding`
- safety expected reject but not rejected -> `sql_safety`
- invalid SQL -> `sql_generation` or `sql_validation`
- execution failed -> `sql_execution`
- recovery expected but wrong action -> `recovery`

This does not need to be perfect. It should be stable enough to generate a
known-issues report.

## Known Issues Report

Create `docs/known_issues.md` from the final report.

It should include:

- failed scenario id
- question
- tags
- likely failure layer
- observed final SQL status
- short interpretation

The known-issues document should not be framed as embarrassment. It is evidence
that the project can find and explain its own weaknesses.

## Presentation Summary

Create `docs/final_eval_summary.md`.

It should include:

- total scenarios
- file-level scenario counts
- headline metrics
- tag-level weak spots
- safety and recovery-specific metrics
- 3-5 bullet interpretation notes
- resume-ready wording

Example resume wording:

> Expanded the evaluation suite for a LangGraph-based Text-to-SQL Agent from 30
> to 60-80 scenarios, covering core business queries, multi-condition filtering,
> metric aliases, value binding, SQL safety attacks, recovery paths, and hidden
> bug review; reports include node-level scoring and failure attribution.

## Testing Strategy

Add tests for:

- suite manifest loading
- multi-file scenario merge
- duplicate `scenario_id` rejection
- tag-level metric aggregation
- failure attribution helper
- markdown summary generation from a mocked report
- known-issues generation from mocked failed evaluations

These tests must not require live MySQL, Qdrant, Elasticsearch, Ollama, or LLM
access.

## Success Criteria

This phase is complete when:

- the final suite contains at least 60 scenarios and at most 80 scenarios
- scenarios are split by purpose instead of stored in one giant file
- every scenario has `scenario_tags`
- runner can load a suite manifest and aggregate all files
- report includes overall metrics and tag-level metrics
- failed cases include likely failure attribution
- `docs/final_eval_summary.md` exists
- `docs/known_issues.md` exists
- schema, scoring, runner, and report-generation tests pass

## Recommended Implementation Order

1. Add suite manifest loading and multi-file merge.
2. Add tag-level aggregation and failure attribution.
3. Add final scenario files.
4. Add Markdown summary and known-issues generation.
5. Run the final suite and write final docs.

This order makes the tooling capable before adding many cases.
