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
class BrokerSettingsStatusResponse(BaseModel):
    provider: str
    authenticated_username: str
    api_key_configured: bool
    broker_user_id: str | None = None
    access_token_configured: bool
    access_token_source: Literal["user_login", "environment", "missing"] = "missing"
    endpoint: str | None = None
    rest_base_url: str | None = None


class BrokerLoginRequest(BaseModel):
    user_id: str = Field(..., min_length=1, max_length=80, examples=["your_mstock_user_id"])
    password: str = Field(..., min_length=1, max_length=128, examples=["your_broker_password"])
    verification_method: Literal["otp", "totp"] = Field("totp", examples=["totp"])
    otp: str | None = Field(None, min_length=6, max_length=8, examples=["123456"])
    totp: str | None = Field(None, min_length=6, max_length=8, examples=["123456"])

    def verification_code(self) -> str:
        return (self.totp if self.verification_method == "totp" else self.otp) or self.otp or self.totp or ""


class BrokerLoginResponse(BaseModel):
    status: Literal["success"] = "success"
    message: str
    provider: str
    broker_user_id: str
    access_token_configured: bool
    access_token_source: Literal["user_login"] = "user_login"
    authenticated_username: str


class AuthSessionResponse(BaseModel):
    role: Literal["guest", "user"]
    credits: int
    user_id: int | None = None
    username: str | None = None
    email: EmailStr | None = None


class SendMailRequest(BaseModel):
    recipient: EmailStr = Field(..., examples=["recipient@example.com"])
    subject: str = Field(..., min_length=1, max_length=180, examples=["TradingBox update"])
    body: str = Field(..., min_length=1, max_length=10000, examples=["Hello from TradingBox."])


class SendMailResponse(BaseModel):
    status: Literal["success"] = "success"
    message: str
    recipient: EmailStr
    sender: str
    message_id: str | None = None
    thread_id: str | None = None
class AlertDeliverySettingsUpdate(BaseModel):
    alert_email: EmailStr | None = Field(None, examples=["alerts@example.com"])
    alert_mobile: str | None = Field(None, max_length=32, examples=["+919876543210"])
    send_email: bool = True
    send_mobile: bool = False


class AlertDeliverySettingsResponse(BaseModel):
    status: Literal["success"] = "success"
    message: str
    alert_email: EmailStr | None = None
    alert_mobile: str | None = None
    send_email: bool
    send_mobile: bool
