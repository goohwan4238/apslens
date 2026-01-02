"""Pydantic models for keyword mapping management API."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class KeywordMappingBase(BaseModel):
    """Base keyword mapping model with common fields."""

    synonyms: Optional[List[str]] = None
    mapped_tables: Optional[List[str]] = None
    priority: Optional[int] = Field(None, ge=1, le=100)
    description: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None


class KeywordMappingCreate(KeywordMappingBase):
    """Model for creating a new keyword mapping."""

    canonical_keyword: str = Field(..., min_length=1, max_length=100)
    synonyms: List[str] = Field(default_factory=list)
    mapped_tables: List[str] = Field(..., min_length=1)
    priority: int = Field(default=10, ge=1, le=100)


class KeywordMappingUpdate(BaseModel):
    """Model for updating an existing keyword mapping."""

    synonyms: Optional[List[str]] = None
    mapped_tables: Optional[List[str]] = None
    priority: Optional[int] = Field(None, ge=1, le=100)
    description: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None
    change_reason: Optional[str] = Field(None, max_length=255)
    changed_by: Optional[str] = Field(None, max_length=100)


class KeywordMappingResponse(BaseModel):
    """Response model for a keyword mapping."""

    id: str
    canonical_keyword: str
    synonyms: List[str] = Field(default_factory=list)
    mapped_tables: List[str] = Field(default_factory=list)
    priority: int
    description: Optional[str] = None
    is_active: bool
    metadata: Dict[str, Any] = Field(default_factory=dict)
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    current_version: int = 1

    class Config:
        from_attributes = True


class KeywordMappingHistoryResponse(BaseModel):
    """Response model for keyword mapping history entry."""

    id: str
    keyword_mapping_id: str
    version: int
    synonyms: List[str] = Field(default_factory=list)
    mapped_tables: List[str] = Field(default_factory=list)
    priority: int
    change_reason: Optional[str] = None
    changed_by: Optional[str] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class KeywordMappingListResponse(BaseModel):
    """Response model for list of keyword mappings."""

    mappings: List[KeywordMappingResponse]
    total: int


class KeywordMappingHistoryListResponse(BaseModel):
    """Response model for list of keyword mapping history entries."""

    history: List[KeywordMappingHistoryResponse]
    total: int


class RollbackRequest(BaseModel):
    """Request model for rolling back to a specific version."""

    change_reason: Optional[str] = Field(None, max_length=255)
    changed_by: Optional[str] = Field(None, max_length=100)


class HybridSearchRequest(BaseModel):
    """Request model for hybrid search."""

    query: str = Field(..., min_length=1)
    keyword_weight: float = Field(default=0.4, ge=0.0, le=1.0)
    vector_weight: float = Field(default=0.6, ge=0.0, le=1.0)
    top_k: int = Field(default=5, ge=1, le=20)


class HybridSearchResult(BaseModel):
    """Single result from hybrid search (tri-hybrid: glossary + keyword + vector)."""

    table_name: str
    combined_score: float
    glossary_score: float = 0.0  # Glossary 관련 테이블 점수 (가장 높은 우선순위)
    keyword_score: float = 0.0
    vector_score: float = 0.0
    matched_keywords: List[str] = Field(default_factory=list)
    content: Optional[str] = None
    is_glossary_match: bool = False  # Glossary에서 추천된 테이블인지 여부


class HybridSearchResponse(BaseModel):
    """Response model for hybrid search."""

    results: List[HybridSearchResult]
    query: str
    total_matches: int
