"use client";

import { ChangeEvent, FormEvent, useCallback, useEffect, useState } from "react";

import CandlestickChart, {
  type ChartTradeSetup,
  type FibonacciExtensionTarget,
  type FibonacciOverlayLevel,
  type OptionConfirmation
} from "./CandlestickChart";
import SymbolSearchInput from "./SymbolSearchInput";
import { type CreditInfo, useCredits } from "../context/CreditsContext";
import { readJsonResponse } from "../utils/http";

type TradeSignal = {
  signal: string;
  entry: number;
  target: number | null;
  stop_loss: number | null;
  rsi?: number | null;
  macd?: number | null;
  macd_signal?: number | null;
  macd_crossover?: string;
  volume?: number | null;
  volume_sma?: number | null;
  volume_spike?: boolean;
  trend_confirmed?: boolean;
  reason?: string;
  fibonacci?: {
    levels?: Record<string, number>;
    support?: number | null;
    resistance?: number | null;
  };
};

type SignalResponse = {
  symbol: string;
  interval: string;
  period: string;
  signal: TradeSignal;
  option_confirmation: OptionConfirmation;
  credit_usage?: CreditInfo;
};

type FibonacciTarget = FibonacciExtensionTarget;
type FibonacciTargetPayload = FibonacciTarget | number;

const FIBONACCI_TIMEFRAME = "15m";

type TodayFibonacciLevel = FibonacciOverlayLevel;

type TodayFibonacciResponse = {
  symbol: string;
  timeframe: string;
  include_intraday: boolean;
  source?: string;
  retracements: TodayFibonacciLevel[];
  extensions: TodayFibonacciLevel[];
  swing_points?: {
    swing_high?: number | null;
    swing_low?: number | null;
    latest_close?: number | null;
    trend?: string;
  };
  ohlcv_context?: {
    swing_high?: number | null;
    swing_low?: number | null;
    swing_points?: {
      swing_high?: number | null;
      swing_low?: number | null;
      latest_close?: number | null;
      trend?: string;
    };
    previous_day?: {
      date?: string;
      high?: number | null;
      low?: number | null;
    };
    today?: {
      date?: string;
      high?: number | null;
      low?: number | null;
      current_high?: number | null;
      current_low?: number | null;
    };
  };
};

type PivotLevelsResponse = {
  symbol: string;
  timeframe: string;
  source: string;
  previous_day?: {
    date?: string;
    high?: number | null;
    low?: number | null;
    close?: number | null;
  };
  pivot: number | null;
  R1: number | null;
  S1: number | null;
  R2: number | null;
  S2: number | null;
};
type FibonacciSignalResponse = {
  symbol: string;
  timeframe: string;
  entry: number | null;
  stop_loss: number | null;
  stop?: number | null;
  targets: FibonacciTargetPayload[];
  extension_targets?: FibonacciTarget[];
  selected_target: number | null;
  signal: string;
  reason?: string | null;
  source?: string;
  swing_points?: {
    swing_high?: number | null;
    swing_low?: number | null;
    latest_close?: number | null;
    trend?: string;
  };
  ohlcv_context?: {
    swing_high?: number | null;
    swing_low?: number | null;
  };
  swing_trade_setup?: {
    entry_level?: number | null;
    stop_loss?: number | null;
    target_level?: number | null;
  };
};

type FibTradeResponse = {
  symbol: string;
  timeframe: string;
  period: string;
  trade_direction: string;
  entry_level: number | null;
  stop_loss: number | null;
  target_level: number | null;
  risk_reward_ratio: number | null;
  setup_status?: string;
  current_price?: number | null;
  swing_high?: number | null;
  swing_low?: number | null;
  trend?: string;
  fibonacci_levels?: {
    retracements?: Record<string, number>;
    extensions?: Record<string, number>;
  };
};

type AiTradeSetup = {
  signal: string;
  type: string;
  entry: number | null;
  target: number | null;
  stop_loss: number | null;
  strategy_suggestion?: string | null;
  reasoning: string;
};

type RuleTradeSetup = {
  signal: string;
  type: string;
  entry: number | null;
  target: number | null;
  stop_loss: number | null;
  strategy_suggestion?: string | null;
  reason?: string;
};

type AiTradeAnalysis = {
  market_mood: string;
  suggested_strategy: string;
  short_term: AiTradeSetup;
  long_term: AiTradeSetup;
  reasoning: string;
  risk: string;
};

type AiTradeResponse = {
  symbol: string;
  trade_signals?: {
    short_term?: RuleTradeSetup;
    long_term?: RuleTradeSetup;
  };
  ai_analysis: AiTradeAnalysis;
};

type SignalAnalyzerProps = {
  title: string;
};

type PcrTrendPoint = {
  label: string;
  value: number;
};

function formatNumber(value: number | null | undefined) {
  if (typeof value !== "number") {
    return "N/A";
  }

  return value.toFixed(2);
}

function getSignalClassName(signal: string) {
  return `signal signal-${signal.toLowerCase()}`;
}

function getFibTradeSignal(direction: string | null | undefined) {
  const normalizedDirection = direction?.trim().toLowerCase();

  if (normalizedDirection === "long") {
    return "BUY";
  }

  if (normalizedDirection === "short") {
    return "SELL";
  }

  return "HOLD";
}

function getMoodClassName(mood: string) {
  if (mood === "Bullish") {
    return "signal signal-buy";
  }

  if (mood === "Bearish") {
    return "signal signal-sell";
  }

  return "signal signal-hold";
}

function getMoodLabel(optionConfirmation: OptionConfirmation | null | undefined) {
  if (!optionConfirmation?.available) {
    return "Unavailable";
  }

  return optionConfirmation.option_bias;
}

function getMoodSignal(optionConfirmation: OptionConfirmation | null | undefined) {
  const mood = getMoodLabel(optionConfirmation);

  if (mood === "Bullish") {
    return "BUY";
  }

  if (mood === "Bearish") {
    return "SELL";
  }

  return "HOLD";
}

function getRecommendedStrategy(
  result: SignalResponse | null,
  aiResult: AiTradeResponse | null
) {
return (
    aiResult?.ai_analysis.suggested_strategy ||
    result?.option_confirmation.suggested_strategy ||
    result?.option_confirmation.strategies[0] ||
    null
  );
}

function getAiSetupStrategy(
  aiResult: AiTradeResponse | null,
  setupKey: "short_term" | "long_term"
) {
  if (!aiResult) {
    return null;
  }

return (
    aiResult.ai_analysis[setupKey].strategy_suggestion ||
    aiResult.trade_signals?.[setupKey]?.strategy_suggestion ||
    aiResult.ai_analysis.suggested_strategy ||
    null
  );
}

function getChartTradeSetup(
  result: SignalResponse | null,
  aiResult: AiTradeResponse | null
): ChartTradeSetup | null {
  const volumeContext = result?.signal;
  const aiShortTerm = aiResult?.ai_analysis.short_term;
  if (
    aiShortTerm &&
    aiShortTerm.signal !== "HOLD" &&
    typeof aiShortTerm.entry === "number"
  ) {
    return {
      signal: aiShortTerm.signal,
      type: aiShortTerm.type,
      entry: aiShortTerm.entry,
      target: aiShortTerm.target,
      stop_loss: aiShortTerm.stop_loss,
      volume: volumeContext?.volume,
      volume_sma: volumeContext?.volume_sma,
      volume_spike: volumeContext?.volume_spike
    };
  }

  if (!result) {
    return null;
  }

  const confirmedSignal = result.option_confirmation?.confirmed_signal;
  const fallbackSignal =
    confirmedSignal && confirmedSignal !== "HOLD"
      ? confirmedSignal
      : result.signal.signal;

  if (fallbackSignal === "HOLD") {
    return null;
  }

  return {
    signal: fallbackSignal,
    type: confirmedSignal && confirmedSignal !== "HOLD" ? "Confirmed setup" : "Technical setup",
    entry: result.signal.entry,
    target: result.signal.target,
    stop_loss: result.signal.stop_loss,
    volume: result.signal.volume,
    volume_sma: result.signal.volume_sma,
    volume_spike: result.signal.volume_spike
  };
}

function normalizeFibonacciTargets(
  payload: FibonacciSignalResponse
): FibonacciTarget[] {
  if (payload.extension_targets?.length) {
    return payload.extension_targets;
  }

  return payload.targets
    .map((target) => {
      if (typeof target === "number") {
        return { ratio: null, level: target };
      }

      return target;
    })
    .filter(
      (target): target is FibonacciTarget =>
        typeof target.level === "number" && !Number.isNaN(target.level)
    );
}

function getFibonacciTradeSetup(
  fibonacciResult: FibonacciSignalResponse | null
): ChartTradeSetup | null {
  if (
    !fibonacciResult ||
    fibonacciResult.signal === "HOLD" ||
    typeof fibonacciResult.entry !== "number" ||
    typeof fibonacciResult.stop_loss !== "number" ||
    typeof fibonacciResult.selected_target !== "number"
  ) {
    return null;
  }

  return {
    signal: fibonacciResult.signal,
    type: "Fibonacci Signals",
    entry: fibonacciResult.entry,
    target: fibonacciResult.selected_target,
    stop_loss: fibonacciResult.stop_loss,
    volume_spike: null
  };
}

function PcrTrendLine({ points }: { points: PcrTrendPoint[] }) {
  const recentPoints = points.slice(-16);
  const values = recentPoints.map((point) => point.value);
  const width = 320;
  const height = 96;
  const padding = 18;
  const minValue = values.length ? Math.min(...values, 0.7) : 0.7;
  const maxValue = values.length ? Math.max(...values, 1) : 1;
  const range = maxValue - minValue || 1;
  const pathPoints = recentPoints.map((point, index) => {
    const x =
      recentPoints.length === 1
        ? width / 2
        : padding +
          (index * (width - padding * 2)) / (recentPoints.length - 1);
    const y =
      height -
      padding -
      ((point.value - minValue) / range) * (height - padding * 2);

    return `${x},${y}`;
  });
  const latest = recentPoints[recentPoints.length - 1];

  return (
    <div className="pcr-trend">
      <div className="pcr-trend-header">
        <span className="metric-label">PCR trend</span>
        <strong>{latest ? latest.value.toFixed(2) : "N/A"}</strong>
      </div>
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label="PCR trend line">
        <line
          x1={padding}
          x2={width - padding}
          y1={height - padding - ((1 - minValue) / range) * (height - padding * 2)}
          y2={height - padding - ((1 - minValue) / range) * (height - padding * 2)}
          className="pcr-reference-line"
        />
        {pathPoints.length > 1 ? (
          <polyline points={pathPoints.join(" ")} className="pcr-line" />
        ) : null}
        {pathPoints.map((point, index) => {
          const [cx, cy] = point.split(",").map(Number);

          return (
            <circle
              key={`${point}-${index}`}
              cx={cx}
              cy={cy}
              r={3}
              className="pcr-point"
            />
          );
        })}
      </svg>
      <div className="pcr-trend-footer">
        <span>{recentPoints[0]?.label || "Waiting for PCR"}</span>
        <span>{latest?.label || ""}</span>
      </div>
    </div>
  );
}
export default function SignalAnalyzer({ title }: SignalAnalyzerProps) {
  const { isUsingCredit, updateFromCreditUsage, useCredit } = useCredits();
  const fibonacciTimeframe = FIBONACCI_TIMEFRAME;
  const [symbol, setSymbol] = useState("NIFTY");
  const [activeSymbol, setActiveSymbol] = useState("NIFTY");
  const [result, setResult] = useState<SignalResponse | null>(null);
  const [aiResult, setAiResult] = useState<AiTradeResponse | null>(null);
  const [fibonacciResult, setFibonacciResult] =
    useState<FibonacciSignalResponse | null>(null);
  const [fibTradeResult, setFibTradeResult] = useState<FibTradeResponse | null>(
    null
  );
  const [showExtensions, setShowExtensions] = useState(false);
  const [showTodayFib, setShowTodayFib] = useState(false);
  const [todayFibonacciResult, setTodayFibonacciResult] =
    useState<TodayFibonacciResponse | null>(null);
  const [showPivotLevels, setShowPivotLevels] = useState(false);
  const [pivotLevelsResult, setPivotLevelsResult] =
    useState<PivotLevelsResponse | null>(null);
  const [fibonacciExtensionTargets, setFibonacciExtensionTargets] = useState<
    FibonacciTarget[]
  >([]);
  const [pcrHistory, setPcrHistory] = useState<PcrTrendPoint[]>([]);
  const [error, setError] = useState("");
  const [aiError, setAiError] = useState("");
  const [fibonacciError, setFibonacciError] = useState("");
  const [todayFibonacciError, setTodayFibonacciError] = useState("");
  const [pivotLevelsError, setPivotLevelsError] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [isFibonacciLoading, setIsFibonacciLoading] = useState(false);
  const [isFibonacciExtensionLoading, setIsFibonacciExtensionLoading] =
    useState(false);
  const [isTodayFibonacciLoading, setIsTodayFibonacciLoading] =
    useState(false);
  const [isPivotLevelsLoading, setIsPivotLevelsLoading] = useState(false);
  const recommendedStrategy = getRecommendedStrategy(result, aiResult);
  const fibonacciTradeSetup = getFibonacciTradeSetup(fibonacciResult);
  const chartTradeSetup = fibonacciTradeSetup ?? getChartTradeSetup(result, aiResult);
  const marketMood = aiResult?.ai_analysis.market_mood || getMoodLabel(result?.option_confirmation);
  const moodSignal =
    marketMood === "Bullish" ? "BUY" : marketMood === "Bearish" ? "SELL" : "HOLD";
  const shortTermStrategy = getAiSetupStrategy(aiResult, "short_term");
  const longTermStrategy = getAiSetupStrategy(aiResult, "long_term");
  const fibonacciStopLoss =
    fibonacciResult?.stop_loss ?? fibonacciResult?.stop ?? null;
  const fibTradeSignal = getFibTradeSignal(fibTradeResult?.trade_direction);

  async function analyzeSymbol(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const trimmedSymbol = symbol.trim();
    if (!trimmedSymbol) {
      setError("Enter a stock symbol.");
      setResult(null);
      setAiResult(null);
      setFibonacciResult(null);
      setFibTradeResult(null);
      setShowExtensions(false);
      setShowTodayFib(false);
      setTodayFibonacciResult(null);
      setShowPivotLevels(false);
      setPivotLevelsResult(null);
      setFibonacciExtensionTargets([]);
      setAiError("");
      setFibonacciError("");
      setTodayFibonacciError("");
      setPivotLevelsError("");
      return;
    }

    setIsLoading(true);
    setError("");
    setAiError("");
    setFibonacciError("");
    setTodayFibonacciError("");
    setPivotLevelsError("");
    setResult(null);
    setAiResult(null);
    setFibonacciResult(null);
    setFibTradeResult(null);
    setFibonacciExtensionTargets([]);
    setActiveSymbol(trimmedSymbol);

    try {
      await useCredit("stock_analyzer");

      const apiUrl = new URL("/signal", window.location.origin);
      apiUrl.searchParams.set("symbol", trimmedSymbol);

      const response = await fetch(apiUrl.toString());
      const signalPayload = await readJsonResponse<SignalResponse>(
        response,
        "Unable to analyze this symbol."
      );
      setResult(signalPayload);
      updateFromCreditUsage(signalPayload.credit_usage);

      const pcr = signalPayload.option_confirmation?.pcr;
      if (typeof pcr === "number") {
        setPcrHistory((current) =>
          [
            ...current,
            {
              label: new Date().toLocaleTimeString([], {
                hour: "2-digit",
                minute: "2-digit"
              }),
              value: pcr
            }
          ].slice(-24)
        );
      }

      try {
        const aiUrl = new URL("/signal/ai-trade", window.location.origin);
        aiUrl.searchParams.set("symbol", trimmedSymbol);
        aiUrl.searchParams.set("option_symbol", "NIFTY");

        const aiResponse = await fetch(aiUrl.toString());
        const aiPayload = await readJsonResponse<AiTradeResponse>(
          aiResponse,
          "AI analysis is unavailable right now."
        );

        setAiResult(aiPayload);
      } catch (caughtAiError) {
        const message =
          caughtAiError instanceof Error
            ? caughtAiError.message
            : "AI analysis is unavailable right now.";
        setAiError(message);
      }
    } catch (caughtError) {
      const message =
        caughtError instanceof Error
          ? caughtError.message
          : "Unable to analyze this symbol.";
      setError(message);
      setResult(null);
    } finally {
      setIsLoading(false);
    }
  }

  async function fetchFibonacciSignals() {
    const trimmedSymbol = symbol.trim();
    if (!trimmedSymbol) {
      setFibonacciError("Enter a stock symbol.");
      setFibTradeResult(null);
      return;
    }

    setIsFibonacciLoading(true);
    setError("");
    setFibonacciError("");
    setFibTradeResult(null);
    setActiveSymbol(trimmedSymbol);

    try {
      const apiUrl = new URL(
        `/fib_trade/${encodeURIComponent(trimmedSymbol)}`,
        window.location.origin
      );
      apiUrl.searchParams.set("timeframe", fibonacciTimeframe);

      const response = await fetch(apiUrl.toString());
      const payload = await readJsonResponse<FibTradeResponse>(
        response,
        "Unable to load Fibonacci signals."
      );

      setFibTradeResult(payload);
    } catch (caughtError) {
      const message =
        caughtError instanceof Error
          ? caughtError.message
          : "Unable to load Fibonacci signals.";
      setFibonacciError(message);
      setFibTradeResult(null);
    } finally {
      setIsFibonacciLoading(false);
    }
  }

  const loadFibonacciExtensions = useCallback(
    async (nextSymbol: string, timeframe = fibonacciTimeframe) => {
      const trimmedSymbol = nextSymbol.trim();
      if (!trimmedSymbol) {
        setFibonacciError("Enter a stock symbol.");
        setFibonacciResult(null);
        setFibonacciExtensionTargets([]);
        return;
      }

      setIsFibonacciExtensionLoading(true);
      setError("");
      setFibonacciError("");
      setFibonacciExtensionTargets([]);

      try {
        const apiUrl = new URL("/signals/fibonacci", window.location.origin);
        apiUrl.searchParams.set("symbol", trimmedSymbol);
        apiUrl.searchParams.set("timeframe", timeframe);
        apiUrl.searchParams.set("include_extensions", "true");

        const response = await fetch(apiUrl.toString());
        const payload = await readJsonResponse<FibonacciSignalResponse>(
          response,
          "Unable to load Fibonacci extension levels."
        );
        const targets = normalizeFibonacciTargets(payload);

        setFibonacciResult(payload);
        setFibonacciExtensionTargets(targets);
        if (!targets.length) {
          setFibonacciError("Fibonacci extension levels are unavailable right now.");
        }
      } catch (caughtError) {
        const message =
          caughtError instanceof Error
            ? caughtError.message
            : "Unable to load Fibonacci extension levels.";
        setFibonacciError(message);
        setFibonacciResult(null);
        setFibonacciExtensionTargets([]);
      } finally {
        setIsFibonacciExtensionLoading(false);
      }
    },
    [fibonacciTimeframe]
  );

  useEffect(() => {
    if (!showExtensions) {
      return;
    }

    void loadFibonacciExtensions(activeSymbol, fibonacciTimeframe);
  }, [activeSymbol, fibonacciTimeframe, loadFibonacciExtensions, showExtensions]);

  function toggleFibonacciExtensions(event: ChangeEvent<HTMLInputElement>) {
    const shouldShow = event.target.checked;
    setShowExtensions(shouldShow);

    if (!shouldShow) {
      setFibonacciExtensionTargets([]);
      return;
    }

    const trimmedSymbol = symbol.trim();
    if (!trimmedSymbol) {
      setShowExtensions(false);
      setFibonacciError("Enter a stock symbol.");
      setFibonacciResult(null);
      setFibonacciExtensionTargets([]);
      return;
    }

    setActiveSymbol(trimmedSymbol);
  }
  const loadTodayFibonacci = useCallback(
    async (nextSymbol: string, timeframe = fibonacciTimeframe) => {
      const trimmedSymbol = nextSymbol.trim();
      if (!trimmedSymbol) {
        setTodayFibonacciError("Enter a stock symbol.");
        setTodayFibonacciResult(null);
        return;
      }

      setIsTodayFibonacciLoading(true);
      setError("");
      setTodayFibonacciError("");

      try {
        const apiUrl = new URL("/signals/fibonacci_today", window.location.origin);
        apiUrl.searchParams.set("symbol", trimmedSymbol);
        apiUrl.searchParams.set("timeframe", timeframe);
        apiUrl.searchParams.set("include_intraday", "true");

        const response = await fetch(apiUrl.toString());
        const payload = await readJsonResponse<TodayFibonacciResponse>(
          response,
          "Unable to load intraday Fibonacci levels."
        );

        setTodayFibonacciResult(payload);
        if (!payload.retracements.length && !payload.extensions.length) {
          setTodayFibonacciError("Intraday Fibonacci levels are unavailable right now.");
        }
      } catch (caughtError) {
        const message =
          caughtError instanceof Error
            ? caughtError.message
            : "Unable to load intraday Fibonacci levels.";
        setTodayFibonacciError(message);
        setTodayFibonacciResult(null);
      } finally {
        setIsTodayFibonacciLoading(false);
      }
    },
    [fibonacciTimeframe]
  );

  useEffect(() => {
    if (!showTodayFib) {
      return;
    }

    void loadTodayFibonacci(activeSymbol, fibonacciTimeframe);
  }, [activeSymbol, fibonacciTimeframe, loadTodayFibonacci, showTodayFib]);

  function toggleTodayFibonacci(event: ChangeEvent<HTMLInputElement>) {
    const shouldShow = event.target.checked;
    setShowTodayFib(shouldShow);

    if (!shouldShow) {
      setTodayFibonacciResult(null);
      setTodayFibonacciError("");
      return;
    }

    const trimmedSymbol = symbol.trim();
    if (!trimmedSymbol) {
      setShowTodayFib(false);
      setTodayFibonacciError("Enter a stock symbol.");
      setTodayFibonacciResult(null);
      return;
    }

    setActiveSymbol(trimmedSymbol);
  }

  const loadPivotLevels = useCallback(
    async (nextSymbol: string, timeframe = fibonacciTimeframe) => {
      const trimmedSymbol = nextSymbol.trim();
      if (!trimmedSymbol) {
        setPivotLevelsError("Enter a stock symbol.");
        setPivotLevelsResult(null);
        return;
      }

      setIsPivotLevelsLoading(true);
      setError("");
      setPivotLevelsError("");

      try {
        const apiUrl = new URL("/signals/pivot_levels", window.location.origin);
        apiUrl.searchParams.set("symbol", trimmedSymbol);
        apiUrl.searchParams.set("timeframe", timeframe);

        const response = await fetch(apiUrl.toString());
        const payload = await readJsonResponse<PivotLevelsResponse>(
          response,
          "Unable to load pivot levels."
        );

        setPivotLevelsResult(payload);
      } catch (caughtError) {
        const message =
          caughtError instanceof Error
            ? caughtError.message
            : "Unable to load pivot levels.";
        setPivotLevelsError(message);
        setPivotLevelsResult(null);
      } finally {
        setIsPivotLevelsLoading(false);
      }
    },
    [fibonacciTimeframe]
  );

  useEffect(() => {
    if (!showPivotLevels) {
      return;
    }

    void loadPivotLevels(activeSymbol, fibonacciTimeframe);
  }, [activeSymbol, fibonacciTimeframe, loadPivotLevels, showPivotLevels]);

  function togglePivotLevels(event: ChangeEvent<HTMLInputElement>) {
    const shouldShow = event.target.checked;
    setShowPivotLevels(shouldShow);

    if (!shouldShow) {
      setPivotLevelsResult(null);
      setPivotLevelsError("");
      return;
    }

    const trimmedSymbol = symbol.trim();
    if (!trimmedSymbol) {
      setShowPivotLevels(false);
      setPivotLevelsError("Enter a stock symbol.");
      setPivotLevelsResult(null);
      return;
    }

    setActiveSymbol(trimmedSymbol);
  }
  return (
    <main className="page-shell">
      <section className="analysis-panel" aria-labelledby="page-title">
        <div className="header-block">
          <p className="eyebrow">TradingBox</p>
          <h1 id="page-title">{title}</h1>
        </div>

        <form className="analysis-form" onSubmit={analyzeSymbol}>
          <label htmlFor="symbol">Stock symbol</label>
          <div className="input-row">
            <SymbolSearchInput
              id="symbol"
              name="symbol"
              value={symbol}
              onChange={setSymbol}
              placeholder="NIFTY"
            />
            <button type="submit" disabled={isLoading || isUsingCredit}>
              {isLoading || isUsingCredit ? "Analyzing" : "Analyze"}
            </button>
            <button
              className="secondary-button"
              type="button"
              disabled={isFibonacciLoading}
              onClick={fetchFibonacciSignals}
            >
              {isFibonacciLoading ? "Loading" : "Fibonacci Signals"}
            </button>
          </div>
        </form>

        <div className="fibonacci-toggle-row">
          <label className="fibonacci-extension-toggle">
            <input
              type="checkbox"
              checked={showExtensions}
              disabled={isFibonacciExtensionLoading}
              onChange={toggleFibonacciExtensions}
            />
            <span>Show Fibonacci Extensions</span>
            {isFibonacciExtensionLoading ? <small>Loading levels</small> : null}
          </label>

          <label className="fibonacci-extension-toggle">
            <input
              type="checkbox"
              checked={showTodayFib}
              disabled={isTodayFibonacciLoading}
              onChange={toggleTodayFibonacci}
            />
            <span>Intraday Fibonacci (Swing High/Low)</span>
            {isTodayFibonacciLoading ? <small>Loading levels</small> : null}
          </label>
          <label className="fibonacci-extension-toggle">
            <input
              type="checkbox"
              checked={showPivotLevels}
              disabled={isPivotLevelsLoading}
              onChange={togglePivotLevels}
            />
            <span>Show Pivot Levels (Prev Day)</span>
            {isPivotLevelsLoading ? <small>Loading levels</small> : null}
          </label>
        </div>

        {error ? <p className="error-message">{error}</p> : null}
        {fibonacciError ? <p className="error-message">{fibonacciError}</p> : null}
        {todayFibonacciError ? (
          <p className="error-message">{todayFibonacciError}</p>
        ) : null}
        {pivotLevelsError ? <p className="error-message">{pivotLevelsError}</p> : null}

      

        <CandlestickChart
          symbol={activeSymbol}
          optionConfirmation={result?.option_confirmation ?? null}
          tradeSetup={chartTradeSetup}
          volumeConfirmation={result?.signal ?? null}
          showExtensions={showExtensions}
          fibonacciExtensionTargets={fibonacciExtensionTargets}
          showTodayFib={showTodayFib}
          todayFibonacciRetracements={
            todayFibonacciResult?.retracements ?? []
          }
          todayFibonacciExtensions={todayFibonacciResult?.extensions ?? []}
          showPivotLevels={showPivotLevels}
          pivotLevels={pivotLevelsResult}
        />

        {showPivotLevels ? (
          <section
            className="fibonacci-extension-panel"
            aria-label="Previous-day pivot levels"
          >
            <div className="fibonacci-extension-panel-header">
              <div>
                <span className="metric-label">Pivot levels</span>
                <strong>
                  {activeSymbol.trim().toUpperCase()} - {pivotLevelsResult?.timeframe || fibonacciTimeframe}
                </strong>
              </div>
              {isPivotLevelsLoading ? (
                <span className="chart-badge">Loading levels</span>
              ) : null}
            </div>

            <div className="fibonacci-extension-grid pivot-level-grid">
              {[
                ["Pivot", pivotLevelsResult?.pivot],
                ["R1", pivotLevelsResult?.R1],
                ["S1", pivotLevelsResult?.S1],
                ["R2", pivotLevelsResult?.R2],
                ["S2", pivotLevelsResult?.S2]
              ].map(([label, value]) => (
                <div key={String(label)}>
                  <span className="metric-label">{label}</span>
                  <strong>{formatNumber(value as number | null | undefined)}</strong>
                </div>
              ))}
            </div>
          </section>
        ) : null}


        {fibTradeResult ? (
          <section
            className="fibonacci-extension-panel"
            aria-label="Fibonacci trade setup"
          >
            <div className="fibonacci-extension-panel-header">
              <div>
                <span className="metric-label">Fibonacci trade setup</span>
                <strong>
                  {fibTradeResult.symbol} - {fibTradeResult.timeframe}
                </strong>
              </div>
              <strong className={getSignalClassName(fibTradeSignal)}>
                {fibTradeResult.trade_direction}
              </strong>
            </div>

            <div className="fibonacci-extension-grid">
              <div>
                <span className="metric-label">Entry 0.618</span>
                <strong>{formatNumber(fibTradeResult.entry_level)}</strong>
              </div>
              <div>
                <span className="metric-label">Stop loss</span>
                <strong>{formatNumber(fibTradeResult.stop_loss)}</strong>
              </div>
              <div>
                <span className="metric-label">Target 1.618</span>
                <strong>{formatNumber(fibTradeResult.target_level)}</strong>
              </div>
              <div>
                <span className="metric-label">Risk reward</span>
                <strong>{formatNumber(fibTradeResult.risk_reward_ratio)}</strong>
              </div>
              <div>
                <span className="metric-label">Current price</span>
                <strong>{formatNumber(fibTradeResult.current_price)}</strong>
              </div>
              <div>
                <span className="metric-label">Status</span>
                <strong>{fibTradeResult.setup_status || "N/A"}</strong>
              </div>
            </div>
          </section>
        ) : null}

        {showExtensions ? (
          <section
            className="fibonacci-extension-panel"
            aria-label="Fibonacci extension levels"
          >
            <div className="fibonacci-extension-panel-header">
              <div>
                <span className="metric-label">Fibonacci extensions</span>
                <strong>
                  {activeSymbol.trim().toUpperCase()} - {fibonacciResult?.timeframe || fibonacciTimeframe}
                </strong>
              </div>
              {isFibonacciExtensionLoading ? (
                <span className="chart-badge">Loading levels</span>
              ) : null}
            </div>

            <div className="fibonacci-extension-grid">
              <div>
                <span className="metric-label">Entry</span>
                <strong>{formatNumber(fibonacciResult?.entry)}</strong>
              </div>
              <div>
                <span className="metric-label">Stop loss</span>
                <strong>{formatNumber(fibonacciStopLoss)}</strong>
              </div>
              <div>
                <span className="metric-label">Swing range</span>
                <strong>
                  {formatNumber(fibonacciResult?.swing_points?.swing_low ?? fibonacciResult?.ohlcv_context?.swing_low)} / {formatNumber(fibonacciResult?.swing_points?.swing_high ?? fibonacciResult?.ohlcv_context?.swing_high)}
                </strong>
              </div>
              <div>
                <span className="metric-label">Extension targets</span>
                <ul className="fibonacci-target-list">
                  {fibonacciExtensionTargets.length ? (
                    fibonacciExtensionTargets.map((target, index) => (
                      <li key={`${target.ratio || "target"}-${target.level}-${index}`}>
                        <span>
                          {target.ratio ? `${target.ratio} Target` : `Target ${index + 1}`}
                        </span>
                        <strong>{formatNumber(target.level)}</strong>
                      </li>
                    ))
                  ) : (
                    <li>
                      <span>No targets loaded</span>
                      <strong>N/A</strong>
                    </li>
                  )}
                </ul>
              </div>
            </div>
          </section>
        ) : null}

        
        {showTodayFib ? (
          <section
            className="fibonacci-extension-panel"
            aria-label="Intraday Fibonacci levels"
          >
            <div className="fibonacci-extension-panel-header">
              <div>
                <span className="metric-label">Intraday Fibonacci</span>
                <strong>
                  {activeSymbol.trim().toUpperCase()} - {todayFibonacciResult?.timeframe || fibonacciTimeframe}
                </strong>
              </div>
              {isTodayFibonacciLoading ? (
                <span className="chart-badge">Loading levels</span>
              ) : null}
            </div>

            <div className="fibonacci-extension-grid fibonacci-intraday-grid">
              <div>
                <span className="metric-label">Swing range</span>
                <strong>
                  {formatNumber(todayFibonacciResult?.swing_points?.swing_low ?? todayFibonacciResult?.ohlcv_context?.swing_low)} / {formatNumber(todayFibonacciResult?.swing_points?.swing_high ?? todayFibonacciResult?.ohlcv_context?.swing_high)}
                </strong>
              </div>
              <div>
                <span className="metric-label">Retracements</span>
                <ul className="fibonacci-target-list">
                  {todayFibonacciResult?.retracements.length ? (
                    todayFibonacciResult.retracements.map((level) => (
                      <li key={`retracement-${level.ratio}-${level.level}`}>
                        <span>{level.ratio}</span>
                        <strong>{formatNumber(level.level)}</strong>
                      </li>
                    ))
                  ) : (
                    <li>
                      <span>No retracements loaded</span>
                      <strong>N/A</strong>
                    </li>
                  )}
                </ul>
              </div>
              <div>
                <span className="metric-label">Extensions</span>
                <ul className="fibonacci-target-list">
                  {todayFibonacciResult?.extensions.length ? (
                    todayFibonacciResult.extensions.map((level) => (
                      <li key={`extension-${level.ratio}-${level.level}`}>
                        <span>{level.ratio}</span>
                        <strong>{formatNumber(level.level)}</strong>
                      </li>
                    ))
                  ) : (
                    <li>
                      <span>No extensions loaded</span>
                      <strong>N/A</strong>
                    </li>
                  )}
                </ul>
              </div>
            </div>
          </section>
        ) : null}

          {result ? (
          <section
            className={`market-mood-banner market-mood-${moodSignal.toLowerCase()}`}
            aria-label="Market mood"
          >
            <div>
              <span className="metric-label">Market Mood</span>
              <strong>{marketMood}</strong>
            </div>
            <div>
              <span className="metric-label">Confirmed signal</span>
              <strong className={getSignalClassName(result.option_confirmation.confirmed_signal)}>
                {result.option_confirmation.confirmed_signal}
              </strong>
            </div>
          </section>
        ) : null}

        {result ? (
          <section className="recommended-strategy-card" aria-label="Recommended strategy">
            <div>
              <span className="metric-label">Recommended strategy</span>
              <strong>
                {recommendedStrategy
                  ? `Consider ${recommendedStrategy}`
                  : "No strategy recommendation"}
              </strong>
            </div>
            <p>
              {aiResult?.ai_analysis.reasoning ||
                result.option_confirmation.market_mood_summary ||
                result.option_confirmation.reason}
            </p>
          </section>
        ) : null}
        
        {result ? (
          <section className="result-grid" aria-label="Signal result">
            {(() => {
              const confirmedSignal =
                result.option_confirmation?.confirmed_signal ||
                result.signal.signal;

              return (
                <>
            <div
              className={`metric-tile signal-card signal-card-${confirmedSignal.toLowerCase()}`}
            >
              <span className="metric-label">Confirmed signal</span>
              <strong className={getSignalClassName(confirmedSignal)}>
                {confirmedSignal}
              </strong>
            </div>

            <div className="metric-tile">
              <span className="metric-label">Entry</span>
              <strong>{formatNumber(result.signal.entry)}</strong>
            </div>

            <div className="metric-tile">
              <span className="metric-label">Target</span>
              <strong>{formatNumber(result.signal.target)}</strong>
            </div>

            <div className="metric-tile">
              <span className="metric-label">Stop loss</span>
              <strong>{formatNumber(result.signal.stop_loss)}</strong>
            </div>

            <div className="basic-panel">
              <span className="metric-label">Signal rules</span>
              <p>
                Technical signal{" "}
                <strong className={getSignalClassName(result.signal.signal)}>
                  {result.signal.signal}
                </strong>{" "}
                - option confirmed{" "}
                {result.option_confirmation?.confirmed ? "yes" : "no"}
              </p>
              <p>
                RSI {formatNumber(result.signal.rsi)} - MACD{" "}
                {formatNumber(result.signal.macd)} / Signal{" "}
                {formatNumber(result.signal.macd_signal)} -{" "}
                {result.signal.macd_crossover || "NONE"}
              </p>
              <p>
                Volume {formatNumber(result.signal.volume)} / SMA{" "}
                {formatNumber(result.signal.volume_sma)} -{" "}
                {result.signal.volume_spike ? "trend confirmed" : "not confirmed"}
              </p>
              <p>
                Fibonacci support{" "}
                {formatNumber(result.signal.fibonacci?.support)} - resistance{" "}
                {formatNumber(result.signal.fibonacci?.resistance)}
              </p>
              {result.signal.reason ? <p>{result.signal.reason}</p> : null}
            </div>

            <div className="basic-panel option-confirmation-panel">
              <span className="metric-label">Option-chain confirmation</span>
              <div className="confirmation-summary">
                <div>
                  <span className="metric-label">Bias</span>
                  <strong
                    className={getSignalClassName(
                      result.option_confirmation.option_bias === "Bullish"
                        ? "BUY"
                        : result.option_confirmation.option_bias === "Bearish"
                          ? "SELL"
                          : "HOLD"
                    )}
                  >
                    {result.option_confirmation.option_bias}
                  </strong>
                </div>
                <div>
                  <span className="metric-label">PCR</span>
                  <strong>{formatNumber(result.option_confirmation.pcr)}</strong>
                </div>
                <div>
                  <span className="metric-label">Mood</span>
                  <strong>{result.option_confirmation.market_mood}</strong>
                </div>
                <div>
                  <span className="metric-label">Max pain</span>
                  <strong>
                    {formatNumber(result.option_confirmation.max_pain?.strike)}
                  </strong>
                </div>
              </div>
              <PcrTrendLine points={pcrHistory} />
              <p>{result.option_confirmation.reason}</p>
              {result.option_confirmation.suggested_strategy ? (
                <p>
                  Consider {result.option_confirmation.suggested_strategy} for
                  this option-chain setup.
                </p>
              ) : null}
              {result.option_confirmation.strategies.length ? (
                <p>
                  Strategies: {result.option_confirmation.strategies.join(", ")}
                </p>
              ) : null}
              {result.option_confirmation.market_mood_summary ? (
                <p>{result.option_confirmation.market_mood_summary}</p>
              ) : null}
            </div>
                </>
              );
            })()}
          </section>
        ) : null}

        {aiResult ? (
          <section className="ai-panel" aria-label="AI trade analysis result">
            <div className="ai-panel-header">
              <span className="metric-label">Gemini AI trade analysis</span>
              <strong className={getMoodClassName(aiResult.ai_analysis.market_mood)}>
                {aiResult.ai_analysis.market_mood}
              </strong>
            </div>
            <div className="ai-summary">
              <div>
                <span className="metric-label">Strategy</span>
                <strong>{aiResult.ai_analysis.suggested_strategy || "N/A"}</strong>
              </div>
              <div>
                <span className="metric-label">Risk</span>
                <p>{aiResult.ai_analysis.risk || "N/A"}</p>
              </div>
            </div>
            <div className="ai-trade-grid">
              <article>
                <div className="ai-trade-card-header">
                  <span className="metric-label">Short-term</span>
                  <strong
                    className={getSignalClassName(
                      aiResult.ai_analysis.short_term.signal
                    )}
                  >
                    {aiResult.ai_analysis.short_term.signal}
                  </strong>
                </div>
                <p>{aiResult.ai_analysis.short_term.type}</p>
                <p className="ai-trade-strategy">
                  Strategy: {shortTermStrategy || "N/A"}
                </p>
                <dl className="ai-trade-stats">
                  <div>
                    <dt>Entry</dt>
                    <dd>{formatNumber(aiResult.ai_analysis.short_term.entry)}</dd>
                  </div>
                  <div>
                    <dt>Target</dt>
                    <dd>{formatNumber(aiResult.ai_analysis.short_term.target)}</dd>
                  </div>
                  <div>
                    <dt>Stop loss</dt>
                    <dd>
                      {formatNumber(aiResult.ai_analysis.short_term.stop_loss)}
                    </dd>
                  </div>
                </dl>
                <p>{aiResult.ai_analysis.short_term.reasoning}</p>
              </article>
              <article>
                <div className="ai-trade-card-header">
                  <span className="metric-label">Long-term</span>
                  <strong
                    className={getSignalClassName(
                      aiResult.ai_analysis.long_term.signal
                    )}
                  >
                    {aiResult.ai_analysis.long_term.signal}
                  </strong>
                </div>
                <p>{aiResult.ai_analysis.long_term.type}</p>
                <p className="ai-trade-strategy">
                  Strategy: {longTermStrategy || "N/A"}
                </p>
                <dl className="ai-trade-stats">
                  <div>
                    <dt>Entry</dt>
                    <dd>{formatNumber(aiResult.ai_analysis.long_term.entry)}</dd>
                  </div>
                  <div>
                    <dt>Target</dt>
                    <dd>{formatNumber(aiResult.ai_analysis.long_term.target)}</dd>
                  </div>
                  <div>
                    <dt>Stop loss</dt>
                    <dd>
                      {formatNumber(aiResult.ai_analysis.long_term.stop_loss)}
                    </dd>
                  </div>
                </dl>
                <p>{aiResult.ai_analysis.long_term.reasoning}</p>
              </article>
            </div>
            <div className="ai-reasoning">
              <span className="metric-label">Overall reasoning</span>
              <p>{aiResult.ai_analysis.reasoning}</p>
            </div>
          </section>
        ) : null}

        {aiError ? (
          <section className="ai-panel ai-panel-error" aria-label="AI error">
            <span className="metric-label">AI response</span>
            <p>{aiError}</p>
          </section>
        ) : null}
      </section>
    </main>
  );
}
