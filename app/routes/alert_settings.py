import re
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.schema import AlertDeliverySettingsResponse, AlertDeliverySettingsUpdate
from app.routes.auth import get_current_user

router = APIRouter(prefix="/alert-settings", tags=["alert settings"])
MOBILE_PATTERN = re.compile(r"^\+?\d{10,15}$")


def _clean_mobile(value: str | None) -> str | None:
    if value is None:
        return None

    cleaned = re.sub(r"[\s().-]", "", value.strip())
    if not cleaned:
        return None

    if not MOBILE_PATTERN.fullmatch(cleaned):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mobile number must contain 10 to 15 digits and may start with '+'.",
        )

    return cleaned


def _bool_user_value(current_user: Any, attribute: str, default: bool) -> bool:
    value = getattr(current_user, attribute, default)
    if value is None:
        return default
    return bool(value)


def _settings_response(current_user: Any, message: str) -> AlertDeliverySettingsResponse:
    return AlertDeliverySettingsResponse(
        message=message,
        alert_email=getattr(current_user, "alert_email", None) or current_user.email,
        alert_mobile=getattr(current_user, "alert_mobile", None),
        send_email=_bool_user_value(current_user, "alert_send_email", True),
        send_mobile=_bool_user_value(current_user, "alert_send_mobile", False),
    )


@router.get("", response_model=AlertDeliverySettingsResponse)
def get_alert_delivery_settings(
    current_user: Annotated[Any, Depends(get_current_user)],
) -> AlertDeliverySettingsResponse:
    return _settings_response(current_user, "Alert delivery settings loaded.")


@router.post("", response_model=AlertDeliverySettingsResponse)
def update_alert_delivery_settings(
    request: AlertDeliverySettingsUpdate,
    current_user: Annotated[Any, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> AlertDeliverySettingsResponse:
    cleaned_email = str(request.alert_email).strip().lower() if request.alert_email else None
    cleaned_mobile = _clean_mobile(request.alert_mobile)

    if not request.send_email and not request.send_mobile:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Select at least one alert destination.",
        )

    if request.send_email and not cleaned_email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Alert email is required when email alerts are enabled.",
        )

    if request.send_mobile and not cleaned_mobile:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mobile number is required when mobile alerts are enabled.",
        )

    current_user.alert_email = cleaned_email
    current_user.alert_mobile = cleaned_mobile
    current_user.alert_send_email = request.send_email
    current_user.alert_send_mobile = request.send_mobile
    db.add(current_user)
    db.commit()
    db.refresh(current_user)

    return _settings_response(current_user, "Alert delivery settings saved.")