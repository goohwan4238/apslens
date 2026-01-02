"""API endpoints for domain knowledge management (glossary and column value codes)."""

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query

from app.models.domain_knowledge import (
    DomainGlossaryCreate,
    DomainGlossaryUpdate,
    DomainGlossaryResponse,
    DomainGlossaryListResponse,
    ColumnValueCodeCreate,
    ColumnValueCodeUpdate,
    ColumnValueCodeResponse,
    ColumnValueCodeListResponse,
    ColumnValueCodeBulkCreate,
    DomainContextRequest,
    DomainContextResponse,
)
from app.services.domain_knowledge_service import get_domain_knowledge_service

router = APIRouter(prefix="/api/domain-knowledge", tags=["domain-knowledge"])


# =============================================================================
# Domain Glossary Endpoints
# =============================================================================

@router.get("/glossary", response_model=DomainGlossaryListResponse)
async def list_glossary(
    target_id: Optional[str] = Query(None, description="Target database ID"),
    include_inactive: bool = Query(False, description="Include inactive entries"),
    category: Optional[str] = Query(None, description="Filter by category"),
    search: Optional[str] = Query(None, description="Search term"),
):
    """List all domain glossary entries."""
    service = get_domain_knowledge_service(target_id=target_id)
    items = await service.list_glossary(
        include_inactive=include_inactive,
        category=category,
        search=search,
    )
    return DomainGlossaryListResponse(items=items, total=len(items))


@router.post("/glossary", response_model=DomainGlossaryResponse)
async def create_glossary(
    create: DomainGlossaryCreate,
    target_id: Optional[str] = Query(None, description="Target database ID"),
):
    """Create a new domain glossary entry."""
    service = get_domain_knowledge_service(target_id=target_id)

    # Check if term already exists
    existing = await service.get_glossary_by_term(create.term)
    if existing:
        raise HTTPException(
            status_code=409,
            detail=f"Glossary entry already exists for term: {create.term}",
        )

    entry = await service.create_glossary(create)

    # Store embedding asynchronously (best effort)
    try:
        await service.store_glossary_embedding(entry.id)
    except Exception:
        pass  # Non-critical, embedding can be rebuilt later

    return entry


@router.get("/glossary/{glossary_id}", response_model=DomainGlossaryResponse)
async def get_glossary(glossary_id: str):
    """Get a domain glossary entry by ID."""
    service = get_domain_knowledge_service()
    entry = await service.get_glossary(glossary_id)
    if not entry:
        raise HTTPException(
            status_code=404, detail=f"Glossary entry not found: {glossary_id}"
        )
    return entry


@router.put("/glossary/{glossary_id}", response_model=DomainGlossaryResponse)
async def update_glossary(glossary_id: str, update: DomainGlossaryUpdate):
    """Update a domain glossary entry."""
    service = get_domain_knowledge_service()
    entry = await service.update_glossary(glossary_id, update)
    if not entry:
        raise HTTPException(
            status_code=404, detail=f"Glossary entry not found: {glossary_id}"
        )

    # Update embedding asynchronously (best effort)
    try:
        await service.store_glossary_embedding(glossary_id)
    except Exception:
        pass  # Non-critical, embedding can be rebuilt later

    return entry


@router.delete("/glossary/{glossary_id}")
async def delete_glossary(glossary_id: str):
    """Soft delete a domain glossary entry."""
    service = get_domain_knowledge_service()
    deleted = await service.delete_glossary(glossary_id)
    if not deleted:
        raise HTTPException(
            status_code=404, detail=f"Glossary entry not found: {glossary_id}"
        )
    return {"message": "Glossary entry deleted successfully"}


@router.get("/glossary/search/terms", response_model=DomainGlossaryListResponse)
async def search_glossary(
    query: str = Query(..., min_length=1, description="Search query"),
    target_id: Optional[str] = Query(None, description="Target database ID"),
    limit: int = Query(5, ge=1, le=20, description="Maximum results"),
):
    """Search glossary entries by query text."""
    service = get_domain_knowledge_service(target_id=target_id)
    items = await service.search_glossary(query=query, limit=limit)
    return DomainGlossaryListResponse(items=items, total=len(items))


# =============================================================================
# Column Value Codes Endpoints
# =============================================================================

@router.get("/column-codes", response_model=ColumnValueCodeListResponse)
async def list_column_codes(
    target_id: Optional[str] = Query(None, description="Target database ID"),
    table_name: Optional[str] = Query(None, description="Filter by table name"),
    column_name: Optional[str] = Query(None, description="Filter by column name"),
    include_inactive: bool = Query(False, description="Include inactive codes"),
):
    """List all column value codes."""
    service = get_domain_knowledge_service(target_id=target_id)
    items = await service.list_column_codes(
        table_name=table_name,
        column_name=column_name,
        include_inactive=include_inactive,
    )
    return ColumnValueCodeListResponse(items=items, total=len(items))


@router.post("/column-codes", response_model=ColumnValueCodeResponse)
async def create_column_code(
    create: ColumnValueCodeCreate,
    target_id: Optional[str] = Query(None, description="Target database ID"),
):
    """Create a new column value code."""
    service = get_domain_knowledge_service(target_id=target_id)
    return await service.create_column_code(create)


@router.post("/column-codes/bulk", response_model=ColumnValueCodeListResponse)
async def create_column_codes_bulk(
    bulk: ColumnValueCodeBulkCreate,
    target_id: Optional[str] = Query(None, description="Target database ID"),
):
    """Bulk create column value codes for a table/column."""
    service = get_domain_knowledge_service(target_id=target_id)
    items = await service.create_column_codes_bulk(
        table_name=bulk.table_name,
        column_name=bulk.column_name,
        codes=bulk.codes,
    )
    return ColumnValueCodeListResponse(items=items, total=len(items))


@router.get("/column-codes/distinct-columns")
async def get_distinct_columns(
    target_id: Optional[str] = Query(None, description="Target database ID"),
) -> List[Dict[str, str]]:
    """Get distinct table/column combinations that have codes defined."""
    service = get_domain_knowledge_service(target_id=target_id)
    return await service.get_distinct_table_columns()


@router.get("/column-codes/{table_name}/{column_name}", response_model=ColumnValueCodeListResponse)
async def get_codes_for_column(
    table_name: str,
    column_name: str,
    target_id: Optional[str] = Query(None, description="Target database ID"),
):
    """Get all codes for a specific table/column."""
    service = get_domain_knowledge_service(target_id=target_id)
    items = await service.get_codes_for_column(table_name, column_name)
    return ColumnValueCodeListResponse(items=items, total=len(items))


@router.get("/column-codes/by-id/{code_id}", response_model=ColumnValueCodeResponse)
async def get_column_code(code_id: str):
    """Get a column value code by ID."""
    service = get_domain_knowledge_service()
    code = await service.get_column_code(code_id)
    if not code:
        raise HTTPException(
            status_code=404, detail=f"Column value code not found: {code_id}"
        )
    return code


@router.put("/column-codes/{code_id}", response_model=ColumnValueCodeResponse)
async def update_column_code(code_id: str, update: ColumnValueCodeUpdate):
    """Update a column value code."""
    service = get_domain_knowledge_service()
    code = await service.update_column_code(code_id, update)
    if not code:
        raise HTTPException(
            status_code=404, detail=f"Column value code not found: {code_id}"
        )
    return code


@router.delete("/column-codes/{code_id}")
async def delete_column_code(code_id: str):
    """Soft delete a column value code."""
    service = get_domain_knowledge_service()
    deleted = await service.delete_column_code(code_id)
    if not deleted:
        raise HTTPException(
            status_code=404, detail=f"Column value code not found: {code_id}"
        )
    return {"message": "Column value code deleted successfully"}


# =============================================================================
# Domain Context Endpoints
# =============================================================================

@router.post("/context/build", response_model=DomainContextResponse)
async def build_domain_context(
    request: DomainContextRequest,
    target_id: Optional[str] = Query(None, description="Target database ID"),
):
    """Build domain context string for SQL generation.

    This endpoint allows testing/previewing the domain context that will be
    injected into SQL generation prompts.
    """
    service = get_domain_knowledge_service(target_id=target_id)
    return await service.build_domain_context(
        query=request.query,
        schema_tables=request.schema_tables,
        include_glossary=request.include_glossary,
        include_column_codes=request.include_column_codes,
        glossary_limit=request.glossary_limit,
    )


# =============================================================================
# Vector Search and Auto Extraction Endpoints
# =============================================================================

@router.post("/glossary/embeddings/rebuild")
async def rebuild_glossary_embeddings(
    target_id: Optional[str] = Query(None, description="Target database ID"),
):
    """Rebuild all glossary embeddings in the vector store.

    This should be called when:
    - Initializing the system for the first time
    - After bulk importing glossary entries
    - If the vector store data is corrupted or lost
    """
    service = get_domain_knowledge_service(target_id=target_id)
    count = await service.rebuild_all_embeddings()
    return {"message": f"Rebuilt {count} glossary embeddings", "count": count}


@router.get("/glossary/search/semantic")
async def search_glossary_semantic(
    query: str = Query(..., min_length=1, description="Search query"),
    target_id: Optional[str] = Query(None, description="Target database ID"),
    limit: int = Query(5, ge=1, le=20, description="Maximum results"),
    min_similarity: float = Query(0.3, ge=0, le=1, description="Minimum similarity"),
):
    """Search glossary entries using semantic similarity (vector search).

    This performs vector similarity search using embeddings, which can find
    semantically related terms even if they don't share exact keywords.
    """
    service = get_domain_knowledge_service(target_id=target_id)
    results = await service.search_glossary_semantic(
        query=query,
        limit=limit,
        min_similarity=min_similarity,
    )
    return {
        "items": [
            {
                "entry": entry.model_dump(),
                "similarity": similarity,
            }
            for entry, similarity in results
        ],
        "total": len(results),
    }


@router.get("/column-codes/auto-extract/{table_name}/{column_name}")
async def auto_extract_column_codes(
    table_name: str,
    column_name: str,
    target_id: str = Query(..., description="Target database ID (required)"),
    max_distinct: int = Query(50, ge=1, le=200, description="Max distinct values"),
):
    """Auto-extract distinct values from a column as potential codes.

    Analyzes the target database to find distinct values in the specified column.
    Returns suggested codes that the user can review and save.

    Note: Only works for columns with a reasonable number of distinct values.
    """
    service = get_domain_knowledge_service(target_id=target_id)
    try:
        suggestions = await service.auto_extract_column_codes(
            table_name=table_name,
            column_name=column_name,
            max_distinct_values=max_distinct,
        )
        return {
            "table_name": table_name,
            "column_name": column_name,
            "suggestions": suggestions,
            "count": len(suggestions),
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to extract column codes: {str(e)}",
        )


@router.get("/column-codes/suggest-columns")
async def suggest_code_columns(
    target_id: str = Query(..., description="Target database ID (required)"),
    max_distinct: int = Query(30, ge=1, le=100, description="Max distinct values"),
):
    """Suggest columns that might benefit from code definitions.

    Analyzes all tables in the target database to find columns with
    a small number of distinct string values that could be codes.
    """
    service = get_domain_knowledge_service(target_id=target_id)
    try:
        suggestions = await service.suggest_code_columns(
            max_distinct_values=max_distinct,
        )
        return {
            "suggestions": suggestions,
            "count": len(suggestions),
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to suggest code columns: {str(e)}",
        )
