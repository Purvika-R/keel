from dataclasses import dataclass
from decimal import Decimal


ROLE_RANK = {
    "AP_CLERK": 1,
    "DEPARTMENT_MANAGER": 2,
    "FINANCE_CONTROLLER": 3,
    "ADMIN": 4,
}

# Exception codes that require Finance Controller (or Admin) to override if approving.
HIGH_RISK_EXCEPTIONS = {
    "DUPLICATE_DETECTED",
    "BANK_ACCOUNT_MISMATCH",
    "VENDOR_BLOCKED",
    "MATH_MISMATCH",
    "UNKNOWN_VENDOR",
    "OVERBILLED_PO",
}

CONTROLLER_ONLY_PAYMENT_ROLES = {"FINANCE_CONTROLLER", "ADMIN", "DEPARTMENT_MANAGER"}


@dataclass
class RoutingDecision:
    status: str
    requires_human_review: bool
    assigned_approver_role: str | None
    risk_score: int
    rules_triggered: list[dict]
    rationale: str


def evaluate_deterministic_routing(
    total_amount: Decimal | None,
    exception_codes: list[str],
    ocr_confidence: float | None,
    extraction_confidence: float | None,
    po_match_status: str,
    auto_approve_limit: Decimal,
    manager_approve_limit: Decimal,
    min_ocr_confidence: Decimal,
) -> RoutingDecision:
    """Pure deterministic policy engine deciding invoice status, risk score, and required approver."""
    rules_triggered: list[dict] = []
    risk_score = 0

    if total_amount is None:
        rules_triggered.append({
            "rule_id": "RULE-101",
            "severity": "HIGH",
            "message": "Total amount could not be deterministically verified from document.",
        })
        return RoutingDecision(
            status="EXCEPTION_HOLD",
            requires_human_review=True,
            assigned_approver_role="DEPARTMENT_MANAGER",
            risk_score=85,
            rules_triggered=rules_triggered,
            rationale="Missing total amount prevents automated processing; routed to exception hold.",
        )

    # 1. Confidence checks
    min_conf = float(min_ocr_confidence)
    if (ocr_confidence is not None and ocr_confidence < min_conf) or (
        extraction_confidence is not None and extraction_confidence < min_conf
    ):
        risk_score += 30
        if "LOW_EXTRACTION_CONFIDENCE" not in exception_codes:
            exception_codes.append("LOW_EXTRACTION_CONFIDENCE")
        rules_triggered.append({
            "rule_id": "RULE-102",
            "severity": "MEDIUM",
            "message": f"OCR/Extraction confidence below minimum threshold ({min_conf:.2f}).",
        })

    # 2. High-risk / blocking exceptions
    high_risk_hits = [c for c in exception_codes if c in HIGH_RISK_EXCEPTIONS]
    for code in exception_codes:
        if code in HIGH_RISK_EXCEPTIONS:
            risk_score += 35
            rules_triggered.append({
                "rule_id": f"RULE-EXC-{code}",
                "severity": "HIGH",
                "message": f"High-risk exception detected: {code}",
            })
        else:
            risk_score += 15
            rules_triggered.append({
                "rule_id": f"RULE-EXC-{code}",
                "severity": "MEDIUM",
                "message": f"Policy exception detected: {code}",
            })

    # 3. Amount tier rules
    if total_amount > manager_approve_limit:
        risk_score += 20
        rules_triggered.append({
            "rule_id": "RULE-402",
            "severity": "MEDIUM",
            "message": f"Invoice total ${total_amount:,.2f} exceeds manager limit (${manager_approve_limit:,.2f}); Finance Controller sign-off required.",
        })
    elif total_amount > auto_approve_limit:
        risk_score += 10
        rules_triggered.append({
            "rule_id": "RULE-401",
            "severity": "LOW",
            "message": f"Invoice total ${total_amount:,.2f} exceeds STP limit (${auto_approve_limit:,.2f}); Department Manager approval required.",
        })

    risk_score = min(100, risk_score)

    # 4. Final deterministic routing
    if high_risk_hits or (exception_codes and po_match_status in {"MISMATCH", "UNMATCHED_NO_PO"}):
        required_role = "FINANCE_CONTROLLER" if (high_risk_hits or total_amount > manager_approve_limit) else "DEPARTMENT_MANAGER"
        return RoutingDecision(
            status="EXCEPTION_HOLD",
            requires_human_review=True,
            assigned_approver_role=required_role,
            risk_score=max(risk_score, 55 if high_risk_hits else 35),
            rules_triggered=rules_triggered,
            rationale=f"Routed to EXCEPTION_HOLD due to: {', '.join(exception_codes)}.",
        )

    if exception_codes:
        required_role = "FINANCE_CONTROLLER" if total_amount > manager_approve_limit else "DEPARTMENT_MANAGER"
        return RoutingDecision(
            status="PENDING_APPROVAL",
            requires_human_review=True,
            assigned_approver_role=required_role,
            risk_score=max(risk_score, 30),
            rules_triggered=rules_triggered,
            rationale=f"Minor policy flags ({', '.join(exception_codes)}) require human approval.",
        )

    # Clean invoice (no exceptions)
    if total_amount <= auto_approve_limit and po_match_status in {"MATCHED_3WAY", "MATCHED_2WAY"}:
        rules_triggered.append({
            "rule_id": "RULE-001",
            "severity": "INFO",
            "message": f"Clean {po_match_status} within STP auto-approval threshold (${auto_approve_limit:,.2f}).",
        })
        return RoutingDecision(
            status="AUTO_APPROVED",
            requires_human_review=False,
            assigned_approver_role=None,
            risk_score=risk_score,
            rules_triggered=rules_triggered,
            rationale="Passed all deterministic vendor, duplicate, math, and PO match checks within STP limit.",
        )

    required_role = "FINANCE_CONTROLLER" if total_amount > manager_approve_limit else "DEPARTMENT_MANAGER"
    return RoutingDecision(
        status="PENDING_APPROVAL",
        requires_human_review=True,
        assigned_approver_role=required_role,
        risk_score=risk_score,
        rules_triggered=rules_triggered,
        rationale=f"Clean invoice requires {required_role} sign-off by amount threshold.",
    )


def validate_human_approval_authority(
    user_role: str,
    user_limit: Decimal,
    invoice_total: Decimal | None,
    exception_codes: list[str],
    decision: str,
    vendor_status: str | None,
    required_role: str | None = None,
) -> tuple[bool, str | None]:
    """Deterministic RBAC enforcement for human-in-the-loop decisions."""
    if decision in {"REJECTED", "VENDOR_CLARIFICATION", "HOLD"}:
        return True, None

    if decision not in {"APPROVED", "OVERRIDE_APPROVED"}:
        return False, f"Unsupported decision type: {decision}"

    if required_role and ROLE_RANK.get(user_role, 0) < ROLE_RANK.get(required_role, 0):
        return False, f"Role {user_role} cannot approve this invoice; {required_role} approval is required."

    if vendor_status == "BLOCKED":
        return False, "Cannot approve an invoice for a BLOCKED vendor. Unblock vendor compliance status first."

    amount = invoice_total or Decimal("0.00")
    high_risk_hits = [c for c in exception_codes if c in HIGH_RISK_EXCEPTIONS]

    if high_risk_hits and user_role not in {"FINANCE_CONTROLLER", "ADMIN"}:
        return (
            False,
            f"Role {user_role} cannot approve/override high-risk exceptions ({', '.join(high_risk_hits)}). Finance Controller required.",
        )

    if user_role not in {"FINANCE_CONTROLLER", "ADMIN"} and amount > user_limit:
        return (
            False,
            f"Invoice amount ${amount:,.2f} exceeds your role approval limit of ${user_limit:,.2f}.",
        )

    if exception_codes and decision == "APPROVED" and high_risk_hits:
        return (
            False,
            f"High-risk exceptions ({', '.join(high_risk_hits)}) require explicit OVERRIDE_APPROVED with documented rationale.",
        )

    return True, None
