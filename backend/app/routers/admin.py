from fastapi import APIRouter, Depends, HTTPException
from pathlib import Path
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db
from ..auth import require_admin, hash_password
from ..seed import seed_demo_screenings

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/officers")
def list_officers(admin: models.Officer = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.query(models.Officer).order_by(models.Officer.id).all()
    return [
        {"id": r.id, "badge_id": r.badge_id, "display_name": r.display_name, "role": r.role,
         "created_at": r.created_at.isoformat() if r.created_at else None}
        for r in rows
    ]


@router.post("/officers")
def create_officer(
    payload: schemas.CreateOfficerRequest,
    admin: models.Officer = Depends(require_admin),
    db: Session = Depends(get_db),
):
    existing = db.query(models.Officer).filter(models.Officer.badge_id == payload.badge_id).first()
    if existing:
        raise HTTPException(status_code=400, detail="Badge ID already exists")
    officer = models.Officer(
        badge_id=payload.badge_id,
        display_name=payload.display_name,
        password_hash=hash_password(payload.password),
        role=payload.role,
    )
    db.add(officer)
    db.commit()
    db.refresh(officer)
    return {"id": officer.id, "badge_id": officer.badge_id, "display_name": officer.display_name, "role": officer.role}


@router.delete("/officers/{officer_id}")
def delete_officer(
    officer_id: int,
    admin: models.Officer = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if officer_id == admin.id:
        raise HTTPException(status_code=400, detail="Cannot delete your own account while signed in")
    row = db.query(models.Officer).filter(models.Officer.id == officer_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Officer not found")
    db.delete(row)
    db.commit()
    return {"ok": True}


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
    db.commit()
    seeded = seed_demo_screenings(db)
    return {"ok": True, "deleted": count, "demo_seeded": seeded}
