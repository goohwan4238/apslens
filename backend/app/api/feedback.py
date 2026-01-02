"""Feedback API endpoints for query evaluation and history."""

from typing import List, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.services.feedback_service import get_feedback_service

router = APIRouter()


# ============================================================================
# Request/Response Models
# ============================================================================

class FeedbackRequest(BaseModel):
    """User feedback submission request."""

    query_id: str = Field(..., description="Query history ID")
    rating: Optional[int] = Field(None, ge=1, le=5, description="Rating 1-5")
    is_correct: bool = Field(default=True, description="Whether result was correct")
    feedback_type: Optional[str] = Field(None, description="Type: thumbs_up, thumbs_down, correction")
    comment: Optional[str] = Field(None, description="Optional comment")
    corrected_sql: Optional[str] = Field(None, description="User-corrected SQL")
    correction_reason: Optional[str] = Field(None, description="Reason for correction")


class FeedbackResponse(BaseModel):
    """Feedback submission response."""

    success: bool
    message: str
    feedback_id: Optional[str] = None
    is_golden: bool = False


class QueryHistoryItem(BaseModel):
    """Query history item."""

    id: str
    session_id: Optional[str] = None
    user_query: str
    generated_sql: str
    execution_success: bool
    result_count: int
    execution_time_ms: int
    llm_score: float
    user_rating: Optional[int] = None
    is_golden: bool = False
    error_message: Optional[str] = None
    created_at: str


class QueryHistoryListResponse(BaseModel):
    """Response for query history list."""

    history: List[QueryHistoryItem]
    total: int


class GoldenExample(BaseModel):
    """Golden example for few-shot learning."""

    user_query: str
    generated_sql: str
    score: float


class StatisticsResponse(BaseModel):
    """Feedback statistics response."""

    total_queries: int
    success_count: int
    success_rate: float
    golden_count: int
    avg_llm_score: float
    avg_user_rating: float
    feedback_count: int


# ============================================================================
# API Endpoints
# ============================================================================

@router.post("/feedback", response_model=FeedbackResponse)
async def submit_feedback(request: FeedbackRequest) -> FeedbackResponse:
    """
    Submit user feedback for a query result.

    This feedback is used to:
    1. Mark high-quality queries as "golden examples"
    2. Improve future query generation through few-shot learning
    3. Track user satisfaction metrics
    """
    service = get_feedback_service()

    try:
        feedback = await service.submit_feedback(
            query_id=request.query_id,
            rating=request.rating,
            is_correct=request.is_correct,
            feedback_type=request.feedback_type,
            comment=request.comment,
            corrected_sql=request.corrected_sql,
            correction_reason=request.correction_reason,
        )

        # Check if marked as golden
        is_golden = request.rating is not None and request.rating >= 4 and request.is_correct

        return FeedbackResponse(
            success=True,
            message=f"Feedback recorded. {'Marked as golden example.' if is_golden else ''}",
            feedback_id=feedback["id"],
            is_golden=is_golden,
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# NOTE: Specific routes MUST come before parameterized routes (/feedback/{query_id})
# to prevent FastAPI from matching "history", "statistics", etc. as query_id

@router.get("/feedback/history", response_model=QueryHistoryListResponse)
async def get_query_history(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    session_id: Optional[str] = None,
    golden_only: bool = False,
    target_id: Optional[str] = None,
) -> QueryHistoryListResponse:
    """
    Get query execution history.

    Args:
        limit: Maximum number of items to return (1-100)
        offset: Number of items to skip
        session_id: Filter by session ID
        golden_only: If True, only return golden examples
    """
    service = get_feedback_service()

    try:
        history = await service.get_query_history(
            limit=limit,
            offset=offset,
            session_id=session_id,
            golden_only=golden_only,
            target_id=target_id,
        )

        items = [
            QueryHistoryItem(
                id=h["id"],
                session_id=h.get("session_id"),
                user_query=h["user_query"],
                generated_sql=h["generated_sql"],
                execution_success=h.get("execution_success", False),
                result_count=h.get("result_count", 0),
                execution_time_ms=h.get("execution_time_ms", 0),
                llm_score=h.get("llm_score", 0.0),
                user_rating=h.get("user_rating"),
                is_golden=h.get("is_golden", False),
                error_message=h.get("error_message"),
                created_at=h.get("created_at", ""),
            )
            for h in history
        ]

        return QueryHistoryListResponse(history=items, total=len(items))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/feedback/golden-examples", response_model=List[GoldenExample])
async def get_golden_examples(
    limit: int = Query(10, ge=1, le=50),
    target_id: Optional[str] = None,
) -> List[GoldenExample]:
    """
    Get golden examples for few-shot prompting.

    Returns high-quality query examples that can be used
    to improve future query generation.
    """
    service = get_feedback_service()

    try:
        examples = await service.get_golden_examples(limit=limit, target_id=target_id)
        return [
            GoldenExample(
                user_query=e["user_query"],
                generated_sql=e["generated_sql"],
                score=e["score"],
            )
            for e in examples
        ]
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/feedback/statistics", response_model=StatisticsResponse)
async def get_statistics(target_id: Optional[str] = None) -> StatisticsResponse:
    """Get feedback and query statistics for dashboard."""
    service = get_feedback_service()

    try:
        stats = await service.get_statistics(target_id=target_id)
        return StatisticsResponse(**stats)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/feedback/mark-golden/{query_id}")
async def mark_as_golden(query_id: str, is_golden: bool = True):
    """Mark or unmark a query as golden example."""
    service = get_feedback_service()

    try:
        success = await service.mark_as_golden(query_id, is_golden)
        if not success:
            raise HTTPException(status_code=404, detail="Query not found")
        return {"success": True, "is_golden": is_golden}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# Parameterized route MUST come last to avoid matching "history", "statistics", etc.
@router.get("/feedback/{query_id}")
async def get_feedback(query_id: str):
    """Get all feedback for a specific query."""
    service = get_feedback_service()

    try:
        feedbacks = await service.get_feedback(query_id)
        return {"feedbacks": feedbacks, "total": len(feedbacks)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
