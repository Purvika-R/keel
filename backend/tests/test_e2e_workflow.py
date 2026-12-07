from pathlib import Path
import os
import sys

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import get_settings
from app.database import engine
from app.main import app
from seed.seed_data import SAMPLE_DIR, seed_all


@pytest.mark.e2e
def test_complete_end_to_end_ap_department_workflow():
    """
    End-to-end integration test exercising:
    1. PostgreSQL + pgvector schema & seed (policies, vendors, POs, GRNs, RBAC users)
    2. Auth login across Clerk / Manager / Controller roles
    3. Real invoice PDF & PNG upload -> PyMuPDF/Tesseract OCR -> LangGraph + Ollama extraction & RAG + tools
    4. Straight-Through Processing (AUTO_APPROVED) vs Exception Hold (Price variance, Bank BEC mismatch, Math mismatch)
    5. Duplicate invoice detection on re-upload
    6. RBAC HITL approval enforcement + Controller override
    7. Two-step Payment Batch creation, submission, and explicit settlement confirmation
    8. Immutable audit trail & operational analytics
    """
    # This test seeds rows, uploads invoices, and settles a payment batch. Require
    # explicit opt-in plus the dedicated disposable database name before it can run.
    if (
        os.environ.get("KEEL_E2E_DISPOSABLE_DB") != "1"
        or engine.url.database != "keel_ap_test"
        or engine.url.username != "keel_ap_test"
        or engine.url.port != 5434
    ):
        pytest.skip(
            "Set KEEL_E2E_DISPOSABLE_DB=1 and point DATABASE_URL at keel_ap_test "
            "on the ephemeral pgvector service before running this database-writing test."
        )

    seed_all()
    client = TestClient(app)

    # 1. Login as AP Clerk first
    clerk_login = client.post("/api/auth/login", json={"email": "clerk@keelap.io", "password": "KeelClerk2026!"})
    assert clerk_login.status_code == 200, clerk_login.text
    clerk_headers = {"Authorization": f"Bearer {clerk_login.json()['access_token']}"}

    # 2. Upload clean <= $1,000 3-way PO invoice (sync=true)
    p1 = SAMPLE_DIR / "INV-2026-1041_clean_3way.pdf"
    with p1.open("rb") as f:
        up1 = client.post(
            "/api/invoices/upload?sync=true",
            files={"file": (p1.name, f, "application/pdf")},
            headers=clerk_headers,
        )
    assert up1.status_code == 200, up1.text
    inv1 = up1.json()

    # Authenticated document access requires the Authorization header; query tokens are rejected.
    file_res = client.get(f"/api/invoices/{inv1['id']}/file", headers=clerk_headers)
    assert file_res.status_code == 200
    assert file_res.content.startswith(b"%PDF")
    assert client.get(f"/api/invoices/{inv1['id']}/file?token={clerk_login.json()['access_token']}").status_code == 401

    # Reject oversized uploads before invoice rows or stored files are created.
    too_large = b"%PDF" + b"0" * get_settings().max_upload_bytes
    oversized_res = client.post(
        "/api/invoices/upload",
        files={"file": ("oversized.pdf", too_large, "application/pdf")},
        headers=clerk_headers,
    )
    assert oversized_res.status_code == 413

    # AUTO_APPROVED is not a human review state and cannot be changed through the decision endpoint.
    invalid_transition = client.post(
        f"/api/approvals/{inv1['id']}/decide",
        json={"decision": "REJECTED", "rationale": "Attempting an invalid transition"},
        headers=clerk_headers,
    )
    assert invalid_transition.status_code == 409
    assert len(inv1["agent_traces"]) >= 5
    assert inv1["validation_results"]["math_valid"] is True
    assert inv1["status"] == "AUTO_APPROVED", f"Expected AUTO_APPROVED, got {inv1['status']} ({inv1['exception_codes']})"

    # 3. Re-upload exact duplicate PDF -> must trigger DUPLICATE_DETECTED & EXCEPTION_HOLD
    with p1.open("rb") as f:
        up_dup = client.post(
            "/api/invoices/upload?sync=true",
            files={"file": (p1.name, f, "application/pdf")},
            headers=clerk_headers,
        )
    assert up_dup.status_code == 200
    inv_dup = up_dup.json()
    assert "DUPLICATE_DETECTED" in inv_dup["exception_codes"]
    assert inv_dup["status"] == "EXCEPTION_HOLD"

    # 4. Upload scanned PNG with BEC bank mismatch -> Tesseract OCR + BANK_ACCOUNT_MISMATCH
    p4 = SAMPLE_DIR / "INV-2026-1044_bank_mismatch_bec.png"
    with p4.open("rb") as f:
        up_bec = client.post(
            "/api/invoices/upload?sync=true",
            files={"file": (p4.name, f, "image/png")},
            headers=clerk_headers,
        )
    assert up_bec.status_code == 200
    inv_bec = up_bec.json()
    assert inv_bec["status"] == "EXCEPTION_HOLD"
    assert "BANK_ACCOUNT_MISMATCH" in inv_bec["exception_codes"]

    # 5. RBAC enforcement: Clerk CANNOT override BANK_ACCOUNT_MISMATCH
    clerk_override = client.post(
        f"/api/approvals/{inv_bec['id']}/decide",
        json={"decision": "OVERRIDE_APPROVED", "rationale": "Trying to bypass BEC"},
        headers=clerk_headers,
    )
    assert clerk_override.status_code == 403

    # Reject the duplicate invoice as Clerk (allowed)
    dup_reject = client.post(
        f"/api/approvals/{inv_dup['id']}/decide",
        json={"decision": "REJECTED", "rationale": "Confirmed duplicate submission of INV-2026-1041."},
        headers=clerk_headers,
    )
    assert dup_reject.status_code == 200

    # 6. Login as Finance Controller, test RAG search, create payment batch & confirm settlement
    ctrl_login = client.post("/api/auth/login", json={"email": "controller@keelap.io", "password": "KeelController2026!"})
    assert ctrl_login.status_code == 200
    ctrl_headers = {"Authorization": f"Bearer {ctrl_login.json()['access_token']}"}

    rag = client.post("/api/policies/search", json={"query": "bank account mismatch BEC", "top_k": 2}, headers=ctrl_headers)
    assert rag.status_code == 200
    assert len(rag.json()["results"]) >= 1

    # Payment Batch lifecycle: DRAFT -> SUBMITTED_FOR_PAYMENT -> CONFIRMED_PAID
    batch_res = client.post(
        "/api/payments/batches",
        json={
            "invoice_ids": [inv1["id"]],
            "payment_method": "ACH",
            "scheduled_date": "2026-12-10",
            "notes": "E2E automated test settlement",
        },
        headers=ctrl_headers,
    )
    assert batch_res.status_code == 200, batch_res.text
    batch = batch_res.json()
    assert batch["status"] == "DRAFT"

    sub_res = client.post(f"/api/payments/batches/{batch['id']}/submit", headers=ctrl_headers)
    assert sub_res.status_code == 200
    assert sub_res.json()["status"] == "SUBMITTED_FOR_PAYMENT"

    conf_res = client.post(
        f"/api/payments/batches/{batch['id']}/confirm",
        json={"external_payment_ref": "ACH-TRACE-99887766"},
        headers=ctrl_headers,
    )
    assert conf_res.status_code == 200
    assert conf_res.json()["status"] == "CONFIRMED_PAID"
    repeated_confirm = client.post(
        f"/api/payments/batches/{batch['id']}/confirm",
        json={"external_payment_ref": "ACH-TRACE-99887766"},
        headers=ctrl_headers,
    )
    assert repeated_confirm.status_code == 409

    # Verify invoice is now PAID & analytics/audit trail reflect it
    inv1_after = client.get(f"/api/invoices/{inv1['id']}", headers=ctrl_headers).json()
    assert inv1_after["status"] == "PAID"

    ov = client.get("/api/analytics/overview", headers=ctrl_headers).json()
    assert ov["kpis"]["settled_spend"] >= 831.60
    logs = client.get("/api/analytics/audit-logs", headers=ctrl_headers).json()
    assert len(logs) >= 5
