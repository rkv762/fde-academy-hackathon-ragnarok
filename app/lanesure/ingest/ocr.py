"""OCR for scanned pages and images (T033): Tesseract at higher resolution than the 90 dpi that garbled the
rate-card table, with confidence, cached by file hash (research R-03).

A 2x upscale, binarisation and page-segmentation mode 4 read clean tables; mode 6 reads letters. Numbers are the weak
spot of OCR (a rupee sign is often read as a digit), so ingestion records the confidence and lets reviewed
transcriptions or a vision model take over where it matters (vision.py).
"""
from __future__ import annotations

import hashlib
import io
import json
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps


@dataclass
class OcrResult:
    text: str
    confidence: float | None  # 0-100 mean word confidence; None when Tesseract is unavailable
    error: str | None = None


def have_tesseract() -> bool:
    return shutil.which("tesseract") is not None


def _prepare(data: bytes, scale: float, threshold: int | None) -> Image.Image:
    im = Image.open(io.BytesIO(data)).convert("L")
    im = im.resize((int(im.width * scale), int(im.height * scale)), Image.LANCZOS)
    im = ImageOps.autocontrast(im)
    if threshold:
        im = im.point(lambda p: 255 if p > threshold else 0)
    return im


def _run(im: Image.Image, psm: int) -> OcrResult:
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / "page.png"
        im.save(png)
        proc = subprocess.run(["tesseract", str(png), "-", "--psm", str(psm), "-l", "eng", "tsv"], capture_output=True,
                              timeout=90)
    tsv = proc.stdout.decode("utf-8", "replace")
    words, confs, lines = [], [], {}
    for row in tsv.splitlines()[1:]:
        cols = row.split("\t")
        if len(cols) < 12 or not cols[11].strip():
            continue
        try:
            conf = float(cols[10])
        except ValueError:
            continue
        if conf < 0:
            continue
        key = (cols[2], cols[3], cols[4])  # block, paragraph, line
        lines.setdefault(key, []).append(cols[11])
        confs.append(conf)
    text = "\n".join(" ".join(w) for w in lines.values())
    return OcrResult(text, sum(confs) / len(confs) if confs else 0.0)


def ocr_image(data: bytes, cache_dir: Path | None = None) -> OcrResult:
    """OCR one image. Tries the table-friendly and the letter-friendly settings and keeps the better read."""
    if not have_tesseract():
        return OcrResult("", None, "tesseract not installed")
    key = hashlib.sha256(data).hexdigest()
    cache = (cache_dir / f"{key}.json") if cache_dir else None
    if cache and cache.exists():
        d = json.loads(cache.read_text(encoding="utf-8"))
        return OcrResult(d["text"], d["confidence"])
    best = OcrResult("", 0.0)
    for scale, thr, psm in ((2.0, 170, 4), (2.5, None, 6), (3.0, None, 6)):
        try:
            r = _run(_prepare(data, scale, thr), psm)
        except Exception as exc:
            r = OcrResult("", 0.0, type(exc).__name__)
        score = (r.confidence or 0) * min(len(r.text), 400) / 400
        if score > (best.confidence or 0) * min(len(best.text), 400) / 400:
            best = r
    if cache:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"text": best.text, "confidence": best.confidence}), encoding="utf-8")
    return best
