from datetime import date
from decimal import Decimal
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.permissions import evaluate_deterministic_routing, validate_human_approval_authority
from app.services.financial_validator import validate_invoice_financials


def test_financial_validator_exact_reconciliation():
    res = validate_invoice_financials(
        invoice_number="INV-100",
        invoice_date=date(2026, 11, 1),
        due_date=date(2026, 12, 1),
        subtotal=Decimal("770.00"),
        tax_amount=Decimal("61.60"),
        shipping_amount=Decimal("0.00"),
        discount_amount=Decimal("0.00"),
        total_amount=Decimal("831.60"),
        line_items=[
            {"quantity": 10, "unit_price": 45.00, "line_total": 450.00},
            {"quantity": 5, "unit_price": 64.00, "line_total": 320.00},
        ],
    )
    assert res["math_valid"] is True
    assert res["exception_codes"] == []
    assert res["reconciled_total"] == "831.60"


def test_financial_validator_catches_overcharge():
    res = validate_invoice_financials(
        invoice_number="INV-101",
        invoice_date=date(2026, 11, 1),
        due_date=date(2026, 12, 1),
        subtotal=Decimal("90.00"),
        tax_amount=Decimal("7.20"),
        shipping_amount=Decimal("0.00"),
        discount_amount=Decimal("0.00"),
        total_amount=Decimal("197.20"),  # $100 discrepancy
        line_items=[
            {"quantity": 2, "unit_price": 45.00, "line_total": 90.00},
        ],
    )
    assert res["math_valid"] is False
    assert "MATH_MISMATCH" in res["exception_codes"]


def test_deterministic_routing_stp_and_escalation():
    # Clean under $1,000 -> AUTO_APPROVED
    d1 = evaluate_deterministic_routing(
        total_amount=Decimal("831.60"),
        exception_codes=[],
        ocr_confidence=0.99,
        extraction_confidence=0.95,
        po_match_status="MATCHED_3WAY",
        auto_approve_limit=Decimal("1000.00"),
        manager_approve_limit=Decimal("10000.00"),
        min_ocr_confidence=Decimal("0.65"),
    )
    assert d1.status == "AUTO_APPROVED"
    assert d1.requires_human_review is False

    # Clean $4,850 -> PENDING_APPROVAL by DEPARTMENT_MANAGER
    d2 = evaluate_deterministic_routing(
        total_amount=Decimal("4850.00"),
        exception_codes=[],
        ocr_confidence=0.99,
        extraction_confidence=0.95,
        po_match_status="MATCHED_3WAY",
        auto_approve_limit=Decimal("1000.00"),
        manager_approve_limit=Decimal("10000.00"),
        min_ocr_confidence=Decimal("0.65"),
    )
    assert d2.status == "PENDING_APPROVAL"
    assert d2.assigned_approver_role == "DEPARTMENT_MANAGER"

    # High-risk duplicate -> EXCEPTION_HOLD by FINANCE_CONTROLLER
    d3 = evaluate_deterministic_routing(
        total_amount=Decimal("500.00"),
        exception_codes=["DUPLICATE_DETECTED"],
        ocr_confidence=0.99,
        extraction_confidence=0.95,
        po_match_status="MATCHED_3WAY",
        auto_approve_limit=Decimal("1000.00"),
        manager_approve_limit=Decimal("10000.00"),
        min_ocr_confidence=Decimal("0.65"),
    )
    assert d3.status == "EXCEPTION_HOLD"
    assert d3.assigned_approver_role == "FINANCE_CONTROLLER"


def test_rbac_approval_authority_enforced():
    # Clerk cannot approve $4,850
    ok, msg = validate_human_approval_authority(
        user_role="AP_CLERK",
        user_limit=Decimal("1000.00"),
        invoice_total=Decimal("4850.00"),
        exception_codes=[],
        decision="APPROVED",
        vendor_status="ACTIVE",
    )
    assert ok is False
    assert "limit" in (msg or "").lower()

    # Manager cannot override BANK_ACCOUNT_MISMATCH
    ok2, msg2 = validate_human_approval_authority(
        user_role="DEPARTMENT_MANAGER",
        user_limit=Decimal("10000.00"),
        invoice_total=Decimal("4850.00"),
        exception_codes=["BANK_ACCOUNT_MISMATCH"],
        decision="OVERRIDE_APPROVED",
        vendor_status="ACTIVE",
    )
    assert ok2 is False
    assert "controller" in (msg2 or "").lower()

    # Controller CAN override with OVERRIDE_APPROVED if vendor not BLOCKED
    ok3, _ = validate_human_approval_authority(
        user_role="FINANCE_CONTROLLER",
        user_limit=Decimal("1000000.00"),
        invoice_total=Decimal("4850.00"),
        exception_codes=["BANK_ACCOUNT_MISMATCH"],
        decision="OVERRIDE_APPROVED",
        vendor_status="ACTIVE",
    )
    assert ok3 is True

    # Nobody can approve a BLOCKED vendor
    ok4, _ = validate_human_approval_authority(
        user_role="FINANCE_CONTROLLER",
        user_limit=Decimal("1000000.00"),
        invoice_total=Decimal("100.00"),
        exception_codes=[],
        decision="APPROVED",
        vendor_status="BLOCKED",
    )
    assert ok4 is False


def test_assigned_approver_role_is_enforced_even_when_amount_is_within_clerk_limit():
    ok, msg = validate_human_approval_authority(
        user_role="AP_CLERK",
        user_limit=Decimal("1000.00"),
        invoice_total=Decimal("500.00"),
        exception_codes=[],
        decision="APPROVED",
        vendor_status="ACTIVE",
        required_role="DEPARTMENT_MANAGER",
    )
    assert ok is False
    assert "department_manager" in (msg or "").lower()
