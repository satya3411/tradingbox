from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.models.models import User
from app.models.schema import SendMailRequest, SendMailResponse
from app.routes.auth import get_current_user
from app.services.mail_service import (
    GmailConfigurationError,
    GmailSendError,
    send_gmail_message,
)


router = APIRouter(tags=["mail"])


@router.post("/sendmail", response_model=SendMailResponse)
def sendmail(
    request: SendMailRequest,
    current_user: Annotated[User, Depends(get_current_user)],
) -> SendMailResponse:
    try:
        result = send_gmail_message(
            recipient=str(request.recipient),
            subject=request.subject.strip(),
            body=request.body,
        )
    except GmailConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc
    except GmailSendError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc

    return SendMailResponse(
        status="success",
        message="Email sent successfully.",
        recipient=str(request.recipient),
        sender=current_user.username,
        message_id=result.get("id"),
        thread_id=result.get("threadId"),
    )