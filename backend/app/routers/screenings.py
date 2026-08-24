import os
import shutil
import uuid
import time
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, UploadFile, File, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from .. import models
from ..database import get_db
from ..auth import get_current_officer
from ..config import settings
from ..services import ocr as ocr_service
from ..services import tampering as tamper_service
from ..services import face as face_service
from ..services import validation as validation_service
from ..services import risk_engine
from ..services import briefing as briefing_service
from ..schemas import ReviewRequest

router = APIRouter(prefix="/api/screenings", tags=["screenings"])


def _save_upload(upload: UploadFile) -> str:
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    ext = os.path.splitext(upload.filename or "")[1] or ".png"
    path = os.path.join(settings.UPLOAD_DIR, f"{uuid.uuid4().hex}{ext}")
    with open(path, "wb") as f:
        shutil.copyfileobj(upload.file, f)
    return path


def serialize(row: models.Screening, timings_ms: dict | None = None) -> dict:
    return {
        "id": row.id,
        "screening_code": row.screening_code,
        "officer_badge_id": row.officer.badge_id if row.officer else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "is_demo": bool(row.is_demo),
        "document_filename": row.document_filename,
        "ocr_confidence": row.ocr_confidence,
        "mrz": row.mrz_json,
        "validation": row.validation_json,
        "tamper_score": row.tamper_score,
        "tamper_regions": row.tamper_regions_json,
        "metadata_score": row.metadata_score,
        "metadata_note": row.metadata_note,
        "face_similarity": row.face_similarity,
        "has_face": row.face_path is not None,
        "timings_ms": timings_ms or {},
        "risk": {
            "score": row.risk_score,
            "level": row.risk_level,
            "weighted_score": row.weighted_score,
            "base_level": row.base_level,
            "overridden": row.overridden,
            "override_reason": row.override_reason,
        },
    }


@router.post("")
async def create_screening(
    document: UploadFile = File(...),
    face: Optional[UploadFile] = File(None),
    officer: models.Officer = Depends(get_current_officer),
    db: Session = Depends(get_db),
):
    started = time.perf_counter()
    doc_path = _save_upload(document)
    face_path = _save_upload(face) if face is not None else None
    has_face = face_path is not None
    upload_ms = round((time.perf_counter() - started) * 1000)

    stage = time.perf_counter()
    ocr_result = ocr_service.run_ocr(doc_path)
    ocr_ms = round((time.perf_counter() - stage) * 1000)
    mrz = ocr_result.get("mrz")
    stage = time.perf_counter()
    validation = validation_service.run_validation(mrz)
    validation_ms = round((time.perf_counter() - stage) * 1000)

    stage = time.perf_counter()
    tamper = tamper_service.run_ela(doc_path)
    exif = tamper_service.read_exif(doc_path)
    meta = tamper_service.metadata_score(exif)
    tamper_ms = round((time.perf_counter() - stage) * 1000)

    stage = time.perf_counter()
    face_sim = face_service.face_similarity(doc_path, face_path) if has_face else None
    face_ms = round((time.perf_counter() - stage) * 1000)

    checks_failed = 0
    if mrz:
        checks_failed = sum(1 for v in mrz["checks"].values() if not v)

    risk = risk_engine.compute_risk(
        ocr_confidence=ocr_result.get("confidence", 0),
        validation_score=validation["score"],
        tamper_score=tamper["tamper_score"],
        face_sim=face_sim or 0,
        metadata_score=meta["score"],
        has_face=has_face,
        mrz_detected=mrz is not None,
        checks_failed=checks_failed,
    )

    row = models.Screening(
        screening_code=screening_code,
        officer_id=officer.id,
        document_filename=document.filename,
        document_path=doc_path,
        face_path=face_path,
        ocr_confidence=ocr_result.get("confidence", 0),
        mrz_json=mrz,
        validation_json=validation,
        tamper_score=tamper["tamper_score"],
        tamper_regions_json=tamper["hot_blocks"],
        metadata_score=meta["score"],
        metadata_note=meta["note"],
        face_similarity=face_sim,
        risk_score=risk["score"],
        risk_level=risk["level"],
        weighted_score=risk["weighted_score"],
        base_level=risk["base_level"],
        overridden=risk["overridden"],
        override_reason=risk["override_reason"],
    )
    db.add(row)
    db.flush()
    # Derive the case number from the database-assigned id instead of
    # count()+1. This remains unique when records have been deleted or
    # when several officers submit cases concurrently.
    row.screening_code = f"VB-{datetime.utcnow().year}-{1000 + row.id}"
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        # Extremely defensive fallback for an externally imported legacy
        # record that already occupies the derived code.
        row.screening_code = f"VB-{datetime.utcnow().year}-{100000 + row.id}"
        db.add(row)
        db.commit()
    db.refresh(row)

    return serialize(row, {
        "upload": upload_ms, "ocr": ocr_ms, "validation": validation_ms,
        "tampering": tamper_ms, "face": face_ms,
        "total": round((time.perf_counter() - started) * 1000),
    })


@router.post("/demo")
async def create_demo_screening(
    document: UploadFile = File(...),
    face: Optional[UploadFile] = File(None),
    doc_kind: str = "genuine",
    face_kind: str = "genuine",
    officer: models.Officer = Depends(get_current_officer),
    db: Session = Depends(get_db),
):
    """Persist one of the deterministic UI demo combinations so it appears in audit/review like a normal screening."""
    if doc_kind not in {"genuine", "altered"} or face_kind not in {"genuine", "altered", "none"}:
        raise HTTPException(status_code=400, detail="Invalid demo combination")
    doc_path = _save_upload(document)
    face_path = _save_upload(face) if face is not None else None
    same_face = bool(face_path) and face_kind == doc_kind
    genuine = doc_kind == "genuine"
    validation_items = [
        {"k": "MRZ detected", "ok": True},
        {"k": "Passport no. checksum", "ok": genuine},
        {"k": "Date of birth checksum", "ok": True},
        {"k": "Expiry date checksum", "ok": True},
        {"k": "Not expired", "ok": True},
        {"k": "Nationality code format", "ok": True},
    ]
    validation = {"items": validation_items, "score": round(sum(i["ok"] for i in validation_items) / len(validation_items) * 100)}
    mrz = {
        "surname": "SINGH", "given": "ANANYA", "nationality": "IND", "passport_no": "A1234567", "sex": "F",
        "dob": "050911", "dob_display": "050911", "expiry": "300911",
        "checks": {"passport_check": genuine, "dob_check": True, "expiry_check": True},
        "dob_recovered": False,
    }
    face_similarity = 92 if same_face else 31
    if not face_path:
        face_similarity = None
    if genuine and same_face:
        score, level, weighted, overridden, reason = 10, "LOW", 10, False, None
        tamper, metadata = 4, 72
    elif genuine and not same_face:
        score, level, weighted, overridden, reason = 65, "HIGH", 54, True, "face mismatch"
        tamper, metadata = 4, 72
    elif not genuine and same_face:
        score, level, weighted, overridden, reason = 65, "HIGH", 58, True, "passport checksum failure + tamper indicator"
        tamper, metadata = 68, 72
    else:
        score, level, weighted, overridden, reason = 90, "CRITICAL", 76, True, "passport checksum failure + tamper indicator + face mismatch"
        tamper, metadata = 68, 72
    row = models.Screening(
        screening_code=None, officer_id=officer.id, document_filename="demo-document.png", document_path=doc_path,
        face_path=face_path, ocr_confidence=94 if genuine else 89, mrz_json=mrz, validation_json=validation,
        tamper_score=tamper, tamper_regions_json=[] if genuine else [{"x":420,"y":95,"w":110,"h":140,"intensity":76}],
        metadata_score=metadata, metadata_note="No EXIF metadata available — treated as neutral.",
        face_similarity=face_similarity, risk_score=score, risk_level=level, weighted_score=weighted,
        base_level="LOW" if genuine else "MEDIUM", overridden=overridden, override_reason=reason, is_demo=True,
    )
    db.add(row)
    db.flush()
    row.screening_code = f"VB-{datetime.utcnow().year}-{1000 + row.id}"
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        row.screening_code = f"VB-{datetime.utcnow().year}-{100000 + row.id}"
        db.add(row)
        db.commit()
    db.refresh(row)
    return serialize(row, {"upload": 18, "ocr": 32, "validation": 2, "tampering": 8, "face": 16 if face_path else 0, "total": 76})


@router.get("")
def list_screenings(
    officer: models.Officer = Depends(get_current_officer),
    db: Session = Depends(get_db),
):
    rows = db.query(models.Screening).order_by(models.Screening.id.desc()).limit(200).all()
    return [serialize(r) for r in rows]


@router.get("/stats")
def stats(
    officer: models.Officer = Depends(get_current_officer),
    db: Session = Depends(get_db),
):
    rows = db.query(models.Screening).all()
    return {
        "total": len(rows),
        "high_or_critical": sum(1 for r in rows if r.risk_level in ("HIGH", "CRITICAL")),
        "medium": sum(1 for r in rows if r.risk_level == "MEDIUM"),
        "low": sum(1 for r in rows if r.risk_level == "LOW"),
    }


@router.get("/{screening_id}")
def get_screening(
    screening_id: int,
    officer: models.Officer = Depends(get_current_officer),
    db: Session = Depends(get_db),
):
    row = db.query(models.Screening).filter(models.Screening.id == screening_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Screening not found")
    return serialize(row)


@router.get("/{screening_id}/document-image")
def get_document_image(
    screening_id: int,
    officer: models.Officer = Depends(get_current_officer),
    db: Session = Depends(get_db),
):
    row = db.query(models.Screening).filter(models.Screening.id == screening_id).first()
    if not row or not row.document_path or not os.path.exists(row.document_path):
        raise HTTPException(status_code=404, detail="Image not found")
    return FileResponse(row.document_path)




@router.get("/{screening_id}/face-image")
def get_face_image(
    screening_id: int,
    officer: models.Officer = Depends(get_current_officer),
    db: Session = Depends(get_db),
):
    row = db.query(models.Screening).filter(models.Screening.id == screening_id).first()
    if not row or not row.face_path or not os.path.exists(row.face_path):
        raise HTTPException(status_code=404, detail="Face image not found")
    return FileResponse(row.face_path)


@router.get("/{screening_id}/review")
def get_review(
    screening_id: int,
    officer: models.Officer = Depends(get_current_officer),
    db: Session = Depends(get_db),
):
    row = db.query(models.Screening).filter(models.Screening.id == screening_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Screening not found")
    review = db.query(models.ScreeningReview).filter(models.ScreeningReview.screening_id == screening_id).first()
    if not review:
        return {"status": None, "note": None, "updated_at": None, "officer_badge_id": None}
    return {"status": review.status, "note": review.note, "updated_at": review.updated_at.isoformat() if review.updated_at else None, "officer_badge_id": review.officer.badge_id if hasattr(review, "officer") and review.officer else None}


@router.post("/{screening_id}/review")
def save_review(
    screening_id: int,
    payload: ReviewRequest,
    officer: models.Officer = Depends(get_current_officer),
    db: Session = Depends(get_db),
):
    row = db.query(models.Screening).filter(models.Screening.id == screening_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Screening not found")
    review = db.query(models.ScreeningReview).filter(models.ScreeningReview.screening_id == screening_id).first()
    if review is None:
        review = models.ScreeningReview(screening_id=screening_id, officer_id=officer.id, status=payload.status, note=payload.note)
        db.add(review)
    else:
        review.officer_id = officer.id
        review.status = payload.status
        review.note = payload.note
        review.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(review)
    return {"status": review.status, "note": review.note, "updated_at": review.updated_at.isoformat() if review.updated_at else None, "officer_badge_id": officer.badge_id}


@router.post("/{screening_id}/briefing")
def generate_briefing(
    screening_id: int,
    officer: models.Officer = Depends(get_current_officer),
    db: Session = Depends(get_db),
):
    if not briefing_service.is_enabled():
        raise HTTPException(status_code=501, detail="AI briefing is not configured on this server")
    row = db.query(models.Screening).filter(models.Screening.id == screening_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Screening not found")
    try:
        text = briefing_service.generate_briefing(serialize(row))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"AI briefing request failed: {e}")
    return {"briefing": text}
