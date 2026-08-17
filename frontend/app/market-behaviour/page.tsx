"use client";

import { FormEvent, useMemo, useState } from "react";

import SymbolSearchInput from "../components/SymbolSearchInput";
import { type CreditInfo, useCredits } from "../context/CreditsContext";
import { readJsonResponse } from "../utils/http";

type TimeframeSignal = {
  symbol: string;
  interval: string;
  period: string;
  latest_price: number | null;
  rsi: number | null;
  macd: number | null;
  trend: string;
  signal: string;
  reason: string;
};

type MarketBehaviourResponse = {
  symbol: string;
  period: string;
  supported_timeframes: string[];
  timeframes: Record<string, TimeframeSignal>;
  credit_usage?: CreditInfo;
};

function formatNumber(value: number | null | undefined) {
  if (typeof value !== "number") {
    return "N/A";
  }

  return value.toFixed(2);
}

function getBehaviourLabel(signals: TimeframeSignal[]) {
  const buyCount = signals.filter((item) => item.signal === "BUY").length;
  const sellCount = signals.filter((item) => item.signal === "SELL").length;

  if (buyCount > sellCount) {
    return "Bullish";
  }

  if (sellCount > buyCount) {
    return "Bearish";
  }

  return "Neutral";
}

export default function MarketBehaviourPage() {
  const { isUsingCredit, updateFromCreditUsage, useCredit } = useCredits();
  const [symbol, setSymbol] = useState("NIFTY");
  const [result, setResult] = useState<MarketBehaviourResponse | null>(null);
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(false);

  const timeframeSignals = useMemo(() => {
    if (!result) {
      return [];
    }

    return result.supported_timeframes
      .map((timeframe) => result.timeframes[timeframe])
      .filter(Boolean);
  }, [result]);

  const behaviour = getBehaviourLabel(timeframeSignals);

  async function analyzeBehaviour(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const trimmedSymbol = symbol.trim();
    if (!trimmedSymbol) {
      setError("Enter a stock symbol.");
      setResult(null);
      return;
    }

    setIsLoading(true);
    setError("");

    try {
      await useCredit("market_analyzer");

      const apiUrl = new URL("/signal/all", window.location.origin);
      apiUrl.searchParams.set("symbol", trimmedSymbol);

      const response = await fetch(apiUrl.toString());
      const payload = await readJsonResponse<MarketBehaviourResponse>(
        response,
        "Unable to analyze market behaviour."
      );

      setResult(payload);
      updateFromCreditUsage(payload.credit_usage);
    } catch (caughtError) {
      const message =
        caughtError instanceof Error
          ? caughtError.message
          : "Unable to analyze market behaviour.";
      setError(message);
      setResult(null);
    } finally {
      setIsLoading(false);
    }
  }

  return (
    <main className="page-shell">
      <section className="analysis-panel" aria-labelledby="behaviour-title">
        <div className="header-block">
          <p className="eyebrow">TradingBox</p>
          <h1 id="behaviour-title">Market Behaviour</h1>
        </div>

        <form className="analysis-form" onSubmit={analyzeBehaviour}>
          <label htmlFor="behaviour-symbol">Stock symbol</label>
          <div className="input-row">
            <SymbolSearchInput
              id="behaviour-symbol"
              name="symbol"
              value={symbol}
              onChange={setSymbol}
              placeholder="NIFTY"
            />
            <button type="submit" disabled={isLoading || isUsingCredit}>
              {isLoading || isUsingCredit ? "Analyzing" : "Analyze"}
            </button>
          </div>
        </form>

        {error ? <p className="error-message">{error}</p> : null}

        {result ? (
          <>
            <section className="behaviour-summary" aria-label="Behaviour summary">
              <div>
                <span className="metric-label">Overall behaviour</span>
                <strong
                  className={`signal signal-${behaviour === "Bullish" ? "buy" : behaviour === "Bearish" ? "sell" : "hold"}`}
                >
                  {behaviour}
                </strong>
              </div>
              <div>
                <span className="metric-label">Symbol</span>
                <strong>{result.symbol}</strong>
              </div>
              <div>
                <span className="metric-label">Period</span>
                <strong>{result.period}</strong>
              </div>
            </section>

            <section className="behaviour-grid" aria-label="Timeframe behaviour">
              {timeframeSignals.map((item) => (
                <article className="behaviour-card" key={item.interval}>
                  <div className="behaviour-card-header">
                    <div>
                      <span className="metric-label">Timeframe</span>
                      <h2>{item.interval}</h2>
                    </div>
                    <strong className={`signal signal-${item.signal.toLowerCase()}`}>
                      {item.signal}
                    </strong>
                  </div>
                  <dl className="behaviour-stats">
                    <div>
                      <dt>Price</dt>
                      <dd>{formatNumber(item.latest_price)}</dd>
                    </div>
                    <div>
                      <dt>RSI</dt>
                      <dd>{formatNumber(item.rsi)}</dd>
                    </div>
                    <div>
                      <dt>MACD</dt>
                      <dd>{formatNumber(item.macd)}</dd>
                    </div>
                    <div>
                      <dt>Trend</dt>
                      <dd>{item.trend}</dd>
                    </div>
                  </dl>
                  <p>{item.reason}</p>
                </article>
              ))}
            </section>
          </>
        ) : null}
      </section>
    </main>
  );
}
