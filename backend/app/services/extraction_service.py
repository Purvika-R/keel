from datetime import date
from decimal import Decimal, InvalidOperation
import json
import re
from typing import Any, Callable

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from app.core.llm_factory import ProviderConfig, get_chat_model, invoke_with_transient_retries


class ExtractedLineItemSchema(BaseModel):
    line_number: int = Field(default=1)
    sku: str | None = Field(default=None, description="SKU or item code if explicitly printed, else null")
    description: str = Field(description="Line item description from the invoice")
    quantity: float | None = Field(default=None, description="Numeric quantity, else null")
    unit_price: float | None = Field(default=None, description="Numeric unit price, else null")
    line_total: float | None = Field(default=None, description="Line total amount, else null")


class ExtractedInvoiceSchema(BaseModel):
    vendor_name: str | None = Field(default=None, description="Supplier/vendor company name from top of invoice, NOT the Bill-To company")
    vendor_tax_id: str | None = Field(default=None, description="Vendor Tax ID / EIN / VAT number if printed, else null")
    vendor_email: str | None = Field(default=None, description="Vendor billing/contact email if printed, else null")
    bank_account_last4: str | None = Field(default=None, description="Last 4 digits of remittance bank account if shown, else null")
    invoice_number: str | None = Field(default=None, description="Invoice identifier string, else null")
    po_number: str | None = Field(default=None, description="Purchase Order / PO number if printed, else null")
    invoice_date: str | None = Field(default=None, description="ISO YYYY-MM-DD if clearly present, else null")
    due_date: str | None = Field(default=None, description="ISO YYYY-MM-DD if clearly present, else null")
    currency: str = Field(default="USD", description="3-letter ISO currency code")
    subtotal: float | None = Field(default=None, description="Invoice subtotal before tax/shipping, else null")
    tax_amount: float | None = Field(default=None, description="Tax amount if printed, else null")
    shipping_amount: float | None = Field(default=None, description="Shipping/freight charge if separately itemized, else null")
    discount_amount: float | None = Field(default=None, description="Discount amount if printed, else null")
    total_amount: float | None = Field(default=None, description="Final Total Due / Grand Total amount, else null")
    line_items: list[ExtractedLineItemSchema] = Field(default_factory=list, description="Ordered list of invoice line items")
    extraction_notes: str | None = Field(default=None)


EXTRACTION_SYSTEM_PROMPT = """You are a forensic Accounts Payable document extraction engine.
Extract structured invoice fields strictly from the provided OCR text and return ONLY valid JSON.

CRITICAL RULES:
1. NEVER invent, guess, or fabricate missing fields. If a field is not explicitly printed in the OCR text, return null.
2. vendor_name is the SUPPLIER issuing the invoice (usually at the top), NEVER the 'Bill To' customer.
3. Normalize dates to YYYY-MM-DD when clearly parseable; otherwise return null.
4. Return numeric values without currency symbols or thousands separators.
5. For bank_account_last4, extract only the last 4 digits (e.g. "4410" or "9912") if remittance/account digits appear; otherwise null.
6. Extract every line item faithfully in order with sequential line_number (1, 2, 3...).

Required JSON keys:
{
  "vendor_name": string|null,
  "vendor_tax_id": string|null,
  "vendor_email": string|null,
  "bank_account_last4": string|null,
  "invoice_number": string|null,
  "po_number": string|null,
  "invoice_date": "YYYY-MM-DD"|null,
  "due_date": "YYYY-MM-DD"|null,
  "currency": "USD",
  "subtotal": number|null,
  "tax_amount": number|null,
  "shipping_amount": number|null,
  "discount_amount": number|null,
  "total_amount": number|null,
  "line_items": [{"line_number": int, "sku": string|null, "description": string, "quantity": number|null, "unit_price": number|null, "line_total": number|null}],
  "extraction_notes": string|null
}"""


def normalize_invoice_number(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = re.sub(r"[^A-Z0-9]", "", value.upper())
    return cleaned or None


def _to_decimal(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    try:
        return Decimal(str(val)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None


def _parse_date(val: str | None) -> date | None:
    if not val:
        return None
    try:
        return date.fromisoformat(val.strip()[:10])
    except ValueError:
        return None


def _token_grounded_in_text(value: str | None, ocr_text: str, strict_identifier: bool = False) -> bool:
    if not value:
        return True
    norm_ocr = re.sub(r"\s+", " ", ocr_text.lower())
    norm_val = re.sub(r"\s+", " ", value.strip().lower())
    if norm_val in norm_ocr:
        return True
    # Also check alphanumeric stripped match (e.g. INV-2026-001 vs INV 2026 001)
    alnum_ocr = re.sub(r"[^a-z0-9]", "", norm_ocr)
    alnum_val = re.sub(r"[^a-z0-9]", "", norm_val)
    if alnum_val and alnum_val in alnum_ocr:
        return True
    if strict_identifier:
        return False
    # For multi-word vendor names, check significant non-generic tokens
    tokens = [t for t in re.split(r"\W+", norm_val) if len(t) >= 3]
    if tokens:
        matched = sum(1 for t in tokens if t in norm_ocr)
        return matched >= max(1, (len(tokens) + 1) // 2)
    return False


def _amount_grounded_in_text(amount: float | Decimal | None, ocr_text: str) -> bool:
    if amount is None:
        return True
    dec = _to_decimal(amount)
    if dec is None:
        return False
    plain = f"{dec:.2f}"
    comma = f"{dec:,.2f}"
    int_part = str(int(dec))
    compact_ocr = ocr_text.replace(" ", "")
    return (plain in compact_ocr) or (comma in compact_ocr) or (plain.rstrip("0").rstrip(".") in compact_ocr) or (dec == Decimal("0.00") and int_part in compact_ocr)


def _strip_json_fences(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    # Remove thinking blocks if model emits <think>...</think>
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1]
    return text


def extract_invoice_structured(
    ocr_text: str,
    provider_cfg: ProviderConfig,
    on_retry: Callable[[int, Exception], None] | None = None,
) -> dict[str, Any]:
    """Run LLM structured extraction and deterministic grounding verification."""
    if not ocr_text or len(ocr_text.strip()) < 15:
        return {
            "payload": {},
            "grounding_warnings": ["OCR text is empty or too short for reliable extraction."],
            "extraction_confidence": 0.0,
            "error": "INSUFFICIENT_OCR_TEXT",
        }

    prompt = f"OCR TEXT:\n\"\"\"\n{ocr_text[:12000]}\n\"\"\"\n\nExtract the invoice fields as strict JSON matching the required keys."

    parsed: ExtractedInvoiceSchema | None = None
    raw_error: str | None = None
    fallback_used = False

    # Use native JSON mode first (much higher accuracy on local Ollama & OpenAI JSON mode)
    try:
        json_chat = get_chat_model(provider_cfg, temperature=0.0, json_mode=True)
        resp = invoke_with_transient_retries(
            lambda: json_chat.invoke([
                SystemMessage(content=EXTRACTION_SYSTEM_PROMPT),
                HumanMessage(content=prompt),
            ]),
            operation="invoice JSON extraction",
            on_retry=on_retry,
        )
        content = resp.content if isinstance(resp.content, str) else str(resp.content)
        data = json.loads(_strip_json_fences(content))
        parsed = ExtractedInvoiceSchema.model_validate(data)
    except Exception as exc:
        raw_error = str(exc)

    if parsed is None:
        fallback_used = True
        chat = get_chat_model(provider_cfg, temperature=0.0)
        structured_llm = chat.with_structured_output(ExtractedInvoiceSchema)
        res = invoke_with_transient_retries(
            lambda: structured_llm.invoke([
                SystemMessage(content=EXTRACTION_SYSTEM_PROMPT),
                HumanMessage(content=prompt),
            ]),
            operation="invoice structured extraction fallback",
            on_retry=on_retry,
        )
        if isinstance(res, ExtractedInvoiceSchema):
            parsed = res
        elif isinstance(res, dict):
            parsed = ExtractedInvoiceSchema.model_validate(res)
        else:
            raise RuntimeError(f"Structured extraction failed: {raw_error}")

    payload = parsed.model_dump()
    if payload.get("bank_account_last4"):
        digits = re.sub(r"\D", "", str(payload["bank_account_last4"]))
        payload["bank_account_last4"] = digits[-4:] if len(digits) >= 4 else payload["bank_account_last4"].strip()
    for idx, item in enumerate(payload.get("line_items") or [], start=1):
        item["line_number"] = idx

    grounding_warnings: list[str] = []

    # Deterministic grounding checks: never accept hallucinated identifiers or totals
    if payload.get("invoice_number") and not _token_grounded_in_text(payload["invoice_number"], ocr_text, strict_identifier=True):
        grounding_warnings.append(f"Removed ungrounded invoice_number '{payload['invoice_number']}' not found in OCR.")
        payload["invoice_number"] = None

    if payload.get("po_number") and not _token_grounded_in_text(payload["po_number"], ocr_text, strict_identifier=True):
        grounding_warnings.append(f"Removed ungrounded po_number '{payload['po_number']}' not found in OCR.")
        payload["po_number"] = None

    if payload.get("vendor_name") and not _token_grounded_in_text(payload["vendor_name"], ocr_text):
        grounding_warnings.append(f"Vendor name '{payload['vendor_name']}' weakly grounded in OCR.")

    if payload.get("total_amount") is not None and not _amount_grounded_in_text(payload["total_amount"], ocr_text):
        grounding_warnings.append(f"Total amount {payload['total_amount']} could not be directly verified in OCR text.")

    # Compute deterministic extraction confidence score
    checks = [
        payload.get("vendor_name") is not None,
        payload.get("invoice_number") is not None,
        _parse_date(payload.get("invoice_date")) is not None,
        payload.get("total_amount") is not None,
        len(payload.get("line_items") or []) > 0,
    ]
    base_score = sum(1 for c in checks if c) / len(checks)
    penalty = min(0.45, 0.15 * len(grounding_warnings))
    extraction_confidence = round(max(0.0, base_score - penalty), 4)

    return {
        "payload": payload,
        "grounding_warnings": grounding_warnings,
        "extraction_confidence": extraction_confidence,
        "fallback_used": fallback_used,
    }
