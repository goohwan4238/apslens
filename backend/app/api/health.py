"""Health check endpoint."""

from fastapi import APIRouter

router = APIRouter()


@router.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "service": "apslens"}


@router.get("/")
async def root():
    """Root endpoint."""
    return {
        "service": "APSLens",
        "version": "0.1.0",
        "description": "Natural Language to SQL Query System",
    }
