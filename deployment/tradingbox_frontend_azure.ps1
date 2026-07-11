param(
  [string]$ResourceGroup = "tradingbox-rg",
  [string]$Plan = "tradingbox-plan",
  [string]$FrontendApp = "tradingbox-web-satya",
  [string]$ApiBaseUrl = "https://tradingbox-api-satya.azurewebsites.net",
  [string]$NodeRuntime = "NODE:22-lts"
)

$ErrorActionPreference = "Stop"

$DeploymentRoot = $PSScriptRoot
$ProjectRoot = Split-Path -Parent $DeploymentRoot
$FrontendRoot = Join-Path $ProjectRoot "frontend"

Set-Location -LiteralPath $DeploymentRoot

Push-Location -LiteralPath $FrontendRoot
try {
  $PreviousApiBaseUrl = $env:API_BASE_URL
  $env:API_BASE_URL = $ApiBaseUrl

  if (-not (Test-Path -LiteralPath "node_modules\next")) {
    npm ci
  }

  npm run build
}
finally {
  if ($null -eq $PreviousApiBaseUrl) {
    Remove-Item Env:\API_BASE_URL -ErrorAction SilentlyContinue
  }
  else {
    $env:API_BASE_URL = $PreviousApiBaseUrl
  }

  Pop-Location
}

Remove-Item -Recurse -Force .\deploy-frontend -ErrorAction SilentlyContinue
New-Item -ItemType Directory .\deploy-frontend | Out-Null

Copy-Item -Path "$FrontendRoot\.next\standalone\*" -Destination .\deploy-frontend -Recurse -Force

New-Item -ItemType Directory .\deploy-frontend\.next -Force | Out-Null
Copy-Item -Path "$FrontendRoot\.next\static" -Destination .\deploy-frontend\.next -Recurse -Force

if (Test-Path -LiteralPath "$FrontendRoot\public") {
  Copy-Item -Path "$FrontendRoot\public" -Destination .\deploy-frontend -Recurse -Force
}

Remove-Item -Force .\frontend.zip -ErrorAction SilentlyContinue
tar.exe -a -cf .\frontend.zip -C .\deploy-frontend .
tar.exe -tf .\frontend.zip | Select-Object -First 20

$existingApp = az webapp show --resource-group $ResourceGroup --name $FrontendApp --query name -o tsv 2>$null
if (-not $existingApp) {
  az webapp create `
    --resource-group $ResourceGroup `
    --plan $Plan `
    --name $FrontendApp `
    --runtime $NodeRuntime
}

az webapp config appsettings set --resource-group $ResourceGroup --name $FrontendApp --settings `
  SCM_DO_BUILD_DURING_DEPLOYMENT=false `
  ENABLE_ORYX_BUILD=false `
  API_BASE_URL=$ApiBaseUrl `
  HOSTNAME=0.0.0.0 `
  WEBSITES_PORT=8080

az webapp config set --resource-group $ResourceGroup --name $FrontendApp `
  --startup-file "node server.js"

$deploySucceeded = $false
for ($attempt = 1; $attempt -le 3; $attempt++) {
  Write-Host "Deploying frontend zip, attempt $attempt of 3..."
  az webapp deploy --resource-group $ResourceGroup --name $FrontendApp --src-path .\frontend.zip --type zip --clean true --restart false

  if ($LASTEXITCODE -eq 0) {
    $deploySucceeded = $true
    break
  }

  Write-Warning "Frontend deployment attempt $attempt failed with exit code $LASTEXITCODE."
  if ($attempt -lt 3) {
    Write-Host "Restarting app before retry..."
    az webapp restart --resource-group $ResourceGroup --name $FrontendApp
    Start-Sleep -Seconds (20 * $attempt)
  }
}

if (-not $deploySucceeded) {
  Write-Error "Frontend deployment failed. Check https://$FrontendApp.scm.azurewebsites.net/api/deployments/latest for Kudu details."
  exit 1
}

az webapp restart --resource-group $ResourceGroup --name $FrontendApp
Write-Host "Frontend deployed. Test: https://$FrontendApp.azurewebsites.net"
