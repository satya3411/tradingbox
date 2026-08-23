"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import PracticeCandlestickChart, {
  type ChartPattern,
  type PracticeCandle
} from "../components/PracticeCandlestickChart";
import { readJsonResponse } from "../utils/http";

type TradeSide = "BUY" | "SELL";

type MockTradeFill = {
  id: string;
  symbol: string;
  side: TradeSide;
  quantity: number;
  fill_price: number;
  notional: number;
  status: string;
  message: string;
  created_at: string;
};

type PracticeTrade = MockTradeFill & {
  exit_price?: number;
  closed_at?: string;
};

type NiftyDemoResponse = {
  symbol: string;
  mode: string;
  interval_seconds: number;
  generated_at: string;
  tick: {
    symbol: string;
    ltp: number;
    change: number;
    change_pct: number;
    volume: number;
    timestamp: string;
  };
  candles: PracticeCandle[];
  patterns: ChartPattern[];
};

function formatPrice(value: number | null | undefined) {
  if (typeof value !== "number" || Number.isNaN(value)) {
    return "N/A";
  }

  return value.toLocaleString(undefined, {
    maximumFractionDigits: 2,
    minimumFractionDigits: 2
  });
}

function formatMoney(value: number) {
  const sign = value > 0 ? "+" : "";
  return `${sign}${formatPrice(value)}`;
}

function buildPracticeCandles(seed = 0): PracticeCandle[] {
  const now = Math.floor(Date.now() / 60000) * 60000;
  const candles: PracticeCandle[] = [];
  let previousClose = 22500;

  for (let index = 0; index < 120; index += 1) {
    const wave = Math.sin((index + seed) / 7) * 44 + Math.sin((index + seed) / 19) * 75;
    const close = 22500 + index * 1.15 + wave;
    const open = previousClose + Math.sin((index + seed) / 3) * 4;
    const range = 16 + Math.abs(Math.cos((index + seed) / 5)) * 17;
    const high = Math.max(open, close) + range;
    const low = Math.min(open, close) - range * 0.82;

    candles.push({
      timestamp: new Date(now - (119 - index) * 60000).toISOString(),
      open: Number(open.toFixed(2)),
      high: Number(high.toFixed(2)),
      low: Number(low.toFixed(2)),
      close: Number(close.toFixed(2)),
      volume: Math.round(180000 + Math.abs(Math.sin(index / 9)) * 95000)
    });

    previousClose = close;
  }

  return candles;
}

function point(candles: PracticeCandle[], index: number, key: "high" | "low" | "close", label: string) {
  const candle = candles[Math.max(0, Math.min(index, candles.length - 1))];
  return { time: candle.timestamp, price: candle[key], label };
}

function buildPracticePatterns(candles: PracticeCandle[]): ChartPattern[] {
  const last = candles.length - 1;
  const highs = candles.slice(-60).map((candle) => candle.high);
  const lows = candles.slice(-60).map((candle) => candle.low);
  const resistance = Math.max(...highs);
  const support = Math.min(...lows);

  return [
    {
      type: "HEAD_AND_SHOULDERS",
      label: "Head & Shoulders",
      bias: "Bearish reversal",
      confidence: 0.69,
      level: Number((support + (resistance - support) * 0.35).toFixed(2)),
      points: [
        point(candles, last - 58, "high", "Left shoulder"),
        point(candles, last - 47, "low", "Neckline"),
        point(candles, last - 35, "high", "Head"),
        point(candles, last - 24, "low", "Neckline"),
        point(candles, last - 13, "high", "Right shoulder")
      ]
    },
    {
      type: "DOUBLE_TOP",
      label: "Double Top",
      bias: "Resistance",
      confidence: 0.72,
      level: Number(resistance.toFixed(2)),
      points: [
        point(candles, last - 43, "high", "Top 1"),
        point(candles, last - 29, "low", "Valley"),
        point(candles, last - 15, "high", "Top 2")
      ]
    },
    {
      type: "DOUBLE_BOTTOM",
      label: "Double Bottom",
      bias: "Support",
      confidence: 0.67,
      level: Number(support.toFixed(2)),
      points: [
        point(candles, last - 51, "low", "Bottom 1"),
        point(candles, last - 37, "high", "Neckline"),
        point(candles, last - 23, "low", "Bottom 2")
      ]
    },
    {
      type: "TRIANGLE",
      label: "Triangle",
      bias: "Breakout watch",
      confidence: 0.7,
      level: Number(((resistance + support) / 2).toFixed(2)),
      points: [
        point(candles, last - 36, "high", "Lower high"),
        point(candles, last - 25, "low", "Higher low"),
        point(candles, last - 14, "high", "Lower high"),
        point(candles, last - 5, "low", "Higher low")
      ]
    },
    {
      type: "FLAG",
      label: "Flag",
      bias: "Continuation",
      confidence: 0.64,
      level: candles[last].close,
      points: [
        point(candles, last - 22, "close", "Impulse"),
        point(candles, last - 15, "high", "Flag high"),
        point(candles, last - 8, "low", "Flag low"),
        point(candles, last, "close", "Breakout watch")
      ]
    }
  ];
}

function getTradePnl(trade: PracticeTrade, currentPrice: number) {
  const exitPrice = trade.exit_price ?? currentPrice;
  const move = trade.side === "BUY" ? exitPrice - trade.fill_price : trade.fill_price - exitPrice;
  return move * trade.quantity;
}

export default function MockTradingPage() {
  const [scenario, setScenario] = useState(0);
  const [quantity, setQuantity] = useState(50);
  const [trades, setTrades] = useState<PracticeTrade[]>([]);
  const [feedData, setFeedData] = useState<NiftyDemoResponse | null>(null);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [error, setError] = useState("");
  const [feedError, setFeedError] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isFeedLoading, setIsFeedLoading] = useState(false);
  const fallbackCandles = useMemo(() => buildPracticeCandles(scenario), [scenario]);
  const fallbackPatterns = useMemo(() => buildPracticePatterns(fallbackCandles), [fallbackCandles]);
  const candles = feedData?.candles?.length ? feedData.candles : fallbackCandles;
  const patterns = feedData?.patterns?.length ? feedData.patterns : fallbackPatterns;
  const currentPrice = feedData?.tick.ltp ?? candles[candles.length - 1]?.close ?? 0;
  const openTrades = trades.filter((trade) => trade.exit_price === undefined);
  const closedTrades = trades.filter((trade) => trade.exit_price !== undefined);
  const unrealizedPnl = openTrades.reduce((sum, trade) => sum + getTradePnl(trade, currentPrice), 0);
  const realizedPnl = closedTrades.reduce((sum, trade) => sum + getTradePnl(trade, currentPrice), 0);

  const loadDemoFeed = useCallback(async () => {
    setIsFeedLoading(true);
    setFeedError("");

    try {
      const response = await fetch("/api/nifty-demo?limit=120", { cache: "no-store" });
      const payload = await readJsonResponse<NiftyDemoResponse>(response, "Unable to load demo feed.");
      setFeedData(payload);
    } catch (caughtError) {
      setFeedError(caughtError instanceof Error ? caughtError.message : "Unable to load demo feed.");
    } finally {
      setIsFeedLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadDemoFeed();
  }, [loadDemoFeed]);

  useEffect(() => {
    if (!autoRefresh) {
      return undefined;
    }

    const intervalId = window.setInterval(() => {
      void loadDemoFeed();
    }, 2000);

    return () => window.clearInterval(intervalId);
  }, [autoRefresh, loadDemoFeed]);
  async function placeTrade(side: TradeSide) {
    setIsSubmitting(true);
    setError("");

    try {
      const response = await fetch("/api/mock-trade", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ symbol: "NIFTY", side, quantity, price: currentPrice })
      });
      const fill = await readJsonResponse<MockTradeFill>(response, "Unable to place mock trade.");
      setTrades((currentTrades) => [fill, ...currentTrades]);
    } catch (caughtError) {
      setError(caughtError instanceof Error ? caughtError.message : "Unable to place mock trade.");
    } finally {
      setIsSubmitting(false);
    }
  }

  function closeTrade(tradeId: string) {
    setTrades((currentTrades) =>
      currentTrades.map((trade) =>
        trade.id === tradeId && trade.exit_price === undefined
          ? { ...trade, exit_price: currentPrice, closed_at: new Date().toISOString() }
          : trade
      )
    );
  }

  return (
    <main className="page-shell practice-page">
      <section className="analysis-panel practice-panel">
        <div className="practice-header-row">
          <div className="header-block">
            <p className="eyebrow">Practice Mode</p>
            <h1>MockTrading</h1>
          </div>
          <div className="practice-price-card">
            <span>NIFTY demo LTP</span>
            <strong>{formatPrice(currentPrice)}</strong>
            <em className={(feedData?.tick.change ?? 0) >= 0 ? "practice-profit" : "practice-loss"}>
              {formatPrice(feedData?.tick.change)} ({formatPrice(feedData?.tick.change_pct)}%)
            </em>
          </div>
        </div>

        {error ? <p className="error-message">{error}</p> : null}
        {feedError ? <p className="error-message">{feedError}</p> : null}

        <section className="practice-chart-card">
          <div className="practice-section-header">
            <div>
              <span>Pattern overlays</span>
              <strong>Head & Shoulders, Double Top/Bottom, Triangle, Flag</strong>
            </div>
            <div className="practice-action-row">
              <button className="secondary-button" onClick={() => void loadDemoFeed()} type="button" disabled={isFeedLoading}>
                {isFeedLoading ? "Refreshing..." : "Refresh Feed"}
              </button>
              <label className="marketwatch-toggle">
                <input
                  checked={autoRefresh}
                  onChange={(event) => setAutoRefresh(event.target.checked)}
                  type="checkbox"
                />
                Auto-refresh
              </label>
              <button className="secondary-button" onClick={() => setScenario((value) => value + 1)} type="button">
                Fallback Scenario
              </button>
            </div>
          </div>
          <PracticeCandlestickChart candles={candles} patterns={patterns} />
        </section>

        <section className="practice-trading-grid">
          <article className="practice-order-card">
            <h2>Mock order</h2>
            <label>
              Quantity
              <input
                min="1"
                onChange={(event) => setQuantity(Math.max(1, Number(event.target.value) || 1))}
                type="number"
                value={quantity}
              />
            </label>
            <div className="practice-action-row">
              <button disabled={isSubmitting} onClick={() => void placeTrade("BUY")} type="button">
                Buy
              </button>
              <button className="danger-button" disabled={isSubmitting} onClick={() => void placeTrade("SELL")} type="button">
                Sell
              </button>
            </div>
          </article>

          <article className="practice-pnl-card">
            <h2>Simulated P&L</h2>
            <div className="practice-pnl-grid">
              <div>
                <span>Open trades</span>
                <strong>{openTrades.length}</strong>
              </div>
              <div>
                <span>Realized</span>
                <strong className={realizedPnl >= 0 ? "practice-profit" : "practice-loss"}>{formatMoney(realizedPnl)}</strong>
              </div>
              <div>
                <span>Unrealized</span>
                <strong className={unrealizedPnl >= 0 ? "practice-profit" : "practice-loss"}>{formatMoney(unrealizedPnl)}</strong>
              </div>
            </div>
          </article>
        </section>

        <section className="practice-pattern-list">
          {patterns.map((pattern) => (
            <article key={pattern.type}>
              <strong>{pattern.label}</strong>
              <span>{pattern.bias}</span>
              <em>{Math.round((pattern.confidence ?? 0) * 100)}% confidence</em>
            </article>
          ))}
        </section>

        <section className="practice-trade-table-card">
          <h2>Trade journal</h2>
          <div className="practice-trade-table-wrap">
            <table className="practice-trade-table">
              <thead>
                <tr>
                  <th>Side</th>
                  <th>Qty</th>
                  <th>Entry</th>
                  <th>Exit</th>
                  <th>P&L</th>
                  <th>Status</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {trades.length ? (
                  trades.map((trade) => {
                    const pnl = getTradePnl(trade, currentPrice);
                    return (
                      <tr key={trade.id}>
                        <td className={trade.side === "BUY" ? "practice-buy" : "practice-sell"}>{trade.side}</td>
                        <td>{trade.quantity}</td>
                        <td>{formatPrice(trade.fill_price)}</td>
                        <td>{trade.exit_price === undefined ? "Open" : formatPrice(trade.exit_price)}</td>
                        <td className={pnl >= 0 ? "practice-profit" : "practice-loss"}>{formatMoney(pnl)}</td>
                        <td>{trade.exit_price === undefined ? "OPEN" : "CLOSED"}</td>
                        <td>
                          {trade.exit_price === undefined ? (
                            <button className="secondary-button" onClick={() => closeTrade(trade.id)} type="button">
                              Close
                            </button>
                          ) : (
                            <span>Done</span>
                          )}
                        </td>
                      </tr>
                    );
                  })
                ) : (
                  <tr>
                    <td colSpan={7}>No mock trades yet.</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>
      </section>
    </main>
  );
}