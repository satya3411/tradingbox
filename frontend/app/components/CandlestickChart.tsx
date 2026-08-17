"use client";

import {
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  HistogramSeries,
  LineSeries,
  createSeriesMarkers,
  createChart,
  type CandlestickData,
  type HistogramData,
  type IChartApi,
  type IPriceLine,
  type ISeriesMarkersPluginApi,
  type ISeriesApi,
  type LineData,
  type SeriesMarker,
  type Time,
  type UTCTimestamp
} from "lightweight-charts";
import { useEffect, useRef, useState } from "react";

import { readJsonResponse } from "../utils/http";

type IndicatorDataRow = {
  timestamp: string;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number | null;
  volume: number | null;
  macd: number | null;
  macd_signal: number | null;
  macd_histogram: number | null;
  [key: string]: string | number | null;
};

type IndicatorResponse = {
  symbol: string;
  interval: string;
  period: string;
  count: number;
  data: IndicatorDataRow[];
};

export type OptionConfirmation = {
  available: boolean;
  confirmed: boolean;
  indicator_signal: string;
  confirmed_signal: string;
  option_bias: string;
  market_mood: string;
  pcr: number | null;
  strategies: string[];
  suggested_strategy?: string | null;
  max_pain?: {
    strike: number;
    call_oi?: number;
    put_oi?: number;
    combined_oi?: number;
  } | null;
  reason: string;
  market_mood_summary?: string | null;
};

export type ChartTradeSetup = {
  signal: string;
  type?: string;
  entry: number | null;
  target: number | null;
  stop_loss: number | null;
  volume?: number | null;
  volume_sma?: number | null;
  volume_spike?: boolean | null;
};

export type VolumeConfirmation = {
  volume?: number | null;
  volume_sma?: number | null;
  volume_spike?: boolean | null;
};

export type FibonacciExtensionTarget = {
  ratio: string | null;
  level: number;
};

export type FibonacciOverlayLevel = {
  ratio: string | null;
  level: number;
  description?: string | null;
};

export type PivotLevels = {
  pivot?: number | null;
  R1?: number | null;
  S1?: number | null;
  R2?: number | null;
  S2?: number | null;
};

type CandlestickChartProps = {
  symbol: string;
  interval?: string;
  period?: string;
  optionConfirmation?: OptionConfirmation | null;
  tradeSetup?: ChartTradeSetup | null;
  volumeConfirmation?: VolumeConfirmation | null;
  showExtensions?: boolean;
  fibonacciExtensionTargets?: FibonacciExtensionTarget[];
  showTodayFib?: boolean;
  todayFibonacciRetracements?: FibonacciOverlayLevel[];
  todayFibonacciExtensions?: FibonacciOverlayLevel[];
  showPivotLevels?: boolean;
  pivotLevels?: PivotLevels | null;
};

type IndicatorKey = "volume" | "rsi" | "macd" | "fibonacci";

type SelectedIndicators = Record<IndicatorKey, boolean>;

type SignalRuleKey = IndicatorKey | "optionChain";

type SelectedSignalRules = Record<SignalRuleKey, boolean>;

type ChartSeriesData = {
  rows: IndicatorDataRow[];
  candles: CandlestickData<Time>[];
  volumes: HistogramData<Time>[];
  rsiValues: LineData<Time>[];
  macdValues: LineData<Time>[];
  macdSignalValues: LineData<Time>[];
  macdHistogramValues: HistogramData<Time>[];
};

const indicatorOptions: { key: IndicatorKey; label: string }[] = [
  { key: "volume", label: "Volume" },
  { key: "rsi", label: "RSI" },
  { key: "macd", label: "MACD" },
  { key: "fibonacci", label: "Fibonacci" }
];

const signalRuleOptions: { key: SignalRuleKey; label: string }[] = [
  { key: "rsi", label: "RSI" },
  { key: "macd", label: "MACD" },
  { key: "volume", label: "Volume" },
  { key: "fibonacci", label: "Fibonacci" },
  { key: "optionChain", label: "Option chain" }
];

const defaultSelectedIndicators: SelectedIndicators = {
  volume: true,
  rsi: true,
  macd: true,
  fibonacci: false
};

const defaultSelectedSignalRules: SelectedSignalRules = {
  volume: true,
  rsi: true,
  macd: true,
  fibonacci: false,
  optionChain: true
};

function toTimestamp(value: string): UTCTimestamp | null {
  const timestamp = Date.parse(value);
  if (Number.isNaN(timestamp)) {
    return null;
  }

  return Math.floor(timestamp / 1000) as UTCTimestamp;
}

function toNumber(value: string | number | null | undefined): number | null {
  if (typeof value !== "number" || Number.isNaN(value)) {
    return null;
  }

  return value;
}

function formatPrice(value: number | null) {
  if (typeof value !== "number") {
    return "N/A";
  }

  return value.toLocaleString(undefined, {
    maximumFractionDigits: 2,
    minimumFractionDigits: 2
  });
}

function getRsiValue(row: IndicatorDataRow) {
  const rsiKey = Object.keys(row).find((key) => key.startsWith("rsi_"));
  return rsiKey ? toNumber(row[rsiKey]) : null;
}

function toCandlestickData(row: IndicatorDataRow): CandlestickData<Time> | null {
  const time = toTimestamp(row.timestamp);
  const open = toNumber(row.open);
  const high = toNumber(row.high);
  const low = toNumber(row.low);
  const close = toNumber(row.close);

  if (time === null || open === null || high === null || low === null || close === null) {
    return null;
  }

  return { time, open, high, low, close };
}

function toVolumeData(row: IndicatorDataRow): HistogramData<Time> | null {
  const time = toTimestamp(row.timestamp);
  const value = toNumber(row.volume);
  const open = toNumber(row.open);
  const close = toNumber(row.close);

  if (time === null || value === null) {
    return null;
  }

  return {
    time,
    value,
    color:
      open !== null && close !== null && close >= open
        ? "rgba(18, 183, 106, 0.34)"
        : "rgba(240, 68, 56, 0.34)"
  };
}

function toLineData(
  row: IndicatorDataRow,
  value: number | null
): LineData<Time> | null {
  const time = toTimestamp(row.timestamp);

  if (time === null || value === null) {
    return null;
  }

  return { time, value };
}

function toMacdHistogramData(row: IndicatorDataRow): HistogramData<Time> | null {
  const time = toTimestamp(row.timestamp);
  const value = toNumber(row.macd_histogram);

  if (time === null || value === null) {
    return null;
  }

  return {
    time,
    value,
    color: value >= 0 ? "rgba(18, 183, 106, 0.72)" : "rgba(240, 68, 56, 0.72)"
  };
}

function sortByTime<T extends { time: Time }>(items: T[]) {
  return items.sort((first, second) => Number(first.time) - Number(second.time));
}

function getCandleSwing(candles: CandlestickData<Time>[]) {
  if (!candles.length) {
    return null;
  }

  const high = Math.max(...candles.map((candle) => candle.high));
  const low = Math.min(...candles.map((candle) => candle.low));
  const range = high - low;

  if (range <= 0) {
    return null;
  }

  return {
    high,
    low,
    range,
    isUpMove: candles[candles.length - 1].close >= candles[0].close
  };
}

function buildFibonacciLevels(candles: CandlestickData<Time>[]) {
  const swing = getCandleSwing(candles);
  if (!swing) {
    return [];
  }

  const ratios = [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1];

  return ratios.map((ratio) => ({
    ratio,
    price: swing.isUpMove
      ? swing.high - swing.range * ratio
      : swing.low + swing.range * ratio
  }));
}


function getVolumeSma(rows: IndicatorDataRow[], index: number, windowSize = 20) {
  const windowRows = rows.slice(Math.max(0, index - windowSize + 1), index + 1);
  const volumes = windowRows
    .map((row) => toNumber(row.volume))
    .filter((volume): volume is number => volume !== null);

  if (!volumes.length) {
    return null;
  }

  return volumes.reduce((sum, volume) => sum + volume, 0) / volumes.length;
}

function getFibonacciAction(
  candle: CandlestickData<Time>,
  levels: { ratio: number; price: number }[]
) {
  if (!levels.length) {
    return null;
  }

  const sortedLevels = levels
    .map((level) => level.price)
    .sort((first, second) => first - second);
  const support = [...sortedLevels].reverse().find((level) => level <= candle.close);
  const resistance = sortedLevels.find((level) => level >= candle.close);
  const tolerance = candle.close * 0.0035;

  if (support !== undefined && Math.abs(candle.close - support) <= tolerance) {
    return "BUY";
  }

  if (
    resistance !== undefined &&
    Math.abs(candle.close - resistance) <= tolerance
  ) {
    return "SELL";
  }

  return null;
}

function getOptionBias(optionConfirmation?: OptionConfirmation | null) {
  if (!optionConfirmation?.available) {
    return "UNKNOWN";
  }

  return optionConfirmation.option_bias;
}

function isAlignedWithOptionBias(
  signal: "BUY" | "SELL",
  optionConfirmation?: OptionConfirmation | null
) {
  const optionBias = getOptionBias(optionConfirmation);

  return (
    (signal === "BUY" && optionBias === "Bullish") ||
    (signal === "SELL" && optionBias === "Bearish")
  );
}

function buildSignalMarkers(
  data: ChartSeriesData,
  rules: SelectedSignalRules,
  optionConfirmation?: OptionConfirmation | null,
  volumeConfirmation?: VolumeConfirmation | null
): SeriesMarker<Time>[] {
  if (volumeConfirmation?.volume_spike === false) {
    return [];
  }

  const fibonacciLevels = buildFibonacciLevels(data.candles);
  const markers: SeriesMarker<Time>[] = [];
  let previousSignal: "BUY" | "SELL" | null = null;

  data.rows.forEach((row, index) => {
    const candle = toCandlestickData(row);
    if (!candle) {
      return;
    }

    let signal: "BUY" | "SELL" | null = null;
    const rsi = getRsiValue(row);
    const macd = toNumber(row.macd);
    const macdSignal = toNumber(row.macd_signal);

    if (rules.rsi && rsi !== null) {
      if (rsi < 30) {
        signal = "BUY";
      } else if (rsi > 70) {
        signal = "SELL";
      }
    }

    if (signal === null && rules.macd && macd !== null && macdSignal !== null) {
      signal = macd > macdSignal ? "BUY" : "SELL";
    }

    if (rules.fibonacci) {
      const fibonacciAction = getFibonacciAction(candle, fibonacciLevels);
      if (signal === null) {
        signal = fibonacciAction;
      } else if (fibonacciAction !== null && fibonacciAction !== signal) {
        signal = null;
      }
    }

    if (rules.volume && signal !== null) {
      const volume = toNumber(row.volume);
      const volumeSma = getVolumeSma(data.rows, index);
      const volumeConfirmed =
        volume !== null && volumeSma !== null && volume > volumeSma;

      if (!volumeConfirmed) {
        signal = null;
      }
    }

    if (
      rules.optionChain &&
      signal !== null &&
      !isAlignedWithOptionBias(signal, optionConfirmation)
    ) {
      signal = null;
    }

    if (signal === null) {
      previousSignal = null;
      return;
    }

    if (signal === previousSignal) {
      return;
    }

    previousSignal = signal;
    markers.push({
      time: candle.time,
      position: signal === "BUY" ? "belowBar" : "aboveBar",
      shape: signal === "BUY" ? "arrowUp" : "arrowDown",
      color: signal === "BUY" ? "#027a48" : "#b42318",
      text: rules.optionChain ? `${signal} OI` : signal
    });
  });

  return markers;
}

export default function CandlestickChart({
  symbol,
  interval = "15m",
  period = "5d",
  optionConfirmation = null,
  tradeSetup = null,
  volumeConfirmation = null,
  showExtensions = false,
  fibonacciExtensionTargets = [],
  showTodayFib = false,
  todayFibonacciRetracements = [],
  todayFibonacciExtensions = [],
  showPivotLevels = false,
  pivotLevels = null
}: CandlestickChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candleSeriesRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const volumeSeriesRef = useRef<ISeriesApi<"Histogram"> | null>(null);
  const rsiSeriesRef = useRef<ISeriesApi<"Line"> | null>(null);
  const macdSeriesRef = useRef<ISeriesApi<"Line"> | null>(null);
  const macdSignalSeriesRef = useRef<ISeriesApi<"Line"> | null>(null);
  const macdHistogramSeriesRef = useRef<ISeriesApi<"Histogram"> | null>(null);
  const signalMarkersRef = useRef<ISeriesMarkersPluginApi<Time> | null>(null);
  const chartDataRef = useRef<ChartSeriesData | null>(null);
  const fibonacciLinesRef = useRef<IPriceLine[]>([]);
  const fibonacciExtensionSeriesRef = useRef<ISeriesApi<"Line">[]>([]);
  const intradayFibonacciSeriesRef = useRef<ISeriesApi<"Line">[]>([]);
  const pivotLevelLinesRef = useRef<IPriceLine[]>([]);
  const maxPainLineRef = useRef<IPriceLine | null>(null);
  const tradeSetupLinesRef = useRef<IPriceLine[]>([]);
  const rsiReferenceLinesRef = useRef<IPriceLine[]>([]);
  const selectedIndicatorsRef = useRef<SelectedIndicators>(
    defaultSelectedIndicators
  );
  const [selectedIndicators, setSelectedIndicators] = useState<SelectedIndicators>(
    defaultSelectedIndicators
  );
  const selectedSignalRulesRef = useRef<SelectedSignalRules>(
    defaultSelectedSignalRules
  );
  const [selectedSignalRules, setSelectedSignalRules] =
    useState<SelectedSignalRules>(defaultSelectedSignalRules);
  const [chartError, setChartError] = useState("");
  const [currentPrice, setCurrentPrice] = useState<number | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const optionBias = getOptionBias(optionConfirmation);
  const optionBiasClass = optionBias.toLowerCase();
  const optionBadgeText = optionConfirmation?.available
    ? `OI ${optionBias}`
    : "OI unavailable";

  function clearFibonacciLines() {
    const candleSeries = candleSeriesRef.current;
    if (!candleSeries) {
      fibonacciLinesRef.current = [];
      return;
    }

    fibonacciLinesRef.current.forEach((line) => {
      candleSeries.removePriceLine(line);
    });
    fibonacciLinesRef.current = [];
  }

  function clearFibonacciExtensionLines() {
    const chart = chartRef.current;
    if (!chart) {
      fibonacciExtensionSeriesRef.current = [];
      return;
    }

    fibonacciExtensionSeriesRef.current.forEach((series) => {
      chart.removeSeries(series);
    });
    fibonacciExtensionSeriesRef.current = [];
  }

  function clearIntradayFibonacciLines() {
    const chart = chartRef.current;
    if (!chart) {
      intradayFibonacciSeriesRef.current = [];
      return;
    }

    intradayFibonacciSeriesRef.current.forEach((series) => {
      chart.removeSeries(series);
    });
    intradayFibonacciSeriesRef.current = [];
  }

  function clearPivotLevelLines() {
    const candleSeries = candleSeriesRef.current;
    if (!candleSeries) {
      pivotLevelLinesRef.current = [];
      return;
    }

    pivotLevelLinesRef.current.forEach((line) => {
      candleSeries.removePriceLine(line);
    });
    pivotLevelLinesRef.current = [];
  }
  function clearRsiReferenceLines() {
    const rsiSeries = rsiSeriesRef.current;
    if (!rsiSeries) {
      rsiReferenceLinesRef.current = [];
      return;
    }

    rsiReferenceLinesRef.current.forEach((line) => {
      rsiSeries.removePriceLine(line);
    });
    rsiReferenceLinesRef.current = [];
  }

  function clearMaxPainLine() {
    if (maxPainLineRef.current && candleSeriesRef.current) {
      candleSeriesRef.current.removePriceLine(maxPainLineRef.current);
    }

    maxPainLineRef.current = null;
  }

  function clearTradeSetupLines() {
    const candleSeries = candleSeriesRef.current;
    if (!candleSeries) {
      tradeSetupLinesRef.current = [];
      return;
    }

    tradeSetupLinesRef.current.forEach((line) => {
      candleSeries.removePriceLine(line);
    });
    tradeSetupLinesRef.current = [];
  }

  function drawTradeSetupLines(setup?: ChartTradeSetup | null) {
    clearTradeSetupLines();

    const candleSeries = candleSeriesRef.current;
    if (
      !candleSeries ||
      !setup ||
      setup.signal === "HOLD" ||
      setup.volume_spike === false
    ) {
      return;
    }

    const levels = [
      {
        price: setup.entry,
        color: "#2563eb",
        title: "Entry",
        lineStyle: 0
      },
      {
        price: setup.target,
        color: "#027a48",
        title: "Target",
        lineStyle: 2
      },
      {
        price: setup.stop_loss,
        color: "#b42318",
        title: "Stop",
        lineStyle: 2
      }
    ];

    tradeSetupLinesRef.current = levels
      .filter(
        (level): level is {
          price: number;
          color: string;
          title: string;
          lineStyle: 0 | 1 | 2 | 3 | 4;
        } => typeof level.price === "number"
      )
      .map((level) =>
        candleSeries.createPriceLine({
          price: level.price,
          color: level.color,
          lineWidth: 2,
          lineStyle: level.lineStyle,
          axisLabelVisible: true,
          title: `${level.title} ${level.price.toFixed(2)}`
        })
      );
  }

  function drawMaxPainLine(optionData?: OptionConfirmation | null) {
    clearMaxPainLine();

    const strike = optionData?.max_pain?.strike;
    if (!optionData?.available || typeof strike !== "number" || !candleSeriesRef.current) {
      return;
    }

    maxPainLineRef.current = candleSeriesRef.current.createPriceLine({
      price: strike,
      color: "#7c2d12",
      lineWidth: 2,
      lineStyle: 1,
      axisLabelVisible: true,
      title: `Max pain ${strike}`
    });
  }

  function updatePaneHeights(selection: SelectedIndicators) {
    const chart = chartRef.current;
    if (!chart) {
      return;
    }

    const pricePaneHeight =
      selection.rsi && selection.macd
        ? 320
        : selection.rsi || selection.macd
          ? 430
          : 540;
    const panes = chart.panes();
    panes[0]?.setHeight(pricePaneHeight);
    panes[1]?.setHeight(selection.rsi ? 110 : 1);
    panes[2]?.setHeight(selection.macd ? 130 : 1);
  }

  function drawRsiReferenceLines(selection: SelectedIndicators) {
    clearRsiReferenceLines();

    if (!selection.rsi || !rsiSeriesRef.current) {
      return;
    }

    rsiReferenceLinesRef.current = [
      rsiSeriesRef.current.createPriceLine({
        price: 70,
        color: "#b42318",
        lineWidth: 1,
        lineStyle: 2,
        axisLabelVisible: true,
        title: "70"
      }),
      rsiSeriesRef.current.createPriceLine({
        price: 30,
        color: "#027a48",
        lineWidth: 1,
        lineStyle: 2,
        axisLabelVisible: true,
        title: "30"
      })
    ];
  }

  function drawFibonacciLines(data: ChartSeriesData, selection: SelectedIndicators) {
    clearFibonacciLines();

    if (!selection.fibonacci || !candleSeriesRef.current) {
      return;
    }

    fibonacciLinesRef.current = buildFibonacciLevels(data.candles).map((level) =>
      candleSeriesRef.current!.createPriceLine({
        price: level.price,
        color: "rgba(37, 99, 235, 0.72)",
        lineWidth: 1,
        lineStyle: 2,
        axisLabelVisible: true,
        title: `Fib ${Math.round(level.ratio * 1000) / 10}%`
      })
    );
  }

  function drawFibonacciExtensionLines(
    targets: FibonacciExtensionTarget[],
    isVisible: boolean
  ) {
    clearFibonacciExtensionLines();

    const chart = chartRef.current;
    const data = chartDataRef.current;
    const firstCandle = data?.candles[0];
    const lastCandle = data?.candles[data.candles.length - 1];

    if (!isVisible || !chart || !firstCandle || !lastCandle || !targets.length) {
      return;
    }

    fibonacciExtensionSeriesRef.current = targets
      .filter((target) => typeof target.level === "number" && !Number.isNaN(target.level))
      .map((target) => {
        const label = target.ratio ? `${target.ratio} Target` : "Extension Target";
        const series = chart.addSeries(LineSeries, {
          color: "rgba(2, 122, 72, 0.86)",
          lineWidth: 2,
          lineStyle: 1,
          priceLineVisible: false,
          lastValueVisible: true,
          title: label
        });

        series.setData([
          { time: firstCandle.time, value: target.level },
          { time: lastCandle.time, value: target.level }
        ]);
        series.createPriceLine({
          price: target.level,
          color: "rgba(2, 122, 72, 0.86)",
          lineWidth: 2,
          lineStyle: 1,
          axisLabelVisible: true,
          title: label
        });

        return series;
      });
  }
  function drawIntradayFibonacciLines(
    retracements: FibonacciOverlayLevel[],
    extensions: FibonacciOverlayLevel[],
    isVisible: boolean
  ) {
    clearIntradayFibonacciLines();

    const chart = chartRef.current;
    const data = chartDataRef.current;
    const firstCandle = data?.candles[0];
    const lastCandle = data?.candles[data.candles.length - 1];

    if (!isVisible || !chart || !firstCandle || !lastCandle) {
      return;
    }

    const levels = [
      ...retracements.map((level) => ({
        ...level,
        label: level.ratio
          ? `${level.ratio} Retracement`
          : "Retracement",
        color: "rgba(37, 99, 235, 0.78)",
        lineStyle: 2 as const,
        lineWidth: 1 as const
      })),
      ...extensions.map((level) => ({
        ...level,
        label: level.ratio ? `${level.ratio} Extension` : "Extension",
        color: "rgba(2, 122, 72, 0.86)",
        lineStyle: 1 as const,
        lineWidth: 2 as const
      }))
    ].filter((level) => typeof level.level === "number" && !Number.isNaN(level.level));

    intradayFibonacciSeriesRef.current = levels.map((level) => {
      const series = chart.addSeries(LineSeries, {
        color: level.color,
        lineWidth: level.lineWidth,
        lineStyle: level.lineStyle,
        priceLineVisible: false,
        lastValueVisible: true,
        title: level.label
      });

      series.setData([
        { time: firstCandle.time, value: level.level },
        { time: lastCandle.time, value: level.level }
      ]);
      series.createPriceLine({
        price: level.level,
        color: level.color,
        lineWidth: level.lineWidth,
        lineStyle: level.lineStyle,
        axisLabelVisible: true,
        title: `${level.label} ${level.level.toFixed(2)}`
      });

      return series;
    });
  }

  function drawPivotLevelLines(levels: PivotLevels | null | undefined, isVisible: boolean) {
    clearPivotLevelLines();

    const candleSeries = candleSeriesRef.current;
    if (!isVisible || !candleSeries || !levels) {
      return;
    }

    const pivotEntries: {
      label: string;
      price?: number | null;
      color: string;
      lineStyle: 0 | 1 | 2 | 3 | 4;
    }[] = [
      { label: "Pivot", price: levels.pivot, color: "#2563eb", lineStyle: 0 },
      { label: "R1", price: levels.R1, color: "#b42318", lineStyle: 2 },
      { label: "S1", price: levels.S1, color: "#027a48", lineStyle: 2 },
      { label: "R2", price: levels.R2, color: "#7f1d1d", lineStyle: 1 },
      { label: "S2", price: levels.S2, color: "#065f46", lineStyle: 1 }
    ];

    pivotLevelLinesRef.current = pivotEntries
      .filter(
        (entry): entry is {
          label: string;
          price: number;
          color: string;
          lineStyle: 0 | 1 | 2 | 3 | 4;
        } => typeof entry.price === "number" && !Number.isNaN(entry.price)
      )
      .map((entry) =>
        candleSeries.createPriceLine({
          price: entry.price,
          color: entry.color,
          lineWidth: entry.label === "Pivot" ? 2 : 1,
          lineStyle: entry.lineStyle,
          axisLabelVisible: true,
          title: `${entry.label} ${entry.price.toFixed(2)}`
        })
      );
  }
  function applySelectedIndicators(
    data: ChartSeriesData,
    selection: SelectedIndicators
  ) {
    const chart = chartRef.current;
    const candleSeries = candleSeriesRef.current;
    const volumeSeries = volumeSeriesRef.current;
    const rsiSeries = rsiSeriesRef.current;
    const macdSeries = macdSeriesRef.current;
    const macdSignalSeries = macdSignalSeriesRef.current;
    const macdHistogramSeries = macdHistogramSeriesRef.current;

    if (
      !chart ||
      !candleSeries ||
      !volumeSeries ||
      !rsiSeries ||
      !macdSeries ||
      !macdSignalSeries ||
      !macdHistogramSeries
    ) {
      return;
    }

    candleSeries.setData(data.candles);
    volumeSeries.setData(selection.volume ? data.volumes : []);
    rsiSeries.setData(selection.rsi ? data.rsiValues : []);
    macdSeries.setData(selection.macd ? data.macdValues : []);
    macdSignalSeries.setData(selection.macd ? data.macdSignalValues : []);
    macdHistogramSeries.setData(
      selection.macd ? data.macdHistogramValues : []
    );
    updatePaneHeights(selection);
    drawRsiReferenceLines(selection);
    drawFibonacciLines(data, selection);
    clearFibonacciExtensionLines();
    clearIntradayFibonacciLines();
    drawPivotLevelLines(pivotLevels, showPivotLevels);
    drawMaxPainLine(optionConfirmation);
    drawTradeSetupLines(tradeSetup);
    signalMarkersRef.current?.setMarkers(
      buildSignalMarkers(
        data,
        selectedSignalRulesRef.current,
        optionConfirmation,
        volumeConfirmation
      )
    );
    chart.timeScale().fitContent();
  }

  function toggleIndicator(key: IndicatorKey) {
    setSelectedIndicators((current) => ({
      ...current,
      [key]: !current[key]
    }));
  }

  function toggleSignalRule(key: SignalRuleKey) {
    setSelectedSignalRules((current) => ({
      ...current,
      [key]: !current[key]
    }));
  }

  useEffect(() => {
    const container = containerRef.current;
    if (!container) {
      return;
    }

    const chart = createChart(container, {
      autoSize: true,
      height: 560,
      layout: {
        background: { type: ColorType.Solid, color: "#ffffff" },
        textColor: "#475467"
      },
      grid: {
        vertLines: { color: "#eef2f7" },
        horzLines: { color: "#eef2f7" }
      },
      rightPriceScale: {
        borderColor: "#d7dde8"
      },
      timeScale: {
        borderColor: "#d7dde8",
        timeVisible: true
      },
      crosshair: {
        mode: CrosshairMode.Normal
      }
    });

    const candleSeries = chart.addSeries(
      CandlestickSeries,
      {
        upColor: "#12b76a",
        downColor: "#f04438",
        borderUpColor: "#12b76a",
        borderDownColor: "#f04438",
        wickUpColor: "#12b76a",
        wickDownColor: "#f04438"
      },
      0
    );
    const signalMarkers = createSeriesMarkers(candleSeries, [], {
      autoScale: true,
      zOrder: "top"
    });

    const volumeSeries = chart.addSeries(
      HistogramSeries,
      {
        color: "rgba(102, 112, 133, 0.28)",
        priceFormat: { type: "volume" },
        priceScaleId: "volume"
      },
      0
    );

    const rsiSeries = chart.addSeries(
      LineSeries,
      {
        color: "#7c3aed",
        lineWidth: 2,
        priceLineVisible: false,
        lastValueVisible: true,
        title: "RSI"
      },
      1
    );

    const macdHistogramSeries = chart.addSeries(
      HistogramSeries,
      {
        color: "rgba(102, 112, 133, 0.45)",
        priceScaleId: "right",
        title: "MACD Hist"
      },
      2
    );

    const macdSeries = chart.addSeries(
      LineSeries,
      {
        color: "#2563eb",
        lineWidth: 2,
        priceLineVisible: false,
        title: "MACD"
      },
      2
    );

    const macdSignalSeries = chart.addSeries(
      LineSeries,
      {
        color: "#f59e0b",
        lineWidth: 2,
        priceLineVisible: false,
        title: "Signal"
      },
      2
    );

    chart.priceScale("volume", 0).applyOptions({
      scaleMargins: {
        top: 0.78,
        bottom: 0
      }
    });

    const panes = chart.panes();
    panes[0]?.setHeight(320);
    panes[1]?.setHeight(110);
    panes[2]?.setHeight(130);

    candleSeriesRef.current = candleSeries;
    signalMarkersRef.current = signalMarkers;
    volumeSeriesRef.current = volumeSeries;
    rsiSeriesRef.current = rsiSeries;
    macdSeriesRef.current = macdSeries;
    macdSignalSeriesRef.current = macdSignalSeries;
    macdHistogramSeriesRef.current = macdHistogramSeries;
    chartRef.current = chart;

    const resizeObserver = new ResizeObserver(() => {
      chart.timeScale().fitContent();
    });
    resizeObserver.observe(container);

    return () => {
      resizeObserver.disconnect();
      clearFibonacciLines();
      clearFibonacciExtensionLines();
      clearRsiReferenceLines();
      clearMaxPainLine();
      clearTradeSetupLines();
      chart.remove();
      chartRef.current = null;
      candleSeriesRef.current = null;
      signalMarkers.detach();
      signalMarkersRef.current = null;
      volumeSeriesRef.current = null;
      rsiSeriesRef.current = null;
      macdSeriesRef.current = null;
      macdSignalSeriesRef.current = null;
      macdHistogramSeriesRef.current = null;
      chartDataRef.current = null;
    };
  }, []);

  useEffect(() => {
    selectedIndicatorsRef.current = selectedIndicators;

    if (chartDataRef.current) {
      applySelectedIndicators(chartDataRef.current, selectedIndicators);
    }
  }, [selectedIndicators]);

  useEffect(() => {
    clearFibonacciExtensionLines();
  }, [fibonacciExtensionTargets, showExtensions]);

  useEffect(() => {
    clearIntradayFibonacciLines();
  }, [
    todayFibonacciRetracements,
    todayFibonacciExtensions,
    showTodayFib
  ]);

  useEffect(() => {
    if (chartDataRef.current) {
      drawPivotLevelLines(pivotLevels, showPivotLevels);
    } else {
      clearPivotLevelLines();
    }
  }, [pivotLevels, showPivotLevels]);
  useEffect(() => {
    selectedSignalRulesRef.current = selectedSignalRules;
    if (chartDataRef.current) {
      drawMaxPainLine(optionConfirmation);
      drawTradeSetupLines(tradeSetup);
      signalMarkersRef.current?.setMarkers(
        buildSignalMarkers(
          chartDataRef.current,
          selectedSignalRules,
          optionConfirmation,
          volumeConfirmation
        )
      );
    }
  }, [selectedSignalRules, optionConfirmation, tradeSetup, volumeConfirmation]);

  useEffect(() => {
    const normalizedSymbol = symbol.trim();
    const chart = chartRef.current;
    const candleSeries = candleSeriesRef.current;
    const volumeSeries = volumeSeriesRef.current;
    const rsiSeries = rsiSeriesRef.current;
    const macdSeries = macdSeriesRef.current;
    const macdSignalSeries = macdSignalSeriesRef.current;
    const macdHistogramSeries = macdHistogramSeriesRef.current;

    if (
      !normalizedSymbol ||
      !chart ||
      !candleSeries ||
      !volumeSeries ||
      !rsiSeries ||
      !macdSeries ||
      !macdSignalSeries ||
      !macdHistogramSeries
    ) {
      return;
    }

    const activeChart = chart;
    const activeCandleSeries = candleSeries;
    const activeVolumeSeries = volumeSeries;
    const activeRsiSeries = rsiSeries;
    const activeMacdSeries = macdSeries;
    const activeMacdSignalSeries = macdSignalSeries;
    const activeMacdHistogramSeries = macdHistogramSeries;
    const controller = new AbortController();

    async function loadIndicatorData() {
      setIsLoading(true);
      setChartError("");
      setCurrentPrice(null);

      try {
        const apiUrl = new URL("/indicators", window.location.origin);
        apiUrl.searchParams.set("symbol", normalizedSymbol);
        apiUrl.searchParams.set("interval", interval);
        apiUrl.searchParams.set("period", period);
        apiUrl.searchParams.set("rsi_length", "14");
        apiUrl.searchParams.set("macd_fast", "12");
        apiUrl.searchParams.set("macd_slow", "26");
        apiUrl.searchParams.set("macd_signal", "9");
        apiUrl.searchParams.set("ema_fast", "9");
        apiUrl.searchParams.set("ema_slow", "21");
        apiUrl.searchParams.set("limit", "300");

        const response = await fetch(apiUrl.toString(), {
          signal: controller.signal
        });
        const payload = await readJsonResponse<IndicatorResponse>(
          response,
          "Unable to load indicator data."
        );

        const rows = payload.data;
        const candles = sortByTime(
          rows
            .map(toCandlestickData)
            .filter((item): item is CandlestickData<Time> => item !== null)
        );
        const volumes = sortByTime(
          rows
            .map(toVolumeData)
            .filter((item): item is HistogramData<Time> => item !== null)
        );
        const rsiValues = sortByTime(
          rows
            .map((row) => toLineData(row, getRsiValue(row)))
            .filter((item): item is LineData<Time> => item !== null)
        );
        const macdValues = sortByTime(
          rows
            .map((row) => toLineData(row, toNumber(row.macd)))
            .filter((item): item is LineData<Time> => item !== null)
        );
        const macdSignalValues = sortByTime(
          rows
            .map((row) => toLineData(row, toNumber(row.macd_signal)))
            .filter((item): item is LineData<Time> => item !== null)
        );
        const macdHistogramValues = sortByTime(
          rows
            .map(toMacdHistogramData)
            .filter((item): item is HistogramData<Time> => item !== null)
        );

        if (!candles.length) {
          throw new Error("Indicator data did not contain valid OHLC candles.");
        }

        const nextChartData = {
          rows,
          candles,
          volumes,
          rsiValues,
          macdValues,
          macdSignalValues,
          macdHistogramValues
        };

        chartDataRef.current = nextChartData;
        setCurrentPrice(candles[candles.length - 1].close);
        applySelectedIndicators(nextChartData, selectedIndicatorsRef.current);
      } catch (caughtError) {
        if (controller.signal.aborted) {
          return;
        }

        const message =
          caughtError instanceof Error
            ? caughtError.message
            : "Unable to load chart data.";
        setChartError(message);
        activeCandleSeries.setData([]);
        activeVolumeSeries.setData([]);
        activeRsiSeries.setData([]);
        activeMacdSeries.setData([]);
        activeMacdSignalSeries.setData([]);
        activeMacdHistogramSeries.setData([]);
        signalMarkersRef.current?.setMarkers([]);
        chartDataRef.current = null;
        setCurrentPrice(null);
        clearFibonacciLines();
        clearFibonacciExtensionLines();
        clearRsiReferenceLines();
        clearMaxPainLine();
        clearTradeSetupLines();
        clearPivotLevelLines();
      } finally {
        if (!controller.signal.aborted) {
          setIsLoading(false);
        }
      }
    }

    loadIndicatorData();

    return () => {
      controller.abort();
    };
  }, [symbol, interval, period]);

  return (
    <section className="chart-panel" aria-label={`${symbol} technical chart`}>
      <div className="chart-header">
        <div>
          <span className="metric-label">TradingView chart</span>
          <div className="chart-title-row">
            <h2>{symbol.trim().toUpperCase() || "NIFTY"}</h2>
            <span className="chart-current-price">
              Current {formatPrice(currentPrice)}
            </span>
          </div>
        </div>
        <div className="chart-badges">
          <span className="chart-badge">
            {isLoading ? "Loading" : `${interval} candles + indicators`}
          </span>
          <span className={`chart-badge option-badge option-badge-${optionBiasClass}`}>
            {optionBadgeText}
          </span>
        </div>
      </div>
      <div className="chart-control-groups">
        <fieldset className="chart-controls" aria-label="Chart indicators">
          <legend>Display</legend>
          {indicatorOptions.map((option) => (
            <label className="indicator-toggle" key={option.key}>
              <input
                type="checkbox"
                checked={selectedIndicators[option.key]}
                onChange={() => toggleIndicator(option.key)}
              />
              <span>{option.label}</span>
            </label>
          ))}
        </fieldset>

        <fieldset className="chart-controls" aria-label="Signal rules">
          <legend>Signals</legend>
          {signalRuleOptions.map((option) => (
            <label className="indicator-toggle" key={option.key}>
              <input
                type="checkbox"
                checked={selectedSignalRules[option.key]}
                onChange={() => toggleSignalRule(option.key)}
              />
              <span>{option.label}</span>
            </label>
          ))}
        </fieldset>
      </div>
      {optionConfirmation ? (
        <div className="option-sentiment-strip">
          <span className="metric-label">Option-chain overlay</span>
          <strong className={`signal signal-${optionBias === "Bullish" ? "buy" : optionBias === "Bearish" ? "sell" : "hold"}`}>
            {optionConfirmation.confirmed_signal}
          </strong>
          <span>{optionConfirmation.reason}</span>
        </div>
      ) : null}
      {volumeConfirmation?.volume_spike ? (
        <div className="volume-confirmation-strip" aria-label="Volume spike confirmation">
          <span className="metric-label">Volume confirmation</span>
          <strong>Volume spike</strong>
          <span>
            Latest volume {volumeConfirmation.volume?.toFixed(2) || "N/A"} is above
            20-candle SMA {volumeConfirmation.volume_sma?.toFixed(2) || "N/A"}.
          </span>
        </div>
      ) : null}
      {tradeSetup && tradeSetup.signal !== "HOLD" && tradeSetup.volume_spike !== false ? (
        <div className="trade-level-strip" aria-label="Trade levels">
          <span className="metric-label">{tradeSetup.type || "Trade setup"}</span>
          <span>Entry {tradeSetup.entry?.toFixed(2) || "N/A"}</span>
          <span>Target {tradeSetup.target?.toFixed(2) || "N/A"}</span>
          <span>Stop {tradeSetup.stop_loss?.toFixed(2) || "N/A"}</span>
        </div>
      ) : null}
      <div ref={containerRef} className="chart-canvas chart-canvas-technical" />
      {chartError ? <p className="chart-error">{chartError}</p> : null}
    </section>
  );
}
