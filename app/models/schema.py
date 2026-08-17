from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field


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


class UseCreditRequest(BaseModel):
    user_id: str = Field(..., min_length=1, examples=["demo-user"])
    analyzer: Literal["market_analyzer", "stock_analyzer"] = Field(
        ...,
        examples=["stock_analyzer"],
    )
    credits: int = Field(1, ge=1, examples=[1])


class PurchaseCreditsRequest(BaseModel):
    user_id: str = Field(..., min_length=1, examples=["demo-user"])
    credits: int = Field(100, ge=1, examples=[100])


class AuthenticatedPurchaseCreditsRequest(BaseModel):
    amount: int = Field(..., ge=1, examples=[100])


class AuthenticatedPurchaseCreditsResponse(BaseModel):
    status: Literal["success"] = "success"
    user_id: int
    username: str
    credits: int


class CreditTrackingResponse(BaseModel):
    credits: int
    role: Literal["guest", "user"]


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"


class UserCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=150, examples=["satya"])
    email: EmailStr = Field(..., examples=["satya@example.com"])
    password: str = Field(..., min_length=8, examples=["strong-password"])


class RegisterUserRequest(UserCreate):
    pass


class SignupResponse(BaseModel):
    id: int
    username: str


class UserResponse(BaseModel):
    id: int
    username: str
    email: EmailStr
    credits: int
    created_at: datetime


class AuthSessionResponse(BaseModel):
    role: Literal["guest", "user"]
    credits: int
    user_id: int | None = None
    username: str | None = None
    email: EmailStr | None = None
