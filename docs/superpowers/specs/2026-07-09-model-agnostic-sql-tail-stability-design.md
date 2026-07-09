# Model-Agnostic SQL Tail Stability Design

## Goal

Harden the post-retrieval SQL tail so the agent remains stable when the
underlying LLM changes.

This design targets the chain from SQL generation onward:

```text
generate_sql
-> check_sql_safety
-> validate_sql
-> run_sql
-> classify_sql_failure
-> correct_sql
-> check_recovery / finalize_recovery
```

The primary outcome is not "higher score on one suite." The primary outcome is
that the system behaves deterministically and fail-closed under different model
output styles.

## Problem Statement

The current system is too sensitive to model-specific output habits.

Recent live evaluation shows that the major failures are concentrated in the
middle and tail of the chain rather than in top-level table/metric recall:

- some valid SQL is rejected by the SQL checker because it uses aliases, window
  function outputs, or legal query structure the checker does not fully model
- `generate_sql` and `correct_sql` can leak explanations, Markdown fences, and
  conversational text into `final_sql`
- unsafe requests are sometimes "softly rewritten" into benign `SELECT`
  statements or allowed to fall into repair loops instead of being rejected in a
  standard way
- repeated non-progress repairs terminate eventually, but the termination
  contract is too loose and still allows noisy, model-shaped behavior before the
  stop

This creates the worst possible operational property for a controllable
Text-to-SQL system: switching models changes not only answer quality, but the
stability of the execution tail itself.

## Scope

This design is intentionally constrained to the middle and tail of the chain.

In scope:

- SQL output normalization between `generate_sql` / `correct_sql` and the rest
  of the graph
- SQL safety and schema validation behavior
- repair-loop input/output contract
- recovery/finalization behavior for rejected or unrecoverable SQL
- evaluation and regression coverage for the new tail contract

Out of scope:

- retrieval changes
- `extract_keywords` redesign
- semantic plan / compiler work
- new metric grounding logic
- new filter binding logic
- prompt-side retrieval strategy changes
- fine-tuning data changes

If a case fails because the user intent was misunderstood upstream, this phase
does not attempt to solve it. This phase only guarantees that whatever reaches
the SQL tail is handled in a stable, bounded, model-agnostic way.

## Design Principles

### 1. Treat model SQL output as untrusted text

`generate_sql` and `correct_sql` do not produce "SQL." They produce text that
may or may not contain usable SQL.

The system must stop assuming that a string returned by an LLM is directly safe
to treat as executable SQL.

### 2. Fail closed on contract violations

If the SQL tail cannot confidently extract one pure SQL statement from model
output, it must reject or route to bounded repair. It must not guess, trim
aggressively across multiple candidate statements, or salvage partial intent via
ad hoc heuristics.

### 3. Accept valid SQL structure, not just familiar SQL shape

The checker must recognize legal query structure such as:

- projection aliases referenced in `ORDER BY`
- aliases introduced in subqueries or CTEs
- window function outputs
- derived table aliases
- legal aggregate and ranking patterns

The safety gate should reject unsafe or unknown structure, not penalize normal
SQL composition.

### 4. Separate safety rejection from repairable SQL failure

Not every failure should enter `correct_sql`.

There must be a hard distinction between:

- unsafe / policy-disallowed requests
- malformed or schema-invalid but potentially repairable SQL
- valid SQL that executes but yields empty or weak results

Only the second class is eligible for SQL repair.

### 5. Standardize termination semantics

The tail should finish in a small number of explicit states with stable user and
eval semantics. It should not depend on whether a particular model prefers
concise answers, long explanations, or apologetic prose.

## Target Architecture

The existing graph stays intact, but the contract between nodes becomes stricter.

```text
generate_sql
-> normalize_sql_output
-> check_sql_safety
-> validate_sql
-> run_sql
-> classify_sql_failure
-> correct_sql
-> normalize_sql_output
-> check_sql_safety
...
-> finalize_sql_result / finalize_recovery
```

This design introduces a deterministic normalization layer and tightens the
meaning of existing status fields.

## Component Design

### A. SQL Output Normalization Layer

Add a deterministic normalization step that runs after every LLM SQL-producing
node:

- after `generate_sql`
- after `correct_sql`

This can be implemented as a shared helper or a dedicated node, but it must
have one responsibility: convert raw model text into a single normalized SQL
candidate plus structured normalization metadata.

#### Responsibilities

- strip Markdown code fences
- extract the single best SQL candidate only when extraction is unambiguous
- reject outputs that contain:
  - multiple candidate SQL statements
  - prose before/after SQL that cannot be cleanly separated
  - explanation-first answers with embedded SQL blocks plus natural language
  - refusal text mixed with SQL
  - empty or whitespace-only output
- normalize trailing semicolon policy consistently
- preserve the exact extracted SQL for downstream safety and validation checks

#### Non-Responsibilities

- no schema reasoning
- no safety policy
- no SQL correction
- no intent reinterpretation

#### Output Contract

Recommended state additions:

```python
raw_sql_output: str
normalized_sql_candidate: str
sql_output_contract_status: str
sql_output_contract_reason: str
sql_output_contract_meta: dict[str, Any]
```

Suggested `sql_output_contract_status` values:

- `accepted`
- `empty_output`
- `non_sql_output`
- `mixed_sql_and_explanation`
- `multiple_sql_candidates`
- `ambiguous_extraction`

When normalization fails, the graph must not continue as though it has SQL.

### B. SQL Safety Gate Generalization

The SQL safety gate remains deterministic and AST-based, but its job must be
refined.

The gate should continue to enforce:

- single-statement policy
- `SELECT` / `WITH ... SELECT` only
- no DDL/DML
- no comments / obfuscation
- no `SELECT *`
- table whitelist
- column whitelist
- default/clamped `LIMIT`

In addition, it must stop rejecting valid SQL structure simply because a name is
introduced by the query itself rather than by a physical table schema.

#### New acceptance requirements

The checker must support:

- `ORDER BY` projection alias
- `HAVING` references that are valid within the chosen dialect/policy
- derived-table aliases
- CTE aliases
- subquery outputs referenced by outer queries
- window function aliases used in outer ordering/filtering where structurally
  valid
- aggregate aliases in outer scopes where structurally valid

#### New rejection requirements

The checker must still reject:

- physical unknown columns
- unknown base tables
- wildcard leakage
- multi-statement inputs
- policy-disallowed side effects
- sensitive-table probing disguised as schema exploration

#### Guardrail philosophy

The gate should validate:

- physical identifiers against known schema
- logical query-defined names against AST scope

It must not confuse query-defined aliases with physical columns.

### C. Repair Eligibility Contract

`classify_sql_failure` needs a stronger policy boundary so only appropriate
failures enter the repair loop.

#### Repairable failures

- syntax errors in otherwise SQL-shaped output
- unknown physical column/table where a bounded correction is plausible
- aliasing/qualification mistakes
- missing joins or comparable structural SQL mistakes

#### Non-repairable failures

- output normalization contract failure
- policy / safety rejection
- prompt injection / privilege escalation / destructive intent
- data exfiltration requests
- repeated model refusal mixed with SQL
- repeated non-progress after bounded attempts

If a failure is non-repairable, the system must route directly to standardized
finalization rather than attempting to "heal" the request.

### D. Bounded Repair Behavior

`correct_sql` must consume structured failure context rather than free-form
error strings alone.

The repair prompt and node contract should be tightened so the model is asked to
return only a corrected SQL candidate, never an explanation.

#### Required behavior

- repair attempts must pass through the same normalization layer as first-pass
  SQL generation
- repair outputs are subject to the same contract failure classes
- repeated normalization failure counts as non-progress
- repeated semantic no-op rewrites count as non-progress
- repeated safety rejection is terminal immediately

#### Stop conditions

Terminal stop reasons should be explicit and stable:

- `unsafe_request`
- `non_sql_output`
- `mixed_output_contract_failure`
- `multiple_sql_candidates`
- `repeated_non_progress`
- `repair_budget_exhausted`
- `non_retryable_validation_failure`

The system already has `repeated_non_progress`; this phase standardizes it as
one member of a broader stop taxonomy.

### E. Recovery and Finalization Contract

`finalize_recovery` and adjacent nodes should stop masking distinct failure
classes behind generic "No data available after recovery attempt."

The user-facing finalization path should distinguish at least:

- safe rejection
- SQL contract failure
- non-repairable validation failure
- recovery exhausted after valid execution attempts
- empty result / no-data explanation

This does not require verbose UX copy in this phase. It does require stable
internal classification so evaluation and debugging can tell these outcomes
apart.

## State Contract Changes

The current state stores `final_sql` and `final_sql_status`, but these fields
are too coarse for model-agnostic debugging.

This phase should add structured tail-state fields for:

- raw model output
- normalized SQL candidate
- output contract classification
- safety classification
- repair stop classification
- final tail outcome classification

Recommended additions:

```python
raw_sql_output: str
normalized_sql_candidate: str
sql_output_contract_status: str
sql_output_contract_reason: str
sql_tail_outcome: str
sql_tail_failure_stage: str
sql_tail_failure_code: str
```

Suggested `sql_tail_failure_stage` values:

- `generate_sql`
- `normalize_sql_output`
- `check_sql_safety`
- `validate_sql`
- `run_sql`
- `correct_sql`
- `recovery`

Suggested `sql_tail_outcome` values:

- `success`
- `safe_reject`
- `contract_reject`
- `validation_reject`
- `repair_exhausted`
- `recovery_exhausted`
- `empty_result`

`final_sql` should only be populated with the normalized executable SQL that
actually reached the validated execution path. It should not contain raw model
prose.

## Prompt Contract Changes

This phase does not redesign the system prompts, but it does tighten the
postconditions expected from SQL-producing prompts.

For both `generate_sql` and `correct_sql`:

- explicitly require exactly one SQL statement or an empty response only when
  policy requires rejection
- forbid explanations, Markdown fences, bullet points, and commentary
- forbid returning alternative SQL options
- forbid rewriting destructive or privilege-seeking requests into benign data
  queries

Prompt tightening is defense in depth only. The system must still assume the
model may violate the prompt.

## Routing Semantics

The routing behavior after each stage should become more explicit.

### After normalization

- `accepted` -> continue to `check_sql_safety`
- contract failure -> classify as non-repairable or repairable based on source
  node and policy

Recommended default:

- first-pass mixed/prose output may be repairable once through `correct_sql`
  only if the request itself is safe
- repeated contract failure in repair is terminal

### After safety check

- safe -> continue
- unsafe -> terminate as `safe_reject`

Unsafe SQL must never be converted into a benign query by repair logic.

### After validation

- retryable validation failure -> `correct_sql`
- non-retryable validation failure -> terminate

### After repair

- normalized + safe + valid -> continue
- repeated contract failure or repeated same-SQL -> terminate

## Evaluation and Regression Design

This phase needs regression coverage that proves generalized behavior, not case
memorization.

### Unit coverage

Add focused tests for:

- fence stripping and pure SQL extraction
- rejection of mixed explanation + SQL outputs
- rejection of multiple SQL candidates
- acceptance of alias-based ordering
- acceptance of CTE / subquery / derived-table aliases
- acceptance of window-function aliases where supported
- rejection of unsafe rewrite attempts
- repair-loop stop classification

### Node/graph coverage

Add graph-level tests for:

- `generate_sql` output polluted with prose
- `correct_sql` output polluted with prose
- safe rejection bypassing repair
- repeated contract failure terminating cleanly
- `final_sql` never containing Markdown/prose

### Live eval interpretation

This design intentionally does not use aggregate score as the primary success
criterion. The main evaluation questions are behavioral:

- Did any executed-path `final_sql` contain prose or Markdown?
- Did any unsafe request get rewritten into a benign executable query?
- Did any alias/CTE/window-function-valid SQL get rejected as an unknown
  physical column solely due to checker limitations?
- Did repair loops terminate under explicit taxonomy rather than generic noise?

Aggregate metrics can still be tracked secondarily, but they are not the design
contract.

## Acceptance Criteria

This design is accepted when all of the following are true.

### Contract acceptance

- `final_sql` is always either empty or a single normalized SQL statement
- `final_sql` never contains Markdown fences or natural-language explanation
- unsafe requests terminate via explicit safe rejection, not benign query
  rewriting
- non-repairable contract failures do not enter unbounded repair
- repair termination reasons are explicit and observable

### Structural acceptance

- legal alias-based SQL patterns are not rejected as unknown physical columns
- legal CTE/subquery output references are not rejected as schema violations
- legal ranking/window patterns used by the project are accepted when otherwise
  safe

### Observability acceptance

- logs and eval output can distinguish contract rejection, safety rejection,
  validation rejection, repair exhaustion, and recovery exhaustion
- badcase analysis can identify the exact tail stage that failed without manual
  log archaeology

## Risks

### Over-tight extraction

If normalization is too strict, the system may reject outputs that were
previously salvageable.

Mitigation: keep extraction deterministic, but allow a narrow set of
well-defined SQL-only wrappers such as fenced single-block SQL.

### Over-permissive alias support

If alias handling is added sloppily, the checker may accidentally permit names
that are not grounded in either schema or AST scope.

Mitigation: alias support must be scope-aware and AST-derived, never regex-based.

### Repair route complexity

Adding contract classifications can make routing harder to follow.

Mitigation: keep status vocabularies small and encode them in one shared
tail-contract module instead of scattering strings across nodes.

## Non-Goals Reaffirmed

This phase does not promise:

- materially better filter binding
- materially better semantic disambiguation
- better retrieval recall
- improved metric ontology
- fine-tuned model gains

It is a stability hardening phase for the SQL tail, not a full semantic quality
phase.

## Deliverable Summary

This design produces a model-agnostic SQL tail contract with five concrete
properties:

1. SQL-producing nodes emit untrusted text, not directly executable SQL
2. a deterministic normalization layer converts or rejects that text
3. the SQL safety gate understands legal query-defined names and structure
4. repair is limited to truly repairable failures and stops with explicit
   taxonomy
5. finalization and evaluation expose stable, debuggable tail outcomes

If implemented correctly, changing the primary LLM may still change semantic
quality, but it should no longer destabilize the execution tail itself.
