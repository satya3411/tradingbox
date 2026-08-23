"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";

import SymbolSearchInput from "../components/SymbolSearchInput";
import { readJsonResponse } from "../utils/http";

type ElliottWave = {
  name: string;
  type: string;
  start: number | null;
  end: number | null;
  move: number | null;
};

type ElliottRecommendation = {
  side: "BUY" | "SELL" | string;
  trigger: number | null;
  target: number | null;
  stop_loss: number | null;
  validity: string;
  condition: string;
};

type AdvancedElliottResponse = {
  symbol: string;
  data_source: string;
  marketfeed: {
    nse_symbol?: string;
    instrument_type?: string;
    current_source?: string;
    current_fallback_reason?: string | null;
    previous_day?: {
      date?: string | null;
      high?: number | null;
      low?: number | null;
      close?: number | null;
      source?: string | null;
    };
    today?: {
      open?: number | null;
      wap?: number | null;
      open_or_wap?: number | null;
      latest_price?: number | null;
      high?: number | null;
      low?: number | null;
      source?: string | null;
    };
  };
  elliott: {
    bias: string;
    range: number | null;
    pivot: number | null;
    weighted_pivot: number | null;
    waves: ElliottWave[];
    recommendations: ElliottRecommendation[];
    active_recommendations: ElliottRecommendation[];
    calculation_note?: string;
  };
};

function formatPrice(value: number | null | undefined) {
  if (typeof value !== "number" || Number.isNaN(value)) {
    return "N/A";
  }

  return value.toFixed(2);
}

function getBiasClassName(bias: string | undefined) {
  const normalized = (bias || "neutral").toLowerCase();

  if (normalized.includes("bull")) {
    return "elliott-bias-bullish";
  }

  if (normalized.includes("bear")) {
    return "elliott-bias-bearish";
  }

  return "elliott-bias-neutral";
}

function getRecommendationClassName(side: string) {
  return side.toUpperCase() === "BUY"
    ? "elliott-recommendation-buy"
    : "elliott-recommendation-sell";
}

export default function AdvancedElliottPage() {
  const [symbol, setSymbol] = useState("NIFTY");
  const [result, setResult] = useState<AdvancedElliottResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);

  const loadElliott = useCallback(async (nextSymbol: string) => {
    const trimmedSymbol = nextSymbol.trim() || "NIFTY";
    setIsLoading(true);
    setError(null);

    try {
      const apiUrl = new URL("/elliott/advanced", window.location.origin);
      apiUrl.searchParams.set("symbol", trimmedSymbol);

      const response = await fetch(apiUrl.toString());
      const payload = await readJsonResponse<AdvancedElliottResponse>(
        response,
        "Unable to calculate Advanced Elliott levels."
      );

      setResult(payload);
      setSymbol(payload.symbol || trimmedSymbol);
    } catch (caughtError) {
      setResult(null);
      setError(
        caughtError instanceof Error
          ? caughtError.message
          : "Unable to calculate Advanced Elliott levels."
      );
    } finally {
      setIsLoading(false);
    }
  }, []);

  async function handleAnalyze(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await loadElliott(symbol);
  }

  useEffect(() => {
    const linkedSymbol = new URLSearchParams(window.location.search).get("symbol");
    if (!linkedSymbol?.trim()) {
      return;
    }

    setSymbol(linkedSymbol.trim().toUpperCase());
    void loadElliott(linkedSymbol);
  }, [loadElliott]);

  const previousDay = result?.marketfeed.previous_day;
  const today = result?.marketfeed.today;
  const elliott = result?.elliott;

  return (
    <main className="page-shell elliott-page">
      <section className="analysis-panel elliott-analysis-panel">
        <div className="header-block">
          <p className="eyebrow">TradingBox</p>
          <h1>Advanced Elliott Wave</h1>
        </div>

        <form className="analysis-form" onSubmit={handleAnalyze}>
          <label htmlFor="elliott-symbol">Stock symbol</label>
          <div className="input-row elliott-input-row">
            <SymbolSearchInput
              id="elliott-symbol"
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

        {result && elliott ? (
          <div className="elliott-results">
            <section className={`elliott-bias-strip ${getBiasClassName(elliott.bias)}`}>
              <div>
                <span>Market Bias</span>
                <strong>{elliott.bias}</strong>
              </div>
              <div>
                <span>Symbol</span>
                <strong>{result.symbol}</strong>
              </div>
              <div>
                <span>Current Price</span>
                <strong>{formatPrice(today?.latest_price)}</strong>
              </div>
            </section>

            <section className="elliott-section">
              <div className="elliott-section-header">
                <div>
                  <h2>Marketfeed Inputs</h2>
                  <p>
                    Current source: {result.marketfeed.current_source || result.data_source}. Previous-day source: {previousDay?.source || "NSE"}.
                  </p>
                </div>
                <span>{result.marketfeed.instrument_type || "market"}</span>
              </div>

              <div className="elliott-metric-grid">
                <div>
                  <span>Previous High</span>
                  <strong>{formatPrice(previousDay?.high)}</strong>
                </div>
                <div>
                  <span>Previous Low</span>
                  <strong>{formatPrice(previousDay?.low)}</strong>
                </div>
                <div>
                  <span>Previous Close</span>
                  <strong>{formatPrice(previousDay?.close)}</strong>
                </div>
                <div>
                  <span>Today Open</span>
                  <strong>{formatPrice(today?.open)}</strong>
                </div>
                <div>
                  <span>WAP</span>
                  <strong>{formatPrice(today?.wap)}</strong>
                </div>
                <div>
                  <span>Range</span>
                  <strong>{formatPrice(elliott.range)}</strong>
                </div>
              </div>
            </section>

            <section className="elliott-section">
              <div className="elliott-section-header">
                <div>
                  <h2>Wave Levels</h2>
                  <p>{elliott.calculation_note}</p>
                </div>
                <span>Pivot {formatPrice(elliott.weighted_pivot)}</span>
              </div>

              <div className="elliott-wave-grid">
                {elliott.waves.map((wave) => (
                  <article className="elliott-wave-card" key={wave.name}>
                    <div>
                      <span>{wave.type}</span>
                      <strong>{wave.name}</strong>
                    </div>
                    <p>
                      {formatPrice(wave.start)} to {formatPrice(wave.end)}
                    </p>
                    <small>Move {formatPrice(wave.move)}</small>
                  </article>
                ))}
              </div>
            </section>

            <section className="elliott-section">
              <div className="elliott-section-header">
                <div>
                  <h2>Recommendations</h2>
                  <p>Active side is highlighted from today's open/WAP versus weighted pivot.</p>
                </div>
                <span>{elliott.bias}</span>
              </div>

              <div className="elliott-recommendation-grid">
                {elliott.recommendations.map((item, index) => (
                  <article
                    className={`elliott-recommendation ${getRecommendationClassName(
                      item.side
                    )}`}
                    key={`${item.side}-${item.trigger}-${index}`}
                  >
                    <div className="elliott-recommendation-title">
                      <strong>{item.side}</strong>
                      <span>{item.validity}</span>
                    </div>
                    <dl>
                      <div>
                        <dt>Trigger</dt>
                        <dd>{formatPrice(item.trigger)}</dd>
                      </div>
                      <div>
                        <dt>Target</dt>
                        <dd>{formatPrice(item.target)}</dd>
                      </div>
                      <div>
                        <dt>Stop loss</dt>
                        <dd>{formatPrice(item.stop_loss)}</dd>
                      </div>
                    </dl>
                    <p>{item.condition}</p>
                  </article>
                ))}
              </div>
            </section>
          </div>
        ) : null}
      </section>
    </main>
  );
}
