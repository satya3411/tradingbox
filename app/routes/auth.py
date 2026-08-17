from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.models import User
from app.models.schema import (
    AuthSessionResponse,
    SignupResponse,
    TokenResponse,
    UserCreate,
    UserResponse,
)
from app.services.auth import (
    authenticate_user,
    create_access_token,
    get_user_from_token,
    hash_password,
)


router = APIRouter(tags=["auth"])
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token", auto_error=False)


def _auth_configuration_error(exc: RuntimeError) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail=str(exc),
    )


def _invalid_token_error(exc: ValueError) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=str(exc),
        headers={"WWW-Authenticate": "Bearer"},
    )


def _normalize_signup_fields(request: UserCreate) -> tuple[str, str]:
    return request.username.strip(), str(request.email).strip().lower()


def _create_user(request: UserCreate, db: Session) -> User:
    username, email = _normalize_signup_fields(request)
    if not username:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="username is required",
        )
    if not email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="email is required",
        )

    existing_username = db.query(User).filter(User.username == username).first()
    if existing_username:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username already exists. Please choose another username.",
        )

    existing_email = db.query(User).filter(User.email == email).first()
    if existing_email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already exists. Please use another email address.",
        )

    user = User(
        username=username,
        email=email,
        hashed_password=hash_password(request.password),
    )
    db.add(user)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username or email already exists. Please use different signup details.",
        ) from exc

    db.refresh(user)
    return user


def get_optional_current_user(
    token: Annotated[str | None, Depends(oauth2_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> User | None:
    if not token:
        return None

    try:
        return get_user_from_token(db, token)
    except RuntimeError as exc:
        raise _auth_configuration_error(exc) from exc
    except ValueError as exc:
        raise _invalid_token_error(exc) from exc


def get_current_user(
    current_user: Annotated[User | None, Depends(get_optional_current_user)],
) -> User:
    if current_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return current_user


@router.post("/signup", response_model=SignupResponse, status_code=status.HTTP_201_CREATED)
def signup_user(
    request: UserCreate,
    db: Annotated[Session, Depends(get_db)],
) -> SignupResponse:
    user = _create_user(request, db)
    return SignupResponse(id=user.id, username=user.username)


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register_user(
    request: UserCreate,
    db: Annotated[Session, Depends(get_db)],
) -> UserResponse:
    user = _create_user(request, db)
    return UserResponse(
        id=user.id,
        username=user.username,
        email=user.email,
        credits=user.credits,
        created_at=user.created_at,
    )


@router.post("/token", response_model=TokenResponse)
def login_for_access_token(
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: Annotated[Session, Depends(get_db)],
) -> TokenResponse:
    user = authenticate_user(db, form_data.username, form_data.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        access_token = create_access_token(
            data={"sub": user.username, "user_id": user.id},
        )
    except RuntimeError as exc:
        raise _auth_configuration_error(exc) from exc

    return TokenResponse(access_token=access_token, token_type="bearer")


@router.get("/auth/session", response_model=AuthSessionResponse)
def get_auth_session(
    current_user: Annotated[User | None, Depends(get_optional_current_user)],
) -> AuthSessionResponse:
    if current_user is None:
        return AuthSessionResponse(role="guest", credits=0)

    return AuthSessionResponse(
        role="user",
        credits=current_user.credits,
        user_id=current_user.id,
        username=current_user.username,
        email=current_user.email,
    )