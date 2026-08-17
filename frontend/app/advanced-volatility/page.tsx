"use client";

import { FormEvent, useState } from "react";

import SymbolSearchInput from "../components/SymbolSearchInput";
import { readJsonResponse } from "../utils/http";

type CloseDay = {
  label: string;
  date?: string | null;
  close: number | null;
};

type VolatilitySide = {
  trigger: number | null;
  targets: (number | null)[];
  stop_loss: number | null;
};

type AdvancedVolatilityResponse = {
  symbol: string;
  data_source: string;
  context: {
    closing_days: CloseDay[];
    today: {
      source?: string | null;
      open?: number | null;
      ltp?: number | null;
      open_or_wap?: number | null;
      open_ltp?: number | null;
      fallback_reason?: string | null;
    };
  };
  volatility: {
    today_open_ltp: number | null;
    return_series?: (number | null)[];
    daily_volatility: number | null;
    daily_volatility_percent: number | null;
    annual_volatility: number | null;
    annual_volatility_percent: number | null;
    volatility_move: number | null;
    buy: VolatilitySide;
    sell: VolatilitySide;
    calculation_note?: string;
  };
};

function formatPrice(value: number | null | undefined) {
  if (typeof value !== "number" || Number.isNaN(value)) {
    return "N/A";
  }

  return value.toFixed(2);
}

function formatVolatility(value: number | null | undefined) {
  if (typeof value !== "number" || Number.isNaN(value)) {
    return "N/A";
  }

  return value.toFixed(4);
}

function TradePlan({ side, plan }: { side: "BUY" | "SELL"; plan: VolatilitySide }) {
  const className = side === "BUY" ? "volatility-plan-buy" : "volatility-plan-sell";

  return (
    <article className={`volatility-plan ${className}`}>
      <div className="volatility-plan-title">
        <span>{side === "BUY" ? "Buy At/Above" : "Sell At/Below"}</span>
        <strong>{formatPrice(plan.trigger)}</strong>
      </div>

      <div className="volatility-target-list">
        {plan.targets.map((target, index) => (
          <div key={`${side}-${index}`}>
            <span>Target {index + 1}</span>
            <strong>{formatPrice(target)}</strong>
          </div>
        ))}
      </div>

      <div className="volatility-stop-row">
        <span>Stoploss</span>
        <strong>{formatPrice(plan.stop_loss)}</strong>
      </div>
    </article>
  );
}

export default function AdvancedVolatilityPage() {
  const [symbol, setSymbol] = useState("NIFTY");
  const [result, setResult] = useState<AdvancedVolatilityResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);

  async function handleAnalyze(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const trimmedSymbol = symbol.trim() || "NIFTY";
    setIsLoading(true);
    setError(null);

    try {
      const apiUrl = new URL("/volatility/advanced", window.location.origin);
      apiUrl.searchParams.set("symbol", trimmedSymbol);

      const response = await fetch(apiUrl.toString());
      const payload = await readJsonResponse<AdvancedVolatilityResponse>(
        response,
        "Unable to calculate Advanced Volatility levels."
      );

      setResult(payload);
      setSymbol(payload.symbol || trimmedSymbol);
    } catch (caughtError) {
      setResult(null);
      setError(
        caughtError instanceof Error
          ? caughtError.message
          : "Unable to calculate Advanced Volatility levels."
      );
    } finally {
      setIsLoading(false);
    }
  }

  const volatility = result?.volatility;
  const today = result?.context.today;

  return (
    <main className="page-shell volatility-page">
      <section className="analysis-panel volatility-analysis-panel">
        <div className="header-block">
          <p className="eyebrow">TradingBox</p>
          <h1>Advanced Volatility</h1>
        </div>

        <form className="analysis-form" onSubmit={handleAnalyze}>
          <label htmlFor="volatility-symbol">Stock symbol</label>
          <div className="input-row volatility-input-row">
            <SymbolSearchInput
              id="volatility-symbol"
              name="symbol"
              value={symbol}
              onChange={setSymbol}
              placeholder="NIFTY, RELIANCE.NS, TCS.NS"
            />
            <button type="submit" disabled={isLoading}>
              {isLoading ? "Analyzing..." : "Analyze"}
            </button>
          </div>
        </form>

        {error ? <p className="error-message">{error}</p> : null}

        {result && volatility ? (
          <div className="volatility-results">
            <section className="volatility-summary-strip">
              <div>
                <span>Symbol</span>
                <strong>{result.symbol}</strong>
              </div>
              <div>
                <span>Today Open/LTP</span>
                <strong>{formatPrice(volatility.today_open_ltp)}</strong>
              </div>
              <div>
                <span>Daily Volatility</span>
                <strong>{formatVolatility(volatility.daily_volatility)}</strong>
              </div>
              <div>
                <span>Annual Volatility</span>
                <strong>{formatVolatility(volatility.annual_volatility)}</strong>
              </div>
            </section>

            <section className="volatility-section">
              <div className="volatility-section-header">
                <div>
                  <h2>Input Data</h2>
                  <p>
                    Day 1 previous close, Day 2-Day 5 older closes, plus today open/LTP. Source:{" "}
                    {today?.source || result.data_source}.
                  </p>
                </div>
                <span>Move {formatPrice(volatility.volatility_move)}</span>
              </div>

              <div className="volatility-close-grid">
                {result.context.closing_days.map((day) => (
                  <div key={day.label}>
                    <span>{day.label}</span>
                    <strong>{formatPrice(day.close)}</strong>
                    <small>{day.date || "Latest available"}</small>
                  </div>
                ))}
                <div>
                  <span>Today Open/LTP</span>
                  <strong>{formatPrice(today?.open_ltp)}</strong>
                  <small>{today?.source || result.data_source}</small>
                </div>
              </div>
            </section>

            <section className="volatility-section">
              <div className="volatility-section-header">
                <div>
                  <h2>Trade Levels</h2>
                  <p>{volatility.calculation_note}</p>
                </div>
                <span>Intraday</span>
              </div>

              <div className="volatility-plan-grid">
                <TradePlan side="BUY" plan={volatility.buy} />
                <TradePlan side="SELL" plan={volatility.sell} />
              </div>
            </section>
          </div>
        ) : null}
      </section>
    </main>
  );
}
