param(
  [string]$ApiBaseUrl = "https://tradingbox-api-satya.azurewebsites.net"
)

$ErrorActionPreference = "Stop"

$DeploymentRoot = $PSScriptRoot
$FrontendDeployScript = Join-Path $DeploymentRoot "tradingbox_frontend_azure.ps1"
$PackagePath = Join-Path $DeploymentRoot "frontend.zip"

if (-not (Test-Path -LiteralPath $FrontendDeployScript)) {
  throw "Frontend deployment script not found: $FrontendDeployScript"
}

& $FrontendDeployScript -ApiBaseUrl $ApiBaseUrl -BuildOnly

if ($LASTEXITCODE -ne 0) {
  exit $LASTEXITCODE
}

if (-not (Test-Path -LiteralPath $PackagePath)) {
  throw "Frontend package was not created: $PackagePath"
}

Write-Host "Frontend build-only package created successfully."
Write-Host "Upload this zip manually to Azure: $PackagePath"