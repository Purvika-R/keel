import re
from typing import Any
import uuid

from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.llm_factory import ProviderConfig
from app.models.vendor import Vendor
from app.services.rag_service import embed_text_safe


def _normalize_tax_id(tax_id: str | None) -> str:
    if not tax_id:
        return ""
    return "".join(ch for ch in tax_id.upper() if ch.isalnum())


def match_and_verify_vendor(
    db: Session,
    extracted_vendor_name: str | None,
    extracted_tax_id: str | None,
    extracted_email: str | None,
    extracted_bank_last4: str | None,
    provider_cfg: ProviderConfig,
    override_vendor_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Multi-signal vendor identification (tax ID, domain, RapidFuzz, pgvector) and BEC verification."""
    vendors = db.scalars(select(Vendor)).all()
    matched_vendor: Vendor | None = None
    match_method: str | None = None
    match_confidence: float = 0.0

    # 0. Operator manual vendor link override
    if override_vendor_id is not None:
        matched_vendor = db.get(Vendor, override_vendor_id)
        if matched_vendor:
            match_method = "OPERATOR_OVERRIDE"
            match_confidence = 1.0

    # 1. Exact Tax ID match
    norm_tax = _normalize_tax_id(extracted_tax_id)
    if norm_tax:
        for v in vendors:
            if _normalize_tax_id(v.tax_id) == norm_tax:
                matched_vendor = v
                match_method = "EXACT_TAX_ID"
                match_confidence = 0.99
                break

    # 2. Email domain match
    if matched_vendor is None and extracted_email and "@" in extracted_email:
        domain = extracted_email.split("@", 1)[1].strip().lower()
        for v in vendors:
            if v.email_domain and v.email_domain.lower() == domain:
                matched_vendor = v
                match_method = "EMAIL_DOMAIN"
                match_confidence = 0.92
                break

    # 3. Fuzzy name + aliases match
    if matched_vendor is None and extracted_vendor_name:
        best_score = 0.0
        best_vendor: Vendor | None = None
        target = extracted_vendor_name.strip().lower()
        for v in vendors:
            candidates = [v.name, v.legal_name or "", *(v.aliases or [])]
            for cand in candidates:
                if not cand:
                    continue
                score = fuzz.token_sort_ratio(target, cand.strip().lower())
                if score > best_score:
                    best_score = score
                    best_vendor = v
        if best_vendor is not None and best_score >= 80.0:
            matched_vendor = best_vendor
            match_method = "FUZZY_NAME"
            match_confidence = round(best_score / 100.0, 4)

    # 4. pgvector semantic profile search
    if matched_vendor is None and extracted_vendor_name:
        query_text = f"{extracted_vendor_name} {extracted_tax_id or ''} {extracted_email or ''}".strip()
        q_vec = embed_text_safe(query_text, provider_cfg)
        if q_vec is not None:
            dist_expr = Vendor.profile_embedding.cosine_distance(q_vec)
            row = db.execute(
                select(Vendor, dist_expr.label("distance"))
                .where(Vendor.profile_embedding.is_not(None))
                .order_by(dist_expr.asc())
                .limit(1)
            ).first()
            if row:
                cand_vendor, distance = row
                sim = 1.0 - float(distance)
                if sim >= 0.80:
                    matched_vendor = cand_vendor
                    match_method = "PGVECTOR_SEMANTIC"
                    match_confidence = round(sim, 4)

    exception_codes: list[str] = []
    checks: list[dict[str, str]] = []

    if matched_vendor is None:
        exception_codes.append("UNKNOWN_VENDOR")
        checks.append({
            "check": "VENDOR_MASTER_LOOKUP",
            "status": "FAILED",
            "detail": f"No verified vendor matched '{extracted_vendor_name or 'Unknown'}'.",
        })
        return {
            "matched": False,
            "vendor_id": None,
            "vendor_code": None,
            "vendor_name": None,
            "match_method": None,
            "match_confidence": 0.0,
            "checks": checks,
            "exception_codes": exception_codes,
        }

    checks.append({
        "check": "VENDOR_MASTER_LOOKUP",
        "status": "PASSED",
        "detail": f"Matched {matched_vendor.name} ({matched_vendor.vendor_code}) via {match_method} ({match_confidence:.0%}).",
    })

    # Status checks
    if matched_vendor.status == "BLOCKED":
        exception_codes.append("VENDOR_BLOCKED")
        checks.append({
            "check": "VENDOR_STATUS",
            "status": "FAILED",
            "detail": f"Vendor {matched_vendor.vendor_code} is BLOCKED in supplier master.",
        })
    elif matched_vendor.status == "ON_HOLD":
        exception_codes.append("VENDOR_ON_HOLD")
        checks.append({
            "check": "VENDOR_STATUS",
            "status": "WARNING",
            "detail": f"Vendor {matched_vendor.vendor_code} is currently ON_HOLD.",
        })
    else:
        checks.append({
            "check": "VENDOR_STATUS",
            "status": "PASSED",
            "detail": f"Vendor status is {matched_vendor.status}.",
        })

    # Tax / W-9 compliance
    if not matched_vendor.w9_verified:
        exception_codes.append("VENDOR_TAX_UNVERIFIED")
        checks.append({
            "check": "W9_TAX_COMPLIANCE",
            "status": "WARNING",
            "detail": "Vendor W-9 / tax registration is not verified.",
        })
    else:
        checks.append({
            "check": "W9_TAX_COMPLIANCE",
            "status": "PASSED",
            "detail": f"Tax ID verified ({matched_vendor.tax_id or 'on file'}).",
        })

    # Bank account BEC guard
    if extracted_bank_last4 and matched_vendor.bank_account_last4:
        ext_digits = re.sub(r"\D", "", str(extracted_bank_last4))[-4:]
        master_digits = re.sub(r"\D", "", str(matched_vendor.bank_account_last4))[-4:]
        if ext_digits and master_digits and ext_digits != master_digits:
            exception_codes.append("BANK_ACCOUNT_MISMATCH")
            checks.append({
                "check": "BANK_ACCOUNT_VERIFICATION",
                "status": "FAILED",
                "detail": (
                    f"Invoice remittance account ending in ****{ext_digits} does NOT match "
                    f"vendor master ****{master_digits}. Possible BEC / payment diversion!"
                ),
            })
        elif ext_digits and master_digits:
            checks.append({
                "check": "BANK_ACCOUNT_VERIFICATION",
                "status": "PASSED",
                "detail": f"Remittance account ****{ext_digits} matches vendor master.",
            })

    return {
        "matched": True,
        "vendor_id": str(matched_vendor.id),
        "vendor_code": matched_vendor.vendor_code,
        "vendor_name": matched_vendor.name,
        "vendor_status": matched_vendor.status,
        "risk_tier": matched_vendor.risk_tier,
        "payment_terms_days": matched_vendor.payment_terms_days,
        "match_method": match_method,
        "match_confidence": match_confidence,
        "checks": checks,
        "exception_codes": exception_codes,
    }
