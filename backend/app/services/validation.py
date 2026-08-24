"""Document validation: turns a parsed MRZ (or its absence) into a checklist."""
import re
from datetime import datetime


def _parse_mrz_date(yymmdd: str):
    if not yymmdd or not re.match(r"^\d{6}$", yymmdd):
        return None
    yy, mm, dd = int(yymmdd[0:2]), int(yymmdd[2:4]), int(yymmdd[4:6])
    year = 1900 + yy if yy > 30 else 2000 + yy
    try:
        return datetime(year, mm, dd)
    except ValueError:
        return None


def run_validation(mrz: dict | None) -> dict:
    items = []
    if mrz:
        items.append({"k": "MRZ detected", "ok": True})
        items.append({"k": "Passport no. checksum", "ok": mrz["checks"]["passport_check"]})
        items.append({"k": "Date of birth checksum", "ok": mrz["checks"]["dob_check"]})
        items.append({"k": "Expiry date checksum", "ok": mrz["checks"]["expiry_check"]})

        expiry_date = _parse_mrz_date(mrz.get("expiry"))
        if expiry_date:
            not_expired = expiry_date > datetime.now()
            warn_soon = not_expired and (expiry_date - datetime.now()).days < 180
            items.append({"k": "Not expired", "ok": not_expired, "warn_only": warn_soon})
        else:
            items.append({"k": "Not expired", "ok": False})

        items.append({"k": "Nationality code format", "ok": bool(re.match(r"^[A-Z]{3}$", mrz.get("nationality") or ""))})
    else:
        items.append({"k": "MRZ detected", "ok": False})

    passed = sum(1 for i in items if i["ok"])
    score = round(passed / len(items) * 100) if items else 0
    return {"items": items, "score": score}
