"use client";

import {
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  LineSeries,
  createChart,
  type CandlestickData,
  type IChartApi,
  type IPriceLine,
  type ISeriesApi,
  type LineData,
  type Time,
  type UTCTimestamp
} from "lightweight-charts";
import { useEffect, useMemo, useRef } from "react";

export type PracticeCandle = {
  timestamp: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume?: number | null;
};

export type PatternPoint = {
  time: string;
  price: number;
  label?: string | null;
};

export type ChartPattern = {
  type: string;
  label: string;
  bias?: string | null;
  confidence?: number | null;
  description?: string | null;
  level?: number | null;
  points: PatternPoint[];
};

export type ChartAnnotation = {
  id: string;
  label: string;
  price: number;
  color?: string;
};

type PracticeCandlestickChartProps = {
  candles: PracticeCandle[];
  patterns?: ChartPattern[];
  annotations?: ChartAnnotation[];
  height?: number;
};

const patternColors: Record<string, string> = {
  HEAD_AND_SHOULDERS: "#b42318",
  DOUBLE_TOP: "#dc2626",
  DOUBLE_BOTTOM: "#027a48",
  TRIANGLE: "#2563eb",
  FLAG: "#7c3aed"
};

function toTimestamp(value: string): UTCTimestamp | null {
  const timestamp = Date.parse(value);
  if (Number.isNaN(timestamp)) {
    return null;
  }

  return Math.floor(timestamp / 1000) as UTCTimestamp;
}

function toCandle(candle: PracticeCandle): CandlestickData<Time> | null {
  const time = toTimestamp(candle.timestamp);
  if (time === null) {
    return null;
  }

  return {
    time,
    open: candle.open,
    high: candle.high,
    low: candle.low,
    close: candle.close
  };
}

function toPatternLine(pattern: ChartPattern): LineData<Time>[] {
  const lineData: LineData<Time>[] = [];

  for (const point of pattern.points) {
    const time = toTimestamp(point.time);
    if (time === null || typeof point.price !== "number") {
      continue;
    }

    lineData.push({ time, value: point.price });
  }

  return lineData.sort((left, right) => Number(left.time) - Number(right.time));
}

export default function PracticeCandlestickChart({
  candles,
  patterns = [],
  annotations = [],
  height = 420
}: PracticeCandlestickChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candleSeriesRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const patternSeriesRef = useRef<ISeriesApi<"Line">[]>([]);
  const priceLinesRef = useRef<IPriceLine[]>([]);

  const chartData = useMemo(
    () => candles.map(toCandle).filter((candle): candle is CandlestickData<Time> => candle !== null),
    [candles]
  );

  useEffect(() => {
    if (!containerRef.current) {
      return undefined;
    }

    const chart = createChart(containerRef.current, {
      height,
      layout: {
        background: { type: ColorType.Solid, color: "#ffffff" },
        textColor: "#344054"
      },
      grid: {
        vertLines: { color: "#eef2f7" },
        horzLines: { color: "#eef2f7" }
      },
      crosshair: { mode: CrosshairMode.Normal },
      rightPriceScale: { borderColor: "#d7dde8" },
      timeScale: { borderColor: "#d7dde8", timeVisible: true }
    });

    const candleSeries = chart.addSeries(CandlestickSeries, {
      upColor: "#027a48",
      downColor: "#b42318",
      borderVisible: false,
      wickUpColor: "#027a48",
      wickDownColor: "#b42318"
    });

    chartRef.current = chart;
    candleSeriesRef.current = candleSeries;

    const resizeObserver = new ResizeObserver((entries) => {
      const width = entries[0]?.contentRect.width;
      if (width) {
        chart.applyOptions({ width });
      }
    });
    resizeObserver.observe(containerRef.current);

    return () => {
      resizeObserver.disconnect();
      chart.remove();
      chartRef.current = null;
      candleSeriesRef.current = null;
      patternSeriesRef.current = [];
      priceLinesRef.current = [];
    };
  }, [height]);

  useEffect(() => {
    const chart = chartRef.current;
    const candleSeries = candleSeriesRef.current;
    if (!chart || !candleSeries) {
      return;
    }

    candleSeries.setData(chartData);

    patternSeriesRef.current.forEach((series) => chart.removeSeries(series));
    patternSeriesRef.current = [];
    priceLinesRef.current.forEach((line) => candleSeries.removePriceLine(line));
    priceLinesRef.current = [];

    for (const pattern of patterns) {
      const lineData = toPatternLine(pattern);
      if (lineData.length >= 2) {
        const color = patternColors[pattern.type] ?? "#344054";
        const patternSeries = chart.addSeries(LineSeries, {
          color,
          lineWidth: 2,
          priceLineVisible: false,
          lastValueVisible: false,
          crosshairMarkerVisible: false
        });
        patternSeries.setData(lineData);
        patternSeriesRef.current.push(patternSeries);
      }

      if (typeof pattern.level === "number") {
        priceLinesRef.current.push(
          candleSeries.createPriceLine({
            price: pattern.level,
            color: patternColors[pattern.type] ?? "#344054",
            lineWidth: 1,
            lineStyle: 2,
            axisLabelVisible: true,
            title: pattern.label
          })
        );
      }
    }

    for (const annotation of annotations) {
      priceLinesRef.current.push(
        candleSeries.createPriceLine({
          price: annotation.price,
          color: annotation.color ?? "#f59e0b",
          lineWidth: 2,
          lineStyle: 1,
          axisLabelVisible: true,
          title: annotation.label
        })
      );
    }

    chart.timeScale().fitContent();
  }, [annotations, chartData, patterns]);

  return <div className="practice-chart-canvas" ref={containerRef} />;
}