# Semantic Plan SFT - Export Cloud Training Package
#
# Packages all files needed for cloud GPU training into a single directory.
#
# Usage:
#   .\training\semantic_plan\sft\export_cloud_package.ps1
#
# Output:
#   training/semantic_plan/sft/cloud_package/

$ErrorActionPreference = "Stop"
$SftDir = $PSScriptRoot
$ProjectRoot = (Resolve-Path (Join-Path $SftDir "..\..\..")).Path
$SftDir = Join-Path $ProjectRoot "training\semantic_plan\sft"
$PackageDir = Join-Path $SftDir "cloud_package"

Write-Host "=== Export Cloud Training Package ==="
Write-Host "Project root: $ProjectRoot"
Write-Host "Package dir:  $PackageDir"
Write-Host ""

# Clean
if (Test-Path $PackageDir) {
    Remove-Item -Recurse -Force $PackageDir
}
New-Item -ItemType Directory -Force $PackageDir | Out-Null

# The cloud package preserves the project-relative directory structure
# so that config.yaml paths work without modification.
# Layout:
#   cloud_package/
#     training/semantic_plan/sft/bundles/v1/...
#     training/semantic_plan/data/splits/...
#     training/semantic_plan/artifacts/...
#     app/semantic_plan/...
#     training/__init__.py
#     training/semantic_plan/__init__.py
#     training/semantic_plan/sft/__init__.py
#     training/semantic_plan/sft/  (scripts live here, run via python -m)
#     requirements.txt
#     run_cloud.sh

# 1. Training data bundles (preserving project-relative paths)
$BundleSrc = Join-Path $SftDir "bundles\first_run_v1_1"
$BundleDst = Join-Path $PackageDir "training\semantic_plan\sft\bundles\first_run_v1_1"
New-Item -ItemType Directory -Force $BundleDst | Out-Null
$bundleFiles = @("train.jsonl", "dev.jsonl", "test.jsonl", "bundle_manifest.json")
foreach ($f in $bundleFiles) {
    Copy-Item (Join-Path $BundleSrc $f) $BundleDst
}
Write-Host "[OK] training/semantic_plan/sft/bundles/first_run_v1_1/ (4 files)"

# 2. Gold splits (for evaluation)
$GoldSrc = Join-Path $ProjectRoot "training\semantic_plan\data\splits"
$GoldDst = Join-Path $PackageDir "training\semantic_plan\data\splits"
New-Item -ItemType Directory -Force $GoldDst | Out-Null
$goldFiles = @("dev_v1.jsonl", "test_v1.jsonl", "dev_v2.jsonl", "test_v2.jsonl", "train_seed_v1.jsonl", "dev_test_v2_audit.json", "dev_test_v2_manifest.json")
foreach ($f in $goldFiles) {
    Copy-Item (Join-Path $GoldSrc $f) $GoldDst
}
Write-Host "[OK] training/semantic_plan/data/splits/ (v1/v2 splits + audit)"

# 3. Artifact directories
$ArtifactDst = Join-Path $PackageDir "training\semantic_plan\artifacts"
New-Item -ItemType Directory -Force (Join-Path $ArtifactDst "runs") | Out-Null
New-Item -ItemType Directory -Force (Join-Path $ArtifactDst "final") | Out-Null
New-Item -ItemType Directory -Force (Join-Path $ArtifactDst "reports") | Out-Null
Write-Host "[OK] training/semantic_plan/artifacts/ (runs/final/reports)"

# 4. Config (copy as-is; paths are project-relative and work in cloud_package)
Copy-Item (Join-Path $SftDir "config.yaml") (Join-Path $PackageDir "training\semantic_plan\sft\config.yaml")
Write-Host "[OK] config.yaml"

# 5. App modules needed at runtime
$AppDst = Join-Path $PackageDir "app\semantic_plan"
New-Item -ItemType Directory -Force $AppDst | Out-Null
$appSrc = Join-Path $ProjectRoot "app\semantic_plan"
foreach ($f in (Get-ChildItem -Path $appSrc -Filter "*.py")) {
    Copy-Item $f.FullName $AppDst
}
# __init__.py files for package resolution
$AppInitDir = Join-Path $PackageDir "app"
New-Item -ItemType Directory -Force $AppInitDir | Out-Null
Set-Content -Path (Join-Path $AppInitDir "__init__.py") -Value ""
Set-Content -Path (Join-Path $AppDst "__init__.py") -Value ""
Write-Host "[OK] app/semantic_plan/ modules"

# 5b. Eval fixtures (needed by pre_run_gate)
$FixtureSrc = Join-Path $ProjectRoot "training\semantic_plan\eval\fixtures"
$FixtureDst = Join-Path $PackageDir "training\semantic_plan\eval\fixtures"
if (Test-Path $FixtureSrc) {
    New-Item -ItemType Directory -Force $FixtureDst | Out-Null
    foreach ($f in (Get-ChildItem -Path $FixtureSrc -File)) {
        Copy-Item $f.FullName $FixtureDst
    }
    Write-Host "[OK] training/semantic_plan/eval/fixtures/"
}

# 6. __init__.py for training package hierarchy
$TrInit = Join-Path $PackageDir "training"
$TrSpInit = Join-Path $PackageDir "training\semantic_plan"
$TrSftInit = Join-Path $PackageDir "training\semantic_plan\sft"
New-Item -ItemType Directory -Force $TrInit | Out-Null
New-Item -ItemType Directory -Force $TrSpInit | Out-Null
New-Item -ItemType Directory -Force $TrSftInit | Out-Null
Set-Content -Path (Join-Path $TrInit "__init__.py") -Value ""
Set-Content -Path (Join-Path $TrSpInit "__init__.py") -Value ""
Set-Content -Path (Join-Path $TrSftInit "__init__.py") -Value ""
Write-Host "[OK] training/__init__.py hierarchy"

# 7. Scripts (stay in training/semantic_plan/sft/ for correct _PROJECT_ROOT resolution)
$SftDst = Join-Path $PackageDir "training\semantic_plan\sft"
$scriptNames = @("train_sft.py", "predict_sft.py", "evaluate_pilot.py", "pre_run_gate.py", "convert_gold_to_sft.py")
foreach ($script in $scriptNames) {
    $src = Join-Path $SftDir $script
    if (Test-Path $src) {
        Copy-Item $src $SftDst
        Write-Host "[OK] training/semantic_plan/sft/$script"
    } else {
        Write-Host "[WARN] $script not found"
    }
}

# 8. run_cloud.sh (at cloud_package root)
Copy-Item (Join-Path $SftDir "run_cloud.sh") $PackageDir
Write-Host "[OK] run_cloud.sh"

# 9. Requirements file
$reqContent = @(
    "torch>=2.0",
    "transformers>=4.40",
    "peft>=0.10",
    "trl>=0.8",
    "pyyaml>=6.0",
    "pydantic>=2.0",
    "accelerate>=0.28",
    "datasets>=2.14"
)
Set-Content -Path (Join-Path $PackageDir "requirements.txt") -Value ($reqContent -join "`n")
Write-Host "[OK] requirements.txt"

# 10. Quick-start README
$readmeLines = @(
    "# Cloud Training Package"
    ""
    "## Quick Start"
    ""
    "```bash"
    "pip install -r requirements.txt"
    "python -m training.semantic_plan.sft.pre_run_gate"
    "python -m training.semantic_plan.sft.train_sft"
    "python -m training.semantic_plan.sft.predict_sft --split dev"
    "python -m training.semantic_plan.sft.predict_sft --split test"
    "python -m training.semantic_plan.sft.evaluate_pilot --split dev"
    "python -m training.semantic_plan.sft.evaluate_pilot --split test"
    "```"
    ""
    "## Or use the one-click script"
    ""
    "```bash"
    "bash run_cloud.sh"
    "```"
    ""
    "## Structure"
    ""
    "The package preserves project-relative paths so config.yaml works unchanged."
    "Scripts use python -m module execution for correct path resolution."
    ""
    "- training/semantic_plan/sft/: scripts + config + bundles"
    "- training/semantic_plan/data/splits/: gold data for evaluation"
    "- training/semantic_plan/artifacts/: output directory"
    "- app/semantic_plan/: scoring + validation modules"
)
Set-Content -Path (Join-Path $PackageDir "README.md") -Value ($readmeLines -join "`n")
Write-Host "[OK] README.md"

Write-Host ""
Write-Host "[PASS] Cloud package exported to: $PackageDir"
