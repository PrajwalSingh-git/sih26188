"""
Risk engine.

Combines five signals into a transparent, weighted 0-100 score — and then
applies hard-fail overrides on top. A weighted average alone can dilute one
serious red flag (a failed checksum, a clear face mismatch) across four
passing checks; the overrides make sure a single critical failure can't be
averaged away.
"""
RISK_LEVELS = ["LOW", "MEDIUM", "HIGH", "CRITICAL"]
LEVEL_FLOOR_SCORE = {"LOW": 0, "MEDIUM": 35, "HIGH": 65, "CRITICAL": 85}


def compute_risk(
    ocr_confidence: float,
    validation_score: float,
    tamper_score: float,
    face_sim: float,
    metadata_score: float,
    has_face: bool,
    mrz_detected: bool,
    checks_failed: int,
) -> dict:
    ocr_risk = 100 - ocr_confidence
    validation_risk = 100 - validation_score
    tamper_risk = tamper_score
    face_risk = (100 - face_sim) if has_face else None
    meta_risk = 100 - metadata_score

    weights = {"ocr": 0.15, "val": 0.20, "tamper": 0.35, "face": 0.20, "meta": 0.10}
    if not has_face:
        redistribute = weights["face"]
        weights["face"] = 0
        remain = weights["ocr"] + weights["val"] + weights["tamper"] + weights["meta"]
        weights["ocr"] += redistribute * (weights["ocr"] / remain)
        weights["val"] += redistribute * (weights["val"] / remain)
        weights["tamper"] += redistribute * (weights["tamper"] / remain)
        weights["meta"] += redistribute * (weights["meta"] / remain)

    total = (
        ocr_risk * weights["ocr"]
        + validation_risk * weights["val"]
        + tamper_risk * weights["tamper"]
        + (face_risk * weights["face"] if has_face else 0)
        + meta_risk * weights["meta"]
    )
    weighted_score = round(max(0, min(100, total)))

    base_level = "LOW"
    if weighted_score > 80:
        base_level = "CRITICAL"
    elif weighted_score > 60:
        base_level = "HIGH"
    elif weighted_score > 30:
        base_level = "MEDIUM"

    reasons = []
    floor = "LOW"

    def bump(lvl, why):
        nonlocal floor
        if RISK_LEVELS.index(lvl) > RISK_LEVELS.index(floor):
            floor = lvl
        reasons.append((lvl, why))

    if not mrz_detected:
        bump("MEDIUM", "MRZ could not be read")
    if checks_failed >= 1:
        bump("MEDIUM", "1 MRZ checksum failed")
    if checks_failed >= 2:
        bump("HIGH", "multiple MRZ checksums failed")
    if has_face and face_sim < 40:
        bump("HIGH", "face similarity below 40%")
    elif has_face and face_sim < 60:
        bump("MEDIUM", "face similarity below 60%")
    if tamper_score >= 60:
        bump("HIGH", "tamper indicator score >= 60")
    elif tamper_score >= 35:
        bump("MEDIUM", "tamper indicator score >= 35")
    if metadata_score < 30:
        bump("MEDIUM", "metadata shows editing-software signature")

    final_level = RISK_LEVELS[max(RISK_LEVELS.index(base_level), RISK_LEVELS.index(floor))]
    overridden = final_level != base_level
    score = max(weighted_score, LEVEL_FLOOR_SCORE[final_level])
    override_reason = ", ".join(w for l, w in reasons if l == final_level) if overridden else None

    return {
        "score": score,
        "level": final_level,
        "weighted_score": weighted_score,
        "base_level": base_level,
        "overridden": overridden,
        "override_reason": override_reason,
        "weights": weights,
    }
