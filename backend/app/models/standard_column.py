"""Pydantic models for standard column definitions."""

from typing import List, Optional
from pydantic import BaseModel, Field


class StandardColumnBase(BaseModel):
    """Base model for standard column definitions."""
    base_column: str = Field(..., description="Base column name (e.g., item_id)")
    synonyms: List[str] = Field(default_factory=list, description="List of synonym column names")
    description: Optional[str] = Field(None, description="Column description")
    keywords: List[str] = Field(default_factory=list, description="Search keywords")
    fk_target_table: Optional[str] = Field(None, description="FK target table name")
    fk_target_column: Optional[str] = Field(None, description="FK target column name")
    display_column: Optional[str] = Field(None, description="Display column for FK lookups")


class StandardColumnCreate(StandardColumnBase):
    """Request model for creating a standard column."""
    target_id: str = Field(..., description="Target database ID")


class StandardColumnUpdate(BaseModel):
    """Request model for updating a standard column."""
    synonyms: Optional[List[str]] = None
    description: Optional[str] = None
    keywords: Optional[List[str]] = None
    fk_target_table: Optional[str] = None
    fk_target_column: Optional[str] = None
    display_column: Optional[str] = None
    is_active: Optional[bool] = None


class StandardColumnResponse(StandardColumnBase):
    """Response model for a standard column."""
    id: str
    target_id: str
    is_active: bool = True
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

    class Config:
        from_attributes = True


class StandardColumnListResponse(BaseModel):
    """Response model for listing standard columns."""
    columns: List[StandardColumnResponse]
    total: int


class ApplyStandardColumnsRequest(BaseModel):
    """Request model for applying standard columns."""
    dry_run: bool = Field(True, description="If true, only preview changes")


class ApplyResultItem(BaseModel):
    """Single item in apply results."""
    table_name: str
    column_name: str
    target_table: Optional[str] = None
    target_column: Optional[str] = None
    display_column: Optional[str] = None
    description: Optional[str] = None


class ApplyStandardColumnsResponse(BaseModel):
    """Response model for applying standard columns."""
    dry_run: bool
    summary: dict
    descriptions_to_add: List[ApplyResultItem]
    fks_to_add: List[ApplyResultItem]
