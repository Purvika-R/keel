from datetime import date, timedelta
from decimal import Decimal
from typing import Any
import uuid

from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.invoice import Invoice


def detect_duplicates(
    db: Session,
    current_invoice_id: uuid.UUID,
    file_sha256: str,
    vendor_id: uuid.UUID | None,
    normalized_invoice_number: str | None,
    invoice_date: date | None,
    total_amount: Decimal | None,
    content_embedding: list[float] | None,
    near_dup_days_window: int = 7,
) -> dict[str, Any]:
    """Multi-layer duplicate detection: SHA-256 hash, exact key, near-duplicate amount/date, and pgvector similarity."""
    findings: list[dict[str, Any]] = []
    exception_codes: list[str] = []

    # 1. Exact binary SHA-256 match
    hash_matches = db.scalars(
        select(Invoice).where(
            Invoice.id != current_invoice_id,
            Invoice.file_sha256 == file_sha256,
            Invoice.status != "REJECTED",
        )
    ).all()
    for m in hash_matches:
        findings.append({
            "layer": "EXACT_FILE_SHA256",
            "severity": "HIGH",
            "matched_invoice_id": str(m.id),
            "matched_invoice_number": m.invoice_number,
            "matched_status": m.status,
            "detail": f"Identical document file (SHA-256) already uploaded as invoice {m.invoice_number or m.file_name} ({m.status}).",
        })
        if "DUPLICATE_DETECTED" not in exception_codes:
            exception_codes.append("DUPLICATE_DETECTED")

    # 2. Exact (vendor_id, normalized_invoice_number)
    if vendor_id and normalized_invoice_number:
        key_matches = db.scalars(
            select(Invoice).where(
                Invoice.id != current_invoice_id,
                Invoice.vendor_id == vendor_id,
                Invoice.normalized_invoice_number == normalized_invoice_number,
                Invoice.status != "REJECTED",
            )
        ).all()
        for m in key_matches:
            if any(f["matched_invoice_id"] == str(m.id) for f in findings):
                continue
            findings.append({
                "layer": "EXACT_VENDOR_INVOICE_KEY",
                "severity": "HIGH",
                "matched_invoice_id": str(m.id),
                "matched_invoice_number": m.invoice_number,
                "matched_status": m.status,
                "detail": f"Invoice number '{m.invoice_number}' already exists for this vendor (status: {m.status}).",
            })
            if "DUPLICATE_DETECTED" not in exception_codes:
                exception_codes.append("DUPLICATE_DETECTED")

    # 3. Near-duplicate: same vendor + same total amount within +/- N days + fuzzy invoice number
    if vendor_id and total_amount is not None:
        q = select(Invoice).where(
            Invoice.id != current_invoice_id,
            Invoice.vendor_id == vendor_id,
            Invoice.total_amount == total_amount,
            Invoice.status != "REJECTED",
        )
        if invoice_date is not None:
            q = q.where(
                Invoice.invoice_date >= invoice_date - timedelta(days=near_dup_days_window),
                Invoice.invoice_date <= invoice_date + timedelta(days=near_dup_days_window),
            )
        near_matches = db.scalars(q).all()
        for m in near_matches:
            if any(f["matched_invoice_id"] == str(m.id) for f in findings):
                continue
            num_sim = 0.0
            if normalized_invoice_number and m.normalized_invoice_number:
                num_sim = fuzz.ratio(normalized_invoice_number, m.normalized_invoice_number)
            findings.append({
                "layer": "NEAR_DUPLICATE_AMOUNT_DATE",
                "severity": "MEDIUM",
                "matched_invoice_id": str(m.id),
                "matched_invoice_number": m.invoice_number,
                "matched_status": m.status,
                "number_similarity": round(num_sim, 1),
                "detail": (
                    f"Same vendor and exact total ${total_amount} within {near_dup_days_window}d of "
                    f"{m.invoice_number or m.file_name} ({m.invoice_date}, inv# similarity {num_sim:.0f}%)."
                ),
            })
            if "SUSPECTED_NEAR_DUPLICATE" not in exception_codes and "DUPLICATE_DETECTED" not in exception_codes:
                exception_codes.append("SUSPECTED_NEAR_DUPLICATE")

    # 4. pgvector semantic near-duplicate check
    if content_embedding is not None:
        dist_expr = Invoice.content_embedding.cosine_distance(content_embedding)
        rows = db.execute(
            select(Invoice, dist_expr.label("distance"))
            .where(
                Invoice.id != current_invoice_id,
                Invoice.content_embedding.is_not(None),
                Invoice.status != "REJECTED",
            )
            .order_by(dist_expr.asc())
            .limit(3)
        ).all()
        for m, dist in rows:
            sim = 1.0 - float(dist)
            if sim >= 0.96 and not any(f["matched_invoice_id"] == str(m.id) for f in findings):
                findings.append({
                    "layer": "PGVECTOR_SEMANTIC_DUPLICATE",
                    "severity": "MEDIUM",
                    "matched_invoice_id": str(m.id),
                    "matched_invoice_number": m.invoice_number,
                    "matched_status": m.status,
                    "semantic_similarity": round(sim, 4),
                    "detail": f"Document semantic embedding is {sim:.1%} similar to invoice {m.invoice_number or m.file_name}.",
                })
                if "SUSPECTED_NEAR_DUPLICATE" not in exception_codes and "DUPLICATE_DETECTED" not in exception_codes:
                    exception_codes.append("SUSPECTED_NEAR_DUPLICATE")

    return {
        "is_duplicate": "DUPLICATE_DETECTED" in exception_codes,
        "suspected_near_duplicate": "SUSPECTED_NEAR_DUPLICATE" in exception_codes,
        "findings": findings,
        "exception_codes": exception_codes,
    }
