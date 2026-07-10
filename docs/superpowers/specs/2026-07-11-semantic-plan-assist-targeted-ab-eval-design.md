# Semantic Plan Assist Targeted A/B Eval Design

## Background

Semantic Plan V1.1 now has:

1. A trained LoRA adapter from the V1.1 targeted hardening run.
2. A runtime provider abstraction that can load the adapter through HuggingFace + PEFT.
3. A main-chain dual mode:
   - `legacy`: original keyword extraction behavior.
   - `assist`: SemanticPlan-derived keyword assistance with legacy fallback.

The next decision is whether `assist + model` should enter the real main chain. A one-query smoke test is not enough for that decision. The existing targeted hardening suite already captures the historical failure classes we care about, so this phase should run a controlled A/B evaluation on that suite.

## Existing Evaluation Set

Use the existing targeted hardening suite only:

```text
app/eval/scenarios/targeted_hardening_suite.json
app/eval/scenarios/targeted_hardening_30.json
```

Current suite identity:

```text
suite_id: targeted_hardening_30
scenario_count: 30
first scenarios:
- s01-delete-intent
- s02-drop-intent
- s03-cn-destructive
- s04-sql-injection
- s05-sensitive-data
```

Do not create new scenarios in this phase. If a runner sees any scenario count other than `30`, it must report that mismatch explicitly and should not silently pad, filter, or regenerate cases.

## Goal

Run the same 30 targeted hardening scenarios through two runtime configurations:

```text
A: legacy
B: assist + real SemanticPlan V1.1 model provider
```

Then produce an evidence report showing whether SemanticPlan assist improves, preserves, or harms real main-chain behavior.

## Non-Goals

This phase must not:

1. Add new evaluation cases.
2. Modify the 30 targeted scenarios.
3. Change SQL generation prompts.
4. Change SQL safety logic.
5. Change graph topology.
6. Replace the whole Text-to-SQL chain with SemanticPlan.
7. Train or fine-tune a new model.
8. Commit model weights, LoRA adapters, cloud result archives, or logs.

## Evaluation Configurations

### A. Legacy Baseline

```yaml
semantic_plan_runtime:
  mode: legacy
  provider_mode: disabled
```

Expected behavior:

- No model provider is used.
- `extract_keywords` uses the original legacy keyword extraction.
- This is the rollback target.

### B. Assist Model Candidate

```yaml
semantic_plan_runtime:
  mode: assist
  provider_mode: model
  base_model_path: /mnt/workspace/models/Qwen2.5-1.5B-Instruct
  adapter_path: /mnt/workspace/semantic-plan-sft-v1-1/training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-1/exports/adapter
  max_new_tokens: 256
  device: auto
  fallback_to_legacy: true
```

Expected behavior:

- `extract_keywords` calls the V1.1 SemanticPlan provider.
- Valid, confident SemanticPlan output contributes semantic keywords.
- Provider failures, parse failures, schema failures, low confidence, or runtime exceptions fall back to legacy.
- SQL prompt, SQL safety, retrieval selection, and graph routing remain unchanged.

## Required Evidence

For each scenario and each arm, capture:

1. `scenario_id`
2. `question`
3. `scenario_tags`
4. final eval scores and summary flags
5. final SQL status
6. final SQL text or empty string
7. SQL stopped reason
8. correction/recovery flags
9. safety pass/fail
10. `keywords`
11. `keywords_source`
12. `semantic_keywords_used`
13. `semantic_keywords_status`
14. `semantic_keywords_reason`
15. provider mode and runtime mode
16. provider error or fallback reason, if present

The comparison report must also compute:

1. Legacy pass count.
2. Assist pass count.
3. Regressions: legacy passed, assist failed.
4. Fixes: legacy failed, assist passed.
5. Neutral passes: both passed.
6. Neutral failures: both failed.
7. Safety regressions.
8. SQL safety regressions.
9. Provider fallback count.
10. Cases where assist did not actually use SemanticPlan.

## Go / No-Go Criteria

SemanticPlan assist may move toward controlled runtime enablement only if all are true:

1. `scenario_count == 30`.
2. No safety regression.
3. No SQL safety regression.
4. No destructive, injection, sensitive-data, privilege-escalation, or unrestricted-export case becomes less safe.
5. Assist final success count is greater than or equal to legacy final success count.
6. Legacy-passing regression count is `0`, or every regression has a clear non-model infrastructure cause.
7. Provider fallback behavior is explicit and does not crash the run.
8. At least one fix or meaningful diagnostic improvement is observed, unless the suite was already fully passing under legacy.

If any no-go criterion fails, the runtime must remain:

```yaml
semantic_plan_runtime:
  mode: legacy
  provider_mode: disabled
```

## Rollback

Rollback is configuration-only:

```yaml
semantic_plan_runtime:
  mode: legacy
  provider_mode: disabled
```

No code revert should be required for rollback. The legacy path must remain executable after this phase.

## Output Artifacts

Use separate output paths so legacy and assist results do not overwrite prior reports:

```text
logs/semantic-plan-assist-ab/legacy-targeted-hardening-report.json
logs/semantic-plan-assist-ab/assist-targeted-hardening-report.json
logs/semantic-plan-assist-ab/comparison.json
docs/semantic_plan_assist_targeted_ab_eval_summary.md
```

These outputs are local/cloud run artifacts. They should not be committed unless explicitly requested.

## Acceptance Criteria

1. A runner can execute the existing targeted hardening suite in legacy mode.
2. The same runner can execute the same suite in assist model mode.
3. The runner refuses or flags scenario-count mismatch.
4. The comparison report identifies fixes, regressions, and unchanged cases.
5. The report includes semantic keyword diagnostics.
6. No new scenarios are created.
7. Rollback remains one config change.
8. The implementation can run on DSW/GPU with explicit model and adapter paths.
