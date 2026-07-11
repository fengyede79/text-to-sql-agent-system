# SFT Bundle Format Specification

## Version

`v1`

## Purpose

Defines the chat-template format used to convert gold SemanticPlan samples into
SFT training data for the semantic plan model.

## Chat Template

Each training sample is a JSON object with a `messages` array following the
standard three-turn chat template compatible with Qwen2.5-Instruct models.

```json
{
  "messages": [
    {
      "role": "system",
      "content": "<SYSTEM_PROMPT>"
    },
    {
      "role": "user",
      "content": "<USER_QUERY>"
    },
    {
      "role": "assistant",
      "content": "<SEMANTIC_PLAN_JSON>"
    }
  ]
}
```

## System Prompt

The system prompt is fixed for all samples:

```text
你是一个电商数据分析助手。根据用户的自然语言问题，输出一个结构化的 SemanticPlan JSON 对象。

规则：
- 只输出 JSON，不要输出其他内容
- 使用逻辑业务名称，不要使用物理表名或列名
- retrieval_queries 中不要包含 SQL 或物理标识符
- action 和 intent 必须匹配
- confidence 必须是 0 到 1 之间的有限数字
```

## Assistant Output

The assistant content is the `output` field from the gold sample, serialized
as a compact JSON string (no extra whitespace, no indentation).

This matches the `SemanticPlan` Pydantic schema defined in
`app/semantic_plan/types.py`.

## Sample Metadata

Each SFT JSONL line also includes a `_meta` field for traceability:

```json
{
  "messages": [...],
  "_meta": {
    "sample_id": "sp-gold-031",
    "tags": ["gold_v1", "batch_a", "metric", "dimension", "time_range"],
    "source": "human_gold",
    "split": "train"
  }
}
```

The `_meta` field is not used during training. It is preserved for evaluation
traceability and pre-run gate validation.

## File Layout

```text
training/semantic_plan/sft/
  format_spec.md              (this file)
  config.yaml                 (training hyperparameters and paths)
  convert_gold_to_sft.py      (gold -> SFT bundle converter)
  pre_run_gate.py             (pre-training validation gate)
  train_sft.py                (LoRA SFT training script)
  predict_sft.py              (inference / prediction script)
  evaluate_pilot.py           (scoring + report generation)
  export_cloud_package.ps1    (cloud package exporter)
  run_cloud.sh                (cloud one-click pipeline)
  bundles/
    v1/
      train.jsonl             (SFT training samples)
      dev.jsonl               (SFT evaluation samples)
      test.jsonl              (SFT held-out test samples)
      bundle_manifest.json    (provenance, counts, format version)
    first_run_v1/
      (reserved for >=1000 sample official first run)
```

## Constraints

- The `_meta` field must not be included in the training loss computation.
  Training frameworks should be configured to ignore it.
- The system prompt must be identical across train/dev/test.
- The assistant content must pass the `SemanticPlan` validator
  (`app/semantic_plan/validator.py:parse_semantic_plan`).
- No sample may appear in more than one split.
