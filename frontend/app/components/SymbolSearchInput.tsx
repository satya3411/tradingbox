"use client";

import { ChangeEvent, useEffect, useState } from "react";

import { readJsonResponse } from "../utils/http";

type StockMatch = {
  symbol: string;
  name: string;
};

type SearchResponse = {
  query: string;
  count: number;
  matches: StockMatch[];
};

type SymbolSearchInputProps = {
  id: string;
  name: string;
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
};

export default function SymbolSearchInput({
  id,
  name,
  value,
  onChange,
  placeholder
}: SymbolSearchInputProps) {
  const [matches, setMatches] = useState<StockMatch[]>([]);
  const [isFocused, setIsFocused] = useState(false);

  useEffect(() => {
    const query = value.trim();
    if (!query) {
      setMatches([]);
      return;
    }

    const controller = new AbortController();
    const timeoutId = window.setTimeout(async () => {
      try {
        const apiUrl = new URL("/search_stock", window.location.origin);
        apiUrl.searchParams.set("query", query);
        apiUrl.searchParams.set("limit", "8");

        const response = await fetch(apiUrl.toString(), {
          signal: controller.signal
        });

        const payload = await readJsonResponse<SearchResponse>(
          response,
          "Unable to search symbols."
        );
        setMatches(payload.matches || []);
      } catch {
        if (!controller.signal.aborted) {
          setMatches([]);
        }
      }
    }, 180);

    return () => {
      window.clearTimeout(timeoutId);
      controller.abort();
    };
  }, [value]);

  function handleInputChange(event: ChangeEvent<HTMLInputElement>) {
    onChange(event.target.value);
  }

  function selectMatch(match: StockMatch) {
    onChange(match.symbol);
    setMatches([]);
    setIsFocused(false);
  }

  return (
    <div className="symbol-search">
      <input
        id={id}
        name={name}
        type="text"
        value={value}
        onBlur={() => window.setTimeout(() => setIsFocused(false), 120)}
        onChange={handleInputChange}
        onFocus={() => setIsFocused(true)}
        placeholder={placeholder}
        autoComplete="off"
      />

      {isFocused && matches.length ? (
        <div className="symbol-suggestions" role="listbox">
          {matches.map((match) => (
            <button
              type="button"
              className="symbol-suggestion"
              key={match.symbol}
              onMouseDown={(event) => {
                event.preventDefault();
                selectMatch(match);
              }}
            >
              <strong>{match.symbol}</strong>
              <span>{match.name}</span>
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
