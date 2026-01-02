"""Pydantic models for target database management API."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class TargetDatabaseBase(BaseModel):
    """Base target database model with common fields."""

    display_name: Optional[str] = Field(None, max_length=200)
    description: Optional[str] = None
    connection_url: Optional[str] = Field(None, max_length=500)
    sync_connection_url: Optional[str] = Field(None, max_length=500)
    db_type: Optional[str] = Field(None, max_length=50)
    schema_name: Optional[str] = Field(None, max_length=100)
    metadata: Optional[Dict[str, Any]] = None


class TargetDatabaseCreate(TargetDatabaseBase):
    """Model for creating a new target database."""

    name: str = Field(..., min_length=1, max_length=100, pattern=r"^[a-z0-9_]+$")
    display_name: str = Field(..., min_length=1, max_length=200)
    connection_url: str = Field(..., min_length=1, max_length=500)
    db_type: str = Field(default="postgresql", max_length=50)
    schema_name: str = Field(default="public", max_length=100)
    is_default: bool = Field(default=False)


class TargetDatabaseUpdate(BaseModel):
    """Model for updating an existing target database."""

    display_name: Optional[str] = Field(None, min_length=1, max_length=200)
    description: Optional[str] = None
    connection_url: Optional[str] = Field(None, min_length=1, max_length=500)
    sync_connection_url: Optional[str] = Field(None, max_length=500)
    db_type: Optional[str] = Field(None, max_length=50)
    schema_name: Optional[str] = Field(None, max_length=100)
    is_active: Optional[bool] = None
    metadata: Optional[Dict[str, Any]] = None


class TargetDatabaseResponse(BaseModel):
    """Response model for a target database."""

    id: str
    name: str
    display_name: str
    description: Optional[str] = None
    connection_url: str
    sync_connection_url: Optional[str] = None
    db_type: str
    schema_name: str
    is_active: bool
    is_default: bool
    metadata: Dict[str, Any] = Field(default_factory=dict)
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class TargetDatabaseListResponse(BaseModel):
    """Response model for list of target databases."""

    targets: List[TargetDatabaseResponse]
    total: int


class TargetConnectionTestRequest(BaseModel):
    """Request model for testing database connection."""

    connection_url: Optional[str] = Field(
        None,
        description="Connection URL to test. If not provided, uses the stored URL."
    )


class TargetConnectionTestResponse(BaseModel):
    """Response model for connection test result."""

    success: bool
    message: str
    details: Optional[Dict[str, Any]] = None
    latency_ms: Optional[int] = None


class TargetSchemaSyncRequest(BaseModel):
    """Request model for schema synchronization."""

    force_refresh: bool = Field(
        default=False,
        description="Force refresh even if schema was recently synced"
    )
    include_views: bool = Field(
        default=False,
        description="Include database views in schema extraction"
    )


class TargetSchemaSyncResponse(BaseModel):
    """Response model for schema sync result."""

    success: bool
    message: str
    tables_synced: int = 0
    columns_synced: int = 0
    fk_relationships_found: int = 0
    duration_ms: Optional[int] = None
    errors: List[str] = Field(default_factory=list)


class TargetStatsResponse(BaseModel):
    """Response model for target database statistics."""

    target_id: str
    target_name: str
    display_name: str
    table_count: int = 0
    column_count: int = 0
    schema_description_count: int = 0
    fk_relationship_count: int = 0
    keyword_mapping_count: int = 0
    query_history_count: int = 0
    golden_sample_count: int = 0
    last_sync_at: Optional[datetime] = None


class SetDefaultRequest(BaseModel):
    """Request model for setting default target."""

    pass  # No additional fields needed, target_id comes from path
