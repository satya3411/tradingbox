from __future__ import annotations

import asyncio
import json
import math
import time
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

router = APIRouter(tags=["mock-trading"])

DEMO_SYMBOL = "NIFTY"
DEMO_INTERVAL_SECONDS = 60


class MockTradeRequest(BaseModel):
    symbol: str = "NIFTY"
    side: Literal["BUY", "SELL"]
    quantity: int = Field(gt=0)
    price: float = Field(gt=0)


class MockTradeResponse(BaseModel):
    id: str
    symbol: str
    side: str
    quantity: int
    fill_price: float
    notional: float
    status: str
    message: str
    created_at: str


def _iso_from_cursor(cursor: int) -> str:
    timestamp = cursor * DEMO_INTERVAL_SECONDS
    return datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat()


def _round_price(value: float) -> float:
    return round(value, 2)


def _demo_close(cursor: int) -> float:
    cycle_position = cursor % 6000
    trend = (cycle_position - 3000) * 0.015
    wave = math.sin(cursor / 8) * 42 + math.sin(cursor / 21) * 76
    micro = math.sin(cursor / 2.7) * 9
    return 22450 + trend + wave + micro


def _live_tick_offset(now: float) -> float:
    return math.sin(now / 2.0) * 7 + math.sin(now / 5.7) * 4


def _generate_demo_candles(limit: int, cursor: int) -> list[dict[str, Any]]:
    start_cursor = max(1, cursor - limit + 1)
    candles: list[dict[str, Any]] = []
    previous_close = _demo_close(start_cursor - 1)

    for candle_cursor in range(start_cursor, cursor + 1):
        close = _demo_close(candle_cursor)
        open_price = previous_close + math.sin(candle_cursor / 3.4) * 3
        spread = 18 + abs(math.sin(candle_cursor / 5.5)) * 16
        high = max(open_price, close) + spread * (0.55 + abs(math.sin(candle_cursor / 6)) * 0.45)
        low = min(open_price, close) - spread * (0.5 + abs(math.cos(candle_cursor / 7)) * 0.4)
        volume = int(180000 + abs(math.sin(candle_cursor / 9)) * 95000 + (candle_cursor % 13) * 4400)

        candles.append(
            {
                "timestamp": _iso_from_cursor(candle_cursor),
                "open": _round_price(open_price),
                "high": _round_price(high),
                "low": _round_price(low),
                "close": _round_price(close),
                "volume": volume,
            }
        )
        previous_close = close

    return candles


def _pattern_point(candles: list[dict[str, Any]], index: int, price_key: str, label: str) -> dict[str, Any]:
    candle = candles[max(0, min(index, len(candles) - 1))]
    return {
        "time": candle["timestamp"],
        "price": candle[price_key],
        "label": label,
    }


def _demo_patterns(candles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if len(candles) < 80:
        return []

    last = len(candles) - 1
    recent = candles[-60:]
    recent_high = max(candle["high"] for candle in recent)
    recent_low = min(candle["low"] for candle in recent)
    recent_range = max(recent_high - recent_low, 1)

    patterns = [
        {
            "type": "HEAD_AND_SHOULDERS",
            "label": "Head & Shoulders",
            "bias": "Bearish reversal watch",
            "confidence": 0.68,
            "description": "Three-peak structure with neckline support used for practice annotations.",
            "level": _round_price(recent_low + recent_range * 0.34),
            "points": [
                _pattern_point(candles, last - 56, "high", "Left shoulder"),
                _pattern_point(candles, last - 46, "low", "Neckline"),
                _pattern_point(candles, last - 34, "high", "Head"),
                _pattern_point(candles, last - 23, "low", "Neckline"),
                _pattern_point(candles, last - 12, "high", "Right shoulder"),
            ],
        },
        {
            "type": "DOUBLE_TOP",
            "label": "Double Top",
            "bias": "Resistance / sell practice",
            "confidence": 0.72,
            "description": "Two nearby highs define resistance; practice short entries below the valley.",
            "level": _round_price(recent_high),
            "points": [
                _pattern_point(candles, last - 42, "high", "Top 1"),
                _pattern_point(candles, last - 29, "low", "Valley"),
                _pattern_point(candles, last - 16, "high", "Top 2"),
            ],
        },
        {
            "type": "DOUBLE_BOTTOM",
            "label": "Double Bottom",
            "bias": "Support / buy practice",
            "confidence": 0.66,
            "description": "Two nearby lows define support; practice long entries above the neckline.",
            "level": _round_price(recent_low),
            "points": [
                _pattern_point(candles, last - 52, "low", "Bottom 1"),
                _pattern_point(candles, last - 38, "high", "Neckline"),
                _pattern_point(candles, last - 24, "low", "Bottom 2"),
            ],
        },
        {
            "type": "TRIANGLE",
            "label": "Triangle",
            "bias": "Compression / breakout watch",
            "confidence": 0.7,
            "description": "Converging highs and lows show a compression zone.",
            "level": _round_price((recent_high + recent_low) / 2),
            "points": [
                _pattern_point(candles, last - 36, "high", "Lower high"),
                _pattern_point(candles, last - 25, "low", "Higher low"),
                _pattern_point(candles, last - 14, "high", "Lower high"),
                _pattern_point(candles, last - 5, "low", "Higher low"),
            ],
        },
        {
            "type": "FLAG",
            "label": "Flag",
            "bias": "Trend continuation practice",
            "confidence": 0.64,
            "description": "Impulse followed by a tight pullback channel.",
            "level": _round_price(candles[-1]["close"]),
            "points": [
                _pattern_point(candles, last - 22, "close", "Impulse"),
                _pattern_point(candles, last - 15, "high", "Flag high"),
                _pattern_point(candles, last - 8, "low", "Flag low"),
                _pattern_point(candles, last, "close", "Breakout watch"),
            ],
        },
    ]

    return patterns


def _nifty_demo_payload(limit: int) -> dict[str, Any]:
    now = time.time()
    cursor = int(now) // DEMO_INTERVAL_SECONDS
    candles = _generate_demo_candles(limit=limit, cursor=cursor)
    latest = dict(candles[-1])
    previous = candles[-2] if len(candles) > 1 else latest

    ltp = _round_price(latest["close"] + _live_tick_offset(now))
    latest["close"] = ltp
    latest["high"] = _round_price(max(latest["high"], ltp))
    latest["low"] = _round_price(min(latest["low"], ltp))
    latest["volume"] = int(latest["volume"] + (now % DEMO_INTERVAL_SECONDS) * 850)
    latest["timestamp"] = datetime.fromtimestamp(now, tz=timezone.utc).isoformat()
    candles[-1] = latest

    change = ltp - previous["close"]

    return {
        "symbol": DEMO_SYMBOL,
        "mode": "demo",
        "interval_seconds": DEMO_INTERVAL_SECONDS,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "tick": {
            "symbol": DEMO_SYMBOL,
            "ltp": ltp,
            "change": _round_price(change),
            "change_pct": _round_price((change / previous["close"]) * 100) if previous["close"] else 0,
            "volume": latest["volume"],
            "timestamp": latest["timestamp"],
        },
        "candles": candles,
        "patterns": _demo_patterns(candles),
    }


@router.post("/mock/trade", response_model=MockTradeResponse)
def create_mock_trade(request: MockTradeRequest) -> MockTradeResponse:
    symbol = request.symbol.strip().upper() or DEMO_SYMBOL
    fill_price = _round_price(request.price)
    return MockTradeResponse(
        id=str(uuid4()),
        symbol=symbol,
        side=request.side,
        quantity=request.quantity,
        fill_price=fill_price,
        notional=_round_price(fill_price * request.quantity),
        status="FILLED",
        message="Mock trade filled for practice mode. No real order was placed.",
        created_at=datetime.now(timezone.utc).isoformat(),
    )


@router.get("/nifty/demo", response_model=None)
async def nifty_demo(
    limit: int = Query(default=120, ge=40, le=240),
    stream: bool = Query(default=False),
) -> dict[str, Any] | StreamingResponse:
    if not stream:
        return _nifty_demo_payload(limit=limit)

    async def event_stream():
        while True:
            yield f"data: {json.dumps(_nifty_demo_payload(limit=limit))}\n\n"
            await asyncio.sleep(2)

    return StreamingResponse(event_stream(), media_type="text/event-stream")