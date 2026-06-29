# Dev Bootstrap Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a reliable first-time initialization flow and a repeatable daily startup flow that solve Windows startup issues and make environment conflicts explicit.

**Architecture:** Add a small PowerShell orchestration layer under `scripts/` with shared helpers, a one-time `init-dev` entry point, and a repeatable `start-dev` entry point. Add a minimal backend health endpoint so readiness checks do not depend on the docs UI, and align documentation with the new workflow.

**Tech Stack:** PowerShell, FastAPI, uv, uvicorn, Docker Compose, corepack, pnpm

---

### Task 1: Add Shared PowerShell Helpers

**Files:**
- Create: `E:\agent\my agent\scripts\common.ps1`

- [ ] **Step 1: Create the shared helper file**

```powershell
Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Write-Step {
    param([string]$Message)
    Write-Host "[shopkeeper-agent] $Message" -ForegroundColor Cyan
}

function Write-WarnStep {
    param([string]$Message)
    Write-Host "[shopkeeper-agent] $Message" -ForegroundColor Yellow
}

function Fail-Step {
    param([string]$Message)
    throw "[shopkeeper-agent] $Message"
}

function Test-CommandExists {
    param([string]$Name)
    return $null -ne (Get-Command $Name -ErrorAction SilentlyContinue)
}

function Assert-CommandExists {
    param([string]$Name)
    if (-not (Test-CommandExists -Name $Name)) {
        Fail-Step "Required command '$Name' was not found in PATH."
    }
}
```

- [ ] **Step 2: Add port and process helpers**

```powershell
function Get-PortOwner {
    param([int]$Port)
    $connection = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($null -eq $connection) {
        return $null
    }

    $process = Get-Process -Id $connection.OwningProcess -ErrorAction SilentlyContinue
    if ($null -eq $process) {
        return @{ Port = $Port; ProcessId = $connection.OwningProcess; ProcessName = "unknown" }
    }

    return @{ Port = $Port; ProcessId = $process.Id; ProcessName = $process.ProcessName }
}

function Assert-PortAvailable {
    param([int]$Port, [string]$Label)
    $owner = Get-PortOwner -Port $Port
    if ($null -ne $owner) {
        Fail-Step "$Label port $Port is already in use by PID $($owner.ProcessId) ($($owner.ProcessName))."
    }
}

function Start-BackgroundCommand {
    param(
        [string]$FilePath,
        [string[]]$ArgumentList,
        [string]$WorkingDirectory
    )

    return Start-Process -FilePath $FilePath -ArgumentList $ArgumentList -WorkingDirectory $WorkingDirectory -WindowStyle Hidden -PassThru
}
```

- [ ] **Step 3: Add HTTP and Docker readiness helpers**

```powershell
function Wait-HttpOk {
    param(
        [string]$Url,
        [int]$TimeoutSeconds = 60,
        [int]$IntervalSeconds = 2
    )

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        try {
            $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 5
            if ($response.StatusCode -ge 200 -and $response.StatusCode -lt 300) {
                return
            }
        } catch {
        }
        Start-Sleep -Seconds $IntervalSeconds
    }

    Fail-Step "Timed out waiting for HTTP readiness at $Url."
}

function Ensure-DockerServicesRunning {
    param([string]$ProjectRoot)
    Write-Step "Ensuring Docker services are running..."
    docker compose -f (Join-Path $ProjectRoot "docker/docker-compose.yaml") up -d | Out-Host
}

function Assert-EnvValuePresent {
    param([string]$EnvFilePath, [string]$Key)
    if (-not (Test-Path $EnvFilePath)) {
        Fail-Step "Missing environment file at $EnvFilePath."
    }

    $pattern = "^\s*$([regex]::Escape($Key))\s*=\s*.+$"
    $match = Select-String -Path $EnvFilePath -Pattern $pattern -CaseSensitive
    if ($null -eq $match) {
        Fail-Step "Missing non-empty $Key in $EnvFilePath."
    }
}
```

- [ ] **Step 4: Run a syntax check by dot-sourcing the file**

Run: `powershell -ExecutionPolicy Bypass -Command ". 'E:\agent\my agent\scripts\common.ps1'; Get-Command Write-Step, Assert-PortAvailable, Wait-HttpOk | Select-Object Name"`

Expected: output lists the helper function names without PowerShell parse errors.

### Task 2: Add First-Time Initialization Script

**Files:**
- Modify: `E:\agent\my agent\.gitignore`
- Create: `E:\agent\my agent\scripts\init-dev.ps1`
- Create at runtime: `E:\agent\my agent\.codex\dev-state.json`

- [ ] **Step 1: Write the initialization script skeleton and setup checks**

```powershell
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
```

- [ ] **Step 2: Add dependency installation and infrastructure startup**

```powershell
Write-Step "Syncing backend dependencies..."
uv sync | Out-Host

Write-Step "Installing frontend dependencies..."
Push-Location (Join-Path $ProjectRoot "frontend")
try {
    corepack pnpm install | Out-Host
} finally {
    Pop-Location
}

Ensure-DockerServicesRunning -ProjectRoot $ProjectRoot

Write-Step "Waiting for infrastructure services..."
Wait-HttpOk -Url "http://127.0.0.1:9200"
Wait-HttpOk -Url "http://127.0.0.1:6333"
Wait-HttpOk -Url "http://127.0.0.1:8081"
```

- [ ] **Step 3: Add metadata bootstrap and state-file writing**

```powershell
Write-Step "Building metadata knowledge..."
Push-Location $ProjectRoot
try {
    uv run python -m app.scripts.build_meta_knowledge -c conf/meta_config.yaml | Out-Host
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

Write-Step "Initialization complete. State written to $StatePath."
```

- [ ] **Step 4: Verify the script creates the state file**

Run: `powershell -ExecutionPolicy Bypass -File "E:\agent\my agent\scripts\init-dev.ps1"`

Expected: the script completes, metadata build runs, and `.codex/dev-state.json` exists with JSON content.

### Task 3: Add a Dedicated Backend Health Endpoint

**Files:**
- Modify: `E:\agent\my agent\main.py`

- [ ] **Step 1: Add the failing health behavior expectation**

Use this target behavior while editing:

```python
@app.get("/healthz")
async def healthz():
    return {"status": "ok"}
```

Before implementation, verify it is absent:

Run: `powershell -ExecutionPolicy Bypass -Command "& 'E:\agent\my agent\.venv\Scripts\python.exe' -c \"import main; print(hasattr(main.app, 'routes'))\""`

Expected: import succeeds, but no `/healthz` route is defined yet.

- [ ] **Step 2: Implement the minimal health route**

```python
import uuid

from fastapi import FastAPI, Request

from app.api.lifespan import lifespan
from app.api.routers.query_router import query_router
from app.core.context import request_id_ctx_var

app = FastAPI(lifespan=lifespan)
app.include_router(query_router)


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}


@app.middleware("http")
async def add_request_id(request: Request, call_next):
    request_id = uuid.uuid4()
    request_id_ctx_var.set(request_id)
    response = await call_next(request)
    return response
```

- [ ] **Step 3: Verify the health route responds**

Run: `powershell -ExecutionPolicy Bypass -Command "$p = Start-Process -FilePath 'E:\agent\my agent\.venv\Scripts\python.exe' -ArgumentList '-m','uvicorn','main:app','--host','127.0.0.1','--port','8011' -WorkingDirectory 'E:\agent\my agent' -WindowStyle Hidden -PassThru; Start-Sleep -Seconds 6; try { (Invoke-WebRequest -Uri 'http://127.0.0.1:8011/healthz' -UseBasicParsing).Content } finally { Stop-Process -Id $p.Id -Force }"` 

Expected: response body contains `{"status":"ok"}`.

### Task 4: Add the Daily Startup Script

**Files:**
- Create: `E:\agent\my agent\scripts\start-dev.ps1`

- [ ] **Step 1: Create startup arguments and initialization-state guard**

```powershell
param(
    [switch]$BackendOnly,
    [switch]$FrontendOnly
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot "common.ps1")

$StatePath = Join-Path $ProjectRoot ".codex/dev-state.json"
if (-not (Test-Path $StatePath)) {
    Fail-Step "Initialization state not found. Run scripts/init-dev.ps1 first."
}
```

- [ ] **Step 2: Add backend and frontend startup behavior**

```powershell
Assert-CommandExists -Name "uv"
Assert-CommandExists -Name "corepack"
Assert-CommandExists -Name "docker"

Ensure-DockerServicesRunning -ProjectRoot $ProjectRoot

if (-not $FrontendOnly) {
    Assert-PortAvailable -Port 8000 -Label "Backend"
    Write-Step "Starting backend on http://127.0.0.1:8000 ..."
    $backend = Start-BackgroundCommand -FilePath "uv" -ArgumentList @("run", "python", "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", "8000", "--reload") -WorkingDirectory $ProjectRoot
    Wait-HttpOk -Url "http://127.0.0.1:8000/healthz" -TimeoutSeconds 60
}

if (-not $BackendOnly) {
    Assert-PortAvailable -Port 5173 -Label "Frontend"
    Write-Step "Starting frontend on http://127.0.0.1:5173 ..."
    $frontend = Start-BackgroundCommand -FilePath "corepack" -ArgumentList @("pnpm", "dev", "--host", "127.0.0.1") -WorkingDirectory (Join-Path $ProjectRoot "frontend")
}
```

- [ ] **Step 3: Print concrete conflict guidance and success URLs**

```powershell
Write-Host ""
Write-Host "Frontend: http://127.0.0.1:5173" -ForegroundColor Green
Write-Host "Backend docs: http://127.0.0.1:8000/docs" -ForegroundColor Green
Write-Host "Backend health: http://127.0.0.1:8000/healthz" -ForegroundColor Green
Write-Host ""
Write-WarnStep "If a port conflict is reported, stop the existing process shown in the error message before re-running this script."
```

- [ ] **Step 4: Verify the state-file guard fails when expected**

Run: `powershell -ExecutionPolicy Bypass -Command "$root='E:\agent\my agent'; $state=Join-Path $root '.codex/dev-state.json'; $tmp=Join-Path $root '.codex/dev-state.json.bak'; Move-Item $state $tmp; try { & powershell -ExecutionPolicy Bypass -File (Join-Path $root 'scripts/start-dev.ps1') } finally { Move-Item $tmp $state -Force }"`

Expected: the script exits with a clear error telling the developer to run `scripts/init-dev.ps1` first.

- [ ] **Step 5: Verify backend-only startup works**

Run: `powershell -ExecutionPolicy Bypass -File "E:\agent\my agent\scripts\start-dev.ps1" -BackendOnly`

Expected: backend starts, `http://127.0.0.1:8000/healthz` returns 200, and the script prints the backend URLs.

### Task 5: Update Documentation for the New Workflow

**Files:**
- Modify: `E:\agent\my agent\README.md`
- Modify: `E:\agent\my agent\frontend\README.md`

- [ ] **Step 1: Rewrite the main README flow into first-time init plus daily startup**

Use this structure in `README.md`:

```markdown
### 7. 首次初始化

```bash
powershell -ExecutionPolicy Bypass -File scripts/init-dev.ps1
```

这个脚本会：

- 安装后端依赖
- 安装前端依赖
- 启动 Docker 基础服务
- 构建元数据知识库

### 8. 日常启动

```bash
powershell -ExecutionPolicy Bypass -File scripts/start-dev.ps1
```

可选模式：

```bash
powershell -ExecutionPolicy Bypass -File scripts/start-dev.ps1 -BackendOnly
powershell -ExecutionPolicy Bypass -File scripts/start-dev.ps1 -FrontendOnly
```
```

- [ ] **Step 2: Update the frontend README to match `corepack pnpm`**

```markdown
## 启动

```bash
cd frontend
corepack pnpm install
corepack pnpm dev
```

如果本机没有全局 `pnpm`，优先使用 `corepack pnpm`。
```

- [ ] **Step 3: Verify the documentation matches the implemented commands**

Run: `rg -n "fastapi dev|pnpm dev|init-dev.ps1|start-dev.ps1|healthz" "E:\agent\my agent\README.md" "E:\agent\my agent\frontend\README.md"`

Expected: the docs reference `init-dev.ps1`, `start-dev.ps1`, `corepack pnpm`, and `/healthz`, and no longer present `fastapi dev` as the default startup path.

### Task 6: Final End-to-End Verification

**Files:**
- Verify runtime behavior across:
  - `E:\agent\my agent\scripts\common.ps1`
  - `E:\agent\my agent\scripts\init-dev.ps1`
  - `E:\agent\my agent\scripts\start-dev.ps1`
  - `E:\agent\my agent\main.py`
  - `E:\agent\my agent\README.md`
  - `E:\agent\my agent\frontend\README.md`

- [ ] **Step 1: Run frontend build as a regression check**

Run: `corepack pnpm build`

Working directory: `E:\agent\my agent\frontend`

Expected: Vite production build succeeds.

- [ ] **Step 2: Run backend import verification**

Run: `uv run python -c "import main; print('import-ok')"`

Working directory: `E:\agent\my agent`

Expected: output contains `import-ok`.

- [ ] **Step 3: Run end-to-end startup verification**

Run: `powershell -ExecutionPolicy Bypass -File "E:\agent\my agent\scripts\start-dev.ps1"`

Expected:

- backend starts without `UnicodeEncodeError`
- frontend starts without requiring a globally installed `pnpm`
- backend health responds on `/healthz`
- startup output makes any environment conflict explicit

## Self-Review

- Spec coverage:
  - initialization flow -> Tasks 1 and 2
  - daily startup flow -> Task 4
  - explicit conflict handling -> Tasks 1, 4, and 6
  - docs alignment -> Task 5
  - backend readiness strategy -> Task 3
- Placeholder scan:
  - no `TODO`, `TBD`, or “implement later” placeholders remain
- Type consistency:
  - helper names are consistent across `common.ps1`, `init-dev.ps1`, and `start-dev.ps1`
