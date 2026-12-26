# -*- coding: utf-8 -*-
"""Authentication, password-hashing, and JWT security utilities.

Created on Wed May 20 21:48:45 2026
@author: jsharon
"""

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import ExpiredSignatureError, JWTError, jwt
from passlib.context import CryptContext

# ==============================================================================
# Environment & Cryptography Configuration
# ==============================================================================
# Resolve project-root .env explicitly so imports work regardless of CWD
# (e.g., Uvicorn, pytest, or standalone scripts).
_ENV_PATH = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(dotenv_path=_ENV_PATH, override=False)

# Fail fast at startup if SECRET_KEY is absent; never fall back to a hardcoded secret.
SECRET_KEY = (os.getenv("SECRET_KEY") or "").strip()
if not SECRET_KEY:
    raise RuntimeError(f"SECRET_KEY is missing or empty. Check {_ENV_PATH}")

# Bcrypt password hasher; `deprecated="auto"` supports future scheme migrations.
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# HMAC-SHA256 signing algorithm for session/API bearer tokens.
ALGORITHM = "HS256"

# FastAPI dependency that extracts `Authorization: Bearer <token>` headers.
bearer_scheme = HTTPBearer()


# ==============================================================================
# Request Authentication Dependency
# ==============================================================================
def get_current_user(
    creds: HTTPAuthorizationCredentials = Depends(bearer_scheme),
) -> dict:
    """Decode and validate the caller's Bearer JWT and return user context.

    What it does:
        Verifies signature and expiration using `SECRET_KEY` and `ALGORITHM`,
        confirms a subject (`sub` or `userid`) exists, and normalizes tenant/role
        claims for downstream routers and dependencies (such as `require_admin`).

    Usage:
        Inject as `current_user: dict = Depends(get_current_user)` on protected
        FastAPI endpoints. Raises HTTP 401 on missing subject, expired token,
        or invalid signature.
    """
    try:
        claims = jwt.decode(
            creds.credentials,
            SECRET_KEY,
            algorithms=[ALGORITHM],
        )
        user_id = claims.get("sub") or claims.get("userid")
        if not user_id:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token missing subject",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return {
            "user_id": str(user_id),
            "tenant_id": claims.get("tid") or claims.get("tenant_id"),
            "role": claims.get("role"),
            "role_name": claims.get("role_name"),
            "expires": claims["exp"],
        }
    except ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except JWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


# ==============================================================================
# Password Hashing Helpers
# ==============================================================================
def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt.

    Usage:
        Call during user registration, temporary member provisioning, or
        password-reset confirmation. Never store plaintext passwords.
    """
    return pwd_context.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash.

    Usage:
        Call during `AuthService.login` before issuing a session JWT.
    """
    return pwd_context.verify(password, hashed)


# ==============================================================================
# JWT Issuance Helper
# ==============================================================================
def create_token(data: dict, expires_delta: timedelta | None = None) -> str:
    """Create a signed HS256 JWT with issued-at (`iat`) and expiration (`exp`).

    What it does:
        Copies caller claims, attaches `iat` and `exp` (defaulting to 1 hour),
        and signs with `SECRET_KEY`.

    Usage:
        Called by `AuthService.login`. For separate
        signed invite links, consider using a dedicated `INVITE_SIGNING_SECRET`
        and a distinct `purpose` claim so invite tokens cannot be reused as auth
        Bearer tokens.
    """
    now = datetime.now(timezone.utc)
    ttl = expires_delta if expires_delta is not None else timedelta(hours=1)
    payload = {
        **data,
        "iat": int(now.timestamp()),
        "exp": int((now + ttl).timestamp()),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)