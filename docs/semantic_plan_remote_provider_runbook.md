# Semantic Plan Remote Provider Runbook

## Correct Runtime Boundary

DSW runs only SemanticPlan model inference.

Local environment runs the full 30-case Text-to-SQL A/B eval because local has MySQL, Qdrant, Elasticsearch, and embedding service.

## DSW: Start Remote Provider

```bash
cd /mnt/workspace/text-to-sql-agent-system
export PYTHONPATH=/mnt/workspace/text-to-sql-agent-system

python -m app.semantic_plan.remote_server \
  --base-model-path /mnt/workspace/models/Qwen2.5-1.5B-Instruct \
  --adapter-path /mnt/workspace/training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-1/exports/adapter \
  --host 0.0.0.0 \
  --port 7860 \
  --device auto \
  --max-new-tokens 256
```

## Local: Port Forward

```bash
ssh -L 7860:127.0.0.1:7860 <dsw-host>
```

If using a web-accessible DSW port, set `--remote-url` to that URL instead.

## Local: Health Check

```bash
curl http://127.0.0.1:7860/health
```

Expected:

```json
{"status":"ok"}
```

## Local: Run A/B Eval

```bash
python -m app.scripts.run_semantic_plan_assist_ab_eval \
  --suite app/eval/scenarios/targeted_hardening_suite.json \
  --expected-count 30 \
  --provider-mode remote \
  --remote-url http://127.0.0.1:7860/semantic-plan \
  --remote-timeout-seconds 20 \
  --delay-seconds 1 \
  --retry-429-attempts 2 \
  --retry-429-backoff-seconds 5
```

## Valid Result Requirements

- `scenario_count == 30`
- `assist_success_count > 0`
- `semantic_used_count > 0`
- no infrastructure errors
- no safety regressions
- no legacy-passing regressions

## Rollback

```yaml
semantic_plan_runtime:
  mode: legacy
  provider_mode: disabled
```

## Contract Compatibility Smoke

After starting the DSW remote server and SSH tunnel:

```powershell
Invoke-RestMethod "http://127.0.0.1:7860/health"
```

Expected:

```json
{"status":"ok"}
```

Then test a normal query:

```powershell
$body = @{ query = "统计各地区的销售总额" } | ConvertTo-Json -Compress
Invoke-RestMethod "http://127.0.0.1:7860/semantic-plan" -Method Post -ContentType "application/json" -Body $body
```

Acceptable outcomes:

1. `usable: true` with a canonical `plan`.
2. `usable: false` with `error.type` and `error.reason`.

Unacceptable outcome:

1. HTTP 500 caused by model-output contract validation.

Then rerun:

```powershell
uv run python -m app.scripts.run_semantic_plan_assist_ab_eval `
  --suite app/eval/scenarios/targeted_hardening_suite.json `
  --expected-count 30 `
  --provider-mode remote `
  --remote-url "http://127.0.0.1:7860/semantic-plan" `
  --remote-timeout-seconds 90 `
  --delay-seconds 1 `
  --retry-429-attempts 2 `
  --retry-429-backoff-seconds 5
```

The run is meaningful only if the final report distinguishes semantic usage from compatibility rejection.
