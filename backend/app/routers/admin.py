from fastapi import APIRouter, Depends, HTTPException, Query
from pathlib import Path
import uuid
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db
from ..auth import require_admin, provision_supabase_user, delete_supabase_user
from ..seed import seed_demo_screenings

router = APIRouter(prefix="/api/admin", tags=["admin"])


def _next_badge_id(db: Session, role: str) -> str:
    """Generate the next role-specific staff badge automatically."""
    prefix = {"officer": "OFF", "supervisor": "SUP", "admin": "ADMIN"}[role]
    rows = db.query(models.Officer.badge_id).filter(models.Officer.badge_id.ilike(f"{prefix}-%")).all()
    used = set()
    for (badge,) in rows:
        try:
            value = str(badge)
            if value.upper().startswith(prefix + "-"):
                used.add(int(value.split("-", 1)[1]))
        except (TypeError, ValueError):
            continue
    n = (max(used) + 1) if used else 1
    return f"{prefix}-{n:03d}"


def _audit(db: Session, actor_id: int | None, action: str, entity_type: str, entity_id: str | None = None, details: dict | None = None) -> None:
    db.add(models.AuditEvent(event_id=str(uuid.uuid4()), actor_id=actor_id, action=action, entity_type=entity_type, entity_id=entity_id, details=details or {}))


@router.get("/officers")
def list_officers(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=5, le=100),
    search: str | None = Query(None, max_length=120),
    role: str | None = Query(None),
    admin: models.Officer = Depends(require_admin),
    db: Session = Depends(get_db),
):
    q = db.query(models.Officer)
    if search:
        term = f"%{search.strip()}%"
        q = q.filter(models.Officer.badge_id.ilike(term) | models.Officer.display_name.ilike(term))
    if role in {"admin", "supervisor", "officer"}:
        q = q.filter(models.Officer.role == role)
    total = q.count()
    pages = max(1, (total + page_size - 1) // page_size)
    page = min(page, pages)
    rows = q.order_by(models.Officer.id).offset((page - 1) * page_size).limit(page_size).all()
    return {
        "items": [
            {"id": r.id, "badge_id": r.badge_id, "display_name": r.display_name, "role": r.role,
             "is_active": bool(r.is_active), "created_at": r.created_at.isoformat() if r.created_at else None}
            for r in rows
        ],
        "pagination": {"page": page, "page_size": page_size, "total": total, "pages": pages},
    }


@router.post("/officers")
def create_officer(
    payload: schemas.CreateOfficerRequest,
    admin: models.Officer = Depends(require_admin),
    db: Session = Depends(get_db),
):
    badge_id = _next_badge_id(db, payload.role)
    officer = models.Officer(
        badge_id=badge_id,
        display_name=payload.display_name,
        role=payload.role,
    )
    # The badge is generated server-side; never use the deprecated/optional
    # client badge field when provisioning the Supabase identity.
    auth_user_id = None
    try:
        auth_user_id = provision_supabase_user(badge_id, payload.password, payload.display_name)
        officer.auth_user_id = auth_user_id
        db.add(officer)
        db.flush()
        _audit(db, admin.id, "staff.created", "officer", str(officer.id), {"badge_id": officer.badge_id, "role": officer.role})
        db.commit()
        db.refresh(officer)
        return {"id": officer.id, "badge_id": officer.badge_id, "display_name": officer.display_name, "role": officer.role, "auth_user_id": auth_user_id}
    except Exception:
        db.rollback()
        # Do not leave an Auth identity behind when the local account could not
        # be committed. This keeps Supabase Auth and officers consistent.
        if auth_user_id:
            try:
                delete_supabase_user(auth_user_id)
            except Exception:
                pass
        raise


@router.delete("/officers/{officer_id}")
def delete_officer(
    officer_id: int,
    admin: models.Officer = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if officer_id == admin.id:
        raise HTTPException(status_code=400, detail="Cannot deactivate your own account while signed in")
    row = db.query(models.Officer).filter(models.Officer.id == officer_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Officer not found")
    if not row.is_active:
        return {"ok": True, "active": False}
    # Disable the local authorization record first. Historical screenings keep
    # their officer foreign key, and a failure in Supabase cleanup can never
    # leave an otherwise active local account behind.
    row.is_active = False
    _audit(db, admin.id, "staff.deactivated", "officer", str(row.id), {"badge_id": row.badge_id, "role": row.role})
    db.commit()
    try:
        delete_supabase_user(row.auth_user_id)
    except Exception as exc:
        # The local account is already blocked. Surface cleanup failure so an
        # admin can retry, without restoring access to the account.
        raise HTTPException(status_code=502, detail=f"Account deactivated locally, but authentication cleanup failed: {exc}")
    return {"ok": True, "active": False}


@router.delete("/screenings")
def clear_all_screenings(admin: models.Officer = Depends(require_admin), db: Session = Depends(get_db)):
    """Admin-only destructive reset for local/demo environments."""
    db.query(models.ScreeningReview).delete(synchronize_session=False)
    rows = db.query(models.Screening).all()
    for row in rows:
        for path in (row.document_path, row.face_path):
            if path:
                try: Path(path).unlink(missing_ok=True)
                except Exception: pass
    count = len(rows)
    db.query(models.Screening).delete(synchronize_session=False)
    _audit(db, admin.id, "screenings.reset", "system", None, {"deleted_count": count, "demo_reseeded": True})
    db.commit()
    seeded = seed_demo_screenings(db)
    return {"ok": True, "deleted": count, "demo_seeded": seeded}


@router.get("/audit-events")
def list_audit_events(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=5, le=100),
    search: str | None = Query(None, max_length=120),
    action: str | None = Query(None, max_length=80),
    admin: models.Officer = Depends(require_admin),
    db: Session = Depends(get_db),
):
    q = db.query(models.AuditEvent)
    if search:
        term = f"%{search.strip()}%"
        q = q.outerjoin(models.Officer, models.AuditEvent.actor_id == models.Officer.id).filter(
            models.AuditEvent.entity_id.ilike(term)
            | models.AuditEvent.entity_type.ilike(term)
            | models.AuditEvent.action.ilike(term)
            | models.Officer.badge_id.ilike(term)
        )
    if action:
        q = q.filter(models.AuditEvent.action == action.strip())
    total = q.distinct().count()
    pages = max(1, (total + page_size - 1) // page_size)
    page = min(page, pages)
    rows = q.order_by(models.AuditEvent.created_at.desc(), models.AuditEvent.id.desc()).distinct().offset((page-1)*page_size).limit(page_size).all()
    return {
        "items": [{
            "event_id": r.event_id, "action": r.action, "entity_type": r.entity_type, "entity_id": r.entity_id,
            "actor_badge_id": r.actor.badge_id if r.actor else None, "details": r.details,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        } for r in rows],
        "pagination": {"page": page, "page_size": page_size, "total": total, "pages": pages},
    }
