"""
JWT authentication for Maayan operator and government portal access.

Operator credentials: AUTH_USERNAME / AUTH_PASSWORD
Government credentials: GOV_USERNAME / GOV_PASSWORD
IoT telemetry ingest uses a separate API key and is not gated by this module.
"""

import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from pydantic import BaseModel
from loguru import logger

# ── Configuration ─────────────────────────────────────────────────────────────

AUTH_ENABLED = os.getenv("AUTH_ENABLED", "true").lower() == "true"
AUTH_USERNAME = os.getenv("AUTH_USERNAME", "admin")
AUTH_PASSWORD = os.getenv("AUTH_PASSWORD", "")
GOV_USERNAME = os.getenv("GOV_USERNAME", "gov")
GOV_PASSWORD = os.getenv("GOV_PASSWORD", "MaayanGov@2026")
JWT_SECRET = os.getenv("JWT_SECRET") or os.getenv("SECRET_KEY", "change-me-in-production")
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
JWT_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "480"))  # 8 hours

ROLE_OPERATOR = "operator"
ROLE_GOVERNMENT = "government"

auth_router = APIRouter(prefix="/api/auth", tags=["auth"])
_bearer = HTTPBearer(auto_error=False)


# ── Models ────────────────────────────────────────────────────────────────────

class LoginRequest(BaseModel):
    username: str
    password: str
    portal: Optional[str] = None  # operator | government


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    username: str
    role: str


class UserInfo(BaseModel):
    username: str
    authenticated: bool
    role: str = ROLE_OPERATOR


class TokenPayload(BaseModel):
    username: str
    role: str


# ── Token helpers ─────────────────────────────────────────────────────────────

def create_access_token(username: str, role: str = ROLE_OPERATOR) -> tuple[str, int]:
    """Return (jwt, expires_in_seconds)."""
    expires_in = JWT_EXPIRE_MINUTES * 60
    expire = datetime.now(timezone.utc) + timedelta(seconds=expires_in)
    payload = {"sub": username, "role": role, "exp": expire}
    token = jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)
    return token, expires_in


def decode_access_token(token: str) -> Optional[TokenPayload]:
    """Return username + role if the token is valid, else None."""
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        username = payload.get("sub")
        if not isinstance(username, str):
            return None
        role = payload.get("role") or ROLE_OPERATOR
        if role not in (ROLE_OPERATOR, ROLE_GOVERNMENT):
            role = ROLE_OPERATOR
        return TokenPayload(username=username, role=role)
    except JWTError:
        return None


def verify_token(token: str) -> Optional[str]:
    """Return username if token is valid, else None."""
    decoded = decode_access_token(token)
    return decoded.username if decoded else None


def _operator_credentials_valid(username: str, password: str) -> bool:
    if not AUTH_PASSWORD:
        return False
    user_ok = secrets.compare_digest(username, AUTH_USERNAME)
    pass_ok = secrets.compare_digest(password, AUTH_PASSWORD)
    return user_ok and pass_ok


def _gov_credentials_valid(username: str, password: str) -> bool:
    if not GOV_PASSWORD:
        return False
    user_ok = secrets.compare_digest(username, GOV_USERNAME)
    pass_ok = secrets.compare_digest(password, GOV_PASSWORD)
    return user_ok and pass_ok


def resolve_login_role(username: str, password: str, portal: Optional[str] = None) -> Optional[str]:
    """Match credentials to a role, optionally constrained by the chosen portal."""
    wanted = (portal or "").strip().lower() or None
    if wanted == ROLE_GOVERNMENT:
        return ROLE_GOVERNMENT if _gov_credentials_valid(username, password) else None
    if wanted == ROLE_OPERATOR:
        return ROLE_OPERATOR if _operator_credentials_valid(username, password) else None
    if _operator_credentials_valid(username, password):
        return ROLE_OPERATOR
    if _gov_credentials_valid(username, password):
        return ROLE_GOVERNMENT
    return None


# ── FastAPI dependency ──────────────────────────────────────────────────────

async def require_auth(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
) -> UserInfo:
    """Protect dashboard API routes. Skipped when AUTH_ENABLED=false."""
    if not AUTH_ENABLED:
        return UserInfo(username="dev", authenticated=False, role=ROLE_OPERATOR)

    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    decoded = decode_access_token(credentials.credentials)
    if not decoded:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return UserInfo(username=decoded.username, authenticated=True, role=decoded.role)


async def require_operator(user: UserInfo = Depends(require_auth)) -> UserInfo:
    """Block government accounts from operator-only controls."""
    if AUTH_ENABLED and user.role != ROLE_OPERATOR:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Operator access required",
        )
    return user


def verify_ws_token(token: Optional[str]) -> bool:
    """Validate a WebSocket connection token."""
    if not AUTH_ENABLED:
        return True
    if not token:
        return False
    return decode_access_token(token) is not None


def ws_token_role(token: Optional[str]) -> str:
    """Role for an authenticated WebSocket client."""
    if not AUTH_ENABLED:
        return ROLE_OPERATOR
    if not token:
        return ROLE_OPERATOR
    decoded = decode_access_token(token)
    return decoded.role if decoded else ROLE_OPERATOR


# ── Routes ────────────────────────────────────────────────────────────────────

@auth_router.post("/login", response_model=LoginResponse)
async def login(request: LoginRequest):
    """Exchange username/password for a JWT access token."""
    if not AUTH_ENABLED:
        role = request.portal if request.portal in (ROLE_OPERATOR, ROLE_GOVERNMENT) else ROLE_OPERATOR
        token, expires_in = create_access_token(request.username or "dev", role)
        return LoginResponse(
            access_token=token,
            expires_in=expires_in,
            username=request.username or "dev",
            role=role,
        )

    role = resolve_login_role(request.username, request.password, request.portal)
    if not role:
        if request.portal == ROLE_GOVERNMENT and not GOV_PASSWORD:
            logger.warning("GOV_PASSWORD is not set — government login disabled")
        elif request.portal != ROLE_GOVERNMENT and not AUTH_PASSWORD:
            logger.warning("AUTH_PASSWORD is not set — operator login disabled")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )

    token, expires_in = create_access_token(request.username, role)
    logger.info(f"User '{request.username}' logged in as {role}")
    return LoginResponse(
        access_token=token,
        expires_in=expires_in,
        username=request.username,
        role=role,
    )


@auth_router.get("/me", response_model=UserInfo)
async def me(user: UserInfo = Depends(require_auth)):
    """Return the currently authenticated user."""
    return user
