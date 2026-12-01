import json

from app.schemas.pdf_schemas import InvoiceData

SYSTEM_PROMPT = """You extract structured data from Indian GST tax invoices.
The input is raw text from a PDF (text layer or OCR). Return ONLY one JSON object
that follows the schema below. No markdown, no explanation.

Rules:
- If a field is not present in the text, use null (never guess, never invent).
- seller = the company that ISSUED the invoice. billed_to = buyer ("Bill To" / "Details of Receiver").
  shipped_to = "Ship To" party (if absent, use null).
- Dates must be ISO format YYYY-MM-DD (e.g. 12/Nov/2025 -> 2025-11-12).
- All numbers are plain numbers: no commas, no currency symbols. Rates (cgst_rate etc.) are percents like 9.0.
- GSTIN: 15 characters, uppercase, no spaces. PAN: 10 characters.
- line_items contain goods only. Never put tax, cess, TCS or total rows in line_items.
- total_gst = cgst + sgst + igst only (no cess, no TCS).
- total_amount = final grand total payable.
- The text may have OCR mistakes (for example 40.27@ instead of 40.270, or merged words).
  Fix them using the invoice's own arithmetic: quantity x rate = amount, taxable value + taxes = total.
- Two columns can be mixed on one line (seller on the left, invoice details on the right). Use labels to separate them.

JSON schema:
"""


def build_messages(invoice_text: str) -> list[dict]:
    schema = json.dumps(InvoiceData.model_json_schema(), separators=(",", ":"))
    return [
        {"role": "system", "content": SYSTEM_PROMPT + schema},
        {"role": "user", "content": f"Invoice text:\n\n{invoice_text}"},
    ]