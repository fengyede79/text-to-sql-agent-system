param(
    [switch]$BackendOnly,
    [switch]$FrontendOnly,
    [int]$BackendPort = 8000,
    [int]$FrontendPort = 5173
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

if ($BackendOnly -and $FrontendOnly) {
    throw "[shopkeeper-agent] -BackendOnly and -FrontendOnly cannot be used together."
}

$ProjectRoot = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot "common.ps1")

$StatePath = Join-Path $ProjectRoot ".codex/dev-state.json"
if (-not (Test-Path $StatePath)) {
    Fail-Step "Initialization state not found. Run scripts/init-dev.ps1 first."
}

Assert-CommandExists -Name "uv"
Assert-CommandExists -Name "corepack"
Assert-CommandExists -Name "docker"

Ensure-DockerServicesRunning -ProjectRoot $ProjectRoot

$backend = $null
$frontend = $null
$resolvedBackendPort = $BackendPort
$resolvedFrontendPort = $FrontendPort

if (-not $FrontendOnly) {
    $resolvedBackendPort = Get-AvailablePort -StartPort $BackendPort -Label "Backend" -MaxAttempts 20
    if ($resolvedBackendPort -ne $BackendPort) {
        Write-WarnStep "Backend requested port $BackendPort is occupied; using $resolvedBackendPort instead."
    } else {
        Write-Step "Backend requested port $BackendPort is available; using it."
    }

    Write-Step "Starting backend on http://127.0.0.1:$resolvedBackendPort ..."
    $backend = Start-BackgroundCommand -FilePath "uv" -ArgumentList @("run", "python", "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", "$resolvedBackendPort", "--reload") -WorkingDirectory $ProjectRoot
    Wait-HttpOk -Url "http://127.0.0.1:$resolvedBackendPort/healthz" -TimeoutSeconds 60
    Write-SuccessStep "Backend started with PID $($backend.Id)."
}

if (-not $BackendOnly) {
    $resolvedFrontendPort = Get-AvailablePort -StartPort $FrontendPort -Label "Frontend" -MaxAttempts 20
    if ($resolvedFrontendPort -ne $FrontendPort) {
        Write-WarnStep "Frontend requested port $FrontendPort is occupied; using $resolvedFrontendPort instead."
    } else {
        Write-Step "Frontend requested port $FrontendPort is available; using it."
    }

    Write-Step "Starting frontend on http://127.0.0.1:$resolvedFrontendPort ..."
    $frontendLauncher = Join-Path $PSScriptRoot "run-frontend-dev.ps1"
    $frontendArgs = "-ExecutionPolicy Bypass -File `"$frontendLauncher`" -BackendPort $resolvedBackendPort -FrontendPort $resolvedFrontendPort"
    $frontend = Start-Process -FilePath "powershell.exe" -ArgumentList $frontendArgs -WorkingDirectory (Join-Path $ProjectRoot "frontend") -PassThru
    Wait-TcpPort -HostName "127.0.0.1" -Port $resolvedFrontendPort -TimeoutSeconds 60
    Write-SuccessStep "Frontend started with PID $($frontend.Id)."
}

Write-Host ""
if (-not $BackendOnly) {
    Write-Host "Frontend: http://127.0.0.1:$resolvedFrontendPort" -ForegroundColor Green
}
if (-not $FrontendOnly) {
    Write-Host "Backend docs: http://127.0.0.1:$resolvedBackendPort/docs" -ForegroundColor Green
    Write-Host "Backend health: http://127.0.0.1:$resolvedBackendPort/healthz" -ForegroundColor Green
}
Write-Host ""
Write-WarnStep "BackendPort and FrontendPort are probe starting points. The script auto-selects the next free port within 20 attempts."
