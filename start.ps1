$python = "C:\Users\satya\AppData\Local\Python\pythoncore-3.14-64\python.exe"

if (-not $env:AI_PROVIDER) {
  $env:AI_PROVIDER = "gemini"
}

if (-not $env:FINNHUB_API_KEY) {
  Write-Warning "FINNHUB_API_KEY is not set. /market_news will fail until you set it."
}

if ($env:AI_PROVIDER -eq "gemini" -and -not $env:GEMINI_API_KEY) {
  Write-Warning "GEMINI_API_KEY is not set. /signal/ai will fail until you set it."
}

if ($env:AI_PROVIDER -eq "openai" -and -not $env:OPENAI_API_KEY) {
  Write-Warning "OPENAI_API_KEY is not set. /signal/ai will fail until you set it."
}

& $python -m pip install -r requirements.txt
& $python -m uvicorn app.main:app --reload
