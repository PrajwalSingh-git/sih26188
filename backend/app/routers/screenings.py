import os
import uuid
import re
import time
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, UploadFile, File, HTTPException, Query
from fastapi.responses import FileResponse
from PIL import Image, UnidentifiedImageError
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from .. import models
from ..database import get_db
from ..auth import get_current_officer, require_supervisor
from ..config import settings
from ..services import ocr as ocr_service
from ..services import tampering as tamper_service
from ..services import face as face_service
from ..services import validation as validation_service
from ..services import risk_engine
from ..services import briefing as briefing_service
from ..schemas import ReviewRequest

router = APIRouter(prefix="/api/screenings", tags=["screenings"])


def _safe_original_filename(filename: str | None) -> str:
    name = os.path.basename(filename or "document")
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip()
    return name[:255] or "document"


def _cleanup_paths(*paths: str | None) -> None:
    for path in paths:
        if path:
            try:
                os.remove(path)
            except FileNotFoundError:
                pass
            except OSError:
                pass


def _audit(db: Session, actor_id: int | None, action: str, entity_type: str, entity_id: str | None = None, details: dict | None = None) -> None:
    db.add(models.AuditEvent(
        event_id=str(uuid.uuid4()), actor_id=actor_id, action=action,
        entity_type=entity_type, entity_id=entity_id, details=details or {},
    ))


def _save_upload(upload: UploadFile, *, label: str) -> str:
    """Validate and persist an uploaded image using server-generated filenames.

    Validation is based on decoded image content, not the client supplied
    extension or Content-Type header. This prevents oversized/non-image files
    from entering the document evidence store.
    """
    if upload is None:
        raise HTTPException(status_code=400, detail=f"{label} upload is required")
    declared_type = (upload.content_type or "").lower().strip()
    if declared_type and declared_type not in settings.allowed_image_types_list:
        raise HTTPException(status_code=415, detail=f"Unsupported {label.lower()} file type")

    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    temp_path = os.path.join(settings.UPLOAD_DIR, f".upload-{uuid.uuid4().hex}.tmp")
    total = 0
    try:
        with open(temp_path, "wb") as f:
            while True:
                chunk = upload.file.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > settings.MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail=f"{label} file is too large (maximum {settings.MAX_UPLOAD_BYTES // (1024 * 1024)} MB)")
                f.write(chunk)

        try:
            with Image.open(temp_path) as image:
                if image.format not in {"JPEG", "PNG", "WEBP"}:
                    raise HTTPException(status_code=415, detail=f"Unsupported {label.lower()} image format")
                if image.width <= 0 or image.height <= 0:
                    raise HTTPException(status_code=400, detail=f"Invalid {label.lower()} image dimensions")
                if image.width * image.height > settings.MAX_IMAGE_PIXELS:
                    raise HTTPException(status_code=413, detail=f"{label} image dimensions are too large")
                image.verify()
            with Image.open(temp_path) as image:
                width, height = image.size
                fmt = image.format
        except (UnidentifiedImageError, OSError, SyntaxError):
            raise HTTPException(status_code=400, detail=f"Invalid {label.lower()} image")

        ext = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}[fmt]
        final_path = os.path.join(settings.UPLOAD_DIR, f"{uuid.uuid4().hex}{ext}")
        os.replace(temp_path, final_path)
        return final_path
    except HTTPException:
        try:
            os.remove(temp_path)
        except FileNotFoundError:
            pass
        raise
    except Exception:
        try:
            os.remove(temp_path)
        except FileNotFoundError:
            pass
        raise HTTPException(status_code=400, detail=f"Unable to store {label.lower()} upload")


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
        "review": {
            "status": row.review.status if row.review else None,
            "note": row.review.note if row.review else None,
            "updated_at": row.review.updated_at.isoformat() if row.review and row.review.updated_at else None,
            "reviewer_badge_id": row.review.officer.badge_id if row.review and row.review.officer else None,
        },
    }


@router.post("")
async def create_screening(
    document: UploadFile = File(...),
    face: Optional[UploadFile] = File(None),
    officer: models.Officer = Depends(get_current_officer),
    db: Session = Depends(get_db),
):
    doc_path = None
    face_path = None
    try:
        started = time.perf_counter()
        doc_path = _save_upload(document, label="Document")
        try:
            face_path = _save_upload(face, label="Reference face") if face is not None else None
        except Exception:
            try: os.remove(doc_path)
            except OSError: pass
            raise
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
            screening_code=None,
            officer_id=officer.id,
            document_filename=_safe_original_filename(document.filename),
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
        _audit(db, officer.id, "screening.created", "screening", str(row.id), {"screening_code": row.screening_code, "risk_level": row.risk_level, "is_demo": bool(row.is_demo)})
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


    except HTTPException:
        _cleanup_paths(doc_path, face_path)
        raise
    except Exception:
        _cleanup_paths(doc_path, face_path)
        raise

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
    doc_path = None
    face_path = None
    try:
        if doc_kind not in {"genuine", "altered"} or face_kind not in {"genuine", "altered", "none"}:
            raise HTTPException(status_code=400, detail="Invalid demo combination")
        doc_path = _save_upload(document, label="Document")
        try:
            face_path = _save_upload(face, label="Reference face") if face is not None else None
        except Exception:
            try: os.remove(doc_path)
            except OSError: pass
            raise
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
            screening_code=None, officer_id=officer.id, document_filename=_safe_original_filename(document.filename) or "demo-document.png", document_path=doc_path,
            face_path=face_path, ocr_confidence=94 if genuine else 89, mrz_json=mrz, validation_json=validation,
            tamper_score=tamper, tamper_regions_json=[] if genuine else [{"x":420,"y":95,"w":110,"h":140,"intensity":76}],
            metadata_score=metadata, metadata_note="No EXIF metadata available — treated as neutral.",
            face_similarity=face_similarity, risk_score=score, risk_level=level, weighted_score=weighted,
            base_level="LOW" if genuine else "MEDIUM", overridden=overridden, override_reason=reason, is_demo=True,
        )
        db.add(row)
        db.flush()
        row.screening_code = f"VB-{datetime.utcnow().year}-{1000 + row.id}"
        _audit(db, officer.id, "screening.created", "screening", str(row.id), {"screening_code": row.screening_code, "risk_level": row.risk_level, "is_demo": bool(row.is_demo)})
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            row.screening_code = f"VB-{datetime.utcnow().year}-{100000 + row.id}"
            db.add(row)
            db.commit()
        db.refresh(row)
        return serialize(row, {"upload": 18, "ocr": 32, "validation": 2, "tampering": 8, "face": 16 if face_path else 0, "total": 76})


    except HTTPException:
        _cleanup_paths(doc_path, face_path)
        raise
    except Exception:
        _cleanup_paths(doc_path, face_path)
        raise

@router.get("")
def list_screenings(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=5, le=100),
    search: str | None = Query(None, max_length=120),
    risk: str | None = Query(None),
    review_status: str | None = Query(None),
    flagged_only: bool = Query(False),
    officer: models.Officer = Depends(get_current_officer),
    db: Session = Depends(get_db),
):
    q = db.query(models.Screening)
    if officer.role not in {"supervisor", "admin"}:
        q = q.filter(models.Screening.officer_id == officer.id)
    if search:
        term = f"%{search.strip()}%"
        q = q.outerjoin(models.Officer, models.Screening.officer_id == models.Officer.id).filter(
            models.Screening.screening_code.ilike(term)
            | models.Screening.document_filename.ilike(term)
            | models.Officer.badge_id.ilike(term)
        )
    if risk:
        risk_values = [v.strip().upper() for v in risk.split(",") if v.strip().upper() in {"LOW", "MEDIUM", "HIGH", "CRITICAL"}]
        if risk_values:
            q = q.filter(models.Screening.risk_level.in_(risk_values))
    if flagged_only:
        q = q.filter(models.Screening.risk_level.in_(["MEDIUM", "HIGH", "CRITICAL"]))
    if review_status and review_status in {"pending", "verified", "escalated", "needs_more_evidence"}:
        q = q.outerjoin(models.ScreeningReview, models.ScreeningReview.screening_id == models.Screening.id)
        if review_status == "pending":
            q = q.filter((models.ScreeningReview.id == None) | (models.ScreeningReview.status == "pending"))
        else:
            q = q.filter(models.ScreeningReview.status == review_status)
    total = q.distinct().count()
    pages = max(1, (total + page_size - 1) // page_size)
    page = min(page, pages)
    rows = q.order_by(models.Screening.id.desc()).distinct().offset((page - 1) * page_size).limit(page_size).all()
    return {
        "items": [serialize(r) for r in rows],
        "pagination": {"page": page, "page_size": page_size, "total": total, "pages": pages},
    }


@router.get("/stats")
def stats(
    officer: models.Officer = Depends(get_current_officer),
    db: Session = Depends(get_db),
):
    query = db.query(models.Screening)
    if officer.role not in {"supervisor", "admin"}:
        query = query.filter(models.Screening.officer_id == officer.id)
    rows = query.all()
    flagged = [r for r in rows if r.risk_level in ("MEDIUM", "HIGH", "CRITICAL")]
    return {
        "total": len(rows),
        "high_or_critical": sum(1 for r in rows if r.risk_level in ("HIGH", "CRITICAL")),
        "medium": sum(1 for r in rows if r.risk_level == "MEDIUM"),
        "low": sum(1 for r in rows if r.risk_level == "LOW"),
        "flagged": len(flagged),
        "pending": sum(1 for r in flagged if not r.review or r.review.status == "pending"),
        "reviewed": sum(1 for r in flagged if r.review and r.review.status in ("verified", "escalated", "needs_more_evidence")),
        "escalated": sum(1 for r in flagged if r.review and r.review.status == "escalated"),
    }


def _get_authorized_screening(screening_id: int, officer: models.Officer, db: Session) -> models.Screening:
    row = db.query(models.Screening).filter(models.Screening.id == screening_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Screening not found")
    if officer.role not in {"supervisor", "admin"} and row.officer_id != officer.id:
        raise HTTPException(status_code=403, detail="You are not authorized to access this screening")
    return row


@router.get("/{screening_id}")
def get_screening(
    screening_id: int,
    officer: models.Officer = Depends(get_current_officer),
    db: Session = Depends(get_db),
):
    row = _get_authorized_screening(screening_id, officer, db)
    return serialize(row)


@router.get("/{screening_id}/document-image")
def get_document_image(
    screening_id: int,
    officer: models.Officer = Depends(get_current_officer),
    db: Session = Depends(get_db),
):
    row = _get_authorized_screening(screening_id, officer, db)
    if not row.document_path or not os.path.exists(row.document_path):
        raise HTTPException(status_code=404, detail="Image not found")
    return FileResponse(row.document_path, headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})




@router.get("/{screening_id}/face-image")
def get_face_image(
    screening_id: int,
    officer: models.Officer = Depends(get_current_officer),
    db: Session = Depends(get_db),
):
    row = _get_authorized_screening(screening_id, officer, db)
    if not row.face_path or not os.path.exists(row.face_path):
        raise HTTPException(status_code=404, detail="Face image not found")
    return FileResponse(row.face_path, headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.get("/{screening_id}/review")
def get_review(
    screening_id: int,
    officer: models.Officer = Depends(require_supervisor),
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
    officer: models.Officer = Depends(require_supervisor),
    db: Session = Depends(get_db),
):
    row = db.query(models.Screening).filter(models.Screening.id == screening_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Screening not found")
    review = db.query(models.ScreeningReview).filter(models.ScreeningReview.screening_id == screening_id).first()
    previous_status = review.status if review else None
    if review is None:
        review = models.ScreeningReview(screening_id=screening_id, officer_id=officer.id, status=payload.status, note=payload.note)
        db.add(review)
        db.flush()
    else:
        review.officer_id = officer.id
        review.status = payload.status
        review.note = payload.note
        review.updated_at = datetime.utcnow()

    db.add(models.ReviewHistory(
        screening_id=screening_id, reviewer_id=officer.id,
        previous_status=previous_status, status=payload.status, note=payload.note,
    ))
    _audit(db, officer.id, "screening.reviewed", "screening", str(screening_id), {
        "status": payload.status, "previous_status": previous_status,
        "has_note": bool(payload.note),
    })
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Review could not be saved because the case changed concurrently. Refresh and try again.")
    db.refresh(review)
    return {"status": review.status, "note": review.note, "updated_at": review.updated_at.isoformat() if review.updated_at else None, "officer_badge_id": officer.badge_id}


@router.get("/{screening_id}/review-history")
def get_review_history(
    screening_id: int,
    officer: models.Officer = Depends(require_supervisor),
    db: Session = Depends(get_db),
):
    row = db.query(models.Screening).filter(models.Screening.id == screening_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Screening not found")
    history = (db.query(models.ReviewHistory)
               .filter(models.ReviewHistory.screening_id == screening_id)
               .order_by(models.ReviewHistory.reviewed_at.desc(), models.ReviewHistory.id.desc())
               .all())
    return {"items": [{
        "id": item.id, "previous_status": item.previous_status, "status": item.status,
        "note": item.note, "reviewed_at": item.reviewed_at.isoformat() if item.reviewed_at else None,
        "reviewer_badge_id": item.reviewer.badge_id if item.reviewer else None,
    } for item in history]}


@router.post("/{screening_id}/briefing")
def generate_briefing(
    screening_id: int,
    officer: models.Officer = Depends(get_current_officer),
    db: Session = Depends(get_db),
):
    if not briefing_service.is_enabled():
        raise HTTPException(status_code=501, detail="AI briefing is not configured on this server")
    row = _get_authorized_screening(screening_id, officer, db)
    try:
        text = briefing_service.generate_briefing(serialize(row))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"AI briefing request failed: {e}")
    return {"briefing": text}
