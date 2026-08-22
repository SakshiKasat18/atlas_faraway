"""
auth.py
=======
Production-Grade Authentication and RBAC Engine for Atlas Assurance.
Features:
- Native bcrypt password hashing (cost factor 12)
- Environment-configured JWT secrets with strict production validation
- Token expiration validation and algorithm restriction
- Safe bootstrap mechanism for initial AUTHORITY user creation
- Role-based Access Control (RBAC) enforced on dependency injection
- Zero client-side role privilege escalation in public registration
"""

from __future__ import annotations

import datetime
import os
import bcrypt
from typing import Optional, List
import jwt
from fastapi import Depends, HTTPException, status, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from database import get_db
import models

# ── JWT Configuration ─────────────────────────────────────────────────────────

JWT_SECRET = os.environ.get("JWT_SECRET") or os.environ.get("JWT_SECRET_KEY")
ENV_MODE = os.environ.get("ENVIRONMENT", "development").lower()

if not JWT_SECRET:
    if ENV_MODE == "production":
        raise RuntimeError("CRITICAL: JWT_SECRET environment variable is missing in production!")
    JWT_SECRET = "dev-only-insecure-atlas-jwt-secret-do-not-use-in-production-2026"

JWT_ALGORITHM = os.environ.get("JWT_ALGORITHM", "HS256")
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.environ.get("ACCESS_TOKEN_EXPIRE_MINUTES", "1440"))  # Default 24 hours

# Secret token required to register or bootstrap as AUTHORITY/ADMIN during setup.
#
# Anyone holding this value can mint an AUTHORITY account — the role that
# approves baselines and closes assurance cycles. It is guarded exactly like
# JWT_SECRET: a checked-in default is fine for local work, but a production
# deployment that never set it would be handing out privilege escalation to
# anyone who has read this file.
AUTHORITY_BOOTSTRAP_KEY = os.environ.get("AUTHORITY_BOOTSTRAP_KEY")

if not AUTHORITY_BOOTSTRAP_KEY:
    if ENV_MODE == "production":
        raise RuntimeError(
            "CRITICAL: AUTHORITY_BOOTSTRAP_KEY environment variable is missing in production! "
            "It grants AUTHORITY registration and must not fall back to the shared default."
        )
    AUTHORITY_BOOTSTRAP_KEY = "atlas-authority-bootstrap-secret-2026"

security = HTTPBearer(auto_error=True)

# ── Password Hashing ──────────────────────────────────────────────────────────

def get_password_hash(password: str) -> str:
    """Hash password using direct bcrypt with 12 salt rounds."""
    if len(password) < 8:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must be at least 8 characters long.",
        )
    pwd_bytes = password.encode("utf-8")
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(pwd_bytes, salt).decode("utf-8")

def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Constant-time bcrypt password verification."""
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
    except Exception:
        return False

# ── JWT Token Lifecycle ───────────────────────────────────────────────────────

def create_access_token(data: dict, expires_delta: Optional[datetime.timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.datetime.utcnow() + (expires_delta or datetime.timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({
        "exp": expire,
        "iat": datetime.datetime.utcnow(),
        "type": "access_token",
    })
    return jwt.encode(to_encode, JWT_SECRET, algorithm=JWT_ALGORITHM)

def decode_token(token: str) -> dict:
    try:
        payload = jwt.decode(
            token,
            JWT_SECRET,
            algorithms=[JWT_ALGORITHM],
            options={"require": ["exp", "sub", "iat"]},
        )
        if payload.get("type") != "access_token":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token type",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return payload
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token has expired. Please login again.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or malformed authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

# ── Dependency Injection & RBAC ───────────────────────────────────────────────

def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db),
) -> models.User:
    token = credentials.credentials
    payload = decode_token(token)
    user_id: str = payload.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token missing subject identifier",
        )
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user no longer exists",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is deactivated",
        )
    return user

def require_role(*allowed_roles: str):
    """Enforces specific user roles for protected endpoints."""
    def role_checker(current_user: models.User = Depends(get_current_user)):
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied. Operation requires one of the following roles: {list(allowed_roles)}. Your current role is '{current_user.role}'.",
            )
        return current_user
    return role_checker
