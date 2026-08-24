from datetime import datetime, timedelta
from jose import jwt, JWTError
from passlib.context import CryptContext
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from . import models
from .database import get_db
from .config import settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def _bcrypt_safe(password: str) -> str:
    """bcrypt has a hard 72-byte limit — truncate deliberately here rather
    than relying on the underlying library to handle it, so behavior is
    stable across passlib/bcrypt version combinations."""
    return password.encode("utf-8")[:72].decode("utf-8", errors="ignore")


def hash_password(password: str) -> str:
    return pwd_context.hash(_bcrypt_safe(password))


def verify_password(password: str, password_hash: str) -> bool:
    return pwd_context.verify(_bcrypt_safe(password), password_hash)


def create_access_token(data: dict) -> str:
    to_encode = data.copy()
    to_encode["exp"] = datetime.utcnow() + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm="HS256")


def get_current_officer(request: Request, db: Session = Depends(get_db)) -> models.Officer:
    """Reads the JWT from an httpOnly cookie — not localStorage/sessionStorage,
    so the token isn't reachable from client-side JS at all."""
    token = request.cookies.get("access_token")
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=["HS256"])
        badge_id = payload.get("sub")
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid or expired session")

    officer = db.query(models.Officer).filter(models.Officer.badge_id == badge_id).first()
    if not officer:
        raise HTTPException(status_code=401, detail="Officer not found")
    return officer


def require_admin(officer: models.Officer = Depends(get_current_officer)) -> models.Officer:
    if officer.role != "admin":
        raise HTTPException(status_code=403, detail="Admin privileges required")
    return officer
