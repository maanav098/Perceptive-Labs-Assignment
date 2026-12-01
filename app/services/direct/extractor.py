import time
from typing import Literal, Optional

from app.core.config import Settings, get_settings
from app.schemas.pdf_schemas import ExtractionResponse
from app.services.direct.arithmetic import arithmetic_fallback, run_arithmetic_checks
from app.services.direct.fields import extract_all_fields
from app.services.direct.ingest import ingest_pdf
from app.services.direct.models import WordToken
from app.services.direct.ocr import ocr_scanned_page
from app.services.direct.tables import extract_items_and_tax_rows, group_tokens_into_lines


def extract_invoice(
    pdf_bytes: bytes,
    filename: str = "document.pdf",
    settings: Optional[Settings] = None,
) -> ExtractionResponse:
    """Run the deterministic (non-LLM) invoice extraction pipeline on PDF bytes."""
    start = time.perf_counter()
    cfg = settings or get_settings()
    warnings: list[str] = []

    pages = ingest_pdf(pdf_bytes, settings=cfg)
    all_tokens: list[WordToken] = []
    used_ocr = False

    for page in pages:
        if page.is_scanned:
            used_ocr = True
            ocr_tokens = ocr_scanned_page(page, dpi=cfg.OCR_DPI)
            all_tokens.extend(ocr_tokens)
        else:
            all_tokens.extend(page.words)

    text_source: Literal["text_layer", "ocr"] = "ocr" if used_ocr else "text_layer"

    lines = group_tokens_into_lines(all_tokens)
    line_strings = [" ".join(t.text for t in line) for line in lines]
    searchable_text = "\n".join(line_strings)

    items, table_taxes, table_vehicle = extract_items_and_tax_rows(lines)

    invoice_data = extract_all_fields(
        lines=lines,
        line_strings=line_strings,
        searchable_text=searchable_text,
        table_taxes=table_taxes,
        table_vehicle=table_vehicle,
        warnings=warnings,
    )
    invoice_data.line_items = items

    if not invoice_data.line_items:
        arithmetic_fallback(all_tokens, invoice_data)

    if invoice_data.tax.taxable_value is None and invoice_data.line_items:
        amts = [i.amount for i in invoice_data.line_items if i.amount is not None]
        if amts:
            invoice_data.tax.taxable_value = round(sum(amts), 2)

    warnings.extend(run_arithmetic_checks(invoice_data))

    elapsed_ms = int((time.perf_counter() - start) * 1000)
    return ExtractionResponse(
        method="direct",
        filename=filename,
        text_source=text_source,
        data=invoice_data,
        warnings=warnings,
        processing_time_ms=elapsed_ms,
    )
