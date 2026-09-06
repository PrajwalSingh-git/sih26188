from datetime import datetime, timedelta
from pathlib import Path
import shutil
from .database import SessionLocal, engine
from sqlalchemy import inspect, text
from . import models
from .auth import provision_supabase_user
from .config import settings

DEFAULT_ADMIN = {"badge_id": "ADMIN-001", "display_name": "System Administrator", "password": "admin12345", "role": "admin"}
DEFAULT_OFFICER = {"badge_id": "OFF-102", "display_name": "Demo Officer", "password": "changeme123", "role": "officer"}
DEFAULT_SUPERVISOR = {"badge_id": "SUP-201", "display_name": "Demo Supervisor", "password": "supervisor123", "role": "supervisor"}


def _demo_payload(doc_kind, face_kind):
    genuine = doc_kind == "genuine"
    same = doc_kind == face_kind
    items = [
        {"k": "MRZ detected", "ok": True},
        {"k": "Passport no. checksum", "ok": genuine},
        {"k": "Date of birth checksum", "ok": True},
        {"k": "Expiry date checksum", "ok": True},
        {"k": "Not expired", "ok": True},
        {"k": "Nationality code format", "ok": True},
    ]
    if genuine and same: score, level, weighted, reason, tamper = 10, "LOW", 10, None, 4
    elif genuine: score, level, weighted, reason, tamper = 65, "HIGH", 54, "face mismatch", 4
    elif same: score, level, weighted, reason, tamper = 65, "HIGH", 58, "passport checksum failure + tamper indicator", 68
    else: score, level, weighted, reason, tamper = 90, "CRITICAL", 76, "passport checksum failure + tamper indicator + face mismatch", 68
    return {
        "mrz": {"surname":"SINGH","given":"ANANYA","nationality":"IND","passport_no":"A1234567","sex":"F","dob":"050911","dob_display":"050911","expiry":"300911","checks":{"passport_check":genuine,"dob_check":True,"expiry_check":True},"dob_recovered":False},
        "validation": {"items":items,"score":round(sum(i["ok"] for i in items)/len(items)*100)},
        "score":score,"level":level,"weighted":weighted,"reason":reason,"tamper":tamper,"same":same,
        "face":92 if same else 31,
    }


def seed_demo_screenings(db):
    officer = db.query(models.Officer).filter(models.Officer.badge_id == DEFAULT_OFFICER["badge_id"]).first()
    if not officer or db.query(models.Screening).filter(models.Screening.is_demo == True).count() > 0:
        return 0
    assets = Path(__file__).resolve().parent / "demo_assets"
    # Ten records give the UI useful coverage: 3 low, 4 flagged-medium, 3 high/critical.
    records = [
        ("genuine","genuine","low"),("genuine","genuine","low"),("genuine","genuine","low"),
        ("genuine","altered","medium"),("genuine","altered","medium"),("genuine","altered","medium"),("genuine","altered","medium"),
        ("genuine","altered","high"),("altered","genuine","high"),("altered","altered","critical"),
    ]
    now = datetime.utcnow(); created = 0; base_count = db.query(models.Screening).count()
    for idx,(doc_kind,face_kind,mode) in enumerate(records, start=1):
        p=_demo_payload(doc_kind,face_kind)
        if mode == "medium":
            p["score"],p["level"],p["weighted"],p["reason"],p["tamper"],p["face"] = 35,"MEDIUM",35,"manual review threshold",18,58
        doc_src=assets / ("demo_genuine.png" if doc_kind=="genuine" else "demo_altered.png")
        face_src=assets / ("face-genuine.png" if face_kind=="genuine" else "face-altered.png")
        upload_dir=Path(settings.UPLOAD_DIR); upload_dir.mkdir(parents=True,exist_ok=True)
        doc_path=upload_dir/f"seed-demo-{idx}-document.png"; face_path=upload_dir/f"seed-demo-{idx}-face.png"
        shutil.copy2(doc_src,doc_path); shutil.copy2(face_src,face_path)
        row=models.Screening(screening_code=f"VB-{now.year}-{1001+base_count+idx}", officer_id=officer.id,
            document_filename=f"demo-{doc_kind}-{idx}.png",document_path=str(doc_path),face_path=str(face_path),ocr_confidence=94 if doc_kind=="genuine" else 89,
            mrz_json=p["mrz"],validation_json=p["validation"],tamper_score=p["tamper"],tamper_regions_json=[] if doc_kind=="genuine" else [{"x":420,"y":95,"w":110,"h":140,"intensity":76}],
            metadata_score=72,metadata_note="No EXIF metadata available — treated as neutral.",face_similarity=p["face"],risk_score=p["score"],risk_level=p["level"],weighted_score=p["weighted"],base_level="LOW" if mode=="low" else ("MEDIUM" if mode=="medium" else "HIGH"),overridden=bool(p["reason"]),override_reason=p["reason"],is_demo=True,created_at=now-timedelta(minutes=idx*7))
        db.add(row); created += 1
    db.commit(); return created


def seed(seed_demo=True):
    inspector = inspect(engine)
    officer_columns = {c["name"] for c in inspector.get_columns("officers")} if "officers" in inspector.get_table_names() else set()
    if "is_active" not in officer_columns and officer_columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE officers ADD COLUMN is_active BOOLEAN DEFAULT TRUE"))
    if "is_demo" not in {c["name"] for c in inspector.get_columns("screenings")}:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE screenings ADD COLUMN is_demo BOOLEAN DEFAULT FALSE"))
    db = SessionLocal()
    try:
        for account in (DEFAULT_ADMIN, DEFAULT_OFFICER, DEFAULT_SUPERVISOR):
            existing = db.query(models.Officer).filter(models.Officer.badge_id == account["badge_id"]).first()
            if not existing:
                try:
                    auth_user_id = provision_supabase_user(account["badge_id"], account["password"], account["display_name"])
                except Exception as exc:
                    # Do not create a local account that cannot authenticate.
                    # This keeps Supabase as the single password authority.
                    print(f"[veriborder] could not provision {account['badge_id']}: {exc}")
                    continue
                db.add(models.Officer(badge_id=account["badge_id"],display_name=account["display_name"],auth_user_id=auth_user_id,role=account["role"]))
            elif not existing.auth_user_id and settings.SUPABASE_SERVICE_ROLE_KEY and settings.SUPABASE_URL:
                try:
                    existing.auth_user_id = provision_supabase_user(account["badge_id"], account["password"], account["display_name"])
                except Exception as exc:
                    print(f"[veriborder] could not backfill auth for {account['badge_id']}: {exc}")
        db.commit()
        if seed_demo:
            seed_demo_screenings(db)
    finally:
        db.close()
