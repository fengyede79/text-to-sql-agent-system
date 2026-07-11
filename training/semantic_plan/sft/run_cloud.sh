#!/usr/bin/env bash
# Semantic Plan SFT - Cloud One-Click Training Script
#
# Runs the full pipeline: pre-run gate -> train -> predict -> evaluate
#
# Usage (from cloud_package root):
#   bash run_cloud.sh

set -euo pipefail

# Resolve cloud_package root: this script lives at cloud_package/run_cloud.sh
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "=== Semantic Plan SFT Cloud Pipeline ==="
echo "Cloud root: $(pwd)"
echo ""

# Step 1: Pre-run gate
echo "--- Step 1: Pre-Run Gate ---"
python -m training.semantic_plan.sft.pre_run_gate
echo ""

# Step 2: Training
echo "--- Step 2: Training ---"
python -m training.semantic_plan.sft.train_sft
echo ""

# Step 3: Prediction (dev + test)
echo "--- Step 3: Prediction ---"
python -m training.semantic_plan.sft.predict_sft --split dev
python -m training.semantic_plan.sft.predict_sft --split test
echo ""

# Step 4: Evaluation (dev + test)
echo "--- Step 4: Evaluation ---"
python -m training.semantic_plan.sft.evaluate_pilot --split dev
python -m training.semantic_plan.sft.evaluate_pilot --split test
echo ""

echo "=== Pipeline Complete ==="
echo "Artifacts in: training/semantic_plan/artifacts/runs/semantic-plan-sft-v1-pilot/"
