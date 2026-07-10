# Semantic Plan Cloud Training Runbook

## Prerequisites

- GPU instance with >= 16GB VRAM (e.g. A10G, A100-40G)
- Python 3.10+
- CUDA 11.8+ or 12.x

## Step 1: Upload Package

Upload `training/semantic_plan/sft/cloud_package/` to the cloud instance.

```bash
scp -r training/semantic_plan/sft/cloud_package/ user@gpu-host:~/sft/
```

## Step 2: Install Dependencies

```bash
cd ~/sft
pip install -r requirements.txt
```

## Step 3: Pre-Run Gate

```bash
python pre_run_gate.py
```

Expected: all checks pass (21/21).

## Step 4: Training

```bash
python train_sft.py
```

Monitor training logs. Expected ~100 samples, 3 epochs, ~30 min on A10G.

On completion, adapter is saved to `artifacts/runs/semantic-plan-sft-v1-pilot/exports/adapter/`.

## Step 5: Prediction

```bash
python predict_sft.py --split dev
python predict_sft.py --split test
```

## Step 6: Evaluation

```bash
python evaluate_pilot.py --split dev
python evaluate_pilot.py --split test
```

Reports are written to `artifacts/runs/semantic-plan-sft-v1-pilot/eval/`.

## Step 7: Retrieve Artifacts

```bash
scp -r user@gpu-host:~/sft/artifacts/ ./local_artifacts/
```

Copy the best adapter to `training/semantic_plan/artifacts/final/` for Phase 6 shadow mode.

## Troubleshooting

| Issue | Fix |
|-------|-----|
| OOM | Reduce `per_device_train_batch_size` to 2 in config.yaml |
| NaN loss | Check bf16 support; try `bf16: false` |
| Adapter not found | Ensure train_sft.py completed successfully |
