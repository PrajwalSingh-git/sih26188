"""
Face verification.

Default implementation is a pure-Python perceptual-hash + average-color
heuristic (Pillow + numpy only, no compiled dependencies) so `pip install`
works out of the box everywhere Docker runs. It's a similarity signal for a
human officer to sanity-check against the actual photos — not a forensic
biometric match.

For a real deployment, swap this module's `face_similarity` implementation
for a proper face-embedding model (e.g. the `face_recognition` / dlib
library, or a hosted vision API) — the rest of the pipeline only depends on
this function returning an int 0-100.
"""
from PIL import Image
import numpy as np

# Relative (x, y, w, h) of the biodata-page photo box, as a fraction of the
# document image's width/height. Calibrated to the synthetic sample layout
# (640x420 canvas, photo box at 24,106,110,140); for arbitrary real uploads
# this is a best-effort "top-left quadrant" heuristic.
DOC_PHOTO_BOX_REL = (24 / 640, 106 / 420, 110 / 640, 140 / 420)


def _phash(image: Image.Image, size: int = 16) -> np.ndarray:
    gray = image.convert("L").resize((size, size))
    arr = np.array(gray, dtype=np.float64)
    avg = arr.mean()
    return (arr > avg).flatten()


def _hamming(a: np.ndarray, b: np.ndarray) -> int:
    return int(np.sum(a != b))


def _avg_color(image: Image.Image) -> np.ndarray:
    arr = np.array(image.convert("RGB"), dtype=np.float64)
    return arr.reshape(-1, 3).mean(axis=0)


def _crop_rel(image: Image.Image, box_rel):
    w, h = image.size
    x, y, bw, bh = box_rel
    return image.crop((int(x * w), int(y * h), int((x + bw) * w), int((y + bh) * h)))


def face_similarity(doc_image_path: str, face_image_path: str) -> int:
    doc_img = Image.open(doc_image_path).convert("RGB")
    face_img = Image.open(face_image_path).convert("RGB")

    doc_crop = _crop_rel(doc_img, DOC_PHOTO_BOX_REL)

    hash_doc = _phash(doc_crop)
    hash_face = _phash(face_img)
    dist = _hamming(hash_doc, hash_face)
    shape_sim = (1 - dist / len(hash_doc)) * 100

    color_dist = float(np.linalg.norm(_avg_color(doc_crop) - _avg_color(face_img)))
    color_sim = max(0.0, 100 * (1 - color_dist / 220))

    # Weighted toward color: two different faces most often show up as a
    # skin/lighting mismatch before they show up as a shape mismatch.
    similarity = round(0.45 * shape_sim + 0.55 * color_sim)
    return max(0, min(100, similarity))
