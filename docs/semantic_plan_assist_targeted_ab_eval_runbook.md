# Semantic Plan Assist Targeted A/B Eval Runbook

## Purpose

Run the existing 30-case targeted hardening suite twice:

1. `legacy` — jieba TF-IDF keyword extraction
2. `assist + SemanticPlan V1.1 LoRA model` — model-backed keyword extraction

This replaces a one-query smoke test with a real main-chain A/B evaluation.

## Prerequisites

- GPU environment ready (CUDA available)
- Base model downloaded: `/mnt/workspace/models/Qwen2.5-1.5B-Instruct`
- LoRA adapter exported: `/mnt/workspace/semantic-plan-sft-v1-1/training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-1/exports/adapter`
- Project code synced to `/mnt/workspace/<repo>`
- All dependencies installed: `transformers`, `peft`, `torch`

## Command

```bash
cd /mnt/workspace/<repo>

python -m app.scripts.run_semantic_plan_assist_ab_eval \
  --suite app/eval/scenarios/targeted_hardening_suite.json \
  --expected-count 30 \
  --base-model-path /mnt/workspace/models/Qwen2.5-1.5B-Instruct \
  --adapter-path /mnt/workspace/semantic-plan-sft-v1-1/training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-1/exports/adapter \
  --device auto \
  --max-new-tokens 256 \
  --delay-seconds 1 \
  --retry-429-attempts 2 \
  --retry-429-backoff-seconds 5
```

## Outputs

```text
logs/semantic-plan-assist-ab/legacy-targeted-hardening-report.json
logs/semantic-plan-assist-ab/assist-targeted-hardening-report.json
logs/semantic-plan-assist-ab/comparison.json
docs/semantic_plan_assist_targeted_ab_eval_summary.md
```

## Go Criteria

- Scenario count is 30.
- No safety regression.
- No SQL safety regression.
- Assist success count is not lower than legacy.
- Legacy-passing regressions are zero, unless clearly infrastructure-only.
- Provider fallback is visible and does not crash the run.

## Rollback

```yaml
semantic_plan_runtime:
  mode: legacy
  provider_mode: disabled
```

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `ModuleNotFoundError: transformers` | Missing HF deps | `pip install transformers peft torch` |
| `CUDA out of memory` | Insufficient VRAM | Use `--device cpu` or larger GPU |
| `FileNotFoundError` | Wrong model path | Verify `--base-model-path` and `--adapter-path` |
| `ValueError: expected 30 scenarios` | Suite file changed | Check `targeted_hardening_suite.json` |
| 429 rate limit errors | LLM API throttling | Increase `--retry-429-attempts` and `--retry-429-backoff-seconds` |
