$rg="tradingbox-rg"
$plan="tradingbox-plan"
$apiApp="tradingbox-api-satya"

az appservice plan create --name $plan --resource-group $rg --location centralindia --is-linux --sku B1

az webapp create --resource-group $rg --plan $plan --name $apiApp --runtime "PYTHON:3.14"

az webapp config set --resource-group $rg --name $apiApp `
  --startup-file "bash startup.sh"

az webapp config appsettings set --resource-group $rg --name $apiApp --settings `
  SCM_DO_BUILD_DURING_DEPLOYMENT=true `
  AI_PROVIDER=gemini `
  GEMINI_MODEL=gemini-2.5-flash
