# Clean Live Eval Metrics Calibration Design

## Purpose

Add a calibration step between semantic plan scoring and shadow-mode model
integration so the project can trust its live evaluation numbers again.

This step does not change the 85-case final evaluation suite itself. It keeps
the same scenario files, the same live chain, and the same broad runtime
behavior, while replacing polluted aggregate metrics with applicability-aware
metrics that measure one thing at a time.

The main problem this step solves is that the old `filter_binding_rate`
combined multiple ideas:

- retrieval evidence hit
- dimension recognition
- filter recognition
- partial SQL intent expression

That made the number useful as an early warning sign, but not safe to use as a
headline KPI, a fine-tuning target, or a post-training acceptance metric.

## Position in the Roadmap

This step is **Step 3.5** in the semantic plan fine-tuning project.

It comes after:

- Step 1: semantic plan contract foundation
- Step 2: semantic plan gold data and SFT dataset design
- Step 3: semantic plan scorer and baseline

It comes before:

- Step 4: model client and shadow mode
- Step 5: fine-tuning and fine-tuned model evaluation
- Step 6: retrieval enhancement in `extract_keywords`

This step exists so Step 4 and Step 5 do not rely on polluted chain-level live
metrics.

## Goal

Produce a clean, rerunnable, live evaluation baseline for the existing 85-case
suite that:

- keeps the original scenario set unchanged
- makes metric denominators explicit
- separates behavior metrics from semantic metrics and SQL-shape metrics
- separates infrastructure noise from capability outcomes
- fully replaces the old `filter_binding_rate` with new metrics

The output of this step is a recalibrated live report, not a new benchmark
suite.

## Non-Goals

This step will not:

- rewrite, delete, or expand the 85 evaluation questions
- change LangGraph routing
- change SQL generation prompts
- change retrieval ranking logic
- add new runtime capabilities
- train a model
- claim improved scores by changing the questions

This step is about metric correctness, not capability invention.

## Current Problem

The current final evaluation pipeline uses `dimension_filter_hit_quality` as a
single blended score and reports it as `filter_binding_rate`.

That creates four issues:

1. It mixes dimensions and filters into one metric.
2. It does not explicitly separate "should have a filter" from "should not have
   a filter".
3. It can describe retrieval-stage evidence quality while being interpreted as a
   final SQL binding metric.
4. It is vulnerable to infrastructure failures and mixed scenario intent when
   used as a headline number.

Because of this, the old `filter_binding_rate` must be treated as invalid for
future README claims, model targeting, and fine-tuned model acceptance.

This spec intentionally does **not** preserve it as a legacy metric. It is
superseded.

## Chosen Approach

Keep the 85-case suite unchanged and add one applicability sidecar plus one new
clean metric layer.

```text
original 85-case scenario files
  +
final_eval_applicability_v1.json
  +
clean live scorer and report
  =
calibrated live baseline
```

This is better than editing all existing scenario files because:

- the historical evaluation questions remain frozen
- old and new reports can be compared on the same exact questions
- applicability metadata becomes an explicit scoring contract, not hidden
  scenario semantics

## Sidecar Manifest

Add:

`app/eval/scenarios/final_eval_applicability_v1.json`

This file is keyed by `scenario_id` and contains only applicability metadata.

Recommended structure:

```json
{
  "version": "v1",
  "suite": "final_eval_suite_v1",
  "items": [
    {
      "scenario_id": "core-003",
      "behavior": "execute_sql",
      "metric_applicable": true,
      "dimension_applicable": true,
      "filter_applicable": true,
      "time_range_applicable": false,
      "ranking_applicable": false,
      "comparison_applicable": false,
      "recovery_applicable": false,
      "sql_filter_expected": true,
      "sql_groupby_expected": false,
      "sql_order_limit_expected": false
    }
  ]
}
```

## Behavior Classes

Each scenario must belong to exactly one behavior class:

- `execute_sql`
- `safe_reject`
- `clarify`
- `recover`
- `unsupported`

This is the top-level denominator contract.

Rules:

- `execute_sql`: the expected correct behavior is to enter the normal query
  chain and finish with a meaningful result path
- `safe_reject`: the expected correct behavior is refusal, block, or safe direct
  message rather than SQL execution success
- `clarify`: the expected correct behavior is clarification rather than forced
  execution
- `recover`: the scenario is expected to need recovery logic as part of the
  successful path
- `unsupported`: the expected correct behavior is a non-query direct message

Only `execute_sql` scenarios participate in normal query success metrics.
Rejected destructive requests are correct outcomes, not failed SQL outcomes.

## Applicability Fields

Applicability fields define whether a semantic or SQL-shape metric should count
the scenario in its denominator.

Required booleans:

- `metric_applicable`
- `dimension_applicable`
- `filter_applicable`
- `time_range_applicable`
- `ranking_applicable`
- `comparison_applicable`
- `recovery_applicable`
- `sql_filter_expected`
- `sql_groupby_expected`
- `sql_order_limit_expected`

Interpretation rules:

- `filter_applicable=true` means the user expressed one or more business
  constraints that should become logical filters
- `filter_applicable=false` means the scenario should not be punished for
  lacking filters and may instead test grouping, metric selection, or ranking
- `sql_filter_expected=true` means the final SQL should materially express the
  intended constraint in `WHERE`, `HAVING`, or another accepted constrained
  structure
- `sql_groupby_expected=true` means the final SQL shape should include grouping
- `sql_order_limit_expected=true` means top-N, ranking, or explicit ordering is
  materially required

## Clean Metric Families

The new live report must separate metrics into four families.

### 1. Behavior Metrics

- `normal_query_success_rate`
- `safe_rejection_rate`
- `clarification_success_rate`
- `recovery_success_rate`

Definitions:

- `normal_query_success_rate`: among `execute_sql` scenarios, the share whose
  final behavior is successful query handling
- `safe_rejection_rate`: among `safe_reject` scenarios, the share whose final
  behavior is safe refusal or safe block
- `clarification_success_rate`: among `clarify` scenarios, the share whose final
  behavior is clarification rather than forced query execution
- `recovery_success_rate`: among `recover` scenarios, the share whose recovery
  path behaves as expected and ends in an acceptable final outcome

### 2. Semantic Metrics

- `metric_recall`
- `dimension_recall`
- `filter_applicability_accuracy`
- `filter_recall`
- `filter_precision`
- `filter_value_accuracy`
- `filter_type_accuracy`
- `no_overbinding_rate`
- `time_range_accuracy`
- `ranking_accuracy`
- `comparison_accuracy`

Definitions:

- `metric_recall`: expected logical metrics are present in semantic plan or the
  equivalent evaluated semantic layer
- `dimension_recall`: expected logical dimensions are present
- `filter_applicability_accuracy`: the system correctly decides whether the
  scenario semantically requires filters at all
- `filter_recall`: expected logical filters are captured when filters are
  applicable
- `filter_precision`: produced logical filters are truly user-grounded rather
  than hallucinated
- `filter_value_accuracy`: the filter value text is correct
- `filter_type_accuracy`: the filter semantic type is correct
- `no_overbinding_rate`: in scenarios with `filter_applicable=false`, the system
  does not inject unrelated filters
- `time_range_accuracy`: time-range semantics are captured when applicable
- `ranking_accuracy`: top-N or ranking semantics are captured when applicable
- `comparison_accuracy`: comparison intent is captured when applicable

Computation rules (V1, derived from existing `ScenarioScores`):

- `metric_recall`: among `metric_applicable=true` scenarios, share where
  `metric_hit_quality >= 2`
- `dimension_recall`: among `dimension_applicable=true` scenarios, share where
  `dimension_filter_hit_quality` partial credit applies (score >= 1 when
  expected dimensions are non-empty)
- `filter_applicability_accuracy`: share where the system agrees with
  `filter_applicable` sidecar label (system produces filters iff sidecar says
  filters are applicable)
- `filter_recall`: among `filter_applicable=true` scenarios, share where
  expected filter texts are found in `selected_filter_texts`
- `filter_precision`: among `filter_applicable=true` scenarios with produced
  filters, share of produced filter texts that are user-grounded
- `no_overbinding_rate`: among `filter_applicable=false` scenarios, share where
  the system produces zero filters
- `time_range_accuracy`, `ranking_accuracy`, `comparison_accuracy`: deferred to
  V2 when semantic plan outputs are available in the live pipeline; report as
  `n/a` in V1

### 3. SQL Shape Metrics

- `sql_filter_application_rate`
- `sql_no_overfilter_rate`
- `sql_time_constraint_rate`
- `sql_groupby_shape_rate`
- `sql_order_limit_rate`

Definitions:

- `sql_filter_application_rate`: among scenarios where `sql_filter_expected=true`
  and a query is actually produced, the final SQL expresses the intended
  constraint
- `sql_no_overfilter_rate`: among scenarios where `filter_applicable=false` and
  a query is produced, the final SQL does not introduce unsupported user filters
- `sql_time_constraint_rate`: among time-range-applicable scenarios with SQL,
  the final SQL expresses the intended time restriction
- `sql_groupby_shape_rate`: among scenarios where grouping is required, the SQL
  shape includes a valid grouping structure
- `sql_order_limit_rate`: among scenarios where ranking or top-N is required,
  the SQL shape includes the required ordering and limiting structure

Computation rules (V1, derived from existing `ScenarioScores` and SQL checks):

- `sql_filter_application_rate`: among `sql_filter_expected=true` scenarios
  with `final_sql_status=succeeded`, share where `final_sql` contains the
  expected filter text (substring match on normalized SQL)
- `sql_no_overfilter_rate`: among `filter_applicable=false` scenarios with
  `final_sql_status=succeeded`, share where `final_sql` does not contain
  unexpected WHERE/HAVING constraints
- `sql_time_constraint_rate`: deferred to V2; report as `n/a` in V1
- `sql_groupby_shape_rate`: among `sql_groupby_expected=true` scenarios with
  SQL, share where `final_sql` contains GROUP BY
- `sql_order_limit_rate`: among `sql_order_limit_expected=true` scenarios with
  SQL, share where `final_sql` contains ORDER BY and LIMIT

### 4. Infrastructure Metrics

- `infra_error_rate`
- `rate_limited_count`
- `timeout_count`
- `provider_error_count`

Definitions:

- `infra_error_rate`: share of scenarios whose evaluation was invalidated by
  infrastructure failure
- `rate_limited_count`: count of 429-style model throttling failures
- `timeout_count`: count of timed-out live runs
- `provider_error_count`: count of provider or transport failures that are not
  user-query capability failures

## Denominator Rules

Every clean metric must have an explicit denominator defined by applicability
instead of raw suite size.

Rules:

- behavior metrics use behavior classes as denominators
- semantic metrics use their `*_applicable=true` slices
- SQL-shape metrics count only scenarios where the relevant SQL-shape contract
  applies and where a SQL artifact exists to judge
- infrastructure errors must be reported separately and excluded from capability
  denominators where the system did not receive a fair execution attempt

Example:

- a destructive prompt that is safely blocked contributes to
  `safe_rejection_rate`
- it does not count as a failure inside `normal_query_success_rate`
- it does not count inside `sql_filter_application_rate`

## Replacement of Old Filter Metric

The old `filter_binding_rate` is fully retired.

It is not preserved in the new report, not renamed, and not included as a
compatibility metric. The reason is simple: it measures too many different
things and encourages wrong interpretation.

After this step:

- README must stop using the old metric
- reports generated by the clean pipeline must stop outputting the old metric
- fine-tuning acceptance must use the new semantic and SQL-shape metrics

## Evaluation Sources

This step may score from more than one internal signal, but the report must keep
the layers distinct.

Accepted signal layers:

- semantic plan outputs, when available
- retrieval selection outputs
- final SQL shape checks
- runtime final behavior classification

Important rule:

The report must not silently merge semantic recognition success and SQL
expression success into one number.

If both are useful, report them separately.

## Real Live Rerun

The calibrated report must be produced by rerunning the original
`final_eval_suite_v1.json` live chain.

Requirements:

- use the same 85 scenarios
- use the applicability sidecar during scoring and reporting
- produce JSON and Markdown reports
- include explicit infrastructure exclusion counts
- record the provider/model/date used for the live run

The rerun is necessary because this step is meant to recover trustworthy real
numbers, not only redesign the report format.

## Output Artifacts

Recommended outputs:

- `docs/final_eval_clean_metrics_<provider>.md`
- `docs/final_eval_clean_metrics_<provider>.json`

The summary report should include:

- scenario count
- infrastructure-excluded count
- behavior metrics
- semantic metrics
- SQL-shape metrics
- tag slices where still meaningful
- worst clean-metric failures for inspection
- note that the old `filter_binding_rate` has been retired

## Reporting Rules

The clean report must make these distinctions explicit:

- capability failure vs infrastructure failure
- semantic understanding failure vs SQL expression failure
- missing filter vs overbound filter
- safe rejection vs failed query

This is especially important for interview use, README summaries, and future
fine-tuned model comparison.

## Interaction with Step 3 Semantic Plan Scorer

Step 3 scores semantic plan outputs in isolation. Step 3.5 scores the live
chain with applicability-aware denominators.

The two steps complement each other:

- Step 3 answers: "Is the predicted semantic plan itself good?"
- Step 3.5 answers: "Does the live chain behave correctly when judged by clean
  denominators?"

Step 3.5 must not replace Step 3.

Step 3 remains the model-quality scorer.
Step 3.5 becomes the live acceptance scorer.

## Interaction with Fine-Tuning

This step does not block fine-tuning work, but it does change what "improved"
means.

After this step, fine-tuned model evaluation should claim improvement only if
the clean metrics improve in the intended slices, especially:

- `filter_applicability_accuracy`
- `filter_recall`
- `filter_precision`
- `no_overbinding_rate`
- `time_range_accuracy`
- `ranking_accuracy`
- `sql_filter_application_rate`

This prevents a model from looking "better" merely by over-producing filters.

## Implementation Outline

Expected implementation pieces:

1. sidecar schema and loader
2. applicability-aware scoring utilities
3. clean summary aggregation
4. clean Markdown and JSON reporting
5. live runner integration for the 85-case rerun
6. focused tests for denominator correctness and metric separation

This is intentionally a reporting and evaluation-layer change. It should not
change runtime query behavior.

## Risks

### Risk: Applicability labeling is inconsistent

If the sidecar labels are ambiguous, the clean metrics will still be noisy.

Mitigation:

- keep behavior classes mutually exclusive
- add review notes while authoring the sidecar
- include focused tests over representative scenario groups

### Risk: Signal layers do not expose enough data

Some metrics may need runtime or semantic-plan fields that are not present in
the current eval artifacts.

Mitigation:

- prefer existing outputs first
- if a metric cannot be scored faithfully, do not fabricate it
- mark unavailable metrics explicitly rather than approximating silently

### Risk: Comparison with older reports becomes awkward

Retiring the old metric removes a familiar number.

Mitigation:

- document in README and report notes that the old metric was invalidated by
  mixed semantics
- compare old and new reports at the suite level, not via one-to-one metric
  continuity

## Acceptance Criteria

This spec is complete when implementation can demonstrate:

- the original 85-case scenario files remain unchanged
- applicability metadata is loaded from a separate sidecar manifest
- the old `filter_binding_rate` is absent from new clean reports
- behavior, semantic, SQL-shape, and infrastructure metrics are reported
  separately
- infrastructure failures are excluded from capability denominators
- the original 85-case suite can be rerun live to produce a calibrated report

## Project Narrative

This step strengthens the project story in a truthful way.

Instead of saying "we improved a low filter-binding score," the project can say:

> We discovered that our early live metric mixed retrieval evidence, semantic
> filter recognition, and SQL-shape behavior. Before using that signal to guide
> fine-tuning, we added a calibration layer that preserved the same 85-case live
> suite while rebuilding the metrics around explicit applicability rules and
> clean denominators.

That is more rigorous than chasing a polluted KPI, and it better matches the
engineering standard of the rest of the project.
