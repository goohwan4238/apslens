"""Pydantic models for prompt management API."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class PromptBase(BaseModel):
    """Base prompt model with common fields."""

    name: Optional[str] = Field(None, max_length=100)
    description: Optional[str] = None
    content: Optional[str] = None
    temperature: Optional[float] = Field(None, ge=0.0, le=2.0)
    metadata: Optional[Dict[str, Any]] = None


class PromptCreate(PromptBase):
    """Model for creating a new prompt."""

    key: str = Field(..., min_length=1, max_length=50)
    target_id: Optional[str] = Field(None, description="Target database ID for target-specific prompt")
    name: str = Field(..., min_length=1, max_length=100)
    content: str = Field(..., min_length=1)
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)


class PromptUpdate(BaseModel):
    """Model for updating an existing prompt."""

    name: Optional[str] = Field(None, max_length=100)
    description: Optional[str] = None
    content: Optional[str] = Field(None, min_length=1)
    temperature: Optional[float] = Field(None, ge=0.0, le=2.0)
    metadata: Optional[Dict[str, Any]] = None
    change_reason: Optional[str] = Field(None, max_length=255)
    changed_by: Optional[str] = Field(None, max_length=100)


class PromptResponse(BaseModel):
    """Response model for a prompt."""

    id: str
    target_id: Optional[str] = None  # None for global prompts, UUID string for target-specific
    key: str
    name: str
    description: Optional[str] = None
    content: str
    temperature: float
    is_active: bool
    metadata: Dict[str, Any] = Field(default_factory=dict)
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    current_version: int = 1

    class Config:
        from_attributes = True


class PromptHistoryResponse(BaseModel):
    """Response model for prompt history entry."""

    id: str
    prompt_id: str
    version: int
    content: str
    temperature: float
    metadata: Dict[str, Any] = Field(default_factory=dict)
    change_reason: Optional[str] = None
    changed_by: Optional[str] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class PromptListResponse(BaseModel):
    """Response model for list of prompts."""

    prompts: List[PromptResponse]
    total: int


class PromptHistoryListResponse(BaseModel):
    """Response model for list of prompt history entries."""

    history: List[PromptHistoryResponse]
    total: int


class PromptTestRequest(BaseModel):
    """Request model for testing a prompt."""

    prompt_content: Optional[str] = Field(None, description="Content to test (uses current if not provided)")
    temperature: Optional[float] = Field(None, ge=0.0, le=2.0, description="Temperature for test")
    test_input: Dict[str, Any] = Field(default_factory=dict, description="Test input variables")
    test_question: Optional[str] = Field(None, description="Sample question for testing")


class PromptTestResponse(BaseModel):
    """Response model for prompt test result."""

    success: bool
    output: Optional[str] = None
    error: Optional[str] = None
    tokens_used: Optional[int] = None
    execution_time_ms: Optional[int] = None


class RollbackRequest(BaseModel):
    """Request model for rolling back to a specific version."""

    change_reason: Optional[str] = Field(None, max_length=255)
    changed_by: Optional[str] = Field(None, max_length=100)
