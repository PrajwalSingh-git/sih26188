from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db
from ..auth import verify_password, create_access_token, get_current_officer
from ..config import settings

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login")
def login(payload: schemas.LoginRequest, response: Response, db: Session = Depends(get_db)):
    officer = db.query(models.Officer).filter(models.Officer.badge_id == payload.badge_id).first()
    if not officer or not verify_password(payload.password, officer.password_hash):
        raise HTTPException(status_code=401, detail="Invalid badge ID or password")

    token = create_access_token({"sub": officer.badge_id})
    response.set_cookie(
        "access_token", token,
        httponly=True,
        samesite=settings.COOKIE_SAMESITE,
        secure=settings.COOKIE_SECURE,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )
    return {"badge_id": officer.badge_id, "display_name": officer.display_name, "role": officer.role}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie("access_token", samesite=settings.COOKIE_SAMESITE, secure=settings.COOKIE_SECURE)
    return {"ok": True}


@router.get("/me")
def me(officer: models.Officer = Depends(get_current_officer)):
    return {"badge_id": officer.badge_id, "display_name": officer.display_name, "role": officer.role}


# Note: there is deliberately no public /register endpoint. Officer accounts
# are provisioned only by an admin, via /api/admin/officers (see routers/admin.py).
