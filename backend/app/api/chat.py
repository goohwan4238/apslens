"""Chat API endpoints - V4 only.

Deep Agent V4 기반으로 단순화된 채팅 API.
모든 레거시 에이전트 (LangGraph, ReAct, Deep V1/V2/V3)는 제거됨.
"""

import json
import sys
import traceback
from contextlib import contextmanager
from typing import Any, AsyncGenerator, Dict, List, Optional
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

# V4 imports only
from app.agents.deep.harness import (
    create_deep_agent_v4,
    DeepAgentV4Config,
    SSEAdapter,
    SSEEvent,
    SSEEventType,
    format_sse,
)
from app.agents.deep.harness.result_cache import (
    set_current_thread_id,
    get_result_cache,
    delete_result_cache,
)
from app.agents.deep.handlers.approval import get_approval_handler
from app.services.conversation import get_conversation_store
from app.services.evaluation_service import evaluate_query_result
from langchain_core.messages import HumanMessage


class SafeOutputStream:
    """Windows cp949 인코딩 에러를 방지하는 출력 스트림 래퍼."""

    def __init__(self, stream):
        self._stream = stream

    def write(self, text):
        try:
            self._stream.write(text)
        except UnicodeEncodeError:
            safe_text = text.encode('ascii', errors='replace').decode('ascii')
            self._stream.write(safe_text)

    def flush(self):
        self._stream.flush()

    def __getattr__(self, name):
        return getattr(self._stream, name)


@contextmanager
def safe_output():
    """stdout/stderr를 안전한 래퍼로 임시 교체합니다."""
    old_stdout = sys.stdout
    old_stderr = sys.stderr
    try:
        sys.stdout = SafeOutputStream(old_stdout)
        sys.stderr = SafeOutputStream(old_stderr)
        yield
    finally:
        sys.stdout = old_stdout
        sys.stderr = old_stderr


def sanitize_error_message(error: Exception) -> str:
    """에러 메시지를 ASCII-safe하게 변환합니다."""
    try:
        error_str = str(error)
        return error_str.encode('ascii', errors='replace').decode('ascii')
    except Exception:
        return "An error occurred during query processing"


async def safe_stream_wrapper(
    generator: AsyncGenerator[str, None],
    session_id: str
) -> AsyncGenerator[str, None]:
    """스트리밍 제너레이터를 래핑하여 에러 핸들링과 인코딩 안전성을 제공합니다."""
    try:
        with safe_output():
            async for event in generator:
                yield event
    except UnicodeEncodeError as e:
        error_event = {
            "type": "error",
            "error": f"Encoding error: {sanitize_error_message(e)}",
            "session_id": session_id,
        }
        yield f"event: error\ndata: {json.dumps(error_event)}\n\n"
    except Exception as e:
        tb = traceback.format_exc()
        safe_tb = tb.encode('ascii', errors='replace').decode('ascii')
        print(f"[ERROR] Exception in stream:\n{safe_tb}")

        error_event = {
            "type": "error",
            "error": sanitize_error_message(e),
            "session_id": session_id,
        }
        yield f"event: error\ndata: {json.dumps(error_event)}\n\n"


router = APIRouter()


# =============================================================================
# Agent Cache (V4)
# =============================================================================

_agent_cache: Dict[str, Any] = {}


def get_or_create_agent(
    thread_id: str,
    config: DeepAgentV4Config,
) -> Any:
    """Get or create V4 agent for thread."""
    if thread_id not in _agent_cache:
        _agent_cache[thread_id] = create_deep_agent_v4(config)
    return _agent_cache[thread_id]


def get_run_config(thread_id: str) -> Dict[str, Any]:
    """Get run config for agent invocation."""
    return {
        "configurable": {
            "thread_id": thread_id,
        }
    }


# =============================================================================
# Request/Response Models
# =============================================================================


class ChatRequest(BaseModel):
    """Chat request model."""

    message: str = Field(..., min_length=1, max_length=2000)
    session_id: Optional[str] = Field(default=None)
    stream: bool = Field(default=True)
    model: Optional[str] = Field(
        default="gpt-4o",
        description="LLM model to use. Options: gpt-4o (default), gpt-4o-mini"
    )
    target_id: Optional[str] = Field(
        default=None,
        description="Target database ID. If not provided, uses the default target."
    )
    require_plan_approval: bool = Field(
        default=False,
        description="Whether to require plan approval before execution (default: auto-execute)"
    )
    require_sql_approval: bool = Field(
        default=False,
        description="Whether to require SQL approval before execution (default: auto-execute)"
    )


class ChatResponseModel(BaseModel):
    """Chat response model."""

    session_id: str
    response: str
    sql: Optional[str] = None
    result: Optional[Dict[str, Any]] = None
    visualization: Optional[Dict[str, Any]] = None
    evaluation: Optional[Dict[str, Any]] = None
    execution_time_ms: int = 0
    success: bool = True
    todos: Optional[List[Dict[str, Any]]] = None
    llm_score: Optional[float] = None


# =============================================================================
# Main Chat Endpoint (V4)
# =============================================================================


@router.post("/chat")
async def chat(request: ChatRequest):
    """
    Process a chat message using Deep Agent V4.

    Returns Server-Sent Events stream with:
    - start: 에이전트 시작
    - plan_created: 계획 생성 완료
    - waiting_approval: 승인 대기 중 (plan, sql)
    - approval_request: SQL 승인 요청
    - subagent_start: SubAgent 시작
    - subagent_complete: SubAgent 완료
    - sql_result: SQL 결과
    - viz_result: 시각화 결과
    - token: 스트리밍 토큰
    - complete: 최종 결과
    - error: 오류 발생
    """
    thread_id = request.session_id or str(uuid4())

    print(f"[CHAT V4] message={request.message[:50]}, thread_id={thread_id}")

    # Create V4 config
    config = DeepAgentV4Config(
        model=request.model or "gpt-4o",
        target_id=request.target_id,
        require_plan_approval=request.require_plan_approval,
        require_sql_approval=request.require_sql_approval,
    )

    async def stream_generator():
        # Set thread context for result caching
        set_current_thread_id(thread_id)

        # Initialize agent and adapter
        agent = get_or_create_agent(thread_id, config)
        adapter = SSEAdapter(thread_id=thread_id)
        run_config = get_run_config(thread_id)

        # Send start event
        yield adapter.get_start_event().to_sse()

        # Send initial step_update
        yield SSEEvent(
            type=SSEEventType.STEP_UPDATE,
            data={"node": "plan", "status": "running", "message": "요청 분석 중..."},
        ).to_sse()

        try:
            # Stream agent events
            async for event in agent.astream(
                {"messages": [HumanMessage(content=request.message)]},
                run_config,
            ):
                sse_events = adapter.adapt_event(event)
                for sse_event in sse_events:
                    yield sse_event.to_sse()

                # Check for interrupt
                if adapter.is_interrupted:
                    interrupt_event = adapter.get_interrupt_event()
                    if interrupt_event:
                        yield interrupt_event.to_sse()
                    return

            # Get cached results from SubAgent tools
            cache = get_result_cache(thread_id)
            if cache:
                if cache.sql_result:
                    adapter.sql_result = cache.sql_result
                if cache.viz_result:
                    adapter.viz_result = cache.viz_result

            # Evaluate query result quality
            if adapter.sql_result:
                try:
                    eval_result = await evaluate_query_result(
                        user_query=request.message,
                        sql=adapter.sql_result.get("sql", ""),
                        result=adapter.sql_result,
                        target_id=request.target_id,
                        model_name=request.model,
                    )
                    adapter.llm_score = eval_result.get("score")
                    adapter.evaluation_feedback = eval_result.get("feedback")
                except Exception as eval_error:
                    print(f"[CHAT V4] Evaluation failed: {eval_error}")

            # Send complete event
            yield adapter.get_complete_event().to_sse()

        except Exception as e:
            print(f"[CHAT V4] Error: {e}")
            yield adapter.get_error_event(str(e)).to_sse()

    return StreamingResponse(
        safe_stream_wrapper(stream_generator(), thread_id),
        media_type="text/event-stream",
    )


@router.get("/chat/history/{session_id}")
async def get_chat_history(session_id: str):
    """Get chat history for a session."""
    return {"session_id": session_id, "messages": []}


# =============================================================================
# Intent Stack API Endpoints
# =============================================================================


class IntentStackResponse(BaseModel):
    """Intent Stack response model."""

    session_id: str
    intent_stack: Dict[str, Any]
    summary: str
    intent_count: int
    conversation_state: Dict[str, Any] = {}
    query_similarity: float = 1.0


class IntentStackResetResponse(BaseModel):
    """Intent Stack reset response model."""

    session_id: str
    success: bool
    message: str


@router.get("/chat/sessions/{session_id}/intent-stack", response_model=IntentStackResponse)
async def get_intent_stack(session_id: str):
    """Get the current Intent Stack for a session."""
    store = get_conversation_store()
    history = await store.get_or_create(session_id)

    intent_stack = history.get_intent_stack()
    summary = history.get_intent_stack_summary()
    intent_count = len(intent_stack.get("intents", [])) if intent_stack else 0
    conversation_state = history.get_conversation_state()
    query_similarity = history.get_query_similarity()

    return IntentStackResponse(
        session_id=session_id,
        intent_stack=intent_stack,
        summary=summary,
        intent_count=intent_count,
        conversation_state=conversation_state,
        query_similarity=query_similarity,
    )


@router.delete("/chat/sessions/{session_id}/intent-stack", response_model=IntentStackResetResponse)
async def reset_intent_stack(session_id: str):
    """Reset (clear) the Intent Stack for a session."""
    store = get_conversation_store()
    history = await store.get_or_create(session_id)
    history.clear_intent_stack()

    return IntentStackResetResponse(
        session_id=session_id,
        success=True,
        message="Intent stack cleared successfully.",
    )


# =============================================================================
# Approval API Endpoints (V4)
# =============================================================================


class ApprovalRequest(BaseModel):
    """승인 요청 모델."""

    thread_id: str = Field(..., description="스레드 ID")
    decision: str = Field(
        ...,
        description="승인 결정: approve (승인), edit (수정), reject (거부)"
    )
    edited_sql: Optional[str] = Field(
        default=None,
        description="수정된 SQL (decision='edit'인 경우)"
    )
    feedback: Optional[str] = Field(
        default=None,
        description="사용자 피드백"
    )


class ApprovalResponseModel(BaseModel):
    """승인 응답 모델."""

    success: bool
    message: str
    decision: str
    validation_error: Optional[str] = None


@router.post("/chat/approve")
async def approve_execution(request: ApprovalRequest):
    """
    Deep Agent V4의 승인을 처리합니다.

    - approve: 승인, 실행 진행
    - edit: 피드백/수정으로 재처리
    - reject: 거부, 종료
    """
    print(f"[APPROVE V4] thread_id={request.thread_id}, decision={request.decision}")

    valid_decisions = ["approve", "edit", "reject"]
    if request.decision not in valid_decisions:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid decision: {request.decision}. Must be one of: {', '.join(valid_decisions)}"
        )

    # Validate edited SQL if provided
    if request.decision == "edit" and request.edited_sql:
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
        set_current_thread_id(request.thread_id)

        if request.thread_id not in _agent_cache:
            yield format_sse({
                "type": "error",
                "error": f"Session not found: {request.thread_id}",
            })
            return

        agent = _agent_cache[request.thread_id]
        adapter = SSEAdapter(thread_id=request.thread_id)
        run_config = get_run_config(request.thread_id)

        if request.decision == "reject":
            yield format_sse({
                "type": "rejected",
                "thread_id": request.thread_id,
                "message": "사용자가 거부했습니다.",
            })
            del _agent_cache[request.thread_id]
            delete_result_cache(request.thread_id)
            return

        try:
            resume_input = None
            if request.decision == "edit":
                if request.edited_sql:
                    resume_input = {"edited_sql": request.edited_sql}
                elif request.feedback:
                    resume_input = {"feedback": request.feedback}

            async for event in agent.astream(resume_input, run_config):
                sse_events = adapter.adapt_event(event)
                for sse_event in sse_events:
                    yield sse_event.to_sse()

                if adapter.is_interrupted:
                    interrupt_event = adapter.get_interrupt_event()
                    if interrupt_event:
                        yield interrupt_event.to_sse()
                    return

            # Get cached results
            cache = get_result_cache(request.thread_id)
            if cache:
                if cache.sql_result:
                    adapter.sql_result = cache.sql_result
                if cache.viz_result:
                    adapter.viz_result = cache.viz_result

            # Evaluate query result
            if adapter.sql_result:
                try:
                    eval_result = await evaluate_query_result(
                        user_query=adapter.sql_result.get("user_query", ""),
                        sql=adapter.sql_result.get("sql", ""),
                        result=adapter.sql_result,
                    )
                    adapter.llm_score = eval_result.get("score")
                    adapter.evaluation_feedback = eval_result.get("feedback")
                except Exception:
                    pass

            yield adapter.get_complete_event().to_sse()

        except Exception as e:
            print(f"[APPROVE V4] Error: {e}")
            yield adapter.get_error_event(str(e)).to_sse()

    return StreamingResponse(
        safe_stream_wrapper(resume_generator(), request.thread_id),
        media_type="text/event-stream",
    )


class SqlValidationRequest(BaseModel):
    """SQL 검증 요청 모델."""
    sql: str = Field(..., min_length=1)


@router.post("/chat/approve/validate")
async def validate_edited_sql(request: SqlValidationRequest):
    """수정된 SQL의 유효성을 검증합니다."""
    approval_handler = get_approval_handler()
    is_valid, error_msg = approval_handler.validate_sql(request.sql)
    return {"is_valid": is_valid, "error": error_msg}


# =============================================================================
# Session Management
# =============================================================================


@router.get("/chat/sessions/{thread_id}/status")
async def get_session_status(thread_id: str):
    """세션 상태 조회."""
    if thread_id not in _agent_cache:
        return {
            "thread_id": thread_id,
            "found": False,
            "status": "not_found",
        }
    return {
        "thread_id": thread_id,
        "found": True,
        "status": "active",
    }


@router.delete("/chat/sessions/{thread_id}")
async def delete_session(thread_id: str):
    """세션 삭제."""
    deleted_agent = False
    deleted_cache = False

    if thread_id in _agent_cache:
        del _agent_cache[thread_id]
        deleted_agent = True

    deleted_cache = delete_result_cache(thread_id)

    return {
        "thread_id": thread_id,
        "deleted": deleted_agent or deleted_cache,
        "deleted_agent": deleted_agent,
        "deleted_cache": deleted_cache,
    }
