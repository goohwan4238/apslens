"""API endpoints for target database management."""

from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from app.models.target import (
    TargetDatabaseCreate,
    TargetDatabaseUpdate,
    TargetDatabaseResponse,
    TargetDatabaseListResponse,
    TargetConnectionTestRequest,
    TargetConnectionTestResponse,
    TargetSchemaSyncRequest,
    TargetSchemaSyncResponse,
    TargetStatsResponse,
    SetDefaultRequest,
)
from app.services.target_database_service import get_target_database_service

router = APIRouter(prefix="/api/targets", tags=["targets"])


@router.get("", response_model=TargetDatabaseListResponse)
async def list_targets(
    include_inactive: bool = Query(False, description="Include inactive targets"),
):
    """List all target databases."""
    service = get_target_database_service()
    targets = await service.list_targets(include_inactive=include_inactive)
    return TargetDatabaseListResponse(targets=targets, total=len(targets))


@router.get("/default", response_model=TargetDatabaseResponse)
async def get_default_target():
    """Get the default target database."""
    service = get_target_database_service()
    target = await service.get_default_target()
    if not target:
        raise HTTPException(status_code=404, detail="No default target configured")
    return target


@router.get("/{target_id}", response_model=TargetDatabaseResponse)
async def get_target(target_id: str):
    """Get a target database by ID."""
    service = get_target_database_service()
    target = await service.get_target(target_id)
    if not target:
        raise HTTPException(status_code=404, detail=f"Target not found: {target_id}")
    return target


@router.post("", response_model=TargetDatabaseResponse, status_code=201)
async def create_target(data: TargetDatabaseCreate):
    """Create a new target database."""
    service = get_target_database_service()

    # Check if name already exists
    existing = await service.get_target_by_name(data.name)
    if existing:
        raise HTTPException(
            status_code=409,
            detail=f"Target with name '{data.name}' already exists",
        )

    target = await service.create_target(data)
    return target


@router.put("/{target_id}", response_model=TargetDatabaseResponse)
async def update_target(target_id: str, data: TargetDatabaseUpdate):
    """Update a target database."""
    service = get_target_database_service()
    target = await service.update_target(target_id, data)
    if not target:
        raise HTTPException(status_code=404, detail=f"Target not found: {target_id}")
    return target


@router.delete("/{target_id}", status_code=204)
async def delete_target(target_id: str):
    """Delete a target database.

    Warning: This will also delete all associated schema descriptions,
    FK relationships, and keyword mappings.
    """
    service = get_target_database_service()

    # Check if this is the default target
    default = await service.get_default_target()
    if default and default.id == target_id:
        raise HTTPException(
            status_code=400,
            detail="Cannot delete the default target. Set another target as default first.",
        )

    success = await service.delete_target(target_id)
    if not success:
        raise HTTPException(status_code=404, detail=f"Target not found: {target_id}")


@router.post("/{target_id}/set-default", response_model=TargetDatabaseResponse)
async def set_default_target(target_id: str, request: Optional[SetDefaultRequest] = None):
    """Set a target as the default."""
    service = get_target_database_service()
    success = await service.set_default(target_id)
    if not success:
        raise HTTPException(
            status_code=404,
            detail=f"Target not found or inactive: {target_id}",
        )

    target = await service.get_target(target_id)
    return target


@router.post("/{target_id}/test", response_model=TargetConnectionTestResponse)
async def test_connection(
    target_id: str,
    request: Optional[TargetConnectionTestRequest] = None,
):
    """Test connection to a target database."""
    service = get_target_database_service()

    # Check if target exists (unless testing with custom URL)
    connection_url = request.connection_url if request else None
    if not connection_url:
        target = await service.get_target(target_id)
        if not target:
            raise HTTPException(status_code=404, detail=f"Target not found: {target_id}")

    result = await service.test_connection(target_id, connection_url)
    return result


@router.post("/{target_id}/sync-schema", response_model=TargetSchemaSyncResponse)
async def sync_schema(
    target_id: str,
    request: Optional[TargetSchemaSyncRequest] = None,
):
    """Synchronize schema from the target database.

    This extracts table and column information from the target database
    and updates the schema metadata in the system database.
    """
    service = get_target_database_service()

    # Check if target exists
    target = await service.get_target(target_id)
    if not target:
        raise HTTPException(status_code=404, detail=f"Target not found: {target_id}")

    # TODO: Implement schema sync logic
    # This will be implemented in a separate task
    return TargetSchemaSyncResponse(
        success=True,
        message="Schema sync initiated (not yet implemented)",
        tables_synced=0,
        columns_synced=0,
        fk_relationships_found=0,
    )


@router.get("/{target_id}/stats", response_model=TargetStatsResponse)
async def get_target_stats(target_id: str):
    """Get statistics for a target database."""
    service = get_target_database_service()
    stats = await service.get_target_stats(target_id)
    if not stats:
        raise HTTPException(status_code=404, detail=f"Target not found: {target_id}")
    return stats
