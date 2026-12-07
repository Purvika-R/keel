from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Any


MONEY_QUANT = Decimal("0.01")
ROUNDING_TOLERANCE = Decimal("0.03")


def _d(val: Any) -> Decimal | None:
    if val is None:
        return None
    if isinstance(val, Decimal):
        return val.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
    return Decimal(str(val)).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)


def validate_invoice_financials(
    invoice_number: str | None,
    invoice_date: date | None,
    due_date: date | None,
    subtotal: Decimal | None,
    tax_amount: Decimal | None,
    shipping_amount: Decimal | None,
    discount_amount: Decimal | None,
    total_amount: Decimal | None,
    line_items: list[dict[str, Any]],
) -> dict[str, Any]:
    """Deterministic Decimal arithmetic, required-field, and date integrity validation."""
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    exception_codes: list[str] = []

    # 1. Required fields check
    missing_fields: list[str] = []
    if not invoice_number:
        missing_fields.append("invoice_number")
    if invoice_date is None:
        missing_fields.append("invoice_date")
    if total_amount is None:
        missing_fields.append("total_amount")

    if missing_fields:
        exception_codes.append("MISSING_REQUIRED_FIELDS")
        errors.append({
            "code": "MISSING_REQUIRED_FIELDS",
            "message": f"Missing required invoice fields: {', '.join(missing_fields)}",
        })

    # 2. Negative amount check
    for field_name, val in [
        ("subtotal", subtotal),
        ("tax_amount", tax_amount),
        ("shipping_amount", shipping_amount),
        ("discount_amount", discount_amount),
        ("total_amount", total_amount),
    ]:
        if val is not None and val < Decimal("0.00"):
            exception_codes.append("NEGATIVE_AMOUNT")
            errors.append({
                "code": "NEGATIVE_AMOUNT",
                "message": f"Field '{field_name}' cannot be negative ({val}).",
            })

    # 3. Date integrity checks
    if invoice_date and due_date and due_date < invoice_date:
        exception_codes.append("INVALID_DATES")
        warnings.append({
            "code": "INVALID_DATES",
            "message": f"Due date ({due_date}) precedes invoice date ({invoice_date}).",
        })

    # 4. Line-level arithmetic verification
    computed_lines_sum = Decimal("0.00")
    lines_verified_count = 0
    line_math_issues: list[str] = []

    for idx, line in enumerate(line_items, start=1):
        qty = Decimal(str(line["quantity"])) if line.get("quantity") is not None else None
        unit_price = Decimal(str(line["unit_price"])) if line.get("unit_price") is not None else None
        line_total = _d(line.get("line_total"))

        if qty is not None and unit_price is not None:
            expected_line_total = (qty * unit_price).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
            if line_total is not None:
                diff = abs(expected_line_total - line_total)
                if diff > ROUNDING_TOLERANCE:
                    line_math_issues.append(
                        f"Line {idx}: {qty} x ${unit_price} = ${expected_line_total}, printed ${line_total} (diff ${diff})"
                    )
                computed_lines_sum += line_total
                lines_verified_count += 1
            else:
                computed_lines_sum += expected_line_total
                lines_verified_count += 1
        elif line_total is not None:
            computed_lines_sum += line_total
            lines_verified_count += 1

    if line_math_issues:
        if "MATH_MISMATCH" not in exception_codes:
            exception_codes.append("MATH_MISMATCH")
        errors.append({
            "code": "LINE_MATH_MISMATCH",
            "message": "; ".join(line_math_issues),
        })

    # 5. Subtotal vs sum(line_totals)
    effective_subtotal = subtotal
    if subtotal is not None and lines_verified_count > 0:
        sub_diff = abs(subtotal - computed_lines_sum)
        if sub_diff > ROUNDING_TOLERANCE:
            if "MATH_MISMATCH" not in exception_codes:
                exception_codes.append("MATH_MISMATCH")
            errors.append({
                "code": "SUBTOTAL_MISMATCH",
                "message": f"Printed subtotal ${subtotal} does not match sum of lines ${computed_lines_sum} (diff ${sub_diff}).",
            })
    elif subtotal is None and lines_verified_count > 0:
        effective_subtotal = computed_lines_sum

    # 6. Total reconciliation: subtotal + tax + shipping - discount == total_amount
    reconciled_total: Decimal | None = None
    if effective_subtotal is not None and total_amount is not None:
        tax = tax_amount or Decimal("0.00")
        ship = shipping_amount or Decimal("0.00")
        disc = discount_amount or Decimal("0.00")
        reconciled_total = (effective_subtotal + tax + ship - disc).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
        total_diff = abs(reconciled_total - total_amount)
        if total_diff > ROUNDING_TOLERANCE:
            if "MATH_MISMATCH" not in exception_codes:
                exception_codes.append("MATH_MISMATCH")
            errors.append({
                "code": "TOTAL_MATH_MISMATCH",
                "message": (
                    f"Computed total (${effective_subtotal} + tax ${tax} + shipping ${ship} - discount ${disc} = ${reconciled_total}) "
                    f"does not match invoice total ${total_amount} (diff ${total_diff})."
                ),
            })

    return {
        "math_valid": "MATH_MISMATCH" not in exception_codes,
        "computed_lines_sum": str(computed_lines_sum),
        "reconciled_total": str(reconciled_total) if reconciled_total is not None else None,
        "errors": errors,
        "warnings": warnings,
        "exception_codes": list(dict.fromkeys(exception_codes)),
    }
