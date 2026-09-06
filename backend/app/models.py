from datetime import datetime
from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, ForeignKey, JSON, Text, UniqueConstraint, Index
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from .database import Base


class Officer(Base):
    __tablename__ = "officers"

    id = Column(Integer, primary_key=True)
    badge_id = Column(String, unique=True, index=True, nullable=False)
    display_name = Column(String, nullable=False)
    auth_user_id = Column(String, unique=True, index=True, nullable=True)
    role = Column(String, nullable=False, default="officer")  # "admin" | "supervisor" | "officer"
    is_active = Column(Boolean, nullable=False, default=True, server_default="true")
    created_at = Column(DateTime, default=datetime.utcnow)

    screenings = relationship("Screening", back_populates="officer")


class Screening(Base):
    __tablename__ = "screenings"

    id = Column(Integer, primary_key=True)
    screening_code = Column(String, unique=True, index=True)
    officer_id = Column(Integer, ForeignKey("officers.id"))
    officer = relationship("Officer", back_populates="screenings")

    document_filename = Column(String)
    document_path = Column(String)
    face_path = Column(String, nullable=True)

    ocr_confidence = Column(Float, default=0)
    mrz_json = Column(JSON().with_variant(JSONB, "postgresql"), nullable=True)
    validation_json = Column(JSON().with_variant(JSONB, "postgresql"))
    tamper_score = Column(Float)
    tamper_regions_json = Column(JSON().with_variant(JSONB, "postgresql"))
    metadata_score = Column(Float)
    metadata_note = Column(Text)
    face_similarity = Column(Float, nullable=True)

    risk_score = Column(Float)
    risk_level = Column(String)
    weighted_score = Column(Float)
    base_level = Column(String)
    overridden = Column(Boolean, default=False)
    override_reason = Column(Text, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)
    is_demo = Column(Boolean, default=False, nullable=False)
    review = relationship("ScreeningReview", back_populates="screening", uselist=False, cascade="all, delete-orphan")
    review_history = relationship("ReviewHistory", back_populates="screening", cascade="all, delete-orphan", order_by="ReviewHistory.reviewed_at")


class ScreeningReview(Base):
    __tablename__ = "screening_reviews"
    __table_args__ = (UniqueConstraint("screening_id", name="uq_screening_review_screening"),)

    id = Column(Integer, primary_key=True)
    screening_id = Column(Integer, ForeignKey("screenings.id", ondelete="CASCADE"), nullable=False, index=True)
    screening = relationship("Screening", back_populates="review")
    officer_id = Column(Integer, ForeignKey("officers.id"), nullable=False)
    officer = relationship("Officer")
    status = Column(String, nullable=False)
    note = Column(Text, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class ReviewHistory(Base):
    __tablename__ = "review_history"
    __table_args__ = (
        UniqueConstraint("screening_id", "reviewed_at", name="uq_review_history_screening_reviewed_at"),
    )

    id = Column(Integer, primary_key=True)
    screening_id = Column(Integer, ForeignKey("screenings.id", ondelete="CASCADE"), nullable=False, index=True)
    reviewer_id = Column(Integer, ForeignKey("officers.id"), nullable=False, index=True)
    previous_status = Column(String, nullable=True)
    status = Column(String, nullable=False)
    note = Column(Text, nullable=True)
    reviewed_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    screening = relationship("Screening", back_populates="review_history")
    reviewer = relationship("Officer")


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (
        UniqueConstraint("event_id", name="uq_audit_event_event_id"),
    )

    id = Column(Integer, primary_key=True)
    event_id = Column(String, nullable=False, index=True)
    actor_id = Column(Integer, ForeignKey("officers.id", ondelete="SET NULL"), nullable=True, index=True)
    action = Column(String, nullable=False, index=True)
    entity_type = Column(String, nullable=False, index=True)
    entity_id = Column(String, nullable=True, index=True)
    details = Column(JSON().with_variant(JSONB, "postgresql"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    actor = relationship("Officer")


Index("ix_screenings_officer_created", Screening.officer_id, Screening.created_at.desc())
Index("ix_screenings_risk_created", Screening.risk_level, Screening.created_at.desc())
Index("ix_screening_reviews_status_updated", ScreeningReview.status, ScreeningReview.updated_at.desc())
Index("ix_audit_events_actor_created", AuditEvent.actor_id, AuditEvent.created_at.desc())
Index("ix_audit_events_entity_created", AuditEvent.entity_type, AuditEvent.entity_id, AuditEvent.created_at.desc())
