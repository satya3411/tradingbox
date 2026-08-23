param(
  [string]$ApiBaseUrl = "http://127.0.0.1:8090",
  [int]$Port = 3000,
  [switch]$StopExisting
)

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path

Set-Location -LiteralPath $projectRoot
$env:NODE_OPTIONS="--use-system-ca"
$env:API_BASE_URL=$ApiBaseUrl

$portConnections = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($portConnections) {
  $processIds = @($portConnections.OwningProcess | Sort-Object -Unique)

  if (-not $StopExisting) {
    Write-Host "Frontend is already running on http://127.0.0.1:$Port"
    Write-Host "Use '.\start_frontend_local.ps1 -StopExisting' if you want to restart it."
    exit 0
  }

  foreach ($processId in $processIds) {
    Write-Host "Stopping process $processId using port $Port..."
    Stop-Process -Id $processId -Force
  }

  Start-Sleep -Seconds 2
}

Write-Host "Using API_BASE_URL=$env:API_BASE_URL"
Write-Host "Starting frontend on http://127.0.0.1:$Port"

npm --prefix frontend install
npm --prefix frontend run dev