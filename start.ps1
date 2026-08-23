param(
  [int]$Port = 8090,
  [switch]$StopExisting,
  [switch]$SkipInstall,
  [switch]$CheckOnly,
  [switch]$Install
)

$basePython = "C:\Users\satya\AppData\Local\Python\pythoncore-3.14-64\python.exe"
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$venvPython = Join-Path $projectRoot ".venv\Scripts\python.exe"

function Import-LocalEnvFile {
  param([string]$Path)

  if (-not (Test-Path -LiteralPath $Path)) {
    return
  }

  foreach ($rawLine in Get-Content -LiteralPath $Path) {
    $line = $rawLine.Trim()

    if (-not $line -or $line.StartsWith("#")) {
      continue
    }

    if ($line.StartsWith("export ")) {
      $line = $line.Substring(7).Trim()
    }

    $separatorIndex = $line.IndexOf("=")
    if ($separatorIndex -le 0) {
      continue
    }

    $name = $line.Substring(0, $separatorIndex).Trim()
    $value = $line.Substring($separatorIndex + 1).Trim()

    if (($value.StartsWith('"') -and $value.EndsWith('"')) -or ($value.StartsWith("'") -and $value.EndsWith("'"))) {
      $value = $value.Substring(1, $value.Length - 2)
    }

    if (-not [Environment]::GetEnvironmentVariable($name, "Process")) {
      Set-Item -Path "Env:$name" -Value $value
    }
  }
}

function Set-DefaultEnv {
  param(
    [string]$Name,
    [string]$Value
  )

  $existingValue = [Environment]::GetEnvironmentVariable($Name, "Process")
  if (-not $existingValue -or $existingValue -like "your_*" -or $existingValue -like "YOUR_*") {
    Set-Item -Path "Env:$Name" -Value $Value
  }
}

function Get-EnvStatus {
  param([string]$Name)

  $value = [Environment]::GetEnvironmentVariable($Name, "Process")

  if ($value -and $value -notlike "your_*" -and $value -notlike "YOUR_*") {
    return "set"
  }

  return "missing"
}

Set-Location -LiteralPath $projectRoot

Import-LocalEnvFile -Path (Join-Path $projectRoot ".env")

$env:PYTHONPATH = $projectRoot
$env:PORT = "$Port"
$env:WEBSITES_PORT = "$Port"

Set-DefaultEnv -Name "AI_PROVIDER" -Value "gemini"
Set-DefaultEnv -Name "GEMINI_MODEL" -Value "gemini-2.5-flash"
Set-DefaultEnv -Name "OPENAI_MODEL" -Value "gpt-4o-mini"
Set-DefaultEnv -Name "CREDITS_DB_PATH" -Value (Join-Path $projectRoot "tradingbox.db")
Set-DefaultEnv -Name "CREDITS_RESET_TIMEZONE" -Value "Asia/Kolkata"
Set-DefaultEnv -Name "FREE_DAILY_CREDITS" -Value "10"
Set-DefaultEnv -Name "CREDIT_PRICE_INR" -Value "1"
Set-DefaultEnv -Name "DEFAULT_CREDIT_USER_ID" -Value "demo-user"
Set-DefaultEnv -Name "JWT_ALGORITHM" -Value "HS256"
Set-DefaultEnv -Name "ACCESS_TOKEN_EXPIRE_MINUTES" -Value "30"
Set-DefaultEnv -Name "SECRET_KEY" -Value "tradingbox-local-dev-secret-change-before-production"

Write-Host "TradingBox API local environment"
Write-Host "  Project root: $projectRoot"
Write-Host "  Port: $Port"
Write-Host "  AI_PROVIDER: $env:AI_PROVIDER"
Write-Host "  GEMINI_MODEL: $env:GEMINI_MODEL"
Write-Host "  OPENAI_MODEL: $env:OPENAI_MODEL"
Write-Host "  FINNHUB_API_KEY: $(Get-EnvStatus -Name 'FINNHUB_API_KEY')"
Write-Host "  GEMINI_API_KEY: $(Get-EnvStatus -Name 'GEMINI_API_KEY')"
Write-Host "  OPENAI_API_KEY: $(Get-EnvStatus -Name 'OPENAI_API_KEY')"
Write-Host "  MSTOCK_API_KEY: $(Get-EnvStatus -Name 'MSTOCK_API_KEY')"
Write-Host "  GMAIL_SENDER_EMAIL: $(Get-EnvStatus -Name 'GMAIL_SENDER_EMAIL')"
Write-Host "  GMAIL_CLIENT_ID: $(Get-EnvStatus -Name 'GMAIL_CLIENT_ID')"
Write-Host "  GMAIL_CLIENT_SECRET: $(Get-EnvStatus -Name 'GMAIL_CLIENT_SECRET')"
Write-Host "  GMAIL_REFRESH_TOKEN: $(Get-EnvStatus -Name 'GMAIL_REFRESH_TOKEN')"
Write-Host "  MSTOCK_ACCESS_TOKEN optional fallback: $(Get-EnvStatus -Name 'MSTOCK_ACCESS_TOKEN')"
Write-Host "  CREDITS_DB_PATH: $env:CREDITS_DB_PATH"
Write-Host "  DATABASE_URL: $(Get-EnvStatus -Name 'DATABASE_URL')"
Write-Host "  PAYTM_MERCHANT_KEY: $(Get-EnvStatus -Name 'PAYTM_MERCHANT_KEY')"
Write-Host "  SECRET_KEY: $(Get-EnvStatus -Name 'SECRET_KEY')"
Write-Host "  JWT_ALGORITHM: $env:JWT_ALGORITHM"
Write-Host "  ACCESS_TOKEN_EXPIRE_MINUTES: $env:ACCESS_TOKEN_EXPIRE_MINUTES"
Write-Host ""


if ((Get-EnvStatus -Name "FINNHUB_API_KEY") -eq "missing") {
  Write-Warning "FINNHUB_API_KEY is not set. /market_news will fail until you set it."
}

if ($env:AI_PROVIDER -eq "gemini" -and (Get-EnvStatus -Name "GEMINI_API_KEY") -eq "missing") {
  Write-Warning "GEMINI_API_KEY is not set. /signal/ai will fail until you set it."
}

if ($env:AI_PROVIDER -eq "openai" -and (Get-EnvStatus -Name "OPENAI_API_KEY") -eq "missing") {
  Write-Warning "OPENAI_API_KEY is not set. /signal/ai will fail until you set it."
}


if ((Get-EnvStatus -Name "MSTOCK_API_KEY") -eq "missing") {
  Write-Warning "Broker login requires MSTOCK_API_KEY. User id, password, and TOTP are entered on Profile > Broker Settings."
}
if ((Get-EnvStatus -Name "GMAIL_SENDER_EMAIL") -eq "missing" -or (Get-EnvStatus -Name "GMAIL_CLIENT_ID") -eq "missing" -or (Get-EnvStatus -Name "GMAIL_CLIENT_SECRET") -eq "missing" -or (Get-EnvStatus -Name "GMAIL_REFRESH_TOKEN") -eq "missing") {
  Write-Warning "Gmail OAuth settings are not fully set. /sendmail will fail until GMAIL_SENDER_EMAIL, GMAIL_CLIENT_ID, GMAIL_CLIENT_SECRET, and GMAIL_REFRESH_TOKEN are configured."
}

if ((Get-EnvStatus -Name "PAYTM_MERCHANT_KEY") -eq "missing") {
  Write-Warning "PAYTM_MERCHANT_KEY is not set. Verified Paytm callbacks will not add paid credits."
}

if ((Get-EnvStatus -Name "SECRET_KEY") -eq "missing") {
  Write-Warning "SECRET_KEY is not set. Auth token creation will fail until you set it."
}

if ($CheckOnly) {
  Write-Host "Environment check complete. Remove -CheckOnly to start the API."
  exit 0
}

$portConnections = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($portConnections) {
  $processIds = @($portConnections.OwningProcess | Sort-Object -Unique)

  if (-not $StopExisting) {
    try {
      $openApi = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/openapi.json" -TimeoutSec 3
      if ($openApi.info.title -eq "TradingBox API") {
        Write-Host "TradingBox API is already running on http://127.0.0.1:$Port"
        Write-Host "Docs: http://127.0.0.1:$Port/docs"
        Write-Host "Use '.\start.ps1 -StopExisting' if you want to restart it."
        exit 0
      }
    }
    catch {
      # Port is occupied, but it did not respond as this API.
    }

    Write-Error "Port $Port is already in use by PID(s): $($processIds -join ', '). Run '.\start.ps1 -StopExisting' to stop them, or use '.\start.ps1 -Port 8091'."
    exit 1
  }

  foreach ($processId in $processIds) {
    Write-Host "Stopping process $processId using port $Port..."
    Stop-Process -Id $processId -Force
  }

  Start-Sleep -Seconds 2
}

if (-not (Test-Path -LiteralPath $basePython)) {
  Write-Error "Python was not found at $basePython. Update the `$basePython path in start.ps1."
  exit 1
}

if ($Install) {
  if (-not (Test-Path -LiteralPath $venvPython)) {
    Write-Host "Creating local virtual environment at .venv..."
    & $basePython -m venv (Join-Path $projectRoot ".venv")
    if ($LASTEXITCODE -ne 0) {
      exit $LASTEXITCODE
    }
  }

  $python = $venvPython
}
elseif (Test-Path -LiteralPath $venvPython) {
  $python = $venvPython
}
else {
  $python = $basePython
}

if ($Install -and -not $SkipInstall) {
  & $python -m pip install -r requirements.txt
  if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
  }
}
elseif (-not $Install) {
  Write-Host "Skipping dependency install. Run '.\start.ps1 -Install' only when dependencies need setup."
}

& $python -m uvicorn app.main:app --host 127.0.0.1 --port $Port --reload

