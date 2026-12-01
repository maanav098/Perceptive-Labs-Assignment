from fastapi import FastAPI

from app.core.config import get_settings
from app.routes.extract_routes import router as extract_router

settings = get_settings()

app = FastAPI(
    title=settings.APP_NAME,
    version="0.1.0",
    description="Invoice & Bill Extraction API (Deterministic + LLM routes).",
)

app.include_router(extract_router)


@app.get("/health", tags=["Health"])
def health_check() -> dict[str, str]:
    """Simple health-check endpoint."""
    return {"status": "ok"}

from app.routes import llm_routes
app.include_router(llm_routes.router)
