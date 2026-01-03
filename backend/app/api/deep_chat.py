"""Deep Chat API endpoints for Deep Agent V3.

SubAgent 기반 Deep Agent V3를 위한 전용 API 엔드포인트.

Features:
- SSE 스트리밍 채팅
- 계획 승인 (FR-02)
- SQL 승인 (interrupt_on)
- 계획 피드백 및 재계획 (FR-07)
"""

import json
import sys
import traceback
from typing import Any, AsyncGenerator, Dict, List, Optional
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.agents.deep.agent_v3 import (
    run_deep_agent_v3_stream,
    resume_deep_agent_v3,
)
from app.agents.deep.handlers.approval import get_approval_handler


# =============================================================================
# Helper Functions
# =============================================================================

def sanitize_error_message(error: Exception) -> str:
    """에러 메시지를 ASCII-safe하게 변환."""
    try:
        error_str = str(error)
        return error_str.encode('ascii', errors='replace').decode('ascii')
    except Exception:
        return "An error occurred during processing"


async def safe_stream_wrapper(
    generator: AsyncGenerator[str, None],
    thread_id: str
) -> AsyncGenerator[str, None]:
    """스트리밍 제너레이터 래핑 (에러 핸들링 + 인코딩 안전성)."""
    try:
        async for event in generator:
            yield event
    except UnicodeEncodeError as e:
        error_event = {
            "type": "error",
            "error": f"Encoding error: {sanitize_error_message(e)}",
            "thread_id": thread_id,
        }
        yield f"data: {json.dumps(error_event)}\n\n"
    except Exception as e:
        tb = traceback.format_exc()
        safe_tb = tb.encode('ascii', errors='replace').decode('ascii')
        print(f"[ERROR] Exception in deep chat stream:\n{safe_tb}")

        error_event = {
            "type": "error",
            "error": sanitize_error_message(e),
            "thread_id": thread_id,
        }
        yield f"data: {json.dumps(error_event)}\n\n"


# =============================================================================
# API Router
# =============================================================================

router = APIRouter(prefix="/api/deep", tags=["Deep Chat"])


# =============================================================================
# Request/Response Models
# =============================================================================

class DeepChatRequest(BaseModel):
    """Deep Chat 요청 모델."""

    message: str = Field(..., min_length=1, max_length=2000)
    session_id: Optional[str] = Field(default=None)
    target_id: Optional[str] = Field(
        default=None,
        description="대상 데이터베이스 ID"
    )
    model: Optional[str] = Field(
        default="gpt-4o",
        description="LLM 모델: gpt-4o, gpt-4o-mini"
    )
    require_plan_approval: bool = Field(
        default=True,
        description="계획 승인 필요 여부 (FR-02)"
    )
    require_sql_approval: bool = Field(
        default=True,
        description="SQL 실행 승인 필요 여부"
    )


class ApprovePlanRequest(BaseModel):
    """계획 승인 요청 모델."""

    thread_id: str = Field(..., description="스레드 ID")
    decision: str = Field(
        ...,
        description="승인 결정: approve, edit, reject"
    )
    feedback: Optional[str] = Field(
        default=None,
        description="피드백 (edit/reject 시)"
    )


class ApproveSQLRequest(BaseModel):
    """SQL 승인 요청 모델."""

    thread_id: str = Field(..., description="스레드 ID")
    decision: str = Field(
        ...,
        description="승인 결정: approve, edit, reject"
    )
    edited_sql: Optional[str] = Field(
        default=None,
        description="수정된 SQL (edit 시 필수)"
    )
    feedback: Optional[str] = Field(
        default=None,
        description="피드백 (reject 시)"
    )


class PlanFeedbackRequest(BaseModel):
    """계획 피드백 요청 모델 (FR-07)."""

    thread_id: str = Field(..., description="스레드 ID")
    feedback: str = Field(
        ...,
        min_length=1,
        description="계획 수정 피드백"
    )


class SQLValidationRequest(BaseModel):
    """SQL 검증 요청 모델."""

    sql: str = Field(..., min_length=1)


class DeepChatResponseModel(BaseModel):
    """Deep Chat 응답 모델 (비스트리밍)."""

    thread_id: str
    response: str
    sql: Optional[str] = None
    result: Optional[Dict[str, Any]] = None
    visualization: Optional[Dict[str, Any]] = None
    todos: Optional[List[Dict[str, Any]]] = None
    current_plan: Optional[str] = None
    success: bool = True
    execution_time_ms: int = 0


class ApprovalResponseModel(BaseModel):
    """승인 응답 모델."""

    success: bool
    message: str
    decision: str
    validation_error: Optional[str] = None


# =============================================================================
# Endpoints
# =============================================================================

@router.post("/chat")
async def deep_chat(request: DeepChatRequest):
    """
    Deep Agent V3 채팅 (SSE 스트리밍).

    SubAgent 기반 Deep Agent를 실행하고 SSE 스트리밍으로 결과를 반환합니다.

    SSE Event Types:
    - start: 에이전트 시작
    - step_update: 단계 진행 (plan, execute, synthesize)
    - plan_created: 계획 생성 완료, 승인 대기
    - waiting_approval: 승인 대기 중 (plan, sql)
    - todo_update: Todo 상태 변경
    - subagent_start: SubAgent 시작
    - subagent_complete: SubAgent 완료
    - approval_request: SQL 승인 요청
    - complete: 최종 결과
    - error: 오류 발생
    """
    thread_id = request.session_id or str(uuid4())

    print(f"[DEEP CHAT API] message={request.message[:50]}, thread_id={thread_id}")

    async def stream_generator():
        async for event in run_deep_agent_v3_stream(
            user_query=request.message,
            session_id=thread_id,
            target_id=request.target_id,
            llm_model=request.model or "gpt-4o",
            require_plan_approval=request.require_plan_approval,
            require_sql_approval=request.require_sql_approval,
        ):
            yield event  # Already SSE formatted

    return StreamingResponse(
        safe_stream_wrapper(stream_generator(), thread_id),
        media_type="text/event-stream",
    )


@router.post("/chat/approve-plan")
async def approve_plan(request: ApprovePlanRequest):
    """
    계획 승인 (FR-02).

    계획 생성 후 사용자의 승인/수정/거부 결정을 처리합니다.

    Decisions:
    - approve: 계획 승인, 실행 진행
    - edit: 피드백으로 재계획
    - reject: 계획 거부, 종료
    """
    print(f"[APPROVE PLAN API] thread_id={request.thread_id}, decision={request.decision}")

    # Debug: Check pending states (file-based)
    from app.agents.deep.agent_v3 import _list_pending_states
    print(f"[APPROVE PLAN API] Available sessions: {_list_pending_states()}")

    valid_decisions = ["approve", "edit", "reject"]
    if request.decision not in valid_decisions:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid decision: {request.decision}. Must be one of: {', '.join(valid_decisions)}"
        )

    if request.decision == "edit" and not request.feedback:
        raise HTTPException(
            status_code=400,
            detail="feedback is required when decision is 'edit'"
        )

    async def resume_generator():
        async for event in resume_deep_agent_v3(
            thread_id=request.thread_id,
            approval_type="plan",
            decision=request.decision,
            feedback=request.feedback,
        ):
            yield event

    return StreamingResponse(
        safe_stream_wrapper(resume_generator(), request.thread_id),
        media_type="text/event-stream",
    )


@router.post("/chat/approve-sql")
async def approve_sql(request: ApproveSQLRequest):
    """
    SQL 실행 승인.

    SQL 쿼리 실행 전 사용자의 승인/수정/거부 결정을 처리합니다.

    Decisions:
    - approve: SQL 승인, 실행 진행
    - edit: 수정된 SQL로 실행
    - reject: SQL 실행 거부
    """
    print(f"[APPROVE SQL API] thread_id={request.thread_id}, decision={request.decision}")

    valid_decisions = ["approve", "edit", "reject"]
    if request.decision not in valid_decisions:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid decision: {request.decision}. Must be one of: {', '.join(valid_decisions)}"
        )

    if request.decision == "edit":
        if not request.edited_sql:
            raise HTTPException(
                status_code=400,
                detail="edited_sql is required when decision is 'edit'"
            )

        # Validate SQL
        approval_handler = get_approval_handler()
        is_valid, error_msg = approval_handler.validate_sql(request.edited_sql)
        if not is_valid:
            return ApprovalResponseModel(
                success=False,
                message="SQL 검증 실패",
                decision=request.decision,
                validation_error=error_msg,
            )

    async def resume_generator():
        async for event in resume_deep_agent_v3(
            thread_id=request.thread_id,
            approval_type="sql",
            decision=request.decision,
            edited_sql=request.edited_sql,
            feedback=request.feedback,
        ):
            yield event

    return StreamingResponse(
        safe_stream_wrapper(resume_generator(), request.thread_id),
        media_type="text/event-stream",
    )


@router.post("/chat/feedback")
async def plan_feedback(request: PlanFeedbackRequest):
    """
    계획 피드백 (FR-07).

    실행 중 또는 완료 후 계획에 대한 피드백을 제공하여
    재계획을 요청합니다.
    """
    print(f"[PLAN FEEDBACK API] thread_id={request.thread_id}")

    async def resume_generator():
        async for event in resume_deep_agent_v3(
            thread_id=request.thread_id,
            approval_type="plan",
            decision="edit",
            feedback=request.feedback,
        ):
            yield event

    return StreamingResponse(
        safe_stream_wrapper(resume_generator(), request.thread_id),
        media_type="text/event-stream",
    )


@router.post("/chat/validate-sql")
async def validate_sql(request: SQLValidationRequest):
    """
    SQL 검증.

    에디터에서 실시간으로 SQL 유효성을 검증합니다.
    """
    approval_handler = get_approval_handler()
    is_valid, error_msg = approval_handler.validate_sql(request.sql)

    return {
        "is_valid": is_valid,
        "error": error_msg,
    }


# =============================================================================
# Status Endpoints
# =============================================================================

@router.get("/chat/sessions/{thread_id}/status")
async def get_session_status(thread_id: str):
    """
    세션 상태 조회.

    현재 세션의 상태와 대기 중인 승인을 반환합니다.
    """
    from app.agents.deep.agent_v3 import _pending_states

    state = _pending_states.get(thread_id)
    if not state:
        return {
            "thread_id": thread_id,
            "found": False,
            "status": "not_found",
        }

    return {
        "thread_id": thread_id,
        "found": True,
        "status": "pending" if state.get("interrupted") else "active",
        "interrupted": state.get("interrupted", False),
        "interrupt_reason": state.get("interrupt_reason"),
        "current_plan": state.get("current_plan", ""),
        "todos": state.get("todos", []),
        "current_todo_index": state.get("current_todo_index", 0),
    }


@router.get("/chat/sessions/{thread_id}/todos")
async def get_session_todos(thread_id: str):
    """
    세션의 Todo 목록 조회.
    """
    from app.agents.deep.agent_v3 import _pending_states

    state = _pending_states.get(thread_id)
    if not state:
        return {
            "thread_id": thread_id,
            "todos": [],
            "current_plan": "",
            "progress": {"total": 0, "completed": 0, "pending": 0},
        }

    todos = state.get("todos", [])
    total = len(todos)
    completed = sum(1 for t in todos if t.get("status") == "completed")
    in_progress = sum(1 for t in todos if t.get("status") == "in_progress")

    return {
        "thread_id": thread_id,
        "todos": todos,
        "current_plan": state.get("current_plan", ""),
        "progress": {
            "total": total,
            "completed": completed,
            "in_progress": in_progress,
            "pending": total - completed - in_progress,
            "progress_percent": (completed * 100 // total) if total > 0 else 0,
        },
    }
