import os
import time

from dotenv import load_dotenv
from groq import Groq
from pydantic import ValidationError

from app.schemas.pdf_schemas import ExtractionResponse, InvoiceData
from app.services.llm_text import get_invoice_text
from app.utils.prompts import build_messages

load_dotenv()

MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
MAX_RETRIES = 2
_client = None


def _get_client() -> Groq:
    global _client
    if _client is None:
        key = os.getenv("GROQ_API_KEY")
        if not key:
            raise RuntimeError("GROQ_API_KEY is not set in .env")
        _client = Groq(api_key=key)
    return _client


def _sanity_warnings(d: InvoiceData) -> list[str]:
    w = []
    for i, it in enumerate(d.line_items, start=1):
        if it.quantity and it.rate and it.amount:
            if abs(it.quantity * it.rate - it.amount) > 1.0:
                w.append(f"line {i}: quantity x rate != amount")
    t = d.tax
    if d.total_amount is not None and t.taxable_value is not None:
        calc = t.taxable_value + sum(
            v or 0 for v in (t.cgst_amount, t.sgst_amount, t.igst_amount,
                             t.cess_amount, t.tcs_amount, t.round_off)
        )
        if abs(calc - d.total_amount) > 1.0:
            w.append("taxable value + taxes != total_amount")
    return w


def extract_invoice_llm(pdf_bytes: bytes, filename: str) -> ExtractionResponse:
    start = time.perf_counter()
    text, source = get_invoice_text(pdf_bytes)
    if not text:
        raise ValueError("No text could be read from the PDF")

    messages = build_messages(text)
    warnings: list[str] = []
    data = None

    for attempt in range(MAX_RETRIES + 1):
        resp = _get_client().chat.completions.create(
            model=MODEL,
            messages=messages,
            temperature=0,
            response_format={"type": "json_object"},
        )
        raw = resp.choices[0].message.content or ""
        try:
            data = InvoiceData.model_validate_json(raw)
            break
        except ValidationError as exc:
            warnings.append(f"attempt {attempt + 1}: invalid JSON, retried")
            messages = messages + [
                {"role": "assistant", "content": raw},
                {"role": "user", "content": f"Your JSON failed validation: {exc}. Return corrected JSON only."},
            ]

    if data is None:
        raise ValueError("LLM did not return valid JSON after retries")

    warnings.extend(_sanity_warnings(data))
    return ExtractionResponse(
        method="llm",
        filename=filename,
        text_source=source,
        data=data,
        warnings=warnings,
        processing_time_ms=int((time.perf_counter() - start) * 1000),
    )