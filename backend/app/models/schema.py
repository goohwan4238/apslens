"""Database schema-related data models."""

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class ColumnInfo(BaseModel):
    """Database column information."""

    name: str = Field(..., description="Column name")
    type: str = Field(..., description="Data type")
    nullable: bool = Field(default=True, description="Whether column is nullable")
    default: Optional[str] = Field(default=None, description="Default value")
    description: Optional[str] = Field(default=None, description="Column description")
    is_primary_key: bool = Field(default=False, description="Whether column is primary key")
    is_foreign_key: bool = Field(default=False, description="Whether column is foreign key")


class ForeignKeyInfo(BaseModel):
    """Foreign key relationship information."""

    column: str = Field(..., description="Source column name")
    references_table: str = Field(..., description="Referenced table name")
    references_column: str = Field(..., description="Referenced column name")


class IndexInfo(BaseModel):
    """Database index information."""

    name: str = Field(..., description="Index name")
    columns: List[str] = Field(..., description="Indexed columns")
    is_unique: bool = Field(default=False, description="Whether index is unique")
    is_primary: bool = Field(default=False, description="Whether index is primary key")


class TableInfo(BaseModel):
    """Database table information."""

    name: str = Field(..., description="Table name")
    schema: str = Field(default="public", description="Schema name")
    description: Optional[str] = Field(default=None, description="Table description")
    row_count: int = Field(default=0, description="Approximate row count")
    columns: List[ColumnInfo] = Field(default_factory=list, description="Column information")
    foreign_keys: List[ForeignKeyInfo] = Field(default_factory=list, description="Foreign key relationships")
    indexes: List[IndexInfo] = Field(default_factory=list, description="Index information")


class SchemaInfo(BaseModel):
    """Complete database schema information."""

    database_name: str = Field(..., description="Database name")
    schema_name: str = Field(default="public", description="Schema name")
    tables: List[TableInfo] = Field(default_factory=list, description="Table information")
    table_count: int = Field(default=0, description="Number of tables")
    last_synced: Optional[str] = Field(default=None, description="Last sync timestamp")


class SchemaSearchResult(BaseModel):
    """Schema search result from vector store."""

    table_name: str = Field(..., description="Table name")
    content: str = Field(..., description="Schema description content")
    similarity: float = Field(..., description="Similarity score")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Additional metadata")
