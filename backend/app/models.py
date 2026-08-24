from datetime import datetime
from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, ForeignKey, JSON, Text, UniqueConstraint
from sqlalchemy.orm import relationship
from .database import Base


class Officer(Base):
    __tablename__ = "officers"

    id = Column(Integer, primary_key=True)
    badge_id = Column(String, unique=True, index=True, nullable=False)
    display_name = Column(String, nullable=False)
    password_hash = Column(String, nullable=False)
    role = Column(String, nullable=False, default="officer")  # "admin" | "officer"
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
    mrz_json = Column(JSON, nullable=True)
    validation_json = Column(JSON)
    tamper_score = Column(Float)
    tamper_regions_json = Column(JSON)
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


class ScreeningReview(Base):
    __tablename__ = "screening_reviews"
    __table_args__ = (UniqueConstraint("screening_id", name="uq_screening_review_screening"),)

    id = Column(Integer, primary_key=True)
    screening_id = Column(Integer, ForeignKey("screenings.id", ondelete="CASCADE"), nullable=False, index=True)
    officer_id = Column(Integer, ForeignKey("officers.id"), nullable=False)
    officer = relationship("Officer")
    status = Column(String, nullable=False)
    note = Column(Text, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
