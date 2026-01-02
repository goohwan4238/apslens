"""API endpoints for keyword mapping management."""

from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from app.models.keyword_mapping import (
    KeywordMappingCreate,
    KeywordMappingUpdate,
    KeywordMappingResponse,
    KeywordMappingListResponse,
    KeywordMappingHistoryListResponse,
    RollbackRequest,
    HybridSearchRequest,
    HybridSearchResponse,
)
from app.services.keyword_mapping_service import get_keyword_mapping_service

router = APIRouter(prefix="/api/keyword-mappings", tags=["keyword-mappings"])


@router.get("", response_model=KeywordMappingListResponse)
async def list_mappings(
    include_inactive: bool = Query(False, description="Include inactive mappings"),
    target_id: Optional[str] = Query(None, description="Target database ID to filter by"),
):
    """List all keyword mappings."""
    service = get_keyword_mapping_service(target_id=target_id)
    mappings = await service.list_mappings(include_inactive=include_inactive)
    return KeywordMappingListResponse(mappings=mappings, total=len(mappings))


@router.post("", response_model=KeywordMappingResponse)
async def create_mapping(
    create: KeywordMappingCreate,
    target_id: Optional[str] = Query(None, description="Target database ID"),
):
    """Create a new keyword mapping."""
    service = get_keyword_mapping_service(target_id=target_id)

    # Check if mapping already exists
    existing = await service.get_mapping(create.canonical_keyword)
    if existing:
        raise HTTPException(
            status_code=409,
            detail=f"Keyword mapping already exists: {create.canonical_keyword}",
        )

    return await service.create_mapping(create)


@router.get("/search/hybrid", response_model=HybridSearchResponse)
async def hybrid_search(
    query: str = Query(..., min_length=1, description="Search query"),
    keyword_weight: float = Query(0.4, ge=0.0, le=1.0, description="Keyword search weight"),
    vector_weight: float = Query(0.6, ge=0.0, le=1.0, description="Vector search weight"),
    top_k: int = Query(5, ge=1, le=20, description="Number of results"),
):
    """Perform hybrid search combining keyword and vector search."""
    service = get_keyword_mapping_service()
    results = await service.hybrid_search(
        query=query,
        keyword_weight=keyword_weight,
        vector_weight=vector_weight,
        top_k=top_k,
    )
    return HybridSearchResponse(
        results=results,
        query=query,
        total_matches=len(results),
    )


@router.get("/{canonical_keyword}", response_model=KeywordMappingResponse)
async def get_mapping(canonical_keyword: str):
    """Get a keyword mapping by canonical keyword."""
    service = get_keyword_mapping_service()
    mapping = await service.get_mapping(canonical_keyword)
    if not mapping:
        raise HTTPException(
            status_code=404, detail=f"Keyword mapping not found: {canonical_keyword}"
        )
    return mapping


@router.put("/{canonical_keyword}", response_model=KeywordMappingResponse)
async def update_mapping(canonical_keyword: str, update: KeywordMappingUpdate):
    """Update a keyword mapping.

    Creates a new version in history.
    """
    service = get_keyword_mapping_service()
    mapping = await service.update_mapping(canonical_keyword, update)
    if not mapping:
        raise HTTPException(
            status_code=404, detail=f"Keyword mapping not found: {canonical_keyword}"
        )
    return mapping


@router.delete("/{canonical_keyword}")
async def delete_mapping(canonical_keyword: str):
    """Soft delete a keyword mapping."""
    service = get_keyword_mapping_service()
    deleted = await service.delete_mapping(canonical_keyword)
    if not deleted:
        raise HTTPException(
            status_code=404, detail=f"Keyword mapping not found: {canonical_keyword}"
        )
    return {"message": f"Keyword mapping deleted: {canonical_keyword}"}


@router.get("/{canonical_keyword}/history", response_model=KeywordMappingHistoryListResponse)
async def get_mapping_history(
    canonical_keyword: str,
    limit: int = Query(50, ge=1, le=100, description="Maximum number of entries"),
):
    """Get version history for a keyword mapping."""
    service = get_keyword_mapping_service()

    # First check if mapping exists
    mapping = await service.get_mapping(canonical_keyword)
    if not mapping:
        raise HTTPException(
            status_code=404, detail=f"Keyword mapping not found: {canonical_keyword}"
        )

    history = await service.get_mapping_history(canonical_keyword, limit=limit)
    return KeywordMappingHistoryListResponse(history=history, total=len(history))


@router.post("/{canonical_keyword}/rollback/{version}", response_model=KeywordMappingResponse)
async def rollback_mapping(
    canonical_keyword: str,
    version: int,
    request: Optional[RollbackRequest] = None,
):
    """Rollback a keyword mapping to a specific version.

    Creates a new version that is a copy of the target version.
    """
    service = get_keyword_mapping_service()

    change_reason = request.change_reason if request else None
    changed_by = request.changed_by if request else None

    mapping = await service.rollback_mapping(
        canonical_keyword,
        version,
        change_reason=change_reason,
        changed_by=changed_by,
    )

    if not mapping:
        raise HTTPException(
            status_code=404,
            detail=f"Keyword mapping or version not found: {canonical_keyword} v{version}",
        )

    return mapping
