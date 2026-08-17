param(
  [string]$ApiBaseUrl = "http://127.0.0.1:8090"
)

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path

Set-Location -LiteralPath $projectRoot
$env:NODE_OPTIONS="--use-system-ca"
$env:API_BASE_URL=$ApiBaseUrl

Write-Host "Using API_BASE_URL=$env:API_BASE_URL"

npm --prefix frontend install
npm --prefix frontend run dev
