from pathlib import Path
import sys

import pytest
from fastapi import HTTPException

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.models.invoice import Invoice
from app.services.approval_service import apply_human_decision


@pytest.mark.parametrize("status", ["PROCESSING", "AUTO_APPROVED", "APPROVED", "REJECTED", "PAID", "SCHEDULED_FOR_PAYMENT"])
def test_human_decision_rejects_non_review_states(status):
    invoice = Invoice(status=status)
    with pytest.raises(HTTPException) as exc:
        apply_human_decision(None, invoice, None, "REJECTED", "Manual review")
    assert exc.value.status_code == 409


def test_extraction_failure_cannot_be_approved_without_reprocessing():
    invoice = Invoice(status="EXTRACTION_FAILED")
    with pytest.raises(HTTPException) as exc:
        apply_human_decision(None, invoice, None, "APPROVED", "Approve anyway")
    assert exc.value.status_code == 409
