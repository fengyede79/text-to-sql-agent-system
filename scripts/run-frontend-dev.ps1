param(
    [int]$BackendPort = 8000,
    [int]$FrontendPort = 5173
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
# start-dev.ps1 passes the resolved backend port so Vite proxies to the actual backend listener.
$env:VITE_DEV_PROXY_TARGET = "http://127.0.0.1:$BackendPort"

Set-Location (Join-Path $ProjectRoot "frontend")
corepack pnpm dev --host 127.0.0.1 --port $FrontendPort
