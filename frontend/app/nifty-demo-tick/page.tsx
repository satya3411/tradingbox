"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import PracticeCandlestickChart, {
  type ChartAnnotation,
  type ChartPattern,
  type PracticeCandle
} from "../components/PracticeCandlestickChart";
import { readJsonResponse } from "../utils/http";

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

type AnnotationTool = "Support" | "Resistance" | "Note";

function formatPrice(value: number | null | undefined) {
  if (typeof value !== "number" || Number.isNaN(value)) {
    return "N/A";
  }

  return value.toLocaleString(undefined, {
    maximumFractionDigits: 2,
    minimumFractionDigits: 2
  });
}

function getAnnotationColor(tool: AnnotationTool) {
  if (tool === "Support") {
    return "#027a48";
  }

  if (tool === "Resistance") {
    return "#b42318";
  }

  return "#f59e0b";
}

export default function NiftyDemoTickPage() {
  const [data, setData] = useState<NiftyDemoResponse | null>(null);
  const [annotations, setAnnotations] = useState<ChartAnnotation[]>([]);
  const [selectedTool, setSelectedTool] = useState<AnnotationTool>("Support");
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(false);

  const loadDemoTick = useCallback(async () => {
    setIsLoading(true);
    setError("");

    try {
      const response = await fetch("/api/nifty-demo?limit=140", { cache: "no-store" });
      const payload = await readJsonResponse<NiftyDemoResponse>(response, "Unable to load NIFTY demo feed.");
      setData(payload);
    } catch (caughtError) {
      setError(caughtError instanceof Error ? caughtError.message : "Unable to load NIFTY demo feed.");
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadDemoTick();
  }, [loadDemoTick]);

  useEffect(() => {
    if (!autoRefresh) {
      return undefined;
    }

    const intervalId = window.setInterval(() => {
      void loadDemoTick();
    }, 2000);

    return () => window.clearInterval(intervalId);
  }, [autoRefresh, loadDemoTick]);

  const latestPrice = data?.tick.ltp ?? null;
  const changeClass = (data?.tick.change ?? 0) >= 0 ? "practice-profit" : "practice-loss";
  const patternSummary = useMemo(() => data?.patterns ?? [], [data]);

  function addAnnotation() {
    if (latestPrice === null) {
      return;
    }

    setAnnotations((currentAnnotations) => [
      ...currentAnnotations,
      {
        id: `${selectedTool}-${Date.now()}`,
        label: `${selectedTool} ${formatPrice(latestPrice)}`,
        price: latestPrice,
        color: getAnnotationColor(selectedTool)
      }
    ]);
  }

  return (
    <main className="page-shell practice-page">
      <section className="analysis-panel practice-panel">
        <div className="practice-header-row">
          <div className="header-block">
            <p className="eyebrow">Practice Feed</p>
            <h1>Nifty Demo Tick</h1>
          </div>
          <div className="practice-price-card">
            <span>Demo LTP</span>
            <strong>{formatPrice(latestPrice)}</strong>
            <em className={changeClass}>{formatPrice(data?.tick.change)} ({formatPrice(data?.tick.change_pct)}%)</em>
          </div>
        </div>

        {error ? <p className="error-message">{error}</p> : null}

        <section className="practice-toolbar">
          <button onClick={() => void loadDemoTick()} type="button" disabled={isLoading}>
            {isLoading ? "Refreshing..." : "Refresh"}
          </button>
          <label className="marketwatch-toggle">
            <input
              checked={autoRefresh}
              onChange={(event) => setAutoRefresh(event.target.checked)}
              type="checkbox"
            />
            Auto-refresh
          </label>
          <select
            aria-label="Annotation tool"
            onChange={(event) => setSelectedTool(event.target.value as AnnotationTool)}
            value={selectedTool}
          >
            <option value="Support">Support</option>
            <option value="Resistance">Resistance</option>
            <option value="Note">Note</option>
          </select>
          <button className="secondary-button" onClick={addAnnotation} type="button">
            Add Annotation at LTP
          </button>
          <button className="secondary-button" onClick={() => setAnnotations([])} type="button">
            Clear Annotations
          </button>
        </section>

        <section className="practice-chart-card">
          <div className="practice-section-header">
            <div>
              <span>Live demo candles</span>
              <strong>{data ? `${data.candles.length} candles / ${data.interval_seconds}s generated feed` : "Waiting for feed"}</strong>
            </div>
            <div className="practice-feed-badge">{autoRefresh ? "Live demo polling" : "Paused"}</div>
          </div>
          <PracticeCandlestickChart
            annotations={annotations}
            candles={data?.candles ?? []}
            patterns={data?.patterns ?? []}
          />
        </section>

        <section className="practice-trading-grid">
          <article className="practice-pnl-card">
            <h2>Current tick</h2>
            <div className="practice-pnl-grid">
              <div>
                <span>Symbol</span>
                <strong>{data?.symbol ?? "NIFTY"}</strong>
              </div>
              <div>
                <span>Volume</span>
                <strong>{data?.tick.volume?.toLocaleString() ?? "N/A"}</strong>
              </div>
              <div>
                <span>Generated</span>
                <strong>{data ? new Date(data.generated_at).toLocaleTimeString() : "N/A"}</strong>
              </div>
            </div>
          </article>

          <article className="practice-pnl-card">
            <h2>Annotations</h2>
            <div className="practice-annotation-list">
              {annotations.length ? (
                annotations.map((annotation) => (
                  <span key={annotation.id} style={{ borderColor: annotation.color, color: annotation.color }}>
                    {annotation.label}
                  </span>
                ))
              ) : (
                <em>No annotations yet.</em>
              )}
            </div>
          </article>
        </section>

        <section className="practice-pattern-list">
          {patternSummary.map((pattern) => (
            <article key={pattern.type}>
              <strong>{pattern.label}</strong>
              <span>{pattern.bias}</span>
              <em>{Math.round((pattern.confidence ?? 0) * 100)}% confidence</em>
            </article>
          ))}
        </section>
      </section>
    </main>
  );
}