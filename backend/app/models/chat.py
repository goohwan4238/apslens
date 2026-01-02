"""Chat-related data models."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    """User chat message."""

    content: str = Field(..., min_length=1, description="User's natural language query")
    session_id: Optional[str] = Field(default=None, description="Session identifier")


class QueryResult(BaseModel):
    """SQL query execution result."""

    sql: str = Field(..., description="Generated SQL query")
    data: List[Dict[str, Any]] = Field(default_factory=list, description="Query result data")
    columns: List[str] = Field(default_factory=list, description="Column names")
    row_count: int = Field(default=0, description="Number of rows returned")
    execution_time_ms: int = Field(default=0, description="Query execution time in ms")


class VisualizationConfig(BaseModel):
    """Chart visualization configuration."""

    chart_type: str = Field(..., description="Chart type: bar, line, pie, table")
    title: Optional[str] = Field(default=None, description="Chart title")
    x_axis: Optional[str] = Field(default=None, description="X-axis column")
    y_axis: Optional[str] = Field(default=None, description="Y-axis column(s)")
    config: Dict[str, Any] = Field(default_factory=dict, description="Additional chart config")


class ChatResponse(BaseModel):
    """Complete chat response."""

    message: str = Field(..., description="Natural language response")
    sql: Optional[str] = Field(default=None, description="Generated SQL query")
    result: Optional[QueryResult] = Field(default=None, description="Query execution result")
    visualization: Optional[VisualizationConfig] = Field(default=None, description="Visualization config")
    error: Optional[str] = Field(default=None, description="Error message if any")
    created_at: datetime = Field(default_factory=datetime.utcnow)


class QueryFeedback(BaseModel):
    """User feedback for query result."""

    query_id: str = Field(..., description="Query identifier")
    rating: int = Field(..., ge=1, le=5, description="User rating 1-5")
    comment: Optional[str] = Field(default=None, description="User comment")
    is_correct: bool = Field(default=True, description="Whether result was correct")


class QueryHistory(BaseModel):
    """Query execution history record."""

    id: str = Field(..., description="Unique identifier")
    session_id: Optional[str] = Field(default=None)
    user_query: str = Field(..., description="Original natural language query")
    generated_sql: str = Field(..., description="Generated SQL")
    execution_success: bool = Field(default=True)
    result_count: int = Field(default=0)
    execution_time_ms: int = Field(default=0)
    llm_score: Optional[float] = Field(default=None, description="LLM self-evaluation score")
    user_rating: Optional[int] = Field(default=None, description="User feedback rating")
    is_golden: bool = Field(default=False, description="Whether this is a golden example")
    created_at: datetime = Field(default_factory=datetime.utcnow)
