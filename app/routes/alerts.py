from typing import Annotated, Any

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from pydantic import BaseModel, Field

from app.models.models import User
from app.routes.auth import get_current_user

from app.services.alert_service import (
    active_alerts_by_symbol,
    alert_manager,
    create_alert,
    delete_alert,
    list_alerts,
)

router = APIRouter(tags=["alerts"])


class SetAlertRequest(BaseModel):
    symbol: str = Field(..., min_length=1, examples=["RELIANCE.NS"])
    alert_price: float = Field(..., gt=0, examples=[2500])
    direction: str = Field(..., pattern="^(above|below)$", examples=["above"])


@router.post("/set_alert/")
def set_alert(
    request: SetAlertRequest,
    current_user: Annotated[User, Depends(get_current_user)],
) -> dict[str, Any]:
    try:
        alert = create_alert(
            symbol=request.symbol,
            alert_price=request.alert_price,
            direction=request.direction,
            user_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return {
        "status": "success",
        "message": "Alert created",
        "alert": alert,
    }


@router.get("/alerts")
def get_alerts(
    current_user: Annotated[User, Depends(get_current_user)],
    symbols: str | None = Query(None, description="Comma separated symbols"),
) -> dict[str, Any]:
    symbol_list = (
        [symbol.strip() for symbol in symbols.split(",") if symbol.strip()]
        if symbols
        else None
    )
    user_id = current_user.id
    alerts = list_alerts(symbol_list, user_id=user_id)
    return {
        "count": len(alerts),
        "alerts": alerts,
        "summary": active_alerts_by_symbol(symbol_list or [], user_id=user_id),
    }



@router.delete("/alerts/{alert_id}")
def remove_alert(
    alert_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
) -> dict[str, Any]:
    user_id = current_user.id
    if not delete_alert(alert_id, user_id=user_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Alert not found",
        )

    return {
        "status": "success",
        "message": "Alert deleted",
        "id": alert_id,
    }


@router.websocket("/ws/alerts")
async def alerts_websocket(websocket: WebSocket) -> None:
    await alert_manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        await alert_manager.disconnect(websocket)
    except Exception:
        await alert_manager.disconnect(websocket)