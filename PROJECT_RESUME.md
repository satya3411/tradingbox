# TradingBox Project Resume

Last updated: 2026-07-12

## Purpose

TradingBox is a stock signal analyzer with:

- FastAPI backend for market data, NSE option-chain OI, indicators, basic signals, and AI analysis.
- Next.js frontend for entering a stock symbol, viewing a candlestick chart, and showing signal results.
- Azure App Service deployment notes for API and frontend.

## Current Apps

### Web API

- Local URL: `http://127.0.0.1:8090`
- Swagger docs: `http://127.0.0.1:8090/docs`
- Azure app name: `tradingbox-api-satya`
- Azure URL: `https://tradingbox-api-satya.azurewebsites.net`
- Main file: `app/main.py`
- Runtime: FastAPI + Uvicorn

### Web App

- Local URL: `http://localhost:3000`
- Azure app name: `tradingbox-web-satya`
- Main page: `frontend/app/page.tsx`
- Chart component: `frontend/app/components/CandlestickChart.tsx`
- Runtime: Next.js 15 + React 19

## Project Structure For New Developers

Use this section first when opening the project. The app has three main parts:

- `app/` is the FastAPI backend.
- `frontend/` is the Next.js web app.
- `deployment/` contains Azure deployment scripts and generated deployment packages.

Generated folders and logs such as `.next/`, `node_modules/`, `deploy-api/`, `deploy-frontend/`, `api-logs*/`, and `*.zip` are not the source of truth.

### Repository Map

```text
TradingBox/
  app/                         FastAPI backend source
    database.py                SQLite connection helper and UserCredits table creation
    main.py                    Creates the FastAPI app, registers routers, exposes /health
    models/
      schema.py                Pydantic response/request models
    routes/
      indicators.py            /indicators endpoint
      market.py                /market/data, /market/news, /market/options, /market_news
      search.py                /search_stock endpoint
      signal.py                /signal, /signal/basic, /signal/all, /signal/trade, /signal/ai-trade
    services/
      data_service.py          yfinance OHLCV/news, NSE option-chain, Finnhub news
      indicator_service.py     EMA, RSI, MACD, crossover, configurable indicators
      ai_service.py            Rule-based signals, trade setups, Gemini/OpenAI analysis
      credit_service.py        User credit usage tracking and daily midnight reset
      symbol_service.py        Static Indian-market symbol search list

  frontend/                    Next.js frontend source
    app/
      layout.tsx               Root layout and shared shell
      page.tsx                 Home route, renders Stock Analyzer
      stock-analyzer/page.tsx  Stock Analyzer route
      market-behaviour/page.tsx Multi-timeframe signal page
      news/page.tsx            yfinance stock news page
      market-news/page.tsx     Finnhub market news page
      components/
        CreditsDashboard.tsx   Header credit usage widget and purchase button
        SignalAnalyzer.tsx     Main stock analysis UI and API calls
        CandlestickChart.tsx   TradingView lightweight chart, overlays, markers
        SymbolSearchInput.tsx  Reusable autocomplete input
      context/
        CreditsContext.tsx     Fetches/stores daily credit usage and purchase state
      utils/
        http.ts                Safe JSON response parser for API/proxy errors
    next.config.mjs            Next standalone config and backend rewrites
    package.json               Frontend scripts/dependencies

  deployment/                  Azure deployment scripts and generated zip folders
    tradingbox_api.ps1         Builds/deploys FastAPI API App Service
    tradingbox_frontend_azure.ps1 Builds/deploys standalone Next.js App Service
    startup.sh                 Legacy/diagnostic API startup helper
    api.zip                    Generated API deploy package
    frontend.zip               Generated frontend deploy package

  requirements.txt             Backend Python dependencies
  start.ps1                    Local backend startup helper
  start_frontend_local.ps1     Local frontend startup helper
  PROJECT_RESUME.md            This onboarding/resume document
```

### How The Pieces Fit Together

1. The browser opens the Next.js app from `frontend/`.
2. Frontend components call relative URLs such as `/signal`, `/indicators`, and `/market_news`.
3. `frontend/next.config.mjs` rewrites those relative URLs to the FastAPI backend.
4. FastAPI route files in `app/routes/` validate query parameters and call service functions.
5. Service files in `app/services/` contain the real logic:
   - market data fetching
   - indicator calculation
   - option-chain/OI calculations
   - signal generation
   - AI prompt/response handling
6. Responses return to the frontend as JSON and are rendered in the Stock Analyzer, chart, news, and market behaviour pages.

### Development Rules Of Thumb

- Keep route files thin. Put business logic in `app/services/`.
- Keep shared response shapes in `app/models/schema.py` when they need validation or reuse.
- Do not hardcode Azure API URLs inside React components. Use relative frontend paths and let `next.config.mjs` rewrites handle the backend target.
- In production frontend builds, `API_BASE_URL` must be set so rewrites point to `https://tradingbox-api-satya.azurewebsites.net` instead of local development.
- Backend market-data DataFrames use lowercase OHLCV columns: `open`, `high`, `low`, `close`, `volume`.
- User credits are stored in the SQLite `UserCredits` table with `user_id`, `credits_used`, and `last_reset`.
- Credits reset at midnight in `CREDITS_RESET_TIMEZONE`, default `Asia/Kolkata`; set `CREDITS_DB_PATH` to control the SQLite file location.
- Credit reset compares the `last_reset` date with today's date. If it is not today, `credits_used` is reset to `0`.
- Reset runs through a startup/scheduled background task and a request middleware fallback for the first request after midnight.
- The first 10 credits per user per day are free. After that, `charge_user(user_id, amount)` is called as a payment gateway placeholder at ₹1 per extra credit.
- User login/default session fetches credits with `GET /credits`.
- When a user clicks Analyze, the frontend first calls `POST /use-credit`.
- `/use-credit` returns `status: "Credit used (free)"` for free daily usage or `status: "Credit used (₹1 charged)"` after the free limit.
- After credit use succeeds, the frontend calls the analyzer endpoint and updates the credit dashboard.
- Backend analyzer endpoints still support `consume_credit=true` for direct API usage, but the frontend uses the explicit `/use-credit` flow to avoid double-charging.
- yfinance remains only for OHLCV and yfinance stock news. Option-chain/OI data should use NSE APIs or another option-chain provider.
- Finnhub market news is separate from yfinance stock news. Do not merge those two flows.
- Treat `api-logs*/`, `.next/`, `node_modules/`, `deployment/deploy-*`, and zip files as generated artifacts.

## Backend Endpoints

| Endpoint | Purpose |
| --- | --- |
| `GET /` | Redirects to `/docs` |
| `GET /health` | Returns `{ "status": "ok" }` |
| `GET /search_stock?query=reliance` | Searches static ticker/company list and returns matching Yahoo Finance symbols |
| `GET /indicators?symbol=NIFTY&rsi_length=14&macd_fast=12&macd_slow=26` | Computes configurable indicators, preferring `pandas-ta` when available and falling back to `ta` |
| `GET /market/sample` | Returns sample market snapshot |
| `GET /market/data?symbol=NIFTY&interval=15m&period=5d` | Fetches real OHLCV candles from Yahoo Finance |
| `GET /market/news?symbol=NIFTY` | Fetches latest Yahoo Finance news articles from `ticker.news` |
| `GET /market_news?category=general&ticker=NIFTY` | Fetches latest market headlines from Finnhub, India-prioritized and optionally filtered by ticker |
| `GET /market/options?symbol=NIFTY` | Fetches NSE option chain plus OI metrics |
| `GET /credits?user_id=demo-user` | Returns daily credits used, remaining free credits, paid credits, and amount due |
| `POST /use-credit` | Records credits for Market Analyzer or Stock Analyzer; returns `"Credit used (free)"` or `"Credit used (₹1 charged)"` |
| `POST /purchase-credits` | Calls placeholder payment API to purchase a credit pack |
| `GET /signal?symbol=NIFTY` | Runs Stock Analyzer and returns main trading signal |
| `GET /signal/basic?symbol=NIFTY` | Returns older RSI-based basic signal |
| `GET /signal/trade?symbol=NIFTY&option_symbol=NIFTY` | Returns short-term and long-term trade setups with entry, target, stop loss, and strategy suggestion |
| `GET /signal/ai-trade?symbol=NIFTY&option_symbol=NIFTY` | Sends RSI, MACD, PCR, max pain, Fibonacci, and trade setups to Gemini for natural-language trade analysis |
| `GET /signal/all?symbol=NIFTY` | Runs Market Analyzer and returns signals for `5m`, `15m`, and `1h` |
| `GET /signal/ai?symbol=NIFTY` | Returns basic signal plus AI analysis |

## Backend Working Flow

### Market Data

File: `app/services/data_service.py`

- Function: `get_stock_data(symbol, interval, period)`
- Uses `yfinance`.
- Defaults to `NIFTY` and supports Yahoo symbols like `RELIANCE.NS`.
- Alias support:
  - `NIFTY` -> `^NSEI`
  - `NIFTY50` -> `^NSEI`
  - `BANKNIFTY` -> `^NSEBANK`
- Returns a pandas DataFrame with lowercase columns:
  - `open`
  - `high`
  - `low`
  - `close`
  - `volume`
- Drops rows where `open`, `high`, `low`, or `close` is missing so partial/invalid Yahoo candles do not break signal generation.

### Market News

File: `app/services/data_service.py`

- Function: `get_stock_news(symbol, limit=10)`
- Uses `yfinance.Ticker(...).news`.
- Normalizes each article to:
  - `title`
  - `publisher`
  - `link`
  - `providerPublishTime`
- Exposed through:
  - `GET /market/news?symbol=NIFTY`
- Function: `get_finnhub_market_news(category="general", ticker=None)`
- Uses Finnhub's `/api/v1/news` endpoint through `requests`.
- Requires `FINNHUB_API_KEY` in the backend environment.
- Optional ticker filtering checks the Finnhub `related` field first, then headline and summary text.
- Indian market headlines are ranked first using NSE/BSE/Nifty/Sensex/RBI/SEBI keywords and the local Indian stock symbol list.
- Indian stock filters such as `RELIANCE.NS` are normalized to match `RELIANCE`, aliases such as `RIL`, and company-name text.
- Exposed through:
  - `GET /market_news?category=general&ticker=NIFTY`

### Option Chain

File: `app/services/data_service.py`

- Function: `get_option_chain(symbol, expiry=None)`
- Uses NSE option-chain APIs through `requests`.
- `yfinance` is no longer used for option-chain/OI data.
- Uses NSE's current two-step JSON flow:
  - `GET /api/option-chain-contract-info?symbol=NIFTY` to retrieve expiries and strikes
  - `GET /api/option-chain-v3?type=Indices&symbol=NIFTY&expiry=...` for index option chains
  - `GET /api/option-chain-v3?type=Equity&symbol=RELIANCE&expiry=...` for stock option chains
- Keeps the older `option-chain-indices` and `option-chain-equities` routes as fallback only.
- Maintains a warm `requests.Session` with browser-like headers/cookies and retries blocked or empty NSE responses.
- If `expiry` is omitted, uses the first available NSE expiry.
- Accepts NSE expiry format such as `30-Jul-2026` or ISO format such as `2026-07-30`.
- Symbol handling:
  - index aliases such as `NIFTY`, `NIFTY50`, `^NSEI` -> NSE `NIFTY`
  - index aliases such as `BANKNIFTY`, `NIFTYBANK`, `^NSEBANK` -> NSE `BANKNIFTY`
  - equity symbols such as `RELIANCE.NS` -> NSE `RELIANCE`
- Returns:
  - `symbol`
  - `data_source`, currently `NSE`
  - `api_endpoint`
  - `api_params`
  - `nse_symbol`
  - `instrument_type`, either `index` or `equity`
  - `expiry`
  - `expiries`
  - `calls`
  - `puts`
  - `oi_metrics`
- Exposed through:
  - `GET /market/options?symbol=NIFTY`
  - `GET /market/options?symbol=NIFTY&expiry=2026-07-30`
- OI metrics:
  - generated by `calculate_option_oi_metrics(...)`
  - `total_call_oi`
  - `total_put_oi`
  - `pcr` = total put OI divided by total call OI
  - `pcr_sentiment`
  - `market_mood`
  - `strategy_signal`
  - `max_call_oi`
  - `max_put_oi`
  - `max_pain`, defined here as the strike with highest combined call + put OI
  - `combined_oi_by_strike`
  - `intraday_oi_change`
- Market mood rules:
  - helper function `market_mood(pcr)` returns `Bullish`, `Bearish`, or `Neutral`
  - `PCR > 1` -> bullish bias
  - `PCR < 0.7` -> bearish bias
  - `0.7 <= PCR <= 1` -> neutral/consolidation bias
  - highest call-OI strike is treated as resistance
  - highest put-OI strike is treated as support
  - rising call OI at resistance sets `resistance_capped=true`
  - rising put OI at support sets `support_held=true`
  - mood can be `BULLISH`, `BEARISH`, `NEUTRAL`, `RANGE_BOUND`, `BULLISH_CAPPED`, or `BEARISH_SUPPORTED`
- Strategy signal rules:
  - function: `generate_option_strategy_signal(pcr, mood)`
  - Bullish mood suggests long strategies: `Buy Call`, `Bull Call Spread`
  - Bearish mood suggests short strategies: `Buy Put`, `Bear Put Spread`
  - Neutral or range-bound mood suggests range strategies: `Iron Condor`, `Short Straddle`, `Short Strangle`
  - Capped bullish mood prefers defined-risk call spreads
  - Supported bearish mood prefers defined-risk put spreads
- Intraday OI change:
  - compares the current request against the previous option-chain snapshot for the same Yahoo symbol and expiry
  - stored in backend process memory
  - first request returns `has_previous_snapshot=false`
- Note: NSE may reject automated requests if cookies/session headers expire. The service warms a session against `nseindia.com` before calling the option-chain API.

### Stock Search

File: `app/services/symbol_service.py`

- Function: `search_symbols(query, limit=10)`
- Uses a static Indian market symbol list containing common Nifty 50, Sensex, and large-cap companies.
- Matches by:
  - Yahoo Finance ticker symbol
  - company name
  - alias, such as `RIL`, `SBI`, `NIFTY50`, `SENSEX`
- Exposed through:
  - `GET /search_stock?query=reliance`

### Indicators

File: `app/services/indicator_service.py`

- Function: `calculate_indicators(df)`
- Adds:
  - `ema_9`
  - `ema_21`
  - `rsi`
  - `macd`
  - `macd_signal`
  - `signal_line`
- Function: `detect_crossover(df)`
  - Returns `BULLISH`, `BEARISH`, or `NONE`.
- Function: `get_latest_indicators(df)`
  - Returns latest price, RSI, MACD, and simple 20-candle trend.

### Configurable Indicators

File: `app/services/indicator_service.py`

- Function: `calculate_configurable_indicators(df, rsi_length, macd_fast, macd_slow, macd_signal, ema_fast, ema_slow)`
- Prefers `pandas-ta` functions when available:
  - `pandas_ta.rsi`
  - `pandas_ta.ema`
  - `pandas_ta.macd`
- Falls back to the installed `ta` package on Python versions where `pandas-ta` dependencies fail to install.
- Exposed through:
  - `GET /indicators`
- Query params:
  - `symbol`
  - `interval`
  - `period`
  - `rsi_length`
  - `macd_fast`
  - `macd_slow`
  - `macd_signal`
  - `ema_fast`
  - `ema_slow`
  - `limit`
- Returns:
  - `parameters`
  - `latest`
  - `data`

### Signal Logic

File: `app/services/ai_service.py`

- Function: `generate_signal(df)`
- Uses the latest row with a valid `close` price, so a trailing partial candle with missing OHLC does not break AI trade analysis.
- RSI rules:
  - `RSI < 30` -> BUY
  - `RSI > 70` -> SELL
- MACD rules:
  - `MACD > MACD signal` -> BUY
  - otherwise -> SELL
- Signal priority:
  - RSI extreme takes priority.
  - If RSI is neutral, MACD direction decides BUY/SELL.
- Volume confirmation:
  - latest volume above 20-candle volume SMA sets `volume_spike=true`
  - `trend_confirmed=true` when a BUY/SELL signal also has volume confirmation
- Fibonacci:
  - calculates retracement levels from the recent high/low range
  - returns nearest `support` and `resistance`
- BUY target/stop:
  - prefers Fibonacci resistance for target
  - prefers Fibonacci support for stop loss
  - falls back to `target = entry * 1.02` and `stop_loss = entry * 0.99`
- SELL target/stop:
  - prefers Fibonacci support for target
  - prefers Fibonacci resistance for stop loss
  - falls back to `target = entry * 0.98` and `stop_loss = entry * 1.01`

### Trade Signals

File: `app/services/ai_service.py`

- Function: `trade_signal(df, pcr)`
  - returns short-term intraday/swing setup
  - accepts lowercase columns like `close`, `rsi` or uppercase columns like `Close`, `RSI`
  - rules:
    - `RSI < 30` and `PCR > 1` -> `Short-term Buy`
    - `RSI > 70` and `PCR < 0.7` -> `Short-term Sell`
    - otherwise `Short-term Hold`
  - BUY target/stop:
    - `target = entry * 1.05`
    - `stop_loss = entry * 0.97`
    - `strategy_suggestion = Bull Call Spread`
  - SELL target/stop:
    - `target = entry * 0.95`
    - `stop_loss = entry * 1.03`
    - `strategy_suggestion = Bear Put Spread`
  - HOLD setup:
    - `entry`, `target`, and `stop_loss` are `null`
    - `strategy_suggestion = Wait for confirmation`
- Function: `positional_trade_signal(df, pcr)`
  - returns long-term positional setup
  - uses EMA 9 versus EMA 21 plus PCR bias
  - bullish EMA trend and `PCR > 1` -> `Positional Buy`
  - bearish EMA trend and `PCR < 0.7` -> `Positional Sell`
  - otherwise `Positional Hold`
  - BUY target/stop:
    - `target = entry * 1.12`
    - `stop_loss = entry * 0.94`
    - `strategy_suggestion = Bull Call Spread`
  - SELL target/stop:
    - `target = entry * 0.88`
    - `stop_loss = entry * 1.06`
    - `strategy_suggestion = Bear Put Spread`
  - HOLD setup:
    - `entry`, `target`, and `stop_loss` are `null`
    - `strategy_suggestion = Wait for confirmation`
- Function: `generate_trade_signals(short_term_df, long_term_df, pcr)`
  - returns both short-term and long-term setups in one object
- `app/routes/signal.py` enriches both trade setups with NSE option-chain strategy context when available:
  - BUY + bullish OI bias uses the bullish option-chain strategy
  - SELL + bearish OI bias uses the bearish option-chain strategy
  - neutral HOLD can use a neutral/range strategy such as `Iron Condor`
  - otherwise the setup keeps a conservative fallback strategy
- Exposed through:
  - `GET /signal/trade?symbol=NIFTY&option_symbol=NIFTY`
- Query params:
  - `short_interval`, default `15m`
  - `short_period`, default `5d`
  - `long_interval`, default `1d`
  - `long_period`, default `6mo`
  - `option_symbol`
  - `expiry`

### Option Confirmation

File: `app/routes/signal.py`

- `GET /signal` now adds an `option_confirmation` object.
- It fetches option-chain OI metrics through `get_option_chain(...)`.
- Confirmation rules:
  - technical `BUY` is confirmed only when option bias is `Bullish`
  - technical `SELL` is confirmed only when option bias is `Bearish`
  - otherwise `confirmed_signal` is `HOLD`
- Returned confirmation fields include:
  - `available`
  - `confirmed`
  - `indicator_signal`
  - `confirmed_signal`
  - `option_bias`
  - `market_mood`
  - `pcr`
  - `strategies`
  - `suggested_strategy`
  - `max_pain`
  - `reason`
- Optional query params:
  - `option_symbol`, for example `NIFTY`
  - `expiry`
  - `include_options`

### AI Analysis

File: `app/services/ai_service.py`

- Function: `get_ai_analysis(indicators, base_signal)`
- Provider selected by `AI_PROVIDER`.
- Supported values:
  - `gemini`
  - `openai`
- Required env vars:
  - Gemini: `GEMINI_API_KEY`
  - OpenAI: `OPENAI_API_KEY`
- Optional env vars:
  - `GEMINI_MODEL`, default `gemini-2.5-flash`
  - `OPENAI_MODEL`, default `gpt-4o-mini`
- AI response should return:
  - `signal`
  - `confidence`
  - `reasoning`
  - `risk`

### Gemini Trade Analysis

Files:

- `app/services/ai_service.py`
- `app/routes/signal.py`

- Function: `get_gemini_trade_analysis(features, trade_signals)`
- Endpoint:
  - `GET /signal/ai-trade?symbol=NIFTY&option_symbol=NIFTY`
- Requires:
  - `GEMINI_API_KEY`
  - optional `GEMINI_MODEL`, default `gemini-2.5-flash`
- Backend computes and passes these features to Gemini:
  - short-term RSI
  - short-term MACD and MACD signal
  - short-term Fibonacci levels
  - long-term RSI
  - long-term MACD and MACD signal
  - long-term Fibonacci levels
  - PCR
  - max pain
  - option-chain market mood
  - option strategy signal
  - merged sentiment from OI, RSI, MACD, and Fibonacci
  - rule-based short-term and long-term trade setups
- Merged sentiment:
  - produced in `app/routes/signal.py`
  - combines OI bias, RSI state, MACD direction, and Fibonacci support/resistance proximity
  - returns component-level views for `rsi`, `macd`, `fibonacci`, and `oi`
  - returns short-term, long-term, and overall `mood`, `signal`, and score
  - is passed to Gemini as `features.merged_sentiment`
- Gemini is prompted to return JSON with natural-language fields:
  - `market_mood`
  - `suggested_strategy`
  - `short_term`
  - `long_term`
  - `reasoning`
  - `risk`
- `short_term` and `long_term` include:
  - `signal`
  - `type`
  - `entry`
  - `target`
  - `stop_loss`
  - `reasoning`

## Frontend Working Flow

File: `frontend/app/page.tsx`

- User enters a stock symbol.
- User clicks `Analyze`.
- `CreditsContext` loads `/credits`, calls `/use-credit` before analyzer execution, and updates the header credit widget from the credit response.
- Frontend calls:
  - `/signal?symbol={symbol}` for main signal result.
  - `/signal/ai-trade?symbol={symbol}&option_symbol=NIFTY` for Gemini trade analysis.
- Main result displays:
  - Signal
  - Entry price
  - Target
  - Stop loss
  - RSI/MACD indicators
- AI result displays in a separate box:
  - Gemini market mood
  - suggested strategy
  - short-term setup with entry, target, stop loss, strategy suggestion, and reasoning
  - long-term setup with entry, target, stop loss, strategy suggestion, and reasoning
  - overall reasoning
  - risk
- Recommended strategy now also appears in a dedicated strategy card above the chart.
- BUY uses green styling.
- SELL uses red styling.
- HOLD uses warning styling.

File: `frontend/app/components/CandlestickChart.tsx`

- Uses TradingView `lightweight-charts`.
- Loads candles and indicator values from:
  - `/indicators?symbol={symbol}&interval=15m&period=5d`
- Renders:
  - Candlestick base chart
  - Volume histogram overlay on the price pane
  - RSI line pane with 30/70 reference lines
  - MACD line, signal line, and histogram pane
- Provides checkbox controls for:
  - Volume
  - RSI
  - MACD
  - Fibonacci
- Stores selected indicator state in the chart component.
- Reuses cached indicator data when toggles change, so overlays update without another API call.
- Fibonacci draws retracement price lines from the visible high/low range.
- Displays signal markers on the candlestick pane:
  - green `BUY` arrow below candles
  - red `SELL` arrow above candles
- Provides separate checkbox controls for which rules contribute to chart markers:
  - RSI
  - MACD
  - Volume
  - Fibonacci
  - Option chain
- Volume works as confirmation for marker generation rather than creating direction by itself.
- Option chain works as a sentiment confirmation filter:
  - bullish OI keeps BUY markers
  - bearish OI keeps SELL markers
  - neutral or unavailable OI suppresses trade markers while the option-chain rule is enabled
- Displays an OI sentiment badge and overlay strip above the chart after analysis.
- Draws a labelled max-pain price line on the candlestick chart when option-chain data includes `max_pain.strike`.
- Draws labelled trade setup price lines on the chart:
  - Entry
  - Target
  - SL
- Trade setup lines prefer Gemini short-term analysis when available, then fall back to the confirmed technical setup.
- Shows a compact trade-level strip above the chart with Entry, Target, and SL values.
- The Stock Analyzer also shows:
  - `Market Mood` banner using option-chain bias
  - dynamic strategy suggestion, such as `Consider Bull Call Spread`
  - PCR trend sparkline built from successful analysis requests in the current browser session
- Refetches and updates dynamically when the selected symbol, interval, or period changes.

File: `frontend/app/news/page.tsx`

- Menu route: `/news`
- Uses yfinance-backed stock news only.
- User enters a stock symbol.
- Symbol input uses `/search_stock?query={text}` to show matching symbols.
- Frontend calls:
  - `/market/news?symbol={symbol}`
- Displays article title, source, link, and publish time.

File: `frontend/app/market-news/page.tsx`

- Menu route: `/market-news`
- Uses Finnhub-backed market headlines only.
- User selects a market news category.
- User can filter headlines with the same stock autocomplete used by Stock News.
- Indian market headlines are shown first, even when no stock filter is selected.
- Stock filter examples include `NIFTY`, `BANKNIFTY`, and `RELIANCE.NS`.
- Each headline displays a local sentiment tag: `Bullish`, `Bearish`, or `Neutral`.
- Categories:
  - General
  - Forex
  - Crypto
  - Merger & Acquisition
- Frontend calls:
  - `/market_news?category={category}&ticker={ticker}`
- Displays headline, source, related tickers, link, summary, sentiment, and publish time.

File: `frontend/app/market-behaviour/page.tsx`

- Menu route: `/market-behaviour`
- User enters a stock symbol.
- Symbol input uses `/search_stock?query={text}` to show matching symbols.
- Frontend calls:
  - `/signal/all?symbol={symbol}`
- Displays:
  - overall Bullish/Bearish/Neutral behavior
  - 5m, 15m, and 1h cards
  - signal, price, RSI, MACD, trend, and reason per timeframe

File: `frontend/app/components/SymbolSearchInput.tsx`

- Reusable symbol suggestion input.
- Used by:
  - Stock Analyzer
  - News
- Fetches suggestions from:
  - `/search_stock?query={text}&limit=8`

File: `frontend/next.config.mjs`

- Proxies frontend calls to the backend through rewrites:
  - `/signal`
  - `/signal/:path*`
  - `/market/:path*`
- Uses `API_BASE_URL` when deployed.
- Defaults locally to `http://127.0.0.1:8090` during development.
- Production builds require `API_BASE_URL`; otherwise the build fails instead of silently deploying a localhost proxy.

## Local Run Commands

### Backend

Set the AI key first if using `/signal/ai`:

```powershell
cd E:\Development\TradingBox
$env:AI_PROVIDER = "gemini"
$env:GEMINI_API_KEY = "your_new_gemini_key"
.\start.ps1
```

`start.ps1` now forces the working directory and `PYTHONPATH` to `E:\Development\TradingBox`, sets local credit defaults, and refuses to start if the selected port is already in use. Local TradingBox now defaults to port `8090` so it does not collide with other local APIs.

```powershell
.\start.ps1 -StopExisting
```

If port `8090` is occupied, run the API on another port:

```powershell
.\start.ps1 -Port 8091
```

Backend will run at:

```text
http://127.0.0.1:8090
```

### Frontend

```powershell
cd E:\Development\TradingBox
$env:NODE_OPTIONS = "--use-system-ca"
.\start_frontend_local.ps1
```

If the API is running on another local port, pass it to the frontend:

```powershell
.\start_frontend_local.ps1 -ApiBaseUrl "http://127.0.0.1:8091"
```

Frontend will run at:

```text
http://localhost:3000
```

## Azure Deployment

Deployment files are in:

```text
E:\Development\TradingBox\deployment
```

### Deploy API

```powershell
cd E:\Development\TradingBox\deployment
.\tradingbox_api.ps1
```

Before deploying, set secrets in the same PowerShell session. The deploy script reads these and writes them to Azure App Service app settings:

```powershell
$env:GEMINI_API_KEY = "your_new_gemini_key"
$env:FINNHUB_API_KEY = "your_finnhub_key"
$env:AI_PROVIDER = "gemini"
$env:GEMINI_MODEL = "gemini-2.5-flash"
.\tradingbox_api.ps1
```

To rebuild and inspect the API zip without deploying:

```powershell
.\tradingbox_api.ps1 -BuildOnly
```

This packages:

- `app/`
- `requirements.txt`
- `deployment/startup.sh`

The active Azure API startup command should be:

```text
bash /home/site/wwwroot/startup.sh
```

Use Python 3.12 for the API App Service. Python 3.14 caused unreliable Oryx dependency builds for the pandas/yfinance stack and startup logs like `ModuleNotFoundError: No module named 'app'` when the deployment content was not fully built/extracted.

The deploy script sets:

```text
PYTHON|3.12
SCM_DO_BUILD_DURING_DEPLOYMENT=true
ENABLE_ORYX_BUILD=true
WEBSITES_PORT=8000
PORT=8000
PYTHONPATH=/home/site/wwwroot
AI_PROVIDER
GEMINI_MODEL
GEMINI_API_KEY when present in PowerShell
OPENAI_API_KEY when present in PowerShell
FINNHUB_API_KEY when present in PowerShell
CREDITS_DB_PATH=/home/data/tradingbox.db
CREDITS_RESET_TIMEZONE=Asia/Kolkata
FREE_DAILY_CREDITS=10
CREDIT_PRICE_INR=1
DEFAULT_CREDIT_USER_ID=demo-user
```

It deploys to:

```text
https://tradingbox-api-satya.azurewebsites.net
```

### Deploy Frontend

The frontend deploy script builds Next.js locally with `output: "standalone"`, packages `server.js`, `.next`, and the minimal `node_modules`, then starts Azure with `node server.js`. This avoids Azure startup failures like `Cannot find module '/home/site/wwwroot/node_modules/next/dist/bin/next'`.

```powershell
cd E:\Development\TradingBox\deployment
.\tradingbox_frontend_azure.ps1
```

### Azure Env Vars

Set these on the API App Service:

```text
AI_PROVIDER=gemini
GEMINI_MODEL=gemini-2.5-flash
GEMINI_API_KEY=your_new_gemini_key
```

Set this on the frontend App Service:

```text
API_BASE_URL=https://tradingbox-api-satya.azurewebsites.net
```

## Dependencies

Backend:

```text
fastapi
uvicorn
yfinance
pandas
numpy
ta
requests
```

Frontend:

```text
next
react
react-dom
lightweight-charts
typescript
```

## Resume Checklist

1. Start backend with `.\start.ps1`.
2. Visit `http://127.0.0.1:8090/health`.
3. Test `http://127.0.0.1:8090/market/data?symbol=NIFTY&interval=15m&period=5d`.
4. Test `http://127.0.0.1:8090/signal?symbol=NIFTY`.
5. Start frontend with `npm --prefix frontend run dev`.
6. Open `http://localhost:3000`.
7. Enter `NIFTY` and click `Analyze`.
8. Confirm chart, signal box, entry, target, stop loss, and AI box render.

## Important Notes

- Do not commit real API keys.
- A Gemini key was previously exposed in chat/logs. Rotate that key before using the project seriously.
- If Azure API logs show `No module named 'app'`, check that the App Service is on `PYTHON|3.12`, the startup command is `bash /home/site/wwwroot/startup.sh`, and the deployment zip contains `app/main.py`, `requirements.txt`, and `startup.sh` at the zip root.
- If frontend dependency install fails because of certificate issues, run:

```powershell
$env:NODE_OPTIONS = "--use-system-ca"
```
