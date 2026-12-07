from typing import Any, TypedDict


class APWorkflowState(TypedDict, total=False):
    invoice_id: str
    run_id: str
    step_order: int

    ocr_text: str
    ocr_engine: str
    ocr_confidence: float

    extracted_payload: dict[str, Any]
    extraction_confidence: float
    grounding_warnings: list[str]

    vendor_verification: dict[str, Any]
    vendor_id: str | None

    duplicate_check: dict[str, Any]
    validation_results: dict[str, Any]
    match_results: dict[str, Any]

    rag_policies: list[dict[str, Any]]
    investigation_memo: dict[str, Any]
    routing_decision: dict[str, Any]

    exception_codes: list[str]
    fatal_error: str | None
