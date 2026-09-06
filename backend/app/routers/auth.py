from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db
from ..auth import supabase_password_login, get_current_officer
from ..config import settings

router = APIRouter(prefix="/api/auth", tags=["auth"])

def _auth_email(badge_id: str) -> str:
    return f"{badge_id.strip().lower()}@auth.veriborder.local"

@router.post("/login")
def login(payload: schemas.LoginRequest, response: Response, db: Session = Depends(get_db)):
    officer = db.query(models.Officer).filter(models.Officer.badge_id == payload.badge_id.strip()).first()
    if not officer:
        raise HTTPException(status_code=401, detail="Invalid badge ID or password")
    auth = supabase_password_login(_auth_email(officer.badge_id), payload.password)
    auth_user_id = auth.get("user", {}).get("id")
    if not auth_user_id:
        raise HTTPException(status_code=401, detail="Authentication identity missing")
    # PostgreSQL returns UUID columns as UUID objects while Supabase Auth
    # returns the user id as a string. Normalize both before comparing.
    if officer.auth_user_id and str(officer.auth_user_id).strip().lower() != str(auth_user_id).strip().lower():
        raise HTTPException(status_code=403, detail="Authentication identity does not match this account")
    if not officer.auth_user_id:
        officer.auth_user_id = auth_user_id
        db.commit()
    access_token = auth.get("access_token")
    expires = int(auth.get("expires_in", settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60))
    response.set_cookie("access_token", access_token, httponly=True, samesite=settings.COOKIE_SAMESITE, secure=settings.COOKIE_SECURE, max_age=expires, path="/")
    return {"badge_id": officer.badge_id, "display_name": officer.display_name, "role": officer.role}

@router.post("/logout")
def logout(response: Response):
    response.delete_cookie("access_token", samesite=settings.COOKIE_SAMESITE, secure=settings.COOKIE_SECURE, path="/")
    return {"ok": True}

@router.get("/me")
def me(officer: models.Officer = Depends(get_current_officer)):
    return {"badge_id": officer.badge_id, "display_name": officer.display_name, "role": officer.role}
