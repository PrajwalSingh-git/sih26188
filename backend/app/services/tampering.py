"""
Tampering indicators: error-level analysis (ELA) + EXIF metadata check.

ELA re-saves the image at a fixed JPEG quality and diffs it against the
original. Real edits (pasted photo, altered text) leave a different
compression signature than the rest of a genuine page. Hotspots are found
with a median/MAD-based threshold so generic whole-page recompression noise
(which raises every block roughly equally) doesn't itself read as tampering.
"""
import io
from PIL import Image
import numpy as np

EDIT_SOFTWARE = [
    "photoshop", "gimp", "illustrator", "snapseed", "lightroom",
    "paint.net", "canva", "affinity", "pixlr",
]


def run_ela(image_path: str, quality: int = 96, blocks: int = 10) -> dict:
    original = Image.open(image_path).convert("RGB")
    buffer = io.BytesIO()
    original.save(buffer, "JPEG", quality=quality)
    buffer.seek(0)
    resaved = Image.open(buffer).convert("RGB")
    if resaved.size != original.size:
        resaved = resaved.resize(original.size)

    orig_arr = np.array(original, dtype=np.int16)
    resaved_arr = np.array(resaved, dtype=np.int16)
    diff = np.abs(orig_arr - resaved_arr).sum(axis=2)  # H x W diff intensity

    h, w = diff.shape
    bh = max(1, h // blocks + (1 if h % blocks else 0))
    bw = max(1, w // blocks + (1 if w % blocks else 0))

    block_avgs, block_coords = [], []
    for by in range(0, h, bh):
        for bx in range(0, w, bw):
            region = diff[by:min(h, by + bh), bx:min(w, bx + bw)]
            if region.size == 0:
                continue
            block_avgs.append(float(region.mean()))
            block_coords.append({"x": int(bx), "y": int(by), "w": int(min(bw, w - bx)), "h": int(min(bh, h - by))})

    arr = np.array(block_avgs) if block_avgs else np.array([0.0])
    median = float(np.median(arr))
    mad = float(np.median(np.abs(arr - median)))
    threshold = median + max(9.0, 4.5 * mad)

    hot_blocks = []
    for avg, coord in zip(block_avgs, block_coords):
        if avg > threshold:
            hot_blocks.append({**coord, "intensity": round(avg, 1)})

    peak_gap = float(arr.max() - median) if arr.size else 0.0
    tamper_score = max(0, min(100, round(len(hot_blocks) * 13 + min(35.0, peak_gap / 2))))

    return {
        "tamper_score": tamper_score,
        "hot_blocks": hot_blocks,
        "avg_diff": round(float(diff.mean()), 1),
        "width": w,
        "height": h,
    }


def read_exif(image_path: str) -> dict:
    try:
        img = Image.open(image_path)
        exif = img.getexif()
        if not exif or len(exif) == 0:
            return {"available": False, "software": None}
        software = exif.get(305)  # EXIF tag 305 = Software
        return {"available": True, "software": software}
    except Exception:
        return {"available": False, "software": None}


def metadata_score(exif: dict) -> dict:
    if not exif or not exif.get("available"):
        return {
            "score": 72,
            "note": "No EXIF metadata present (common for scans/screenshots) — inconclusive, treated as neutral.",
        }
    sw = (exif.get("software") or "").lower()
    if any(s in sw for s in EDIT_SOFTWARE):
        return {"score": 22, "note": f'Metadata lists editing software: "{exif.get("software")}".'}
    return {"score": 90, "note": "EXIF present with no image-editing software signature."}
