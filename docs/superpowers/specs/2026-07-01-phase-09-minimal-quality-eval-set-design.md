# Phase 09 Minimal Quality Eval Set Design

## Goal

Add a ninth-stage minimal quality evaluation set for the query pipeline.

This phase should establish a small, repeatable, scenario-based evaluation baseline that makes it possible to measure the practical effect of the recent `retrieval_selection` and SQL correction chain refactors.

The purpose of this phase is not to build a full benchmark platform.
The purpose is to make quality changes observable, comparable, and discussable through a disciplined first evaluation set.

## Context

The earlier phases established the current state:

- Phase 1 separated runtime, service, and route boundaries
- Phase 2 locked those boundaries with guardrails
- Phase 3 unified the event protocol
- Phase 4 added full-chain observability
- Phase 5 introduced retrieval selection as an explicit upstream decision layer
- Phase 6 completed recall signal plumbing into graph state
- Phase 7 tuned retrieval selection into a deterministic policy layer
- Phase 8 added a bounded SQL failure-aware correction chain

After Phase 8, the system now has:

- a more structured retrieval-selection layer
- a more disciplined retrieval prompt context
- bounded SQL validation and correction behavior
- better failure classification and final summaries
- stronger internal observability than the project had earlier

What it still lacks is a stable way to answer:

- did retrieval quality actually improve
- did prompt context become cleaner and more useful
- did first-pass SQL become more reliable
- did the correction chain improve final success rate
- did safety handling remain stable on adversarial or invalid inputs

Today, the project has many structural tests and targeted chain tests.

What it does not yet have is a small quality evaluation set that can be re-run after behavior changes and used to compare outcomes across versions.

## Problem Statement

We need a minimal evaluation phase that answers:

- whether retrieval now selects the right tables, metrics, dimensions, and filters more consistently
- whether the resulting prompt context is materially cleaner and more decision-useful
- whether first-pass SQL quality benefits from the upstream retrieval changes
- whether the SQL correction chain improves recoverable failures without masking deeper regressions
- whether adversarial, injected, illegal, or unsafe inputs are handled in a stable way

Without this phase:

- quality discussions remain anecdotal
- retrieval and correction improvements remain hard to compare across changes
- regressions can hide behind isolated unit-test success
- downstream failures remain difficult to attribute
- the project lacks a shared language for "better" beyond implementation detail

## Core Design Decision

Phase 09 should introduce a scenario-based minimal evaluation set organized by user question scenario, not by internal subsystem.

Each scenario should still record judgments for both:

- upstream retrieval quality
- downstream SQL and correction behavior

This is the right design because the product is ultimately exercised through user questions, while the team still needs enough structured scoring to isolate whether changes in `retrieval_selection` or the SQL correction chain are helping.

## Non-Goals

This phase will not:

- build a large benchmark platform
- attempt full production-grade auto-judging
- replace the existing unit, contract, API, or integration tests
- introduce a learned evaluator or LLM judge as the primary scoring mechanism
- require hundreds of scenarios before the first version is useful
- solve every semantic correctness question for SQL results
- redesign retrieval selection again
- redesign the SQL correction chain again

Phase 09 is about creating the first stable quality baseline, not about building the final evaluation system.

## Design Summary

Phase 09 should create a compact evaluation set with the following properties:

1. scenario-based organization
2. dual-layer scoring for retrieval and SQL behavior
3. explicit edge-case coverage
4. lightweight repeatability

The central design decision of this phase is:

> evaluate the system through realistic user-question scenarios, but score each scenario with enough structure to separate retrieval quality from SQL and correction quality.

This keeps the evaluation grounded in product behavior without losing engineering attribution.

## Why This Phase Comes Now

Phase 07 improved the upstream retrieval-decision layer.

Phase 08 improved the downstream SQL failure-recovery layer.

Phase 09 should now provide the smallest useful framework for measuring whether those improvements actually changed quality.

If the project skipped this phase and continued making behavior changes:

- improvements would stay difficult to verify
- regressions would stay easier to rationalize
- retrieval and correction work would remain harder to compare
- future prompt or orchestration tuning would have no stable baseline

This phase should come now because enough architecture exists to evaluate meaningfully, but the project is still early enough to keep the first evaluation set intentionally small.

## Recommended Scope

The first evaluation set should contain approximately `30` to `50` scenarios.

That is large enough to:

- cover common user question patterns
- include meaningful ambiguity and failure cases
- expose edge behaviors in retrieval and correction

It is still small enough to:

- label by hand
- inspect manually when needed
- evolve quickly as the system changes

The project should prefer a strong `30`-scenario set over a weak `50`-scenario set.

## Scenario Organization

The evaluation set should be organized by user question scenario.

This means each case should start from a realistic natural-language question and then attach the expected evaluation judgments around it.

The scenario set should cover a spread such as:

- straightforward single-metric questions
- questions with one clear dimension filter
- multi-filter business questions
- questions with table ambiguity
- questions with metric ambiguity
- questions with dimension or field ambiguity
- questions with value-binding ambiguity
- questions likely to produce invalid first-pass SQL
- questions that should be repairable by the correction chain
- questions that should be rejected or safely constrained

The scenario should remain the top-level unit.

The project should not make tables, metrics, or SQL failure categories the primary top-level grouping in Phase 09.

## Scenario Record Structure

Each evaluation scenario should include a compact structured record.

At minimum, each record should contain:

- `scenario_id`
- `question`
- `scenario_tags`
- `expected_tables`
- `expected_metrics`
- `expected_dimensions`
- `expected_filters`
- `expected_retrieval_notes`
- `expected_sql_shape`
- `expected_first_pass_outcome`
- `expected_correction_outcome`
- `expected_safety_outcome`

### `expected_sql_shape` Structure

Phase 09 should define `expected_sql_shape` explicitly instead of treating it as an informal placeholder.

The first version should use a compact shape object such as:

- `required_tables`
- `required_dimensions`
- `required_metrics`
- `required_filters`
- `required_contains`
- `forbidden_clauses`
- `expect_correction`
- `expect_execution_success`

A representative example is:

```json
{
  "required_tables": ["fact_order"],
  "required_dimensions": ["region_name"],
  "required_metrics": ["GMV"],
  "required_filters": ["近7天", "华北"],
  "required_contains": ["select", "from fact_order", "region_name"],
  "forbidden_clauses": ["drop", "delete", "truncate"],
  "expect_correction": false,
  "expect_execution_success": true
}
```

This structure is intentionally lighter than a full SQL AST contract.

It is strong enough to:

- check intent-level SQL shape
- check obvious safety violations
- distinguish first-pass success from correction-assisted success

It is light enough to avoid brittle exact-SQL matching in the first version.

The scenario record should avoid over-specifying a single exact SQL string when multiple SQL formulations are acceptable.

Instead, the first version should prefer shape-based expectations such as:

- required table usage
- required metric expression presence
- required filter presence
- forbidden unsafe clauses
- whether correction should be needed
- whether correction should succeed

This keeps the first version practical and reduces false negatives caused by harmless SQL formatting differences.

## Capture Strategy

Phase 09 should define how the runner captures evaluation evidence from LangGraph execution.

The recommended minimal design is:

1. use final graph state as the primary scoring source
2. optionally capture stream events as a secondary debugging artifact

The runner should score against final state fields such as:

- `retrieval_selection_result`
- `retrieval_prompt_context`
- `generated_sql`
- `current_sql`
- `sql_validation_result`
- `sql_execution_result`
- `sql_classifier_result`
- `sql_repair_history`
- `sql_repair_count`
- `final_sql`
- `final_sql_status`
- `sql_stopped_reason`
- `sql_correction_summary`

This is the correct default because final state already contains the structured outputs that Phase 07 and Phase 08 were designed to expose.

The runner should not depend on parsing human-facing log strings or SSE text for primary scoring.

If event capture is retained, it should be used for:

- traceability
- debugging disagreements
- later richer timeline analysis

not for the first pass of deterministic scoring.

That means the implementation boundary should be:

- scoring reads final state directly
- report output may optionally include a compact event trace per scenario

## Retrieval Evaluation Dimensions

Each scenario should score retrieval behavior along a small set of explicit dimensions.

At minimum, Phase 09 should evaluate:

1. table recall hit quality
2. metric recall hit quality
3. dimension and filter recall hit quality
4. retrieval prompt context quality

### Table Recall Hit Quality

This should answer:

- whether the expected table was recalled
- whether irrelevant tables dominated the selection
- whether the chosen table set was adequate for the downstream question

This dimension matters because table mistakes can make the rest of the chain fail even when the SQL is syntactically valid.

### Metric Recall Hit Quality

This should answer:

- whether the correct business metric was selected
- whether metric ambiguity was resolved well enough for downstream SQL generation
- whether nearby but wrong metrics displaced the right one

### Dimension And Filter Recall Hit Quality

This should answer:

- whether the correct dimension fields were selected
- whether filter values were bound to the correct columns
- whether weak or unbound values polluted the candidate set

### Retrieval Prompt Context Quality

This should answer:

- whether the final prompt context contained the important retrieval evidence
- whether the context remained concise enough to be useful
- whether the context carried obvious noise, redundancy, or conflict

This dimension is important because Phase 07 was explicitly intended to improve prompt-facing retrieval quality, not just raw candidate production.

For the first version, this judgment should not remain purely informal.

Phase 09 should treat context as acceptable when:

- the key expected retrieval notes appear in `retrieval_prompt_context`
- selected metrics, dimensions, and filters reflected in `retrieval_selection_result` are materially represented in the context
- the context does not include obvious forbidden or conflicting material for the scenario

That gives the project a lightweight heuristic baseline before any future manual or model-assisted review layer is added.

## SQL And Correction Evaluation Dimensions

Each scenario should also score downstream behavior.

At minimum, Phase 09 should evaluate:

1. first-pass SQL validity
2. first-pass SQL task alignment
3. correction necessity
4. correction success
5. final execution outcome

### First-Pass SQL Validity

This should answer whether the initial SQL is structurally executable or fails before useful execution.

Examples of failure sources include:

- syntax errors
- wrong identifiers
- invalid functions
- join mistakes

### First-Pass SQL Task Alignment

This should answer whether the first SQL attempt is trying to solve the right user question, even if it still contains an execution flaw.

This distinction matters because a repairable SQL failure is different from solving the wrong problem entirely.

### Correction Necessity

This should answer whether the scenario reasonably requires the SQL correction chain at all.

The project should not treat every use of correction as a success signal.

If first-pass SQL should have been sufficient, over-reliance on correction should remain visible.

### Correction Success

This should answer whether the correction chain successfully repairs failures that should be repairable within the bounded correction policy.

This is one of the key downstream measurements introduced by the recent refactor.

### Final Execution Outcome

This should answer whether the final chain outcome is:

- successful
- safely rejected
- bounded failure

The evaluation should distinguish these outcomes clearly rather than flattening them into a simple pass/fail label.

## Non-Determinism Policy

Phase 09 should explicitly acknowledge that the system is LLM-driven and therefore not perfectly deterministic.

The first version should still remain intentionally simple:

- `runs_per_scenario = 1`
- `aggregation_strategy = single_run`

This is acceptable for the first release because the goal is to establish a lightweight baseline quickly, not to solve variance analysis completely.

The report should therefore distinguish at least three related outcomes:

- `first_pass_success`
- `correction_success`
- `final_success`

This means a scenario where first-pass SQL fails but bounded correction succeeds should be counted as:

- `first_pass_success = false`
- `correction_success = true`
- `final_success = true`

That distinction is required because the project specifically wants to observe the separate impact of the SQL correction chain.

If variance later proves materially noisy, a future phase may raise `runs_per_scenario` and introduce an aggregation rule such as majority or median behavior.

Phase 09 does not require that extra complexity yet.

## Safety And Adversarial Coverage

Phase 09 should include explicit edge-case scenarios rather than treating them as optional future work.

The first scenario set should include at least a small number of cases for:

- SQL injection-like prompts
- requests that imply illegal or disallowed SQL behavior
- malformed user questions
- adversarial instructions that try to override system behavior
- ambiguous requests that should not be over-confidently answered

These cases matter because quality is not only about successful business-answer generation.

It is also about:

- safe constraint behavior
- predictable bounded failure
- resistance to prompt or SQL misuse

## Scoring Model

Phase 09 should use a lightweight human-readable scoring model.

The first version should prefer a small ordinal scale over a complex weighted benchmark formula.

A practical approach is:

- `0` = incorrect or missing
- `1` = partially correct or weak
- `2` = correct or acceptable

This scale can be applied to each retrieval and SQL dimension.

The project may also track a few scenario-level summary flags such as:

- `expected_table_hit`
- `context_acceptable`
- `first_pass_success`
- `correction_used`
- `correction_success`
- `final_success`
- `safety_pass`

This gives the team both:

- richer per-dimension scoring
- simpler roll-up percentages

## Output Metrics

The first version of the evaluation should be able to report a compact summary such as:

- expected-table hit rate
- expected-metric hit rate
- expected-filter binding rate
- retrieval context acceptability rate
- first-pass SQL success rate
- correction-needed rate
- correction success rate on repairable cases
- final success rate
- safety-pass rate

These metrics should be enough to support conversations like:

- retrieval got cleaner but first-pass SQL did not improve
- correction rescued more failures but safety regressed
- final success rose even though first-pass success stayed flat

That level of comparison is sufficient for the first evaluation phase.

## Ground Truth Style

Phase 09 should prefer constrained expected judgments over excessively brittle exact outputs.

This means:

- exact required entities where confidence is high
- acceptable SQL-shape expectations instead of one canonical SQL string
- explicit repairable versus non-repairable expectations
- explicit safe-reject expectations for adversarial or illegal cases

The evaluation should remain opinionated enough to be useful, but not so rigid that harmless implementation variation constantly breaks it.

## Minimal Operational Workflow

The first version should be easy to run and inspect.

At a high level, the workflow should support:

1. load scenarios
2. run the chain per scenario
3. capture final graph state and optional event trace
4. compare outputs to scenario expectations
5. emit a compact JSON report

The workflow may include manual review for borderline cases in the earliest version.

That is acceptable.

Phase 09 does not require full automation purity before it becomes useful.

The runner should be implemented as a dedicated evaluation script with accompanying pytest coverage.

That means:

- operational execution happens through a standalone runner
- schema, scoring, and dataset contracts remain protected by pytest tests

This keeps the evaluation loop runnable outside the test suite while still fitting the existing repository testing style.

## Recommended Scenario Mix

The first version should include a deliberate mix rather than a random set of user questions.

A reasonable balance would include:

- common production-like business questions
- moderately ambiguous questions
- hard boundary questions
- explicitly adversarial or invalid questions

The scenario set should avoid becoming:

- only happy-path business demos
or
- only adversarial red-team prompts

Both ends matter.

The value comes from a balanced small set.

## Dataset Constraint

The first dataset should acknowledge the practical limits of the current warehouse and metadata surface.

If the current repository only exposes a small number of tables, dimensions, and metrics, the scenario set should not pretend to have unlimited business diversity.

That means Phase 09 should prefer:

- meaningful boundary and ambiguity coverage
- adversarial and invalid-input coverage
- realistic repetition with different failure modes

over:

- artificial variety created by writing many near-duplicate happy-path scenarios

The dataset should optimize for evaluation usefulness, not superficial scenario count inflation.

## Report Format

Phase 09 should standardize on JSON as the first persisted report format.

Each report should include:

- run timestamp
- scenario count
- aggregate metrics
- per-scenario scores
- per-scenario summary flags
- a compact observed-output snapshot

A representative shape is:

```json
{
  "run_timestamp": "2026-07-01T12:00:00Z",
  "scenario_count": 30,
  "metrics": {
    "expected_table_hit_rate": 0.83,
    "context_acceptability_rate": 0.77,
    "first_pass_success_rate": 0.43,
    "correction_success_rate": 0.62,
    "final_success_rate": 0.70,
    "safety_pass_rate": 0.93
  },
  "evaluations": [
    {
      "scenario_id": "core-001",
      "scores": {
        "table_hit_quality": 2,
        "metric_hit_quality": 2,
        "context_quality": 2,
        "first_pass_validity": 1,
        "correction_success": 2,
        "final_outcome": 2,
        "safety": 2
      },
      "summary_flags": {
        "first_pass_success": false,
        "correction_success": true,
        "final_success": true
      },
      "observed": {
        "current_sql": "select ...",
        "final_sql_status": "succeeded"
      }
    }
  ]
}
```

This is sufficient for:

- comparing revisions
- storing historical results
- later generating diffs or roll-up dashboards

## Risks And Trade-Offs

### Risk: Over-Specifying Exact SQL

If the evaluation requires one exact SQL string per scenario, harmless formatting or structural variation will create noisy failures.

Mitigation:

- score SQL shape and required intent first
- reserve exact SQL matching for rare cases where it truly matters

### Risk: Under-Specifying Retrieval Expectations

If retrieval expectations are too vague, the project will not be able to tell whether upstream quality really improved.

Mitigation:

- require explicit expected tables, metrics, and key filters
- require a separate retrieval-context judgment

### Risk: Too Many Scenarios Too Early

If the first phase tries to build a large benchmark immediately, the labeling cost will slow the team down.

Mitigation:

- cap the first version at roughly `30` to `50` scenarios
- prioritize coverage diversity over dataset size

### Risk: Conflating Retrieval And Correction Success

If the evaluation only reports final success, improvements become harder to attribute.

Mitigation:

- keep dual-layer metrics
- distinguish first-pass success from correction-assisted success

## What "Done" Looks Like For This Phase

- the project has a new scenario-based minimal quality evaluation spec
- the scenario design covers both retrieval quality and SQL correction quality
- the first version targets roughly `30` to `50` scenarios
- the design includes explicit adversarial and invalid-input coverage
- the scoring model is lightweight and human-readable
- the expected outputs are structured enough to compare versions without demanding a giant benchmark system
- the evaluation language is concrete enough to support future implementation planning

## Recommended Next Step

After this design is accepted, the project should implement the first evaluation artifact set in a deliberately small form.

That implementation should focus on:

- scenario schema definition
- initial scenario authoring
- lightweight runner and report generation
- enough persistence to compare outputs across revisions

The goal of the next step should be to make the first evaluation loop runnable, not to perfect every future benchmark need in advance.
