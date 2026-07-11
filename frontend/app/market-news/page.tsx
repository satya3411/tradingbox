"use client";

import { useEffect, useState } from "react";

import SymbolSearchInput from "../components/SymbolSearchInput";
import { readJsonResponse } from "../utils/http";

type MarketNewsArticle = {
  id?: number;
  category?: string;
  datetime?: number;
  headline?: string;
  image?: string;
  related?: string;
  source?: string;
  summary?: string;
  url?: string;
};

type NewsCategory = {
  label: string;
  value: string;
};

const newsCategories: NewsCategory[] = [
  { label: "General", value: "general" },
  { label: "Forex", value: "forex" },
  { label: "Crypto", value: "crypto" },
  { label: "Merger & Acquisition", value: "merger" }
];

const bullishKeywords = [
  "beat",
  "beats",
  "bullish",
  "gain",
  "gains",
  "growth",
  "higher",
  "jump",
  "jumps",
  "profit",
  "rally",
  "record",
  "rise",
  "rises",
  "strong",
  "surge",
  "surges",
  "upgrade"
];

const bearishKeywords = [
  "bearish",
  "cut",
  "cuts",
  "decline",
  "declines",
  "downgrade",
  "drop",
  "drops",
  "fall",
  "falls",
  "lawsuit",
  "loss",
  "losses",
  "lower",
  "miss",
  "misses",
  "plunge",
  "probe",
  "weak"
];

function formatPublishedTime(value: number | undefined) {
  if (typeof value !== "number") {
    return "N/A";
  }

  return new Intl.DateTimeFormat("en", {
    dateStyle: "medium",
    timeStyle: "short"
  }).format(new Date(value * 1000));
}

function countKeywordMatches(text: string, keywords: string[]) {
  return keywords.reduce((count, keyword) => {
    const matcher = new RegExp(`\\b${keyword}\\b`, "i");
    return matcher.test(text) ? count + 1 : count;
  }, 0);
}

function getArticleSentiment(article: MarketNewsArticle) {
  const text = `${article.headline || ""} ${article.summary || ""}`;
  const bullishScore = countKeywordMatches(text, bullishKeywords);
  const bearishScore = countKeywordMatches(text, bearishKeywords);

  if (bullishScore > bearishScore) {
    return "Bullish";
  }
  if (bearishScore > bullishScore) {
    return "Bearish";
  }

  return "Neutral";
}

export default function MarketNewsPage() {
  const [category, setCategory] = useState("general");
  const [ticker, setTicker] = useState("");
  const [news, setNews] = useState<MarketNewsArticle[]>([]);
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(false);

  useEffect(() => {
    const controller = new AbortController();

    async function loadMarketNews() {
      setIsLoading(true);
      setError("");

      try {
        const apiUrl = new URL("/market_news", window.location.origin);
        apiUrl.searchParams.set("category", category);
        if (ticker.trim()) {
          apiUrl.searchParams.set("ticker", ticker.trim().toUpperCase());
        }

        const response = await fetch(apiUrl.toString(), {
          signal: controller.signal
        });
        const payload = await readJsonResponse<MarketNewsArticle[]>(
          response,
          "Unable to load market news."
        );

        if (!Array.isArray(payload)) {
          throw new Error("Market news response was invalid.");
        }

        setNews(payload);
      } catch (caughtError) {
        if (controller.signal.aborted) {
          return;
        }

        const message =
          caughtError instanceof Error
            ? caughtError.message
            : "Unable to load market news.";
        setError(message);
        setNews([]);
      } finally {
        if (!controller.signal.aborted) {
          setIsLoading(false);
        }
      }
    }

    loadMarketNews();

    return () => controller.abort();
  }, [category, ticker]);

  return (
    <main className="page-shell">
      <section className="analysis-panel" aria-labelledby="market-news-title">
        <div className="header-block">
          <p className="eyebrow">Finnhub</p>
          <h1 id="market-news-title">Market News</h1>
        </div>

        <div className="analysis-form">
          <div className="news-filter-grid">
            <label htmlFor="market-news-category">
              Category
              <select
                id="market-news-category"
                name="category"
                value={category}
                onChange={(event) => setCategory(event.target.value)}
              >
                {newsCategories.map((item) => (
                  <option key={item.value} value={item.value}>
                    {item.label}
                  </option>
                ))}
              </select>
            </label>
            <label htmlFor="market-news-ticker">
              Stock filter
              <SymbolSearchInput
                id="market-news-ticker"
                name="ticker"
                value={ticker}
                onChange={(value) => setTicker(value.toUpperCase())}
                placeholder="Enter stock symbol"
              />
            </label>
            <span className="chart-badge">
              {isLoading ? "Loading" : `${news.length} headlines`}
            </span>
          </div>
        </div>

        {error ? <p className="error-message">{error}</p> : null}

        <section className="news-list" aria-label={`${category} market news`}>
          {news.length ? (
            news.map((article, index) => (
              <article
                className="news-item"
                key={article.id ?? `${article.url}-${index}`}
              >
                {(() => {
                  const sentiment = getArticleSentiment(article);
                  return (
                    <span
                      className={`news-sentiment news-sentiment-${sentiment.toLowerCase()}`}
                    >
                      {sentiment}
                    </span>
                  );
                })()}
                <div className="news-meta">
                  <span>Source: {article.source || "Unknown"}</span>
                  <span>Published: {formatPublishedTime(article.datetime)}</span>
                  {article.related ? <span>Related: {article.related}</span> : null}
                </div>
                {article.url ? (
                  <a href={article.url} rel="noreferrer" target="_blank">
                    <h2>{article.headline || "Untitled headline"}</h2>
                  </a>
                ) : (
                  <h2>{article.headline || "Untitled headline"}</h2>
                )}
                {article.summary ? <p>{article.summary}</p> : null}
              </article>
            ))
          ) : (
            <article className="news-item">
              <h2>{isLoading ? "Loading headlines" : "No headlines found"}</h2>
            </article>
          )}
        </section>
      </section>
    </main>
  );
}
