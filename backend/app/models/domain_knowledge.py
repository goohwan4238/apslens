"""Pydantic models for domain knowledge management API."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


# ============================================================================
# Domain Glossary Models
# ============================================================================

class DomainGlossaryBase(BaseModel):
    """Base domain glossary model with common fields."""

    term: str = Field(..., min_length=1, max_length=100)
    full_name: Optional[str] = Field(None, max_length=255)
    definition: str = Field(..., min_length=1)
    category: Optional[str] = Field(None, max_length=50)  # metric, concept, abbreviation
    formula: Optional[str] = None
    usage_guide: Optional[str] = None  # Usage guidelines (e.g., "rpt_ 테이블은 JOIN 불필요")
    related_tables: Optional[List[str]] = None
    related_columns: Optional[List[str]] = None
    examples: Optional[List[str]] = None
    keywords: Optional[List[str]] = None


class DomainGlossaryCreate(DomainGlossaryBase):
    """Model for creating a new domain glossary entry."""

    related_tables: List[str] = Field(default_factory=list)
    related_columns: List[str] = Field(default_factory=list)
    examples: List[str] = Field(default_factory=list)
    keywords: List[str] = Field(default_factory=list)


class DomainGlossaryUpdate(BaseModel):
    """Model for updating an existing domain glossary entry."""

    term: Optional[str] = Field(None, min_length=1, max_length=100)
    full_name: Optional[str] = Field(None, max_length=255)
    definition: Optional[str] = None
    category: Optional[str] = Field(None, max_length=50)
    formula: Optional[str] = None
    usage_guide: Optional[str] = None
    related_tables: Optional[List[str]] = None
    related_columns: Optional[List[str]] = None
    examples: Optional[List[str]] = None
    keywords: Optional[List[str]] = None
    is_active: Optional[bool] = None


class DomainGlossaryResponse(BaseModel):
    """Response model for a domain glossary entry."""

    id: str
    target_id: Optional[str] = None
    term: str
    full_name: Optional[str] = None
    definition: str
    category: Optional[str] = None
    formula: Optional[str] = None
    usage_guide: Optional[str] = None
    related_tables: List[str] = Field(default_factory=list)
    related_columns: List[str] = Field(default_factory=list)
    examples: List[str] = Field(default_factory=list)
    keywords: List[str] = Field(default_factory=list)
    is_active: bool = True
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class DomainGlossaryListResponse(BaseModel):
    """Response model for list of domain glossary entries."""

    items: List[DomainGlossaryResponse]
    total: int


# ============================================================================
# Column Value Codes Models
# ============================================================================

class ColumnValueCodeBase(BaseModel):
    """Base column value code model with common fields."""

    table_name: str = Field(..., min_length=1, max_length=100)
    column_name: str = Field(..., min_length=1, max_length=100)
    code_value: str = Field(..., min_length=1, max_length=100)
    display_name: Optional[str] = Field(None, max_length=200)
    description: Optional[str] = None
    sort_order: Optional[int] = Field(default=0)


class ColumnValueCodeCreate(ColumnValueCodeBase):
    """Model for creating a new column value code."""
    pass


class ColumnValueCodeUpdate(BaseModel):
    """Model for updating an existing column value code."""

    display_name: Optional[str] = Field(None, max_length=200)
    description: Optional[str] = None
    sort_order: Optional[int] = None
    is_active: Optional[bool] = None


class ColumnValueCodeResponse(BaseModel):
    """Response model for a column value code."""

    id: str
    target_id: Optional[str] = None
    table_name: str
    column_name: str
    code_value: str
    display_name: Optional[str] = None
    description: Optional[str] = None
    sort_order: int = 0
    is_active: bool = True
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class ColumnValueCodeListResponse(BaseModel):
    """Response model for list of column value codes."""

    items: List[ColumnValueCodeResponse]
    total: int


class ColumnValueCodeBulkCreate(BaseModel):
    """Model for bulk creating column value codes for a table/column."""

    table_name: str = Field(..., min_length=1, max_length=100)
    column_name: str = Field(..., min_length=1, max_length=100)
    codes: List[Dict[str, Any]] = Field(
        ...,
        description="List of code definitions with code_value, display_name, description, sort_order"
    )


# ============================================================================
# Domain Context Models (for SQL generation)
# ============================================================================

class DomainContextRequest(BaseModel):
    """Request model for building domain context."""

    query: str = Field(..., min_length=1)
    schema_tables: List[str] = Field(default_factory=list)
    include_glossary: bool = Field(default=True)
    include_column_codes: bool = Field(default=True)
    glossary_limit: int = Field(default=5, ge=1, le=20)


class DomainContextResponse(BaseModel):
    """Response model for domain context."""

    context: str
    matched_glossary: List[DomainGlossaryResponse] = Field(default_factory=list)
    matched_column_codes: List[ColumnValueCodeResponse] = Field(default_factory=list)
