from fastapi import HTTPException, UploadFile, status

from app.core.config import Settings, get_settings


def read_and_validate_pdf(
    file: UploadFile,
    settings: Settings | None = None,
) -> bytes:
    """Validate an uploaded PDF file synchronously in memory and return its bytes."""
    cfg = settings or get_settings()

    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only .pdf files are supported.",
        )

    content = file.file.read()
    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded PDF file is empty.",
        )

    max_bytes = cfg.MAX_FILE_SIZE_MB * 1024 * 1024
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of {cfg.MAX_FILE_SIZE_MB} MB.",
        )

    if not content.lstrip().startswith(b"%PDF-"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid PDF file header.",
        )

    return content
