"use client";

import { FormEvent, useState } from "react";

import SymbolSearchInput from "../components/SymbolSearchInput";
import { readJsonResponse } from "../utils/http";

type NewsArticle = {
  title: string | null;
  publisher: string | null;
  link: string | null;
  providerPublishTime: number | string | null;
};

type NewsResponse = {
  symbol: string;
  count: number;
  articles: NewsArticle[];
};

function formatPublishedTime(value: number | string | null) {
  if (typeof value === "number") {
    return new Intl.DateTimeFormat("en", {
      dateStyle: "medium",
      timeStyle: "short"
    }).format(new Date(value * 1000));
  }

  if (typeof value === "string" && value.trim()) {
    const parsedDate = new Date(value);
    if (!Number.isNaN(parsedDate.getTime())) {
      return new Intl.DateTimeFormat("en", {
        dateStyle: "medium",
        timeStyle: "short"
      }).format(parsedDate);
    }
  }

  return "N/A";
}

export default function NewsPage() {
  const [symbol, setSymbol] = useState("NIFTY");
  const [newsResult, setNewsResult] = useState<NewsResponse | null>(null);
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(false);

  async function loadNews(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const trimmedSymbol = symbol.trim();
    if (!trimmedSymbol) {
      setError("Enter a stock symbol.");
      setNewsResult(null);
      return;
    }

    setIsLoading(true);
    setError("");

    try {
      const apiUrl = new URL("/market/news", window.location.origin);
      apiUrl.searchParams.set("symbol", trimmedSymbol);

      const response = await fetch(apiUrl.toString());
      const payload = await readJsonResponse<NewsResponse>(
        response,
        "Unable to load news."
      );

      setNewsResult(payload);
    } catch (caughtError) {
      const message =
        caughtError instanceof Error ? caughtError.message : "Unable to load news.";
      setError(message);
      setNewsResult(null);
    } finally {
      setIsLoading(false);
    }
  }

  return (
    <main className="page-shell">
      <section className="analysis-panel" aria-labelledby="news-title">
        <div className="header-block">
          <p className="eyebrow">Yahoo Finance</p>
          <h1 id="news-title">Stock News</h1>
        </div>

        <form className="analysis-form" onSubmit={loadNews}>
          <label htmlFor="news-symbol">Stock symbol</label>
          <div className="input-row">
            <SymbolSearchInput
              id="news-symbol"
              name="symbol"
              value={symbol}
              onChange={setSymbol}
              placeholder="NIFTY"
            />
            <button type="submit" disabled={isLoading}>
              {isLoading ? "Loading" : "Load News"}
            </button>
          </div>
        </form>

        {error ? <p className="error-message">{error}</p> : null}

        {newsResult ? (
          <section className="news-list" aria-label={`${newsResult.symbol} news`}>
            {newsResult.articles.length ? (
              newsResult.articles.map((article, index) => (
                <article className="news-item" key={`${article.link}-${index}`}>
                  <div className="news-meta">
                    <span>Source: {article.publisher || "Unknown"}</span>
                    <span>
                      Published: {formatPublishedTime(article.providerPublishTime)}
                    </span>
                  </div>
                  {article.link ? (
                    <a href={article.link} rel="noreferrer" target="_blank">
                      <h2>{article.title || "Untitled article"}</h2>
                    </a>
                  ) : (
                    <h2>{article.title || "Untitled article"}</h2>
                  )}
                </article>
              ))
            ) : (
              <article className="news-item">
                <h2>No news found for {newsResult.symbol}</h2>
              </article>
            )}
          </section>
        ) : null}
      </section>
    </main>
  );
}
