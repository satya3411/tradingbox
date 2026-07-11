from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class MarketSnapshot(BaseModel):
    symbol: str = Field(..., examples=["AAPL"])
    price: float = Field(..., gt=0)
    volume: int = Field(..., ge=0)
    timestamp: datetime


class SignalResponse(BaseModel):
    symbol: str
    action: Literal["buy", "sell", "hold"]
    confidence: float = Field(..., ge=0, le=1)
    reason: str
