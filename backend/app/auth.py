from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session
import httpx

from . import models
from .database import get_db
from .config import settings


def _supabase_headers(access_token: str | None = None, service: bool = False) -> dict[str, str]:
    key = settings.SUPABASE_SERVICE_ROLE_KEY if service else settings.SUPABASE_PUBLISHABLE_KEY
    if not settings.SUPABASE_URL or not key:
        raise HTTPException(status_code=503, detail="Supabase Auth is not configured")
    headers = {"apikey": key, "Content-Type": "application/json"}
    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"
    return headers


def supabase_password_login(email: str, password: str) -> dict:
    headers = _supabase_headers()
    try:
        r = httpx.post(
            f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/token?grant_type=password",
            headers=headers, json={"email": email, "password": password}, timeout=12.0
        )
    except httpx.HTTPError:
        raise HTTPException(status_code=503, detail="Authentication service unavailable")
    if r.status_code != 200:
        raise HTTPException(status_code=401, detail="Invalid badge ID or password")
    return r.json()


def get_supabase_user(access_token: str) -> dict:
    headers = _supabase_headers(access_token)
    try:
        r = httpx.get(f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/user", headers=headers, timeout=12.0)
    except httpx.HTTPError:
        raise HTTPException(status_code=503, detail="Authentication service unavailable")
    if r.status_code != 200:
        raise HTTPException(status_code=401, detail="Invalid or expired session")
    return r.json()


def provision_supabase_user(badge_id: str, password: str, display_name: str) -> str:
    """Create a staff identity through the Supabase Admin Auth API.
    The service-role key is backend-only and is never exposed to clients."""
    if not settings.SUPABASE_SERVICE_ROLE_KEY or not settings.SUPABASE_URL:
        raise HTTPException(status_code=503, detail="Supabase service credentials are required to provision staff")
    email = f"{badge_id.strip().lower()}@auth.veriborder.local"
    headers = {
        "apikey": settings.SUPABASE_SERVICE_ROLE_KEY,
        "Authorization": f"Bearer {settings.SUPABASE_SERVICE_ROLE_KEY}",
        "Content-Type": "application/json",
    }
    try:
        r = httpx.post(
            f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/admin/users",
            headers=headers,
            json={"email": email, "password": password, "email_confirm": True,
                  "user_metadata": {"badge_id": badge_id, "display_name": display_name}},
            timeout=12.0,
        )
    except httpx.HTTPError:
        raise HTTPException(status_code=503, detail="Authentication service unavailable")
    if r.status_code not in (200, 201):
        detail = r.json().get("msg") or r.json().get("message") or "Unable to provision authentication account"
        raise HTTPException(status_code=400, detail=detail)
    auth_user_id = r.json().get("id")
    if not auth_user_id:
        raise HTTPException(status_code=502, detail="Authentication identity missing from provider response")
    return auth_user_id

def delete_supabase_user(auth_user_id: str | None) -> None:
    if not auth_user_id:
        return
    if not settings.SUPABASE_SERVICE_ROLE_KEY or not settings.SUPABASE_URL:
        raise HTTPException(status_code=503, detail="Supabase service credentials are required")
    headers = {
        "apikey": settings.SUPABASE_SERVICE_ROLE_KEY,
        "Authorization": f"Bearer {settings.SUPABASE_SERVICE_ROLE_KEY}",
    }
    try:
        r = httpx.delete(f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/admin/users/{auth_user_id}", headers=headers, timeout=12.0)
    except httpx.HTTPError:
        raise HTTPException(status_code=503, detail="Authentication service unavailable")
    if r.status_code not in (200, 204):
        detail = r.json().get("msg") or r.json().get("message") or "Unable to remove authentication account"
        raise HTTPException(status_code=400, detail=detail)


def get_current_officer(request: Request, db: Session = Depends(get_db)) -> models.Officer:
    """Authenticate with a Supabase access token stored in an httpOnly cookie.
    The local Officer row remains the authorization source for VeriBorder roles."""
    token = request.cookies.get("access_token")
    if not token:
        authorization = request.headers.get("Authorization", "")
        scheme, _, credentials = authorization.partition(" ")
        if scheme.lower() == "bearer" and credentials.strip():
            token = credentials.strip()
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    user = get_supabase_user(token)
    auth_user_id = user.get("id")
    if not auth_user_id:
        raise HTTPException(status_code=401, detail="Invalid authentication identity")
    officer = db.query(models.Officer).filter(models.Officer.auth_user_id == auth_user_id).first()
    if not officer or not officer.is_active:
        raise HTTPException(status_code=403, detail="VeriBorder account is inactive or not provisioned")
    return officer


def require_admin(officer: models.Officer = Depends(get_current_officer)) -> models.Officer:
    if officer.role != "admin":
        raise HTTPException(status_code=403, detail="Admin privileges required")
    return officer


def require_supervisor(officer: models.Officer = Depends(get_current_officer)) -> models.Officer:
    if officer.role not in {"supervisor", "admin"}:
        raise HTTPException(status_code=403, detail="Supervisor privileges required")
    return officer
