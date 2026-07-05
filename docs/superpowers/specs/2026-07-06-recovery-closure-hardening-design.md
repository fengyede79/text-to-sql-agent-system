# Recovery Closure Hardening Design

## Goal

Close the remaining gaps in the controlled recovery layer so it is bounded,
traceable, and measurable:

- route `regenerate_sql` instead of leaving it as a declared but inactive action
- enforce recovery attempt budget in graph routing, not only by convention
- record attempted recovery retrieval queries for failure attribution
- add a small recovery-focused evaluation set that measures whether empty or
  abnormal outcomes are recovered or explained

This is a focused hardening phase. It does not expand the agent into a broader
multi-turn analyst, and it does not redesign the main Text-to-SQL graph.

## Current State

The project already has a working main query chain:

```text
preflight
-> extract_keywords
-> recall_column / recall_value / recall_metric
-> retrieval_selection
-> filter_table / filter_metric
-> add_extra_context
-> generate_sql
-> check_sql_safety
-> validate_sql
-> run_sql
-> SQL failure classification and bounded correction
-> finalize_sql_result
-> check_recovery
-> diagnose_recovery
-> retry_retrieval or finalize_recovery
```

The recovery layer is already connected to the graph and has several strong
properties:

- Pydantic validates model-produced recovery diagnosis and planning payloads
- `retry_retrieval` can re-enter the stable retrieval and SQL path through
  `prepare_recovery_retrieval -> extract_keywords`
- recovery is configured with `max_attempts=1`
- recovery state fields exist in `DataAgentState`
- SQL safety checking now runs before database validation and execution

The remaining problems are narrower:

1. `RecoveryAction.REGENERATE_SQL` exists in the enum and model contract, but
   the graph currently routes all non-`retry_retrieval` actions to
   `finalize_recovery`.
2. Recovery budget is configured but not enforced as an explicit graph routing
   decision.
3. `prepare_recovery_retrieval` sets `active_query` and clears old candidates,
   but does not record which recovery retrieval queries were attempted.
4. The main Phase 09 eval set measures broad retrieval and SQL quality, but does
   not specifically measure recovery outcomes for empty results and recovery
   explanations.

## Non-Goals

This phase will not:

- add full RBAC / ABAC or data permission enforcement
- add multi-turn conversation state
- replace the recovery model cascade
- implement every `RecoveryTriggerReason`
- turn recovery into an unbounded ReAct loop
- introduce a new parallel SQL generation stack
- rewrite the existing Phase 09 eval framework
- add UI changes beyond whatever existing SSE events already surface

## Design Overview

The design keeps recovery local and bounded.

`diagnose_recovery` may produce one of several actions. The graph should make
only three routing decisions after diagnosis:

```text
retry_retrieval  -> prepare_recovery_retrieval -> extract_keywords
regenerate_sql   -> prepare_recovery_regeneration -> generate_sql
everything else  -> finalize_recovery
```

Before any recovery action is allowed to re-enter the main path, the graph must
check the configured attempt budget. If the budget is exhausted, the route must
go to `finalize_recovery`. `check_recovery` should also avoid starting a new
diagnosis when `recovery_attempt_count >= recovery_max_attempts`; this prevents
a completed recovery attempt from immediately triggering another diagnosis after
the regenerated or re-retrieved path finalizes.

The implementation should add only one new graph node:

```text
prepare_recovery_regeneration
```

Its job is to prepare state for another SQL generation pass using the current
retrieval context plus recovery diagnosis and avoid hints. It should not call
the LLM itself. SQL generation remains owned by `generate_sql`, and the normal
chain remains:

```text
generate_sql -> check_sql_safety -> validate_sql -> run_sql -> finalize_sql_result
```

This preserves the existing safety boundary.

## Graph Routing

Current route helper:

```python
def _route_after_recovery_diagnosis(state: DataAgentState) -> str:
    action = state.get("recovery_action", "")
    if action == "retry_retrieval":
        return "prepare_recovery_retrieval"
    return "finalize_recovery"
```

Target route behavior:

```text
if recovery_attempt_count >= recovery_max_attempts:
    finalize_recovery
elif recovery_action == retry_retrieval:
    prepare_recovery_retrieval
elif recovery_action == regenerate_sql:
    prepare_recovery_regeneration
else:
    finalize_recovery
```

Important detail: `diagnose_recovery` currently increments
`recovery_attempt_count`. The budget check should use that post-diagnosis count.
With `max_attempts=1`, the first recovery diagnosis may finalize directly if the
project interprets "attempt" as "diagnosis attempt". To avoid accidentally
blocking the first action, this phase should make the semantics explicit:

- `recovery_attempt_count` counts executed recovery actions, not diagnosis calls
- `diagnose_recovery` should not increment `recovery_attempt_count`
- `prepare_recovery_retrieval` and `prepare_recovery_regeneration` increment it
- `finalize_recovery` records the final action in history without incrementing
  the action count unless it is finalizing an action that already ran

This makes `max_attempts=1` mean "one re-entry into the main path is allowed".
After that re-entry completes, later `check_recovery` calls should return
`recovery_triggered=False` with a budget-exhausted status instead of calling the
models again.

## Regenerate SQL Route

`regenerate_sql` should be a real route because the enum and planner contract
already expose it. Hiding or deleting it would reduce scope, but it would also
leave recovery unable to handle cases where retrieval context is correct and the
SQL is the problem.

Add:

```text
diagnose_recovery(action=regenerate_sql)
-> prepare_recovery_regeneration
-> generate_sql
-> check_sql_safety
-> validate_sql
-> run_sql
-> finalize_sql_result
-> check_recovery
```

`prepare_recovery_regeneration` should update state with:

- `recovery_attempt_count += 1`
- `recovery_history` appended with action, reason, diagnosis, avoid hints, and
  SQL hash if available
- `recovery_status = "regenerating_sql"`
- `sql_stopped_reason = None`
- `sql_failure_detail = None`
- `error = ""`

It should not clear retrieval candidates. Regeneration intentionally reuses the
current retrieval evidence.

`generate_sql` should receive recovery context through existing state. The
minimal implementation can include recovery context in the prompt inputs by
adding:

- `recovery_diagnosis`
- `recovery_avoid`
- `recovery_reason`

If changing `generate_sql` prompt scope feels too broad for this phase, the
node can first record the recovery fields and route through the current prompt.
However, the preferred implementation is to pass compact recovery hints into
`generate_sql` so the regenerated SQL has a reason to differ from the failed
SQL.

## Hard Recovery Budget

The graph should enforce budget before any re-entry route.

Add a helper in `app/agent/graph.py`:

```python
def _recovery_budget_exhausted(state: DataAgentState) -> bool:
    return state.get("recovery_attempt_count", 0) >= state.get("recovery_max_attempts", 1)
```

Then use it in `_route_after_recovery_diagnosis`.

When budget is exhausted, set enough state for `finalize_recovery` to produce a
clear message:

- `recovery_action = "stop"`
- `recovery_status = "budget_exhausted"`
- `recovery_final_message` if the planner did not provide one

This can be done either in `diagnose_recovery` before routing or in a small
route-preparation helper. Prefer keeping it in a pure helper plus
`finalize_recovery` fallback text so graph routing stays simple.

## Attempted Retrieval Query History

Add state field:

```python
attempted_retrieval_queries: list[str]
```

This field records recovery retrieval queries, not the original user query.

`prepare_recovery_retrieval` should:

- read the existing list with `state.get("attempted_retrieval_queries", [])`
- append the selected `retrieval_query`
- avoid duplicate consecutive entries
- include the list in `recovery_history`

If the same retrieval query is attempted again and the budget is already
exhausted, the graph should finalize instead of retrying.

This improves failure attribution:

- empty after original query
- recovery attempted query `"Lays chips sales GMV product name"`
- still empty or failed
- final answer can explain what was tried

## Recovery Evaluation Set

Add a small recovery-specific eval set instead of expanding Phase 09 directly.

Recommended file:

```text
app/eval/scenarios/recovery_eval_v1.json
```

The set should contain 8 to 12 scenarios. The first version should focus on
empty or abnormal outcomes because those are the recovery layer's clearest
value proposition.

Suggested scenario buckets:

- `empty_retry_retrieval`: first pass likely misses a value, recovery should
  retry retrieval
- `empty_explain_no_data`: filters are valid but no data should exist, recovery
  should explain no data
- `sql_failed_regenerate`: retrieval context is acceptable but SQL generation
  fails or is unsafe, recovery should regenerate SQL or stop safely
- `normal_no_recovery`: successful non-empty result should not trigger recovery

Extend the eval schema only as much as needed. Add optional fields:

```python
expected_recovery_triggered: bool | None
expected_recovery_reason: str
expected_recovery_action: str
expected_recovery_status: str
expected_recovery_message_contains: list[str]
expected_attempted_retrieval_queries_contains: list[str]
```

Extend scoring with a recovery dimension:

- `recovery_trigger_quality`
- `recovery_action_quality`
- `recovery_explanation_quality`

Add aggregate metrics:

- `recovery_trigger_rate`
- `expected_recovery_action_hit_rate`
- `recovery_explanation_acceptability_rate`

This eval should work from final graph state. It should not parse raw SSE
messages.

## Testing Strategy

### Unit Tests

Add or update tests for:

- `_route_after_recovery_diagnosis` routes `regenerate_sql` to
  `prepare_recovery_regeneration`
- `_route_after_recovery_diagnosis` sends exhausted budget to
  `finalize_recovery`
- `diagnose_recovery` does not increment `recovery_attempt_count`
- `prepare_recovery_retrieval` increments action count and records
  `attempted_retrieval_queries`
- `prepare_recovery_regeneration` increments action count and preserves
  retrieval context
- `finalize_recovery` includes attempted query history when available

### Contract Tests

Update `tests/contracts/test_runtime_contracts.py` to require:

- `attempted_retrieval_queries`
- any regeneration-specific state fields if introduced

Avoid adding optional state fields that are not used by the graph.

### Eval Tests

Add tests that load `recovery_eval_v1.json` and score mocked final states:

- expected recovery triggered and observed triggered
- expected no recovery and observed no recovery
- expected `retry_retrieval` action hit
- expected `explain_no_data` message contains required phrase
- attempted retrieval query contains expected term

The eval tests should not require live MySQL, Qdrant, Elasticsearch, Ollama, or
LLM access.

## Observability

Keep observability lightweight:

- log route decisions from `_route_after_recovery_diagnosis`
- include `recovery_action`, `recovery_attempt_count`, `recovery_max_attempts`,
  and `recovery_reason` in recovery node logs
- include a hash or truncated form of attempted retrieval query in logs if the
  full query could be noisy

No new event protocol is required in this phase.

## Success Criteria

This phase is complete when:

- `regenerate_sql` has a real graph route back into SQL generation and the
  existing SQL safety / validation / execution chain
- recovery action attempts are budgeted by graph routing
- retry retrieval records attempted recovery queries in state and history
- a recovery eval set exists and can score mocked final states without external
  services
- existing recovery, SQL safety, SQL correction, and runtime contract tests pass
- the spec and tests make it clear that recovery is bounded and traceable

## Resume-Ready Wording

After implementation, the project can honestly claim:

> Hardened the controlled recovery layer for a LangGraph Text-to-SQL agent by
> closing inactive recovery actions, enforcing graph-level recovery budgets,
> recording recovery retrieval attempts, and adding a recovery-focused eval set
> for empty-result recovery and no-data explanations.
