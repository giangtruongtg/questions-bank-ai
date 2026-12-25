from dataclasses import dataclass
import os

import jwt
from jwt import PyJWKClient
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import text
from sqlalchemy.orm import Session

JWKS_URL = os.getenv("JWKS_URL", "http://localhost:8090/.well-known/jwks.json")
JWT_ISSUER = os.getenv("JWT_ISSUER", "lms-auth-service")

_jwk_client = PyJWKClient(JWKS_URL, cache_keys=True)
_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthUser:
    id: str
    username: str
    role: str  # ADMIN, HEAD, LECTURER


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> AuthUser:
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Thiếu Access Token",
        )
    token = credentials.credentials
    try:
        signing_key = _jwk_client.get_signing_key_from_jwt(token)
        payload = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            issuer=JWT_ISSUER,
            options={"require": ["exp", "iat", "sub", "iss"]},
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Access Token đã hết hạn")
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Access Token không hợp lệ")

    if payload.get("token_type") != "access":
        raise HTTPException(status_code=401, detail="Sai loại token")

    return AuthUser(
        id=str(payload["sub"]),
        username=str(payload.get("username", "")),
        role=str(payload.get("role", "")),
    )


def require_roles(*allowed_roles: str):
    allowed = set(allowed_roles)

    def _checker(user: AuthUser = Depends(get_current_user)) -> AuthUser:
        if user.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Bạn không có quyền thực hiện thao tác này",
            )
        return user

    return _checker


def assert_subject_access(db: Session, user: AuthUser, subject_code: str) -> None:
    if user.role == "ADMIN":
        return
    row = db.execute(
        text(
            "SELECT 1 FROM auth.v_user_subjects "
            "WHERE user_id = :uid AND subject_code = :code LIMIT 1"
        ),
        {"uid": user.id, "code": subject_code},
    ).first()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Bạn chưa được phân công môn học {subject_code}",
        )