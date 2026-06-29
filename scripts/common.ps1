Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $false

function Write-Step {
    param([string]$Message)
    Write-Host "[shopkeeper-agent] $Message" -ForegroundColor Cyan
}

function Write-WarnStep {
    param([string]$Message)
    Write-Host "[shopkeeper-agent] $Message" -ForegroundColor Yellow
}

function Write-SuccessStep {
    param([string]$Message)
    Write-Host "[shopkeeper-agent] $Message" -ForegroundColor Green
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

function Get-PortOwner {
    param([int]$Port)

    $connection = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($null -eq $connection) {
        return $null
    }

    $process = Get-Process -Id $connection.OwningProcess -ErrorAction SilentlyContinue
    if ($null -eq $process) {
        return @{
            Port = $Port
            ProcessId = $connection.OwningProcess
            ProcessName = "unknown"
        }
    }

    return @{
        Port = $Port
        ProcessId = $process.Id
        ProcessName = $process.ProcessName
    }
}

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

function Assert-PortAvailable {
    param(
        [int]$Port,
        [string]$Label
    )

    $owner = Get-PortOwner -Port $Port
    if ($null -ne $owner) {
        Fail-Step "$Label port $Port is already in use by PID $($owner.ProcessId) ($($owner.ProcessName)). Stop that process and retry."
    }
}

function Wait-TcpPort {
    param(
        [string]$HostName,
        [int]$Port,
        [int]$TimeoutSeconds = 60,
        [int]$IntervalMilliseconds = 1000
    )

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        $client = $null
        try {
            $client = [System.Net.Sockets.TcpClient]::new()
            $async = $client.BeginConnect($HostName, $Port, $null, $null)
            $connected = $async.AsyncWaitHandle.WaitOne($IntervalMilliseconds, $false)
            if ($connected -and $client.Connected) {
                $client.EndConnect($async)
                return
            }
        } catch {
        } finally {
            if ($null -ne $client) {
                $client.Dispose()
            }
        }

        Start-Sleep -Milliseconds $IntervalMilliseconds
    }

    Fail-Step "Timed out waiting for TCP readiness at $HostName`:$Port."
}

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
    & docker compose -f (Join-Path $ProjectRoot "docker/docker-compose.yaml") up -d
    if ($LASTEXITCODE -ne 0) {
        Fail-Step "docker compose failed while starting infrastructure services."
    }
}

function Assert-EnvValuePresent {
    param(
        [string]$EnvFilePath,
        [string]$Key
    )

    if (-not (Test-Path $EnvFilePath)) {
        Fail-Step "Missing environment file at $EnvFilePath."
    }

    $pattern = "^\s*$([regex]::Escape($Key))\s*=\s*.+$"
    $match = Select-String -Path $EnvFilePath -Pattern $pattern -CaseSensitive
    if ($null -eq $match) {
        Fail-Step "Missing non-empty $Key in $EnvFilePath."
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
