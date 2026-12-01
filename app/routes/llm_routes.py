from fastapi import APIRouter, File, HTTPException, UploadFile, status

from app.schemas.pdf_schemas import ExtractionResponse
from app.services.llm_service import extract_invoice_llm
from app.utils.file_utils import read_and_validate_pdf

router = APIRouter(prefix="/api/extract", tags=["LLM Extraction"])


@router.post(
    "/llm",
    response_model=ExtractionResponse,
    summary="Extract invoice fields using an LLM",
)
def extract_llm(file: UploadFile = File(..., description="PDF invoice/bill to extract")):
    pdf_bytes = read_and_validate_pdf(file)
    try:
        return extract_invoice_llm(pdf_bytes, file.filename or "document.pdf")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Failed to extract PDF with LLM: {exc}",
        ) from exc