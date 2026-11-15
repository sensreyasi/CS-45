# ruff: noqa: B008
import base64
import hashlib
import hmac
import json
import os
import time

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth.account_service import hash_password, verify_password
from app.auth.authorization_contract import Principal
from app.auth.security import get_current_principal
from app.database.connection import get_db
from app.models.database_models import UserAccount

router = APIRouter(prefix="/api/auth", tags=["Authentication"])

SESSION_LIFETIME_SECONDS = 30 * 60


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=1024)


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class AccountCreateRequest(BaseModel):
    username: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=12, max_length=1024)
    role: str = Field(pattern="^(ADMIN|VIEWER)$")


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _create_session_token(username: str, role: str) -> str:
    secret = (os.getenv("AUTH_JWT_SECRET") or "").strip()
    if len(secret) < 32:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service is unavailable",
        )

    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    claims = {
        "sub": username,
        "role": role,
        "iat": now,
        "exp": now + SESSION_LIFETIME_SECONDS,
    }

    encoded_header = _b64url(
        json.dumps(header, separators=(",", ":")).encode("utf-8")
    )
    encoded_claims = _b64url(
        json.dumps(claims, separators=(",", ":")).encode("utf-8")
    )
    signing_input = f"{encoded_header}.{encoded_claims}"

    signature = hmac.new(
        secret.encode("utf-8"),
        signing_input.encode("ascii"),
        hashlib.sha256,
    ).digest()

    return f"{signing_input}.{_b64url(signature)}"


@router.post("/login", response_model=LoginResponse)
def login(
    request: LoginRequest,
    db: Session = Depends(get_db),
) -> LoginResponse:
    account = (
        db.query(UserAccount)
        .filter(UserAccount.username == request.username)
        .first()
    )

    if (
        account is None
        or not account.is_active
        or not verify_password(request.password, account.password_hash)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = _create_session_token(account.username, account.role)
    return LoginResponse(
        access_token=token,
        expires_in=SESSION_LIFETIME_SECONDS,
    )


@router.post("/accounts", status_code=status.HTTP_201_CREATED)
def create_account(
    request: AccountCreateRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict:
    if principal.role != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions",
        )

    username = request.username.strip()
    if not username:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Username must not be blank",
        )

    existing_account = (
        db.query(UserAccount)
        .filter(UserAccount.username == username)
        .first()
    )
    if existing_account is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username already exists",
        )

    account = UserAccount(
        username=username,
        password_hash=hash_password(request.password),
        role=request.role,
        is_active=True,
    )

    try:
        db.add(account)
        db.commit()
        db.refresh(account)
    except Exception:
        db.rollback()
        raise

    return {
        "id": account.id,
        "username": account.username,
        "role": account.role,
        "is_active": account.is_active,
        "created_at": account.created_at,
    }
