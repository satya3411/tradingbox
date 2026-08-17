param(
  [string]$ResourceGroup = "tradingbox-rg",
  [string]$ApiApp = "tradingbox-api-satya",
  [string]$PythonVersion = "3.14"
)

$ErrorActionPreference = "Stop"

$StartupCommand = "python -m uvicorn app.main:app --host 0.0.0.0 --port 8000"

az webapp config set `
  --resource-group $ResourceGroup `
  --name $ApiApp `
  --linux-fx-version "PYTHON|$PythonVersion" `
  --startup-file $StartupCommand

az webapp config appsettings set `
  --resource-group $ResourceGroup `
  --name $ApiApp `
  --settings `
    WEBSITES_PORT=8000 `
    PORT=8000 `
    PYTHONPATH=/home/site/wwwroot `
    SCM_DO_BUILD_DURING_DEPLOYMENT=true `
    ENABLE_ORYX_BUILD=true

az webapp restart `
  --resource-group $ResourceGroup `
  --name $ApiApp

Write-Host "API startup repaired. Runtime: PYTHON|$PythonVersion"
Write-Host "Startup command: $StartupCommand"
Write-Host "Test: https://$ApiApp.azurewebsites.net/health"
