"""Pydantic models for schema descriptions."""

from datetime import datetime
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class SchemaDescriptionBase(BaseModel):
    """Base model for schema description."""

    description: str = Field(..., min_length=1, max_length=2000)
    keywords: List[str] = Field(default_factory=list)


class SchemaDescriptionCreate(SchemaDescriptionBase):
    """Model for creating a schema description."""

    table_name: str = Field(..., min_length=1, max_length=100)
    column_name: Optional[str] = Field(default=None, max_length=100)


class SchemaDescriptionUpdate(BaseModel):
    """Model for updating a schema description."""

    description: Optional[str] = Field(default=None, min_length=1, max_length=2000)
    keywords: Optional[List[str]] = None


class SchemaDescriptionResponse(SchemaDescriptionBase):
    """Response model for schema description."""

    id: UUID
    table_name: str
    column_name: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class SchemaDescriptionListResponse(BaseModel):
    """Response model for list of schema descriptions."""

    descriptions: List[SchemaDescriptionResponse]
    total: int


class TableDescriptionsResponse(BaseModel):
    """Response model for all descriptions of a table."""

    table_name: str
    table_description: Optional[SchemaDescriptionResponse] = None
    column_descriptions: List[SchemaDescriptionResponse] = Field(default_factory=list)


class SyncWithDescriptionsResponse(BaseModel):
    """Response model for sync with descriptions."""

    synced_tables: int
    synced_columns: int
    descriptions_applied: int
    duration_ms: int
