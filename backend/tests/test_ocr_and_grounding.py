from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from seed.seed_data import generate_sample_invoices
from app.services.extraction_service import _amount_grounded_in_text, _token_grounded_in_text
from app.services.ocr_service import extract_text_from_document


def test_ocr_extracts_generated_pdf_and_scanned_png():
    paths = generate_sample_invoices()
    pdf_path = paths[0]  # INV-2026-1041_clean_3way.pdf
    png_path = paths[3]  # INV-2026-1044_bank_mismatch_bec.png

    pdf_res = extract_text_from_document(str(pdf_path), "application/pdf")
    assert "pymupdf_native" in pdf_res.engine
    assert "INV-2026-1041" in pdf_res.text
    assert "831.60" in pdf_res.text
    assert pdf_res.confidence >= 0.9

    png_res = extract_text_from_document(str(png_path), "image/png")
    assert "tesseract_ocr" in png_res.engine
    assert "NORTHSTAR" in png_res.text.upper()
    assert "9912" in png_res.text
    assert png_res.confidence > 0.5


def test_grounding_prevents_fabricated_values():
    ocr_sample = "Apex Precision Supply\nInvoice #: INV-2026-1041\nTotal: $831.60"
    assert _token_grounded_in_text("INV-2026-1041", ocr_sample, strict_identifier=True) is True
    assert _token_grounded_in_text("INV-FAKE-9999", ocr_sample, strict_identifier=True) is False
    assert _amount_grounded_in_text(831.60, ocr_sample) is True
    assert _amount_grounded_in_text(9999.99, ocr_sample) is False
