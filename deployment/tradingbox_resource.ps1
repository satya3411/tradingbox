$rg="tradingbox-rg"
$plan="tradingbox-plan"
$apiApp="tradingbox-api-satya"
$pythonRuntime="PYTHON:3.12"

az appservice plan create --name $plan --resource-group $rg --location centralindia --is-linux --sku B1

az webapp create --resource-group $rg --plan $plan --name $apiApp --runtime $pythonRuntime

az webapp config set --resource-group $rg --name $apiApp `
  --linux-fx-version "PYTHON|3.12"

az webapp config set --resource-group $rg --name $apiApp `
  --startup-file "bash /home/site/wwwroot/startup.sh"

az webapp config appsettings set --resource-group $rg --name $apiApp --settings `
  SCM_DO_BUILD_DURING_DEPLOYMENT=true `
  ENABLE_ORYX_BUILD=true `
  WEBSITES_PORT=8000 `
  PORT=8000 `
  PYTHONPATH=/home/site/wwwroot `
  AI_PROVIDER=gemini `
  GEMINI_MODEL=gemini-2.5-flash
