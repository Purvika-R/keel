from dataclasses import dataclass
import os
from pathlib import Path
import shutil

import cv2
import fitz  # PyMuPDF
import numpy as np
from PIL import Image
import pytesseract

from app.config import get_settings


@dataclass
class OCRResult:
    text: str
    engine: str
    confidence: float
    page_count: int


def _configure_tesseract() -> None:
    settings = get_settings()
    if settings.tesseract_cmd and Path(settings.tesseract_cmd).exists():
        pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd
        return
    if shutil.which("tesseract"):
        return
    common_win = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
    if common_win.exists():
        pytesseract.pytesseract.tesseract_cmd = str(common_win)


def _preprocess_image_bytes(image_bytes: bytes) -> np.ndarray:
    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Unable to decode image for OCR preprocessing.")
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    # Upscale small images for cleaner Tesseract recognition
    h, w = gray.shape[:2]
    if w < 1400:
        scale = 1400.0 / max(w, 1)
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    denoised = cv2.fastNlMeansDenoising(gray, h=10)
    _, thresh = cv2.threshold(denoised, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return thresh


def _ocr_cv_image(cv_img: np.ndarray) -> tuple[str, float]:
    _configure_tesseract()
    pil_img = Image.fromarray(cv_img)
    data = pytesseract.image_to_data(pil_img, output_type=pytesseract.Output.DICT, config="--psm 6")
    confs = []
    for c in data.get("conf", []):
        try:
            val = float(c)
            if val >= 0:
                confs.append(val / 100.0)
        except (TypeError, ValueError):
            continue
    text = pytesseract.image_to_string(pil_img, config="--psm 6")
    avg_conf = sum(confs) / len(confs) if confs else 0.0
    return text.strip(), round(avg_conf, 4)


def extract_text_from_document(file_path: str, mime_type: str) -> OCRResult:
    """Extract text from PDF (native text or scanned OCR) or image file using open-source tools."""
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Invoice document not found: {file_path}")

    ext = path.suffix.lower()
    if ext == ".pdf" or "pdf" in mime_type.lower():
        doc = fitz.open(str(path))
        page_texts: list[str] = []
        confidences: list[float] = []
        engines_used: set[str] = set()

        for idx, page in enumerate(doc):
            native_text = (page.get_text("text") or "").strip()
            if len("".join(native_text.split())) >= 40:
                page_texts.append(f"--- PAGE {idx + 1} ---\n{native_text}")
                confidences.append(0.99)
                engines_used.add("pymupdf_native")
            else:
                pix = page.get_pixmap(dpi=250)
                img_bytes = pix.tobytes("png")
                pre = _preprocess_image_bytes(img_bytes)
                ocr_txt, ocr_conf = _ocr_cv_image(pre)
                page_texts.append(f"--- PAGE {idx + 1} (OCR) ---\n{ocr_txt}")
                confidences.append(ocr_conf)
                engines_used.add("tesseract_ocr")

        page_count = len(doc)
        doc.close()
        avg_conf = round(sum(confidences) / len(confidences), 4) if confidences else 0.0
        engine_label = "+".join(sorted(engines_used)) or "pymupdf_native"
        return OCRResult(
            text="\n\n".join(page_texts).strip(),
            engine=engine_label,
            confidence=avg_conf,
            page_count=page_count,
        )

    # Image path (PNG, JPG, TIFF, WEBP)
    raw_bytes = path.read_bytes()
    pre = _preprocess_image_bytes(raw_bytes)
    ocr_txt, ocr_conf = _ocr_cv_image(pre)
    return OCRResult(
        text=ocr_txt,
        engine="opencv+tesseract_ocr",
        confidence=ocr_conf,
        page_count=1,
    )
