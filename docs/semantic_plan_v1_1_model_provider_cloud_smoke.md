# Semantic Plan V1.1 Model Provider — Cloud Smoke Test

> 在 DSW / GPU 环境中验证 `HFLoRASemanticPlanProvider` 能正确加载 Qwen2.5 base + LoRA adapter 并生成 SemanticPlan。

## 前置条件

- GPU 环境已就绪（CUDA available）
- Base model 已下载：`/mnt/workspace/models/Qwen2.5-1.5B-Instruct`
- LoRA adapter 已导出：`/mnt/workspace/semantic-plan-sft-v1-1/training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-1/exports/adapter`
- 项目代码已同步到 `/mnt/workspace/<repo>`

## Smoke 命令

```bash
cd /mnt/workspace/<repo>
python - <<'PY'
from app.conf.app_config import SemanticPlanRuntimeConfig
from app.semantic_plan.model_provider import build_semantic_plan_provider
import asyncio

cfg = SemanticPlanRuntimeConfig(
    mode="assist",
    confidence_threshold=0.7,
    max_keywords=12,
    fallback_to_legacy=True,
    provider_mode="model",
    base_model_path="/mnt/workspace/models/Qwen2.5-1.5B-Instruct",
    adapter_path="/mnt/workspace/semantic-plan-sft-v1-1/training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-1/exports/adapter",
    max_new_tokens=256,
    device="auto",
)

provider = build_semantic_plan_provider(cfg)
print(f"Provider type: {type(provider).__name__}")

plan = asyncio.run(provider.get_plan(query="最近7天销售额"))
print(plan.model_dump_json(indent=2))
PY
```

## 预期输出

```text
Provider type: HFLoRASemanticPlanProvider
{
  "action": "run_query",
  "intent": "data_query",
  "normalized_query": "...",
  "metrics": ["销售额"],
  "dimensions": [],
  "filters": [],
  "time_range": {"text": "最近7天", ...},
  "comparison": {"type": "none", ...},
  "missing_slots": [],
  "retrieval_queries": ["销售额"],
  "risk_flags": [],
  "confidence": 0.x,
  "reason": "..."
}
```

## 失败排查

| 现象 | 原因 | 修复 |
|---|---|---|
| `ModuleNotFoundError: transformers` | 未安装 HF 依赖 | `pip install transformers peft torch` |
| `CUDA out of memory` | GPU 显存不足 | 使用 `device="cpu"` 或换更大 GPU |
| `FileNotFoundError` | 模型路径错误 | 确认 `base_model_path` 和 `adapter_path` 存在 |
| JSON 解析失败 | 模型输出格式异常 | 检查 `_extract_json` 日志，调整 `max_new_tokens` |
