# Auto Port Selection Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `scripts/start-dev.ps1` automatically select the next available backend and frontend ports instead of failing on the first port conflict.

**Architecture:** Add a deterministic sequential port-selection helper in `scripts/common.ps1`, use it in `scripts/start-dev.ps1` before service launch, and keep `scripts/run-frontend-dev.ps1` wired to the backend’s actual selected port. Update startup docs so the default command remains the same while clearly documenting automatic fallback behavior.

**Tech Stack:** PowerShell, uvicorn, Vite, corepack, pnpm

---

### Task 1: Add Sequential Free-Port Discovery

**Files:**
- Modify: `E:\agent\my agent\scripts\common.ps1`

- [ ] **Step 1: Add the failing behavior expectation**

The target behavior to implement is:

```powershell
Get-AvailablePort -StartPort 8000 -Label "Backend" -MaxAttempts 20
```

which should:

- return `8000` if it is free
- return the next free port if `8000` is busy
- throw if the entire range is exhausted

- [ ] **Step 2: Add the helper implementation**

Insert this function into `scripts/common.ps1` after `Get-PortOwner`:

```powershell
function Get-AvailablePort {
    param(
        [int]$StartPort,
        [string]$Label,
        [int]$MaxAttempts = 20
    )

    for ($offset = 0; $offset -lt $MaxAttempts; $offset++) {
        $candidate = $StartPort + $offset
        $owner = Get-PortOwner -Port $candidate
        if ($null -eq $owner) {
            return $candidate
        }
    }

    $endPort = $StartPort + $MaxAttempts - 1
    Fail-Step "$Label could not find a free port in range $StartPort-$endPort."
}
```

- [ ] **Step 3: Keep the existing exact-port assertion helper**

Retain `Assert-PortAvailable` for any future scripts that still need strict behavior. Do not remove it.

- [ ] **Step 4: Verify the helper loads cleanly**

Run: `powershell -ExecutionPolicy Bypass -Command ". 'E:\agent\my agent\scripts\common.ps1'; Get-Command Get-AvailablePort | Select-Object Name"`

Expected: output lists `Get-AvailablePort` with no parse errors.

### Task 2: Switch Startup Script to Automatic Port Selection

**Files:**
- Modify: `E:\agent\my agent\scripts\start-dev.ps1`

- [ ] **Step 1: Replace strict backend port assertion with actual-port resolution**

Change the backend section to this structure:

```powershell
$resolvedBackendPort = $BackendPort
$resolvedFrontendPort = $FrontendPort

if (-not $FrontendOnly) {
    $resolvedBackendPort = Get-AvailablePort -StartPort $BackendPort -Label "Backend" -MaxAttempts 20
    if ($resolvedBackendPort -ne $BackendPort) {
        Write-WarnStep "Backend requested port $BackendPort is occupied; using $resolvedBackendPort instead."
    } else {
        Write-Step "Backend using requested port $BackendPort."
    }

    Write-Step "Starting backend on http://127.0.0.1:$resolvedBackendPort ..."
    $backend = Start-BackgroundCommand -FilePath "uv" -ArgumentList @("run", "python", "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", "$resolvedBackendPort", "--reload") -WorkingDirectory $ProjectRoot
    Wait-HttpOk -Url "http://127.0.0.1:$resolvedBackendPort/healthz" -TimeoutSeconds 60
    Write-SuccessStep "Backend started with PID $($backend.Id)."
}
```

- [ ] **Step 2: Replace strict frontend port assertion with actual-port resolution**

Change the frontend section to this structure:

```powershell
if (-not $BackendOnly) {
    $resolvedFrontendPort = Get-AvailablePort -StartPort $FrontendPort -Label "Frontend" -MaxAttempts 20
    if ($resolvedFrontendPort -ne $FrontendPort) {
        Write-WarnStep "Frontend requested port $FrontendPort is occupied; using $resolvedFrontendPort instead."
    } else {
        Write-Step "Frontend using requested port $FrontendPort."
    }

    Write-Step "Starting frontend on http://127.0.0.1:$resolvedFrontendPort ..."
    $frontendLauncher = Join-Path $PSScriptRoot "run-frontend-dev.ps1"
    $frontendArgs = "-ExecutionPolicy Bypass -File `"$frontendLauncher`" -BackendPort $resolvedBackendPort -FrontendPort $resolvedFrontendPort"
    $frontend = Start-Process -FilePath "powershell.exe" -ArgumentList $frontendArgs -WorkingDirectory (Join-Path $ProjectRoot "frontend") -PassThru
    Wait-TcpPort -HostName "127.0.0.1" -Port $resolvedFrontendPort -TimeoutSeconds 60
    Write-SuccessStep "Frontend started with PID $($frontend.Id)."
}
```

- [ ] **Step 3: Print final URLs using the resolved ports**

Update the summary block to use the resolved ports:

```powershell
if (-not $BackendOnly) {
    Write-Host "Frontend: http://127.0.0.1:$resolvedFrontendPort" -ForegroundColor Green
}
if (-not $FrontendOnly) {
    Write-Host "Backend docs: http://127.0.0.1:$resolvedBackendPort/docs" -ForegroundColor Green
    Write-Host "Backend health: http://127.0.0.1:$resolvedBackendPort/healthz" -ForegroundColor Green
}
```

- [ ] **Step 4: Keep manual flags but change their meaning implicitly**

Do not rename `-BackendPort` or `-FrontendPort`. They should now represent the starting point for probing rather than an exact required port.

### Task 3: Keep Frontend Proxy Bound to the Actual Backend Port

**Files:**
- Modify: `E:\agent\my agent\scripts\run-frontend-dev.ps1`

- [ ] **Step 1: Verify the helper already accepts backend and frontend ports**

Confirm the file still has this parameter contract:

```powershell
param(
    [int]$BackendPort = 8000,
    [int]$FrontendPort = 5173
)
```

- [ ] **Step 2: Keep the proxy target bound to the actual backend port**

Ensure this line remains correct:

```powershell
$env:VITE_DEV_PROXY_TARGET = "http://127.0.0.1:$BackendPort"
```

- [ ] **Step 3: Keep Vite bound to the actual frontend port**

Ensure this command remains correct:

```powershell
corepack pnpm dev --host 127.0.0.1 --port $FrontendPort
```

- [ ] **Step 4: Verify helper still works on an explicit non-default port**

Run: `powershell -ExecutionPolicy Bypass -File "E:\agent\my agent\scripts\run-frontend-dev.ps1" -BackendPort 8018 -FrontendPort 5185`

Expected: Vite starts on `5185` and points its proxy to `8018`.

### Task 4: Update Startup Documentation

**Files:**
- Modify: `E:\agent\my agent\README.md`

- [ ] **Step 1: Update the daily-startup section**

Add a short explanation in the startup docs stating:

```markdown
默认会从后端 `8000` 和前端 `5173` 开始尝试启动。
如果端口被占用，脚本会自动顺序尝试下一个空闲端口。
```

- [ ] **Step 2: Keep the default startup example unchanged**

Retain:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/start-dev.ps1
```

- [ ] **Step 3: Update the custom-port example wording**

Explain that custom ports are the probing starting points:

```markdown
如需从其他端口开始探测，可执行：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/start-dev.ps1 -BackendPort 8010 -FrontendPort 5180
```
```

- [ ] **Step 4: Update the conflict-handling description**

Replace any wording that implies the user must always manually choose alternate ports. The primary message should be that the script now auto-falls back and only fails when the configured search range is exhausted.

### Task 5: Verify Automatic Port Fallback

**Files:**
- Verify runtime behavior across:
  - `E:\agent\my agent\scripts\common.ps1`
  - `E:\agent\my agent\scripts\start-dev.ps1`
  - `E:\agent\my agent\scripts\run-frontend-dev.ps1`
  - `E:\agent\my agent\README.md`

- [ ] **Step 1: Verify default-path helper loading**

Run: `powershell -ExecutionPolicy Bypass -Command ". 'E:\agent\my agent\scripts\common.ps1'; Get-Command Get-AvailablePort | Select-Object Name"`

Expected: helper loads successfully.

- [ ] **Step 2: Verify backend auto-fallback when `8000` is occupied**

Run: `powershell -ExecutionPolicy Bypass -File "E:\agent\my agent\scripts\start-dev.ps1" -BackendOnly`

Expected on this machine:

- script does not fail immediately on `8000`
- script selects the next available backend port
- script prints the requested and actual backend port
- `/healthz` responds on the resolved port

- [ ] **Step 3: Verify full startup with explicit occupied starting ports**

Before running, occupy the requested ports or choose known-busy start points. Then run:

```powershell
powershell -ExecutionPolicy Bypass -File "E:\agent\my agent\scripts\start-dev.ps1" -BackendPort 8019 -FrontendPort 5187
```

Expected:

- backend may shift upward if `8019` is unavailable
- frontend may shift upward if `5187` is unavailable
- frontend returns HTTP `200`
- backend `/healthz` returns `{"status":"ok"}`

- [ ] **Step 4: Verify docs and existing checks still pass**

Run:

```powershell
rg -n "自动|start-dev.ps1|BackendPort|FrontendPort" "E:\agent\my agent\README.md"
corepack pnpm build
uv run python -c "import main; print('import-ok')"
```

Expected:

- README reflects auto-fallback behavior
- frontend build succeeds
- backend import succeeds

## Self-Review

- Spec coverage:
  - sequential probing -> Tasks 1 and 2
  - manual port semantics -> Task 2
  - frontend proxy following backend actual port -> Task 3
  - docs update -> Task 4
  - verification of auto-fallback -> Task 5
- Placeholder scan:
  - no `TODO`, `TBD`, or vague “handle later” instructions remain
- Type consistency:
  - `Get-AvailablePort`, `$resolvedBackendPort`, and `$resolvedFrontendPort` are used consistently across the plan
