param()

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot "common.ps1")

Write-Step "Checking required commands..."
Assert-CommandExists -Name "uv"
Assert-CommandExists -Name "docker"
Assert-CommandExists -Name "node"
Assert-CommandExists -Name "corepack"

$EnvFile = Join-Path $ProjectRoot ".env"
Assert-EnvValuePresent -EnvFilePath $EnvFile -Key "LLM_API_KEY"

Write-Step "Syncing backend dependencies..."
Push-Location $ProjectRoot
try {
    & uv sync
    if ($LASTEXITCODE -ne 0) {
        Fail-Step "uv sync failed."
    }
} finally {
    Pop-Location
}

Write-Step "Installing frontend dependencies..."
Push-Location (Join-Path $ProjectRoot "frontend")
try {
    & corepack pnpm install
    if ($LASTEXITCODE -ne 0) {
        Fail-Step "corepack pnpm install failed."
    }
} finally {
    Pop-Location
}

Ensure-DockerServicesRunning -ProjectRoot $ProjectRoot

Write-Step "Waiting for infrastructure services..."
Wait-TcpPort -HostName "127.0.0.1" -Port 3306
Wait-HttpOk -Url "http://127.0.0.1:9200"
Wait-HttpOk -Url "http://127.0.0.1:6333"
Wait-TcpPort -HostName "127.0.0.1" -Port 8081

$existingColumnCountRaw = (& docker exec -e MYSQL_PWD=dili123 mysql mysql -udidilili -N -e "SELECT COUNT(*) FROM meta.column_info;")
$existingColumnCount = 0
if (-not [int]::TryParse(($existingColumnCountRaw | Select-Object -First 1), [ref]$existingColumnCount)) {
    $existingColumnCount = 0
}

if ($existingColumnCount -gt 0) {
    Write-WarnStep "Existing metadata detected in MySQL. Resetting metadata stores before rebuild..."
    & docker exec -e MYSQL_PWD=dili123 mysql mysql -udidilili -e "SET FOREIGN_KEY_CHECKS=0; TRUNCATE TABLE meta.column_metric; TRUNCATE TABLE meta.metric_info; TRUNCATE TABLE meta.column_info; TRUNCATE TABLE meta.table_info; SET FOREIGN_KEY_CHECKS=1;"
    if ($LASTEXITCODE -ne 0) {
        Fail-Step "Failed to reset metadata tables in MySQL."
    }

    try {
        Invoke-WebRequest -Uri "http://127.0.0.1:6333/collections/column_info_collection" -Method Delete -UseBasicParsing -TimeoutSec 10 | Out-Null
    } catch {
    }

    try {
        Invoke-WebRequest -Uri "http://127.0.0.1:6333/collections/metric_info_collection" -Method Delete -UseBasicParsing -TimeoutSec 10 | Out-Null
    } catch {
    }

    try {
        Invoke-WebRequest -Uri "http://127.0.0.1:9200/value_index" -Method Delete -UseBasicParsing -TimeoutSec 10 | Out-Null
    } catch {
    }
}

Write-Step "Building metadata knowledge..."
Push-Location $ProjectRoot
try {
    & uv run python -m app.scripts.build_meta_knowledge -c conf/meta_config.yaml
    if ($LASTEXITCODE -ne 0) {
        Fail-Step "Metadata build failed."
    }
} finally {
    Pop-Location
}

$StateDir = Join-Path $ProjectRoot ".codex"
$StatePath = Join-Path $StateDir "dev-state.json"
if (-not (Test-Path $StateDir)) {
    New-Item -ItemType Directory -Path $StateDir | Out-Null
}

$PythonVersion = & uv run python -c "import sys; print(sys.version.split()[0])"
$State = @{
    initializedAt = [DateTime]::UtcNow.ToString("o")
    python = $PythonVersion.Trim()
    frontendPackageManager = "pnpm"
    metadataConfig = "conf/meta_config.yaml"
}
$State | ConvertTo-Json | Set-Content -Path $StatePath -Encoding UTF8

Write-SuccessStep "Initialization complete."
Write-SuccessStep "State written to $StatePath"
