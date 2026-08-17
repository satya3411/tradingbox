from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.models import User
from app.models.schema import (
    AuthenticatedPurchaseCreditsRequest,
    AuthenticatedPurchaseCreditsResponse,
    CreditTrackingResponse,
    PurchaseCreditsRequest,
    UseCreditRequest,
)
from app.routes.auth import get_current_user, get_optional_current_user
from app.services.credit_service import (
    normalize_user_id,
    purchase_credits,
    use_credit,
)


router = APIRouter(tags=["credits"])


@router.post("/use-credit")
def use_credit_endpoint(request: UseCreditRequest) -> dict[str, object]:
    try:
        result = use_credit(normalize_user_id(request.user_id), request.credits)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return {
        **result,
        "analyzer": request.analyzer,
    }


@router.get("/credits", response_model=CreditTrackingResponse)
def get_credits(
    current_user: Annotated[User | None, Depends(get_optional_current_user)],
) -> CreditTrackingResponse:
    if current_user is None:
        return CreditTrackingResponse(credits=0, role="guest")

    return CreditTrackingResponse(credits=current_user.credits, role="user")


def _purchase_credits_response(request: PurchaseCreditsRequest) -> dict[str, object]:
    try:
        return purchase_credits(normalize_user_id(request.user_id), request.credits)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.post("/purchase-credit")
def purchase_credit_endpoint(request: PurchaseCreditsRequest) -> dict[str, object]:
    return _purchase_credits_response(request)


@router.post("/purchase-credits")
def purchase_credits_endpoint(request: PurchaseCreditsRequest) -> dict[str, object]:
    return _purchase_credits_response(request)


@router.post(
    "/purchase_credits",
    response_model=AuthenticatedPurchaseCreditsResponse,
)
def purchase_authenticated_credits(
    request: AuthenticatedPurchaseCreditsRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> AuthenticatedPurchaseCreditsResponse:
    current_user.credits += request.amount
    db.add(current_user)
    db.commit()
    db.refresh(current_user)

    return AuthenticatedPurchaseCreditsResponse(
        user_id=current_user.id,
        username=current_user.username,
        credits=current_user.credits,
    )