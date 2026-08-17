import os
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from app.models.models import User


SECRET_KEY = os.getenv("SECRET_KEY", "")
ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "30"))

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def _ensure_secret_key() -> None:
    if not SECRET_KEY or SECRET_KEY.startswith("your_"):
        raise RuntimeError("SECRET_KEY must be configured for JWT authentication")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


def create_access_token(data: dict[str, Any]) -> str:
    _ensure_secret_key()

    expires_at = datetime.now(timezone.utc) + timedelta(
        minutes=ACCESS_TOKEN_EXPIRE_MINUTES,
    )
    token_payload = data.copy()
    token_payload.update({"exp": expires_at})

    return jwt.encode(token_payload, SECRET_KEY, algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any]:
    _ensure_secret_key()

    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise ValueError("Token has expired") from exc
    except jwt.PyJWTError as exc:
        raise ValueError("Invalid token") from exc


def get_user_from_token(db: Session, token: str) -> User:
    payload = decode_access_token(token)
    token_user_id = payload.get("user_id")
    token_username = payload.get("sub")
    user = None

    if isinstance(token_user_id, int):
        user = db.get(User, token_user_id)
    elif isinstance(token_user_id, str) and token_user_id.isdigit():
        user = db.get(User, int(token_user_id))

    if user is None and isinstance(token_username, str) and token_username:
        user = db.query(User).filter(User.username == token_username).first()

    if user is None:
        raise ValueError("Token user was not found")

    return user


def authenticate_user(db: Session, username: str, password: str) -> User | None:
    user = db.query(User).filter(User.username == username).first()
    if not user:
        return None
    if not verify_password(password, user.hashed_password):
        return None

    return user
