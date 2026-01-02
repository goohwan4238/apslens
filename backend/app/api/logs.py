"""Execution logs API endpoints."""

from typing import List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.services.step_logger import (
    get_execution_log,
    get_session_logs,
    ExecutionLog,
)


router = APIRouter(prefix="/api/logs", tags=["Logs"])


class StepLogResponse(BaseModel):
    """Step log response model."""
    step_type: str
    status: str
    label: str
    started_at: str
    ended_at: Optional[str] = None
    duration_ms: Optional[int] = None
    input_data: Optional[dict] = None
    output_data: Optional[dict] = None
    error: Optional[str] = None
    details: dict = {}


class ExecutionLogResponse(BaseModel):
    """Execution log response model."""
    execution_id: str
    session_id: str
    user_query: str
    started_at: str
    ended_at: Optional[str] = None
    total_duration_ms: Optional[int] = None
    status: str
    steps: List[StepLogResponse]


class ExecutionLogListResponse(BaseModel):
    """List of execution logs response model."""
    logs: List[ExecutionLogResponse]
    total: int


@router.get("/{execution_id}", response_model=ExecutionLogResponse)
async def get_execution_log_by_id(execution_id: str) -> ExecutionLogResponse:
    """
    Get execution log by ID.

    Returns detailed step-by-step logs for a specific query execution.
    """
    log = get_execution_log(execution_id)

    if log is None:
        raise HTTPException(status_code=404, detail="Execution log not found")

    return ExecutionLogResponse(
        execution_id=log.execution_id,
        session_id=log.session_id,
        user_query=log.user_query,
        started_at=log.started_at.isoformat(),
        ended_at=log.ended_at.isoformat() if log.ended_at else None,
        total_duration_ms=log.total_duration_ms,
        status=log.status.value,
        steps=[
            StepLogResponse(
                step_type=step.step_type.value,
                status=step.status.value,
                label=step.label,
                started_at=step.started_at.isoformat(),
                ended_at=step.ended_at.isoformat() if step.ended_at else None,
                duration_ms=step.duration_ms,
                input_data=step.input_data,
                output_data=step.output_data,
                error=step.error,
                details=step.details,
            )
            for step in log.steps
        ],
    )


@router.get("/session/{session_id}", response_model=ExecutionLogListResponse)
async def get_session_execution_logs(
    session_id: str,
    limit: int = 50,
) -> ExecutionLogListResponse:
    """
    Get all execution logs for a session.

    Returns a list of execution logs for the specified session,
    ordered by most recent first.
    """
    logs = get_session_logs(session_id, limit=limit)

    return ExecutionLogListResponse(
        logs=[
            ExecutionLogResponse(
                execution_id=log.execution_id,
                session_id=log.session_id,
                user_query=log.user_query,
                started_at=log.started_at.isoformat(),
                ended_at=log.ended_at.isoformat() if log.ended_at else None,
                total_duration_ms=log.total_duration_ms,
                status=log.status.value,
                steps=[
                    StepLogResponse(
                        step_type=step.step_type.value,
                        status=step.status.value,
                        label=step.label,
                        started_at=step.started_at.isoformat(),
                        ended_at=step.ended_at.isoformat() if step.ended_at else None,
                        duration_ms=step.duration_ms,
                        input_data=step.input_data,
                        output_data=step.output_data,
                        error=step.error,
                        details=step.details,
                    )
                    for step in log.steps
                ],
            )
            for log in logs
        ],
        total=len(logs),
    )
