"""One-time migration from a VeriBorder SQLite database to Supabase PostgreSQL.

Usage:
  SOURCE_DATABASE_URL=sqlite:///./veriborder.db DATABASE_URL='postgresql://...' \
    python migrate_sqlite_to_supabase.py

The target schema must already exist (run SUPABASE_SCHEMA.sql first).
This script preserves primary keys where possible so existing screening codes,
review history, and audit references remain stable. It never migrates passwords.
"""
import os
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from app.models import Officer, Screening, ScreeningReview, ReviewHistory, AuditEvent

source_url = os.environ.get("SOURCE_DATABASE_URL", "sqlite:///./veriborder.db")
target_url = os.environ.get("DATABASE_URL")
if not target_url or not target_url.startswith("postgresql"):
    raise SystemExit("DATABASE_URL must be a PostgreSQL connection string for the Supabase target")

source = create_engine(source_url, connect_args={"check_same_thread": False})
target = create_engine(target_url, pool_pre_ping=True)

with Session(source) as src, Session(target) as dst:
    # Parent tables first.
    officers = src.execute(select(Officer).order_by(Officer.id)).scalars().all()
    for r in officers:
        dst.merge(Officer(id=r.id, badge_id=r.badge_id, display_name=r.display_name,
                          auth_user_id=r.auth_user_id, role=r.role, is_active=r.is_active,
                          created_at=r.created_at))
    dst.commit()

    screenings = src.execute(select(Screening).order_by(Screening.id)).scalars().all()
    for r in screenings:
        dst.merge(Screening(id=r.id, screening_code=r.screening_code, officer_id=r.officer_id,
            document_filename=r.document_filename, document_path=r.document_path, face_path=r.face_path,
            ocr_confidence=r.ocr_confidence, mrz_json=r.mrz_json, validation_json=r.validation_json,
            tamper_score=r.tamper_score, tamper_regions_json=r.tamper_regions_json,
            metadata_score=r.metadata_score, metadata_note=r.metadata_note, face_similarity=r.face_similarity,
            risk_score=r.risk_score, risk_level=r.risk_level, weighted_score=r.weighted_score,
            base_level=r.base_level, overridden=r.overridden, override_reason=r.override_reason,
            created_at=r.created_at, is_demo=r.is_demo))
    dst.commit()

    reviews = src.execute(select(ScreeningReview).order_by(ScreeningReview.id)).scalars().all()
    for r in reviews:
        dst.merge(ScreeningReview(id=r.id, screening_id=r.screening_id, officer_id=r.officer_id,
                                  status=r.status, note=r.note, updated_at=r.updated_at))
    dst.commit()

    history = src.execute(select(ReviewHistory).order_by(ReviewHistory.id)).scalars().all()
    for r in history:
        dst.merge(ReviewHistory(id=r.id, screening_id=r.screening_id, reviewer_id=r.reviewer_id,
                                previous_status=r.previous_status, status=r.status, note=r.note,
                                reviewed_at=r.reviewed_at))
    dst.commit()

    events = src.execute(select(AuditEvent).order_by(AuditEvent.id)).scalars().all()
    for r in events:
        dst.merge(AuditEvent(id=r.id, event_id=r.event_id, actor_id=r.actor_id, action=r.action,
                             entity_type=r.entity_type, entity_id=r.entity_id, details=r.details,
                             created_at=r.created_at))
    dst.commit()

    # Bring PostgreSQL identity sequences beyond preserved IDs.
    for table in ("officers", "screenings", "screening_reviews", "review_history", "audit_events"):
        dst.execute(__import__('sqlalchemy').text(
            f"select setval(pg_get_serial_sequence('public.{table}', 'id'), coalesce((select max(id) from public.{table}), 1), true)"
        ))
    dst.commit()

print("Migration complete. Authentication passwords are intentionally not copied; Supabase Auth owns them.")
