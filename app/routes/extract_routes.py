from fastapi import APIRouter, File, HTTPException, UploadFile, status

from app.schemas.pdf_schemas import ExtractionResponse
from app.services.direct.extractor import extract_invoice
from app.utils.file_utils import read_and_validate_pdf

router = APIRouter(prefix="/api/extract", tags=["Direct Extraction"])


@router.post(
    "/direct",
    response_model=ExtractionResponse,
    summary="Extract invoice fields without LLM",
    description=(
        "Deterministic invoice extraction using PyMuPDF, RapidOCR fallback for "
        "scanned pages, regex, fuzzy label anchors, word-position table parsing, "
        "and arithmetic consistency checks."
    ),
)
def extract_direct(
    file: UploadFile = File(..., description="PDF invoice/bill to extract"),
) -> ExtractionResponse:
    """Extract structured invoice data using deterministic non-LLM rules."""
    pdf_bytes = read_and_validate_pdf(file)
    try:
        return extract_invoice(
            pdf_bytes=pdf_bytes,
            filename=file.filename or "document.pdf",
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Failed to extract PDF: {exc}",
        ) from exc
