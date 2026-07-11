param(
  [string]$ResourceGroup = "tradingbox-rg",
  [string]$ApiApp = "tradingbox-api-satya",
  [string]$PythonVersion = "3.12"
)

$ErrorActionPreference = "Stop"

$DeploymentRoot = $PSScriptRoot
$ProjectRoot = Split-Path -Parent $DeploymentRoot

Set-Location -LiteralPath $DeploymentRoot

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
Copy-Item -Path "$ProjectRoot\app", "$ProjectRoot\requirements.txt", "$DeploymentRoot\startup.sh" -Destination .\deploy-api -Recurse
Get-ChildItem -Path .\deploy-api -Recurse -Directory -Filter __pycache__ |
  Remove-Item -Recurse -Force

$StartupPath = Join-Path (Resolve-Path .\deploy-api) "startup.sh"
$StartupContent = [System.IO.File]::ReadAllText($StartupPath)
$Utf8NoBom = [System.Text.UTF8Encoding]::new($false)
[System.IO.File]::WriteAllText($StartupPath, ($StartupContent -replace "`r`n", "`n"), $Utf8NoBom)

Remove-Item -Force .\api.zip -ErrorAction SilentlyContinue
tar.exe -a -cf .\api.zip -C .\deploy-api app requirements.txt startup.sh
tar.exe -tf .\api.zip | Select-Object -First 20

az webapp config set --resource-group $ResourceGroup --name $ApiApp `
  --linux-fx-version "PYTHON|$PythonVersion"

az webapp config appsettings set --resource-group $ResourceGroup --name $ApiApp --settings `
  SCM_DO_BUILD_DURING_DEPLOYMENT=true `
  ENABLE_ORYX_BUILD=true `
  WEBSITES_PORT=8000 `
  PORT=8000 `
  PYTHONPATH=/home/site/wwwroot

az webapp config set --resource-group $ResourceGroup --name $ApiApp `
  --startup-file "bash /home/site/wwwroot/startup.sh"

$deploySucceeded = $false
for ($attempt = 1; $attempt -le 3; $attempt++) {
  Write-Host "Deploying API zip, attempt $attempt of 3..."
  az webapp deploy --resource-group $ResourceGroup --name $ApiApp --src-path .\api.zip --type zip --clean true --restart false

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
