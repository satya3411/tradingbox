"use client";

import { Fragment, FormEvent, useCallback, useEffect, useMemo, useState } from "react";

import SymbolSearchInput from "../components/SymbolSearchInput";
import { useCredits } from "../context/CreditsContext";
import { readJsonResponse } from "../utils/http";

const DEFAULT_MARKETWATCH_SYMBOL = "NIFTY";
const MARKETWATCH_STORAGE_KEY = "tradingbox.marketwatch.symbols";
const MARKETWATCH_POLL_INTERVAL_MS = 30000;
const MARKETWATCH_INDEX_ALIASES: Record<string, string[]> = {
  NIFTY: ["NIFTY", "NIFTY50", "NIFTY 50", "^NSEI"],
  NIFTY50: ["NIFTY", "NIFTY50", "NIFTY 50", "^NSEI"],
  "NIFTY 50": ["NIFTY", "NIFTY50", "NIFTY 50", "^NSEI"],
  "^NSEI": ["NIFTY", "NIFTY50", "NIFTY 50", "^NSEI"],
  BANKNIFTY: ["BANKNIFTY", "NIFTYBANK", "NIFTY BANK", "^NSEBANK"],
  NIFTYBANK: ["BANKNIFTY", "NIFTYBANK", "NIFTY BANK", "^NSEBANK"],
  "NIFTY BANK": ["BANKNIFTY", "NIFTYBANK", "NIFTY BANK", "^NSEBANK"],
  "^NSEBANK": ["BANKNIFTY", "NIFTYBANK", "NIFTY BANK", "^NSEBANK"],
  FINNIFTY: ["FINNIFTY", "NIFTY FIN SERVICE"],
  "NIFTY FIN SERVICE": ["FINNIFTY", "NIFTY FIN SERVICE"],
  MIDCPNIFTY: ["MIDCPNIFTY", "NIFTY MID SELECT"],
  "NIFTY MID SELECT": ["MIDCPNIFTY", "NIFTY MID SELECT"]
};
type MarketDepthLevel = {
  price?: number | null;
  quantity?: number | null;
  orders?: number | null;
};

type MarketDepth = {
  bids?: MarketDepthLevel[];
  asks?: MarketDepthLevel[];
};

type MarketWatchRow = {
  symbol: string;
  token?: number | null;
  cmp?: number | null;
  ltp?: number | null;
  high?: number | null;
  low?: number | null;
  close?: number | null;
  change_pct?: number | null;
  percent_change?: number | null;
  volume?: number | null;
  bid_price?: number | null;
  ask_price?: number | null;
  market_depth?: MarketDepth | null;
  received_at?: string | null;
  status: string;
};

type MarketWatchResponse = {
  symbols: string[];
  tokens: number[];
  count: number;
  rows: MarketWatchRow[];
  data_source: string;
  source_error?: string | null;
  unfetched?: unknown[];
};

type AlertDirection = "above" | "below";

type AlertRecord = {
  id: number;
  symbol: string;
  alert_price: number;
  direction: AlertDirection;
  status: "active" | "triggered";
};

type AlertSummary = {
  active: number;
  triggered: number;
};

type AlertsResponse = {
  count: number;
  alerts: AlertRecord[];
  summary: Record<string, AlertSummary>;
};

type AlertNotification = {
  id: number;
  symbol: string;
  cmp: number;
  alert_price: number;
  direction: AlertDirection;
  status: "triggered";
  message: string;
};

type SetAlertResponse = {
  status: "success";
  message: string;
  alert: AlertRecord;
};

type AlertDialogState = {
  symbol: string;
  alert_price: string;
  direction: AlertDirection;
  side: string;
  trigger?: number | null;
  target?: number | null;
  stop_loss?: number | null;
};

type ElliottRecommendation = {
  side?: string | null;
  trigger?: number | null;
  target?: number | null;
  stop_loss?: number | null;
  validity?: string | null;
  condition?: string | null;
};

type ElliottLevels = {
  bias?: string | null;
  wave_3_target?: number | null;
  wave_5_projection?: number | null;
  retracement_support?: number | null;
  recommendations?: ElliottRecommendation[];
  active_recommendations?: ElliottRecommendation[];
};

type VolatilitySignal = {
  signal?: string | null;
  atr?: number | null;
  atr_percent?: number | null;
  historical_volatility?: number | null;
};

type AdvancedSignalResponse = {
  symbol: string;
  elliott_levels?: ElliottLevels | null;
  volatility_signal?: VolatilitySignal | null;
  updated_at?: string | null;
  cached?: boolean;
  source_error?: string | null;
};

type SortKey = "symbol" | "cmp" | "high" | "low" | "close" | "change_pct";
type SortDirection = "asc" | "desc";
type SortConfig = {
  key: SortKey;
  direction: SortDirection;
};

function normalizeSymbolInput(value: string) {
  return value.trim().toUpperCase();
}

function parseSymbolsInput(value: string) {
  return value
    .split(",")
    .map(normalizeSymbolInput)
    .filter(Boolean);
}

function normalizeWatchlist(values: string[]) {
  const seen = new Set<string>();
  const symbols: string[] = [];

  for (const value of values) {
    for (const symbol of parseSymbolsInput(value)) {
      if (!seen.has(symbol)) {
        seen.add(symbol);
        symbols.push(symbol);
      }
    }
  }

  return symbols;
}

function lookupKey(value: string) {
  return value.toUpperCase().replace(/[^A-Z0-9]/g, "");
}

function symbolAliasKeys(symbol: string) {
  const cleaned = normalizeSymbolInput(symbol);
  const [, exchangeSymbol = cleaned] = cleaned.split(":");
  let baseSymbol = exchangeSymbol;

  for (const suffix of [".NS", ".BO"]) {
    if (baseSymbol.endsWith(suffix)) {
      baseSymbol = baseSymbol.slice(0, -suffix.length);
    }
  }

  const withoutEq = baseSymbol.endsWith("-EQ") ? baseSymbol.slice(0, -3) : baseSymbol;
  const candidates = new Set<string>([
    cleaned,
    baseSymbol,
    withoutEq,
    withoutEq.replace(/\s+/g, ""),
    `${withoutEq}-EQ`,
    `NSE:${withoutEq}`,
    `NSE:${withoutEq}-EQ`
  ]);

  for (const aliasSource of [cleaned, baseSymbol, withoutEq, withoutEq.replace(/\s+/g, "")]) {
    for (const alias of MARKETWATCH_INDEX_ALIASES[aliasSource] ?? []) {
      candidates.add(alias);
    }
  }

  return new Set(Array.from(candidates).filter(Boolean).map(lookupKey));
}

function symbolsMatch(left: string, right: string) {
  const leftKeys = symbolAliasKeys(left);
  const rightKeys = symbolAliasKeys(right);

  for (const key of leftKeys) {
    if (rightKeys.has(key)) {
      return true;
    }
  }

  return false;
}

function formatPrice(value: number | null | undefined) {
  if (typeof value !== "number" || Number.isNaN(value)) {
    return "--";
  }

  return value.toFixed(2);
}

function formatPercent(value: number | null | undefined) {
  if (typeof value !== "number" || Number.isNaN(value)) {
    return "--";
  }

  const sign = value > 0 ? "+" : "";
  return `${sign}${value.toFixed(2)}%`;
}

function formatVolume(value: number | null | undefined) {
  if (typeof value !== "number" || Number.isNaN(value)) {
    return "--";
  }

  return new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 }).format(value);
}

function formatSignalNumber(value: number | null | undefined) {
  if (typeof value !== "number" || Number.isNaN(value)) {
    return "--";
  }

  return value.toFixed(2);
}


const NEAR_TRIGGER_POINT_THRESHOLD = 10;

function elliottRecommendationClass(side: string | null | undefined) {
  return side?.toUpperCase() === "BUY"
    ? "marketwatch-elliott-recommendation-buy"
    : "marketwatch-elliott-recommendation-sell";
}

function isNearTrigger(currentPrice: number | null | undefined, trigger: number | null | undefined) {
  if (
    typeof currentPrice !== "number" ||
    Number.isNaN(currentPrice) ||
    typeof trigger !== "number" ||
    Number.isNaN(trigger)
  ) {
    return false;
  }

  return Math.abs(currentPrice - trigger) <= NEAR_TRIGGER_POINT_THRESHOLD;
}

function formatDepthQuantity(value: number | null | undefined) {
  if (typeof value !== "number" || Number.isNaN(value)) {
    return "--";
  }

  return new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 }).format(value);
}


function formatTime(value: string | null | undefined) {
  if (!value) {
    return "Waiting";
  }

  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "Live";
  }

  return date.toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit"
  });
}

function changeClass(value: number | null | undefined) {
  if (typeof value !== "number") {
    return "marketwatch-change-flat";
  }

  if (value > 0) {
    return "marketwatch-change-up";
  }

  if (value < 0) {
    return "marketwatch-change-down";
  }

  return "marketwatch-change-flat";
}

function sourceLabel(dataSource: string | undefined, autoRefresh: boolean) {
  if (dataSource === "mstock_quote_api") {
    return "mStock quote";
  }

  if (dataSource === "watchlist") {
    return "Watchlist";
  }

  if (dataSource === "nse_marketfeed_fallback") {
    return "NSE marketfeed";
  }

  if (dataSource === "yfinance_ohlcv_fallback") {
    return "Yahoo fallback";
  }

  return autoRefresh ? "Cache auto" : "Cache";
}

function getApiBaseUrl() {
  const configuredBaseUrl = process.env.NEXT_PUBLIC_API_BASE_URL?.trim();
  if (configuredBaseUrl) {
    return configuredBaseUrl.replace(/\/$/, "");
  }

  if (typeof window === "undefined") {
    return "http://127.0.0.1:8090";
  }

  const { hostname, origin, protocol } = window.location;
  if (hostname === "localhost" || hostname === "127.0.0.1") {
    return "http://127.0.0.1:8090";
  }

  if (hostname.includes("-web-")) {
    return `${protocol}//${hostname.replace("-web-", "-api-")}`;
  }

  return origin;
}

function buildAuthHeaders(accessToken: string | null): Record<string, string> | undefined {
  if (!accessToken) {
    return undefined;
  }

  return { Authorization: `Bearer ${accessToken}` };
}
function getAlertsWebSocketUrl() {
  const apiUrl = new URL(getApiBaseUrl());
  apiUrl.protocol = apiUrl.protocol === "https:" ? "wss:" : "ws:";
  apiUrl.pathname = "/ws/alerts";
  apiUrl.search = "";
  return apiUrl.toString();
}

function alertStatusText(summary: AlertSummary | undefined) {
  if (!summary || (summary.active === 0 && summary.triggered === 0)) {
    return "No alerts";
  }

  if (summary.active > 0 && summary.triggered > 0) {
    return `${summary.active} active, ${summary.triggered} triggered`;
  }

  if (summary.active > 0) {
    return `${summary.active} active`;
  }

  return `${summary.triggered} triggered`;
}

function alertStatusClass(summary: AlertSummary | undefined) {
  if (summary?.triggered) {
    return "marketwatch-alert-status-triggered";
  }

  if (summary?.active) {
    return "marketwatch-alert-status-active";
  }

  return "marketwatch-alert-status-empty";
}

function findAlertStatus(alertStatuses: Record<string, AlertSummary>, symbol: string) {
  const directStatus = alertStatuses[normalizeSymbolInput(symbol)];
  if (directStatus) {
    return directStatus;
  }

  for (const [statusSymbol, status] of Object.entries(alertStatuses)) {
    if (symbolsMatch(statusSymbol, symbol)) {
      return status;
    }
  }

  return undefined;
}

function getRowSortValue(row: MarketWatchRow, key: SortKey) {
  switch (key) {
    case "symbol":
      return row.symbol;
    case "cmp":
      return row.cmp ?? row.ltp ?? null;
    case "change_pct":
      return row.change_pct ?? row.percent_change ?? null;
    default:
      return row[key] ?? null;
  }
}

function isMissingSortValue(value: string | number | null | undefined) {
  return value === null || value === undefined || value === "";
}

function compareMarketWatchRows(left: MarketWatchRow, right: MarketWatchRow, sortConfig: SortConfig) {
  const leftValue = getRowSortValue(left, sortConfig.key);
  const rightValue = getRowSortValue(right, sortConfig.key);
  const leftMissing = isMissingSortValue(leftValue);
  const rightMissing = isMissingSortValue(rightValue);

  if (leftMissing && rightMissing) {
    return 0;
  }

  if (leftMissing) {
    return 1;
  }

  if (rightMissing) {
    return -1;
  }

  const comparison = typeof leftValue === "string" || typeof rightValue === "string"
    ? String(leftValue).localeCompare(String(rightValue), undefined, {
        numeric: true,
        sensitivity: "base"
      })
    : Number(leftValue) - Number(rightValue);

  return sortConfig.direction === "asc" ? comparison : -comparison;
}

function getSortIndicator(sortConfig: SortConfig, key: SortKey) {
  if (sortConfig.key !== key) {
    return "";
  }

  return sortConfig.direction === "asc" ? "^" : "v";
}

function getAriaSort(sortConfig: SortConfig, key: SortKey): "ascending" | "descending" | "none" {
  if (sortConfig.key !== key) {
    return "none";
  }

  return sortConfig.direction === "asc" ? "ascending" : "descending";
}

function SortHeader({
  label,
  onSort,
  sortConfig,
  sortKey
}: {
  label: string;
  onSort: (key: SortKey) => void;
  sortConfig: SortConfig;
  sortKey: SortKey;
}) {
  const isActive = sortConfig.key === sortKey;

  return (
    <th aria-sort={getAriaSort(sortConfig, sortKey)}>
      <button
        aria-label={`Sort by ${label}`}
        className={`marketwatch-sort-button${isActive ? " marketwatch-sort-button-active" : ""}`}
        onClick={() => onSort(sortKey)}
        type="button"
      >
        <span>{label}</span>
        <span className="marketwatch-sort-indicator" aria-hidden="true">
          {getSortIndicator(sortConfig, sortKey)}
        </span>
      </button>
    </th>
  );
}

function hasMarketDepth(row: MarketWatchRow) {
  return Boolean((row.market_depth?.bids?.length ?? 0) > 0 || (row.market_depth?.asks?.length ?? 0) > 0);
}

function MarketDepthPopover({
  alertStatus,
  row
}: {
  alertStatus?: AlertSummary;
  row: MarketWatchRow;
}) {
  const bids = row.market_depth?.bids ?? [];
  const asks = row.market_depth?.asks ?? [];
  const depthRows = Array.from({ length: Math.max(bids.length, asks.length) }, (_, index) => ({
    bid: bids[index],
    ask: asks[index]
  }));

  return (
    <div className="marketwatch-depth-popover" role="tooltip">
      <div className="marketwatch-depth-header">
        <strong>Market snapshot</strong>
        <span>{row.symbol}</span>
      </div>
      <div className="marketwatch-hover-metrics">
        <div>
          <span>CMP</span>
          <strong>{formatPrice(row.cmp ?? row.ltp)}</strong>
        </div>
        <div>
          <span>High</span>
          <strong>{formatPrice(row.high)}</strong>
        </div>
        <div>
          <span>Low</span>
          <strong>{formatPrice(row.low)}</strong>
        </div>
        <div>
          <span>Close</span>
          <strong>{formatPrice(row.close)}</strong>
        </div>
        <div>
          <span>Change</span>
          <strong>{formatPercent(row.change_pct ?? row.percent_change)}</strong>
        </div>
        <div>
          <span>Volume</span>
          <strong>{formatVolume(row.volume)}</strong>
        </div>
        <div className="marketwatch-hover-alert-status">
          <span>Alerts</span>
          <strong>{alertStatusText(alertStatus)}</strong>
        </div>
      </div>
      {depthRows.length ? (
        <div className="marketwatch-depth-grid">
          <span>Bid price</span>
          <span>Bid qty</span>
          <span>Ask price</span>
          <span>Ask qty</span>
          {depthRows.map(({ bid, ask }, index) => (
            <div className="marketwatch-depth-row" key={`${row.symbol}-depth-${index}`}>
              <span className="marketwatch-depth-bid">{formatPrice(bid?.price)}</span>
              <span>{formatDepthQuantity(bid?.quantity)}</span>
              <span className="marketwatch-depth-ask">{formatPrice(ask?.price)}</span>
              <span>{formatDepthQuantity(ask?.quantity)}</span>
            </div>
          ))}
        </div>
      ) : (
        <p>No market depth available.</p>
      )}
    </div>
  );
}
function AdvancedSignalSummary({
  currentPrice,
  error,
  onSetAlert,
  signal
}: {
  currentPrice?: number | null;
  error?: string;
  onSetAlert?: (recommendation: ElliottRecommendation) => void;
  signal?: AdvancedSignalResponse;
}) {
  if (error) {
    return (
      <div className="marketwatch-advanced-signal marketwatch-advanced-signal-muted">
        Advanced signals unavailable
      </div>
    );
  }

  if (!signal) {
    return (
      <div className="marketwatch-advanced-signal marketwatch-advanced-signal-muted">
        Advanced signals loading
      </div>
    );
  }

  const elliott = signal.elliott_levels ?? {};
  const recommendations = (
    elliott.active_recommendations?.length
      ? elliott.active_recommendations
      : elliott.recommendations ?? []
  ).slice(0, 3);

  if (!recommendations.length) {
    return <div className="marketwatch-advanced-signal marketwatch-advanced-signal-muted">No Elliott recommendation</div>;
  }

  return (
    <div className="marketwatch-advanced-signal" aria-label="Elliott recommendations">
      <span className="marketwatch-signal-strip-label">Elliott signals</span>
      <div className="marketwatch-elliott-recommendations">
        {recommendations.map((recommendation, index) => {
          const nearTrigger = isNearTrigger(currentPrice, recommendation.trigger);

          return (
            <div
              className={`marketwatch-elliott-recommendation ${elliottRecommendationClass(
                recommendation.side
              )}${nearTrigger ? " marketwatch-elliott-recommendation-near" : ""}`}
              key={`${recommendation.side ?? "elliott"}-${recommendation.trigger ?? index}-${index}`}
              title={recommendation.condition ?? undefined}
            >
              <strong>{recommendation.side ?? "ELLIOTT"}</strong>
              {nearTrigger ? <mark>Near trigger</mark> : null}
              <span>{recommendation.validity ?? "active"}</span>
              <em>Trig {formatSignalNumber(recommendation.trigger)}</em>
              <em>Tgt {formatSignalNumber(recommendation.target)}</em>
              <em>SL {formatSignalNumber(recommendation.stop_loss)}</em>
              <button
                className="marketwatch-signal-alert-button"
                disabled={typeof recommendation.trigger !== "number" || Number.isNaN(recommendation.trigger)}
                onClick={() => onSetAlert?.(recommendation)}
                type="button"
              >
                Set alert
              </button>
            </div>
          );
        })}
      </div>
    </div>
  );
}
function readStoredWatchlist() {
  if (typeof window === "undefined") {
    return [DEFAULT_MARKETWATCH_SYMBOL];
  }

  const stored = window.localStorage.getItem(MARKETWATCH_STORAGE_KEY);
  if (!stored) {
    return [DEFAULT_MARKETWATCH_SYMBOL];
  }

  try {
    const parsed = JSON.parse(stored) as unknown;
    if (Array.isArray(parsed)) {
      const symbols = normalizeWatchlist(parsed.filter((value): value is string => typeof value === "string"));
      return symbols.length ? symbols : [DEFAULT_MARKETWATCH_SYMBOL];
    }

    if (typeof parsed === "string") {
      const symbols = normalizeWatchlist([parsed]);
      return symbols.length ? symbols : [DEFAULT_MARKETWATCH_SYMBOL];
    }
  } catch {
    const symbols = normalizeWatchlist([stored]);
    return symbols.length ? symbols : [DEFAULT_MARKETWATCH_SYMBOL];
  }

  return [DEFAULT_MARKETWATCH_SYMBOL];
}

function readLinkedWatchlist() {
  if (typeof window === "undefined") {
    return [];
  }

  const params = new URLSearchParams(window.location.search);
  const linkedSymbols = params.get("symbol") || params.get("symbols") || "";
  return normalizeWatchlist([linkedSymbols]);
}
export default function MarketWatchPage() {
  const { authToken } = useCredits();
  const [symbolInput, setSymbolInput] = useState("");
  const [watchlist, setWatchlist] = useState<string[]>([]);
  const [result, setResult] = useState<MarketWatchResponse | null>(null);
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [hasLoadedStoredWatchlist, setHasLoadedStoredWatchlist] = useState(false);
  const [sortConfig, setSortConfig] = useState<SortConfig>({ key: "symbol", direction: "asc" });
  const [advancedSignals, setAdvancedSignals] = useState<Record<string, AdvancedSignalResponse>>({});
  const [advancedSignalErrors, setAdvancedSignalErrors] = useState<Record<string, string>>({});
  const [alertStatuses, setAlertStatuses] = useState<Record<string, AlertSummary>>({});
  const [alertDialog, setAlertDialog] = useState<AlertDialogState | null>(null);
  const [alertError, setAlertError] = useState("");
  const [alertNotice, setAlertNotice] = useState("");
  const [isAlertSubmitting, setIsAlertSubmitting] = useState(false);
  const [triggeredAlerts, setTriggeredAlerts] = useState<AlertNotification[]>([]);
  const [isAlertsMenuOpen, setIsAlertsMenuOpen] = useState(false);
  const [allAlerts, setAllAlerts] = useState<AlertRecord[]>([]);
  const [isAlertsLoading, setIsAlertsLoading] = useState(false);
  const [alertsMenuError, setAlertsMenuError] = useState("");
  const [deletingAlertId, setDeletingAlertId] = useState<number | null>(null);

  const rows = useMemo(() => {
    const responseRows = result?.rows ?? [];
    if (watchlist.length === 0) {
      return [];
    }

    const filteredRows = responseRows.filter((row) =>
      watchlist.some((symbol) => symbolsMatch(row.symbol, symbol))
    );

    return [...filteredRows].sort((left, right) =>
      compareMarketWatchRows(left, right, sortConfig)
    );
  }, [result, sortConfig, watchlist]);
  const rowSymbolsKey = useMemo(
    () => rows.map((row) => normalizeSymbolInput(row.symbol)).filter(Boolean).join("|"),
    [rows]
  );
  const hasMarketRows = rows.length > 0;
  const brokerFallbackMessage = result?.source_error
    ? hasMarketRows
      ? `Broker live data unavailable. Showing fallback market data: ${result.source_error}`
      : `Broker market data: ${result.source_error}`
    : "";


  const loadMarketWatch = useCallback(async (nextWatchlist: string[]) => {
    const normalizedSymbols = normalizeWatchlist(nextWatchlist);
    if (normalizedSymbols.length === 0) {
      setResult({
        symbols: [],
        tokens: [],
        count: 0,
        rows: [],
        data_source: "watchlist",
        source_error: null,
        unfetched: []
      });
      setError("");
      return;
    }

    setIsLoading(true);
    setError("");

    try {
      const apiUrl = new URL("/api/marketwatch", window.location.origin);
      apiUrl.searchParams.set("symbols", normalizedSymbols.join(","));
      apiUrl.searchParams.set("mode", "OHLC");

      const response = await fetch(apiUrl.toString(), {
        cache: "no-store",
        headers: authToken ? { Authorization: `Bearer ${authToken}` } : undefined
      });
      const payload = await readJsonResponse<MarketWatchResponse>(
        response,
        "Unable to load MarketWatch."
      );

      setResult(payload);
    } catch (caughtError) {
      setError(caughtError instanceof Error ? caughtError.message : "Unable to load MarketWatch.");
    } finally {
      setIsLoading(false);
    }
  }, [authToken]);

  const loadAdvancedSignal = useCallback(async (symbol: string) => {
    const normalizedSymbol = normalizeSymbolInput(symbol);
    if (!normalizedSymbol) {
      return;
    }

    try {
      const response = await fetch(`/signals/advanced/${encodeURIComponent(normalizedSymbol)}`, {
        cache: "no-store"
      });
      const payload = await readJsonResponse<AdvancedSignalResponse>(
        response,
        `Unable to load advanced signals for ${normalizedSymbol}.`
      );

      setAdvancedSignals((currentSignals) => ({
        ...currentSignals,
        [normalizedSymbol]: payload
      }));
      setAdvancedSignalErrors((currentErrors) => {
        const nextErrors = { ...currentErrors };
        delete nextErrors[normalizedSymbol];
        return nextErrors;
      });
    } catch (caughtError) {
      setAdvancedSignalErrors((currentErrors) => ({
        ...currentErrors,
        [normalizedSymbol]: caughtError instanceof Error ? caughtError.message : "Unable to load advanced signals."
      }));
    }
  }, []);

  const loadAlertStatuses = useCallback(async (nextWatchlist: string[]) => {
    const normalizedSymbols = normalizeWatchlist(nextWatchlist);
    if (normalizedSymbols.length === 0) {
      setAlertStatuses({});
      return;
    }

    const controller = new AbortController();
    const timeoutId = window.setTimeout(() => controller.abort(), 5000);

    try {
      const apiUrl = new URL("/api/alerts", window.location.origin);
      apiUrl.searchParams.set("symbols", normalizedSymbols.join(","));
      const response = await fetch(apiUrl.toString(), {
        cache: "no-store",
        headers: buildAuthHeaders(authToken),
        signal: controller.signal
      });
      const payload = await readJsonResponse<AlertsResponse>(
        response,
        "Unable to load alert statuses."
      );
      setAlertStatuses(payload.summary ?? {});
    } catch {
      setAlertStatuses({});
    } finally {
      window.clearTimeout(timeoutId);
    }
  }, [authToken]);

  const loadAllAlerts = useCallback(async () => {
    setIsAlertsLoading(true);
    setAlertsMenuError("");

    try {
      const response = await fetch("/api/alerts", {
        cache: "no-store",
        headers: buildAuthHeaders(authToken)
      });
      const payload = await readJsonResponse<AlertsResponse>(
        response,
        "Unable to load alerts."
      );
      setAllAlerts(payload.alerts ?? []);
      setAlertStatuses(payload.summary ?? {});
    } catch (caughtError) {
      setAlertsMenuError(caughtError instanceof Error ? caughtError.message : "Unable to load alerts.");
    } finally {
      setIsAlertsLoading(false);
    }
  }, [authToken]);

  async function createSignalAlert(symbol: string, alertPrice: number, direction: AlertDirection) {
    const normalizedSymbol = normalizeSymbolInput(symbol);
    if (!Number.isFinite(alertPrice) || alertPrice <= 0) {
      setAlertError("Signal trigger price is unavailable for this alert.");
      setAlertNotice("");
      return;
    }

    try {
      setIsAlertSubmitting(true);
      const response = await fetch("/api/set-alert", {
        body: JSON.stringify({
          symbol: normalizedSymbol,
          alert_price: alertPrice,
          direction
        }),
        headers: {
          ...(buildAuthHeaders(authToken) ?? {}),
          "Content-Type": "application/json"
        },
        method: "POST"
      });
      const payload = await readJsonResponse<SetAlertResponse>(
        response,
        "Unable to set alert."
      );
      setAlertStatuses((currentStatuses) => {
        const current = currentStatuses[normalizedSymbol] ?? { active: 0, triggered: 0 };
        return {
          ...currentStatuses,
          [normalizedSymbol]: {
            ...current,
            active: current.active + 1
          }
        };
      });
      setAlertNotice(`${payload.alert.symbol} alert set ${payload.alert.direction} ${formatPrice(payload.alert.alert_price)}.`);
      setAllAlerts((currentAlerts) => [
        payload.alert,
        ...currentAlerts.filter((alert) => alert.id !== payload.alert.id)
      ]);
      setAlertDialog(null);
      setAlertError("");
    } catch (caughtError) {
      setAlertError(caughtError instanceof Error ? caughtError.message : "Unable to set alert.");
      setAlertNotice("");
    } finally {
      setIsAlertSubmitting(false);
    }
  }

  function handleSetSignalAlert(row: MarketWatchRow, recommendation: ElliottRecommendation) {
    const trigger = recommendation.trigger;
    const side = recommendation.side?.toUpperCase() || "ELLIOTT";
    const direction: AlertDirection = side === "SELL" ? "below" : "above";
    const triggerPrice = typeof trigger === "number" && !Number.isNaN(trigger) ? trigger : null;

    setAlertError("");
    setAlertNotice("");
    setAlertDialog({
      symbol: normalizeSymbolInput(row.symbol),
      alert_price: triggerPrice === null ? "" : String(triggerPrice),
      direction,
      side,
      trigger: recommendation.trigger,
      target: recommendation.target,
      stop_loss: recommendation.stop_loss
    });
  }

  function handleAlertDialogSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!alertDialog) {
      return;
    }

    void createSignalAlert(
      alertDialog.symbol,
      Number(alertDialog.alert_price),
      alertDialog.direction
    );
  }

  async function handleDeleteAlert(alertId: number) {
    setDeletingAlertId(alertId);
    setAlertsMenuError("");

    try {
      const response = await fetch(`/api/alerts/${alertId}`, {
        cache: "no-store",
        method: "DELETE"
      });
      await readJsonResponse<{ status: string; id: number }>(
        response,
        "Unable to delete alert."
      );
      setAllAlerts((currentAlerts) => currentAlerts.filter((alert) => alert.id !== alertId));
      setAlertNotice("Alert deleted.");
      setAlertError("");
      void loadAlertStatuses(watchlist);
    } catch (caughtError) {
      setAlertsMenuError(caughtError instanceof Error ? caughtError.message : "Unable to delete alert.");
    } finally {
      setDeletingAlertId(null);
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const nextSymbols = parseSymbolsInput(symbolInput);
    if (nextSymbols.length === 0) {
      setError("Enter a symbol to add.");
      return;
    }

    setWatchlist((currentWatchlist) => normalizeWatchlist([...currentWatchlist, ...nextSymbols]));
    setSymbolInput("");
  }

  function handleRemoveSymbol(symbol: string) {
    setWatchlist((currentWatchlist) => currentWatchlist.filter((item) => !symbolsMatch(item, symbol)));
  }

  function handleSort(key: SortKey) {
    setSortConfig((currentSort) => ({
      key,
      direction: currentSort.key === key && currentSort.direction === "asc" ? "desc" : "asc"
    }));
  }

  useEffect(() => {
    const linkedWatchlist = readLinkedWatchlist();
    const storedWatchlist = readStoredWatchlist();
    const nextWatchlist = linkedWatchlist.length
      ? normalizeWatchlist([...linkedWatchlist, ...storedWatchlist])
      : storedWatchlist;

    setWatchlist(nextWatchlist);
    if (linkedWatchlist.length) {
      setSymbolInput(linkedWatchlist[0]);
    }
    setHasLoadedStoredWatchlist(true);
  }, []);

  useEffect(() => {
    if (!hasLoadedStoredWatchlist) {
      return;
    }

    window.localStorage.setItem(MARKETWATCH_STORAGE_KEY, JSON.stringify(watchlist));
    void loadMarketWatch(watchlist);
    void loadAlertStatuses(watchlist);
  }, [hasLoadedStoredWatchlist, loadAlertStatuses, loadMarketWatch, watchlist]);

  useEffect(() => {
    if (!autoRefresh || !hasLoadedStoredWatchlist || watchlist.length === 0) {
      return undefined;
    }

    const intervalId = window.setInterval(() => {
      void loadMarketWatch(watchlist);
      void loadAlertStatuses(watchlist);
    }, MARKETWATCH_POLL_INTERVAL_MS);

    return () => window.clearInterval(intervalId);
  }, [autoRefresh, hasLoadedStoredWatchlist, loadAlertStatuses, loadMarketWatch, watchlist]);

  useEffect(() => {
    if (!isAlertsMenuOpen) {
      return;
    }

    void loadAllAlerts();
  }, [isAlertsMenuOpen, loadAllAlerts]);

  useEffect(() => {
    if (!rowSymbolsKey) {
      return;
    }

    const symbols = rowSymbolsKey.split("|").filter(Boolean);
    for (const symbol of symbols) {
      if (!advancedSignals[symbol] && !advancedSignalErrors[symbol]) {
        void loadAdvancedSignal(symbol);
      }
    }
  }, [advancedSignalErrors, advancedSignals, loadAdvancedSignal, rowSymbolsKey]);

  useEffect(() => {
    if (typeof window === "undefined") {
      return undefined;
    }

    let socket: WebSocket | null = null;
    let reconnectTimer: number | undefined;
    let shouldReconnect = true;

    function connect() {
      socket = new WebSocket(getAlertsWebSocketUrl());
      socket.onmessage = (event) => {
        try {
          const notification = JSON.parse(event.data) as AlertNotification;
          const normalizedSymbol = normalizeSymbolInput(notification.symbol);
          setTriggeredAlerts((currentAlerts) => [notification, ...currentAlerts].slice(0, 4));
          setAllAlerts((currentAlerts) =>
            currentAlerts.map((alert) =>
              alert.id === notification.id ? { ...alert, status: "triggered" } : alert
            )
          );
          setAlertStatuses((currentStatuses) => {
            const current = currentStatuses[normalizedSymbol] ?? { active: 0, triggered: 0 };
            return {
              ...currentStatuses,
              [normalizedSymbol]: {
                active: Math.max(current.active - 1, 0),
                triggered: current.triggered + 1
              }
            };
          });
        } catch {
          // Ignore malformed alert messages.
        }
      };
      socket.onclose = () => {
        if (shouldReconnect) {
          reconnectTimer = window.setTimeout(connect, 3000);
        }
      };
    }

    connect();

    return () => {
      shouldReconnect = false;
      if (reconnectTimer !== undefined) {
        window.clearTimeout(reconnectTimer);
      }
      socket?.close();
    };
  }, []);
  return (
    <main className="page-shell marketwatch-page">
      <section className="analysis-panel marketwatch-panel" aria-labelledby="marketwatch-title">
        <div className="marketwatch-header-row">
          <div className="header-block">
            <p className="eyebrow">TradingBox</p>
            <h1 id="marketwatch-title">MarketWatch</h1>
          </div>
          <div className="marketwatch-status-pill">
            <span>{sourceLabel(result?.data_source, autoRefresh)}</span>
            <strong>{isLoading ? "Refreshing" : `${watchlist.length} watched`}</strong>
          </div>
        </div>

        <form className="analysis-form" onSubmit={handleSubmit}>
          <label htmlFor="marketwatch-symbols">Add symbol</label>
          <div className="marketwatch-input-row">
            <SymbolSearchInput
              id="marketwatch-symbols"
              name="symbols"
              onChange={setSymbolInput}
              placeholder="NIFTY"
              value={symbolInput}
            />
            <button type="submit">Add</button>
            <button
              disabled={isLoading || !hasLoadedStoredWatchlist}
              onClick={() => {
                void loadMarketWatch(watchlist);
                void loadAlertStatuses(watchlist);
                if (isAlertsMenuOpen) {
                  void loadAllAlerts();
                }
              }}
              type="button"
            >
              {isLoading ? "Refreshing" : "Refresh"}
            </button>
            <button
              className="marketwatch-secondary-button"
              onClick={() => setIsAlertsMenuOpen((currentValue) => !currentValue)}
              type="button"
            >
              {isAlertsMenuOpen ? "Hide Alerts" : "Alerts"}
            </button>
            <label className="marketwatch-toggle">
              <input
                checked={autoRefresh}
                onChange={(event) => setAutoRefresh(event.target.checked)}
                type="checkbox"
              />
              Auto-refresh
            </label>
          </div>
        </form>



        {error ? <p className="error-message">{error}</p> : null}
        {brokerFallbackMessage ? (
          <p className={hasMarketRows ? "marketwatch-warning-message" : "error-message"}>
            {brokerFallbackMessage}
          </p>
        ) : null}
        {alertNotice ? <p className="marketwatch-alert-message">{alertNotice}</p> : null}
        {alertError ? <p className="error-message">{alertError}</p> : null}
        {triggeredAlerts.length ? (
          <div className="marketwatch-alert-toasts" aria-live="polite">
            {triggeredAlerts.map((alert) => (
              <div className="marketwatch-alert-toast" key={`${alert.id}-${alert.cmp}-${alert.status}`}>
                <strong>{alert.symbol}</strong>
                <span>{alert.message}</span>
                <em>
                  CMP {formatPrice(alert.cmp)} | Alert {formatPrice(alert.alert_price)}
                </em>
              </div>
            ))}
          </div>
        ) : null}

        {isAlertsMenuOpen ? (
          <section className="marketwatch-alerts-panel" aria-label="MarketWatch alerts">
            <div className="marketwatch-alerts-panel-header">
              <div>
                <span>Alerts</span>
                <strong>{isAlertsLoading ? "Loading..." : `${allAlerts.length} saved`}</strong>
              </div>
              <button disabled={isAlertsLoading} onClick={() => void loadAllAlerts()} type="button">
                {isAlertsLoading ? "Refreshing" : "Refresh Alerts"}
              </button>
            </div>
            {alertsMenuError ? <p className="error-message">{alertsMenuError}</p> : null}
            <div className="marketwatch-alerts-list">
              {allAlerts.map((alert) => {
                const statusSummary = {
                  active: alert.status === "active" ? 1 : 0,
                  triggered: alert.status === "triggered" ? 1 : 0
                };

                return (
                  <div className="marketwatch-alert-item" key={alert.id}>
                    <div className="marketwatch-alert-item-main">
                      <strong>{alert.symbol}</strong>
                      <span className={`marketwatch-alert-status ${alertStatusClass(statusSummary)}`}>
                        {alert.status}
                      </span>
                    </div>
                    <div className="marketwatch-alert-item-price">
                      <span>{alert.direction === "above" ? "Above" : "Below"}</span>
                      <strong>{formatPrice(alert.alert_price)}</strong>
                    </div>
                    <button
                      className="marketwatch-alert-delete-button"
                      disabled={deletingAlertId === alert.id}
                      onClick={() => void handleDeleteAlert(alert.id)}
                      type="button"
                    >
                      {deletingAlertId === alert.id ? "Deleting..." : "Delete"}
                    </button>
                  </div>
                );
              })}
              {!allAlerts.length && !isAlertsLoading ? (
                <p className="marketwatch-alerts-empty">No alerts saved yet.</p>
              ) : null}
            </div>
          </section>
        ) : null}

        {alertDialog ? (
          <div className="marketwatch-alert-dialog-backdrop" role="presentation">
            <form
              aria-labelledby="marketwatch-alert-dialog-title"
              aria-modal="true"
              className="marketwatch-alert-dialog"
              onSubmit={handleAlertDialogSubmit}
              role="dialog"
            >
              <div className="marketwatch-alert-dialog-header">
                <div>
                  <p className="marketwatch-dialog-eyebrow">Elliott trigger alert</p>
                  <h2 id="marketwatch-alert-dialog-title">Set price alert</h2>
                </div>
                <button
                  aria-label="Close alert dialog"
                  className="marketwatch-dialog-close-button"
                  onClick={() => setAlertDialog(null)}
                  type="button"
                >
                  x
                </button>
              </div>

              <div className="marketwatch-alert-dialog-summary">
                <strong>{alertDialog.symbol}</strong>
                <span>{alertDialog.side}</span>
                <em>Trigger {formatSignalNumber(alertDialog.trigger)}</em>
                <em>Target {formatSignalNumber(alertDialog.target)}</em>
                <em>SL {formatSignalNumber(alertDialog.stop_loss)}</em>
              </div>

              <div className="marketwatch-alert-dialog-fields">
                <label>
                  Alert price
                  <input
                    autoFocus
                    inputMode="decimal"
                    onChange={(event) =>
                      setAlertDialog((currentDialog) =>
                        currentDialog ? { ...currentDialog, alert_price: event.target.value } : currentDialog
                      )
                    }
                    placeholder="Trigger price"
                    type="text"
                    value={alertDialog.alert_price}
                  />
                </label>
                <label>
                  Direction
                  <select
                    onChange={(event) =>
                      setAlertDialog((currentDialog) =>
                        currentDialog
                          ? { ...currentDialog, direction: event.target.value as AlertDirection }
                          : currentDialog
                      )
                    }
                    value={alertDialog.direction}
                  >
                    <option value="above">Above trigger</option>
                    <option value="below">Below trigger</option>
                  </select>
                </label>
              </div>

              <p className="marketwatch-alert-dialog-help">
                Alert will fire when CMP moves {alertDialog.direction} {formatPrice(Number(alertDialog.alert_price))}.
              </p>

              <div className="marketwatch-alert-dialog-actions">
                <button
                  className="marketwatch-dialog-secondary-button"
                  onClick={() => setAlertDialog(null)}
                  type="button"
                >
                  Cancel
                </button>
                <button disabled={isAlertSubmitting} type="submit">
                  {isAlertSubmitting ? "Setting..." : "Set alert"}
                </button>
              </div>
            </form>
          </div>
        ) : null}

        <section className="marketwatch-table-card" aria-label="MarketWatch table">
          <div className="marketwatch-table-wrap">
            <table className="marketwatch-table">
              <thead>
                <tr>
                  <SortHeader label="Symbol" sortKey="symbol" sortConfig={sortConfig} onSort={handleSort} />
                  <SortHeader label="CMP" sortKey="cmp" sortConfig={sortConfig} onSort={handleSort} />
                  <SortHeader label="High" sortKey="high" sortConfig={sortConfig} onSort={handleSort} />
                  <SortHeader label="Low" sortKey="low" sortConfig={sortConfig} onSort={handleSort} />
                  <SortHeader label="Close" sortKey="close" sortConfig={sortConfig} onSort={handleSort} />
                  <SortHeader label="Change %" sortKey="change_pct" sortConfig={sortConfig} onSort={handleSort} />
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => {
                  const normalizedRowSymbol = normalizeSymbolInput(row.symbol);
                  const rowAlertStatus = findAlertStatus(alertStatuses, row.symbol);

                  return (
                    <Fragment key={`${row.symbol}-${row.token ?? "symbol"}`}>
                      <tr>
                        <td className="marketwatch-symbol-cell">
                          <div className="marketwatch-symbol-hover" tabIndex={0}>
                            <strong>{row.symbol}</strong>
                            <span className={`marketwatch-alert-status ${alertStatusClass(rowAlertStatus)}`}>
                              {alertStatusText(rowAlertStatus)}
                            </span>
                            <MarketDepthPopover alertStatus={rowAlertStatus} row={row} />
                          </div>
                        </td>
                        <td>{formatPrice(row.cmp ?? row.ltp)}</td>
                        <td>{formatPrice(row.high)}</td>
                        <td>{formatPrice(row.low)}</td>
                        <td>{formatPrice(row.close)}</td>
                        <td className={changeClass(row.change_pct ?? row.percent_change)}>{formatPercent(row.change_pct ?? row.percent_change)}</td>
                        <td>
                          <div className="marketwatch-actions">
                            <button className="marketwatch-remove-button" onClick={() => handleRemoveSymbol(row.symbol)} type="button">
                              Remove
                            </button>
                          </div>
                        </td>
                      </tr>
                      <tr className="marketwatch-signal-row">
                        <td colSpan={7}>
                          <AdvancedSignalSummary
                            currentPrice={row.cmp ?? row.ltp}
                            error={advancedSignalErrors[normalizedRowSymbol]}
                            onSetAlert={(recommendation) => handleSetSignalAlert(row, recommendation)}
                            signal={advancedSignals[normalizedRowSymbol]}
                          />
                        </td>
                      </tr>
                    </Fragment>
                  );
                })}
                {rows.length === 0 ? (
                  <tr>
                    <td colSpan={7}>
                      {isLoading ? "Loading MarketWatch data..." : "No market data loaded yet."}
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>
        </section>
      </section>
    </main>
  );
}