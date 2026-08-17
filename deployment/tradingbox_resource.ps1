$rg="tradingbox-rg"
$plan="tradingbox-plan"
$apiApp="tradingbox-api-satya"
$pythonRuntime="PYTHON:3.12"
$aiProvider = if ($env:AI_PROVIDER) { $env:AI_PROVIDER } else { "gemini" }
$geminiModel = if ($env:GEMINI_MODEL) { $env:GEMINI_MODEL } else { "gemini-2.5-flash" }
$creditsDbPath = if ($env:CREDITS_DB_PATH) { $env:CREDITS_DB_PATH } else { "/home/data/tradingbox.db" }
$creditsResetTimezone = if ($env:CREDITS_RESET_TIMEZONE) { $env:CREDITS_RESET_TIMEZONE } else { "Asia/Kolkata" }
$freeDailyCredits = if ($env:FREE_DAILY_CREDITS) { $env:FREE_DAILY_CREDITS } else { "10" }
$creditPriceInr = if ($env:CREDIT_PRICE_INR) { $env:CREDIT_PRICE_INR } else { "1" }
$defaultCreditUserId = if ($env:DEFAULT_CREDIT_USER_ID) { $env:DEFAULT_CREDIT_USER_ID } else { "demo-user" }

az appservice plan create --name $plan --resource-group $rg --location centralindia --is-linux --sku B1

az webapp create --resource-group $rg --plan $plan --name $apiApp --runtime $pythonRuntime

az webapp config set --resource-group $rg --name $apiApp `
  --linux-fx-version "PYTHON|3.12"

$startupCommand = "python -m uvicorn app.main:app --host 0.0.0.0 --port 8000"

az webapp config set --resource-group $rg --name $apiApp `
  --startup-file $startupCommand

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
  "DEFAULT_CREDIT_USER_ID=$defaultCreditUserId"
)

if ($env:GEMINI_API_KEY) {
  $appSettings += "GEMINI_API_KEY=$($env:GEMINI_API_KEY)"
}

if ($env:OPENAI_API_KEY) {
  $appSettings += "OPENAI_API_KEY=$($env:OPENAI_API_KEY)"
}

if ($env:FINNHUB_API_KEY) {
  $appSettings += "FINNHUB_API_KEY=$($env:FINNHUB_API_KEY)"
}

az webapp config appsettings set --resource-group $rg --name $apiApp --settings $appSettings
