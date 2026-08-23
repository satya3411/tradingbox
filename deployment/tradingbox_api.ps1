param(
  [string]$ResourceGroup = "tradingbox-rg",
  [string]$ApiApp = "tradingbox-api-satya",
  [string]$PythonVersion = "3.12",
  [switch]$BuildOnly
)

$ErrorActionPreference = "Stop"

$DeploymentRoot = $PSScriptRoot
$ProjectRoot = Split-Path -Parent $DeploymentRoot

Set-Location -LiteralPath $DeploymentRoot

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

Import-LocalEnvFile -Path (Join-Path $ProjectRoot ".env")

function Wait-ApiDeployment {
  param(
    [string]$ResourceGroup,
    [string]$ApiApp,
    [int]$TimeoutSeconds = 900
  )

  $deadline = (Get-Date).AddSeconds($TimeoutSeconds)

  while ((Get-Date) -lt $deadline) {
    $latestJson = az webapp log deployment list `
      --resource-group $ResourceGroup `
      --name $ApiApp `
      --query "[0].{id:id,status:status,complete:complete,progress:progress,status_text:status_text,end_time:end_time}" `
      -o json

    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($latestJson)) {
      Start-Sleep -Seconds 15
      continue
    }

    $latest = $latestJson | ConvertFrom-Json
    Write-Host "Latest deployment $($latest.id): status=$($latest.status), complete=$($latest.complete), progress=$($latest.progress)"

    if ($latest.status -eq 4 -and $latest.complete -eq $true) {
      return $true
    }

    if ($latest.status -eq 3) {
      return $false
    }

    Start-Sleep -Seconds 20
  }

  return $false
}

Remove-Item -Recurse -Force .\deploy-api -ErrorAction SilentlyContinue
New-Item -ItemType Directory .\deploy-api | Out-Null

$StartupSource = Join-Path $ProjectRoot "startup.sh"
if (-not (Test-Path -LiteralPath $StartupSource)) {
  $StartupSource = Join-Path $DeploymentRoot "startup.sh"
}

Copy-Item -Path @("$ProjectRoot\app", "$ProjectRoot\requirements.txt", $StartupSource) -Destination .\deploy-api -Recurse
Get-ChildItem -Path .\deploy-api -Recurse -Directory -Filter __pycache__ |
  Remove-Item -Recurse -Force

$StartupPath = Join-Path (Resolve-Path .\deploy-api) "startup.sh"
$StartupContent = [System.IO.File]::ReadAllText($StartupPath)
$Utf8NoBom = [System.Text.UTF8Encoding]::new($false)
[System.IO.File]::WriteAllText($StartupPath, ($StartupContent -replace "`r`n", "`n"), $Utf8NoBom)

Remove-Item -Force .\api.zip -ErrorAction SilentlyContinue
tar.exe -a -cf .\api.zip -C .\deploy-api app requirements.txt startup.sh
$zipEntries = tar.exe -tf .\api.zip
$zipEntries | Select-Object -First 30

$requiredEntries = @(
  "app/main.py",
  "app/database.py",
  "app/routes/credits.py",
  "app/routes/signal.py",
  "app/services/credit_service.py",
  "requirements.txt",
  "startup.sh"
)

foreach ($requiredEntry in $requiredEntries) {
  if ($zipEntries -notcontains $requiredEntry) {
    Write-Error "API package is missing required file: $requiredEntry"
    exit 1
  }
}

Write-Host "API package validated: .\api.zip"

if ($BuildOnly) {
  Write-Host "BuildOnly enabled. Skipping Azure deployment."
  return
}

$aiProvider = if ($env:AI_PROVIDER) { $env:AI_PROVIDER } else { "gemini" }
$geminiModel = if ($env:GEMINI_MODEL) { $env:GEMINI_MODEL } else { "gemini-2.5-flash" }
$creditsDbPath = if ($env:CREDITS_DB_PATH) { $env:CREDITS_DB_PATH } else { "/home/data/tradingbox.db" }
$creditsResetTimezone = if ($env:CREDITS_RESET_TIMEZONE) { $env:CREDITS_RESET_TIMEZONE } else { "Asia/Kolkata" }
$freeDailyCredits = if ($env:FREE_DAILY_CREDITS) { $env:FREE_DAILY_CREDITS } else { "10" }
$creditPriceInr = if ($env:CREDIT_PRICE_INR) { $env:CREDIT_PRICE_INR } else { "1" }
$defaultCreditUserId = if ($env:DEFAULT_CREDIT_USER_ID) { $env:DEFAULT_CREDIT_USER_ID } else { "demo-user" }
$jwtAlgorithm = if ($env:JWT_ALGORITHM) { $env:JWT_ALGORITHM } else { "HS256" }
$accessTokenExpireMinutes = if ($env:ACCESS_TOKEN_EXPIRE_MINUTES) { $env:ACCESS_TOKEN_EXPIRE_MINUTES } else { "30" }
$secretKey = if ($env:SECRET_KEY -and $env:SECRET_KEY -notlike "your_*") { $env:SECRET_KEY } else { "" }

if (-not $secretKey) {
  Write-Error "SECRET_KEY is required for JWT login. Set SECRET_KEY in .env or in this PowerShell session before deploying the API."
  exit 1
}

$appSettings = @(
  "SCM_DO_BUILD_DURING_DEPLOYMENT=true",
  "ENABLE_ORYX_BUILD=true",
  "WEBSITES_PORT=8000",
  "PORT=8000",
  "PYTHONPATH=/home/site/wwwroot",
  "AI_PROVIDER=$aiProvider",
  "GEMINI_MODEL=$geminiModel",
  "CREDITS_DB_PATH=$creditsDbPath",
  "CREDITS_RESET_TIMEZONE=$creditsResetTimezone",
  "FREE_DAILY_CREDITS=$freeDailyCredits",
  "CREDIT_PRICE_INR=$creditPriceInr",
  "DEFAULT_CREDIT_USER_ID=$defaultCreditUserId",
  "SECRET_KEY=$secretKey",
  "JWT_ALGORITHM=$jwtAlgorithm",
  "ACCESS_TOKEN_EXPIRE_MINUTES=$accessTokenExpireMinutes"
)

if ($env:GEMINI_API_KEY) {
  $appSettings += "GEMINI_API_KEY=$($env:GEMINI_API_KEY)"
}
else {
  Write-Warning "GEMINI_API_KEY is not set in this PowerShell session. Set it before deploy if Gemini AI should work."
}

if ($env:OPENAI_API_KEY) {
  $appSettings += "OPENAI_API_KEY=$($env:OPENAI_API_KEY)"
}

if ($env:FINNHUB_API_KEY) {
  $appSettings += "FINNHUB_API_KEY=$($env:FINNHUB_API_KEY)"
}
else {
  Write-Warning "FINNHUB_API_KEY is not set in this PowerShell session. Set it before deploy if Finnhub market news should work."
}

az webapp config set --resource-group $ResourceGroup --name $ApiApp `
  --linux-fx-version "PYTHON|$PythonVersion"

az webapp config appsettings set --resource-group $ResourceGroup --name $ApiApp --settings $appSettings

$StartupCommand = "python -m uvicorn app.main:app --host 0.0.0.0 --port 8000"

az webapp config set --resource-group $ResourceGroup --name $ApiApp `
  --startup-file $StartupCommand

$deploySucceeded = $false
for ($attempt = 1; $attempt -le 3; $attempt++) {
  Write-Host "Deploying API zip, attempt $attempt of 3..."
  az webapp deploy --resource-group $ResourceGroup --name $ApiApp --src-path (Resolve-Path .\api.zip) --type zip --clean true --restart false

  if ($LASTEXITCODE -eq 0) {
    $deploySucceeded = $true
    break
  }

  Write-Warning "API deployment attempt $attempt failed with exit code $LASTEXITCODE."
  Write-Host "Checking Kudu deployment status because Azure may continue building after a 502..."
  if (Wait-ApiDeployment -ResourceGroup $ResourceGroup -ApiApp $ApiApp) {
    $deploySucceeded = $true
    break
  }

  if ($attempt -lt 3) {
    Write-Host "Retrying deployment after Kudu status check..."
    Start-Sleep -Seconds (20 * $attempt)
  }
}

if (-not $deploySucceeded) {
  Write-Error "API deployment failed. Check https://$ApiApp.scm.azurewebsites.net/api/deployments/latest for Kudu details."
  exit 1
}

az webapp restart --resource-group $ResourceGroup --name $ApiApp
Write-Host "API deployed. Test: https://$ApiApp.azurewebsites.net/health"
