"""Deep Chat API endpoints for Deep Agent V4.

LangChain Deep Agents Harness 기반 API 엔드포인트.
V3 API와 호환되는 SSE 이벤트 형식 유지.

Features:
- deepagents 패키지의 create_deep_agent() 사용
- 내장 write_todos 도구로 계획 수립
- task() 도구로 SubAgent 위임
- interrupt_on으로 HITL 처리
"""

import json
import logging
import traceback
from typing import Any, AsyncGenerator, Dict, List, Optional
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from langchain_core.messages import HumanMessage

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
from app.services.evaluation_service import evaluate_query_result

logger = logging.getLogger(__name__)


# =============================================================================
# API Router
# =============================================================================

router = APIRouter(prefix="/api/deep/v4", tags=["Deep Chat V4"])


# =============================================================================
# Request/Response Models (V3 Compatible)
# =============================================================================

class DeepChatV4Request(BaseModel):
    """Deep Chat V4 요청 모델."""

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
        default=False,
        description="계획 승인 필요 여부 (기본: 자동 실행)"
    )
    require_sql_approval: bool = Field(
        default=False,
        description="SQL 실행 승인 필요 여부 (기본: 자동 실행)"
    )
    verbose: bool = Field(
        default=True,
        description="상세 진행 로그 활성화 (디버깅용)"
    )


class ApproveV4Request(BaseModel):
    """V4 승인 요청 모델."""

    thread_id: str = Field(..., description="스레드 ID")
    decision: str = Field(
        ...,
        description="승인 결정: approve, edit, reject"
    )
    feedback: Optional[str] = Field(
        default=None,
        description="피드백 (edit/reject 시)"
    )
    edited_sql: Optional[str] = Field(
        default=None,
        description="수정된 SQL (SQL edit 시)"
    )


class DeepChatV4Response(BaseModel):
    """Deep Chat V4 응답 모델 (비스트리밍)."""

    thread_id: str
    response: str
    sql: Optional[str] = None
    result: Optional[Dict[str, Any]] = None
    visualization: Optional[Dict[str, Any]] = None
    todos: Optional[List[Dict[str, Any]]] = None
    success: bool = True
    execution_time_ms: int = 0


# =============================================================================
# Agent Cache
# =============================================================================

# Thread ID -> Agent instance
_agent_cache: Dict[str, Any] = {}


def get_or_create_agent(
    thread_id: str,
    config: DeepAgentV4Config,
) -> Any:
    """Get or create agent for thread.

    Args:
        thread_id: Thread ID
        config: Agent configuration

    Returns:
        Compiled agent graph
    """
    if thread_id not in _agent_cache:
        _agent_cache[thread_id] = create_deep_agent_v4(config)

    return _agent_cache[thread_id]


def get_run_config(thread_id: str) -> Dict[str, Any]:
    """Get run config for agent invocation.

    Args:
        thread_id: Thread ID

    Returns:
        LangGraph run config dict
    """
    return {
        "configurable": {
            "thread_id": thread_id,
        }
    }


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
        yield f"event: error\ndata: {json.dumps(error_event)}\n\n"
    except Exception as e:
        tb = traceback.format_exc()
        safe_tb = tb.encode('ascii', errors='replace').decode('ascii')
        logger.error(f"[DEEP CHAT V4 ERROR]\n{safe_tb}")

        error_event = {
            "type": "error",
            "error": sanitize_error_message(e),
            "thread_id": thread_id,
        }
        yield f"event: error\ndata: {json.dumps(error_event)}\n\n"


# =============================================================================
# Endpoints
# =============================================================================

@router.post("/chat")
async def deep_chat_v4(request: DeepChatV4Request):
    """
    Deep Agent V4 채팅 (SSE 스트리밍).

    deepagents Harness를 사용한 에이전트를 실행하고 SSE 스트리밍으로 결과를 반환합니다.

    SSE Event Types (V3 호환):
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

    logger.info(f"[DEEP CHAT V4] message={request.message[:50]}, thread_id={thread_id}")

    # Create config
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
        adapter = SSEAdapter(thread_id=thread_id, verbose=request.verbose)
        run_config = get_run_config(thread_id)

        # Send start event
        yield adapter.get_start_event().to_sse()

        # Send initial step_update to show progress immediately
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
                # Adapt deepagents events to SSE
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
                    logger.info(f"[DEEP CHAT V4] Using cached sql_result: {cache.sql_result.get('row_count', 0)} rows")
                if cache.viz_result:
                    adapter.viz_result = cache.viz_result
                    logger.info(f"[DEEP CHAT V4] Using cached viz_result: {cache.viz_result.get('chart_type', 'unknown')}")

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
                    logger.info(f"[DEEP CHAT V4] Evaluation score: {adapter.llm_score}")
                except Exception as eval_error:
                    logger.warning(f"[DEEP CHAT V4] Evaluation failed: {eval_error}")

            # Send complete event
            yield adapter.get_complete_event().to_sse()

        except Exception as e:
            logger.error(f"[DEEP CHAT V4] Error: {e}")
            yield adapter.get_error_event(str(e)).to_sse()

    return StreamingResponse(
        safe_stream_wrapper(stream_generator(), thread_id),
        media_type="text/event-stream",
    )


@router.post("/chat/approve")
async def approve_v4(request: ApproveV4Request):
    """
    V4 승인 처리 (계획 또는 SQL).

    계획 또는 SQL에 대한 사용자의 승인/수정/거부 결정을 처리합니다.

    Decisions:
    - approve: 승인, 실행 진행
    - edit: 피드백/수정으로 재처리
    - reject: 거부, 종료
    """
    logger.info(f"[APPROVE V4] thread_id={request.thread_id}, decision={request.decision}")

    valid_decisions = ["approve", "edit", "reject"]
    if request.decision not in valid_decisions:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid decision: {request.decision}. Must be one of: {', '.join(valid_decisions)}"
        )

    async def resume_generator():
        # Set thread context for result caching
        set_current_thread_id(request.thread_id)

        # Get cached agent
        if request.thread_id not in _agent_cache:
            yield format_sse({
                "type": "error",
                "error": f"Session not found: {request.thread_id}",
            })
            return

        agent = _agent_cache[request.thread_id]
        adapter = SSEAdapter(thread_id=request.thread_id, verbose=True)
        run_config = get_run_config(request.thread_id)

        if request.decision == "reject":
            yield format_sse({
                "type": "rejected",
                "thread_id": request.thread_id,
                "message": "사용자가 거부했습니다.",
            })
            # Clean up
            del _agent_cache[request.thread_id]
            delete_result_cache(request.thread_id)
            return

        try:
            # Resume with approval
            # For edit, we need to handle the feedback/edited_sql
            resume_input = None

            if request.decision == "edit":
                if request.edited_sql:
                    # SQL edit - pass edited SQL
                    resume_input = {"edited_sql": request.edited_sql}
                elif request.feedback:
                    # Plan edit - pass feedback for replan
                    resume_input = {"feedback": request.feedback}

            # Stream resumed agent events
            async for event in agent.astream(
                resume_input,  # None for approve, dict for edit
                run_config,
            ):
                sse_events = adapter.adapt_event(event)
                for sse_event in sse_events:
                    yield sse_event.to_sse()

                if adapter.is_interrupted:
                    interrupt_event = adapter.get_interrupt_event()
                    if interrupt_event:
                        yield interrupt_event.to_sse()
                    return

            # Get cached results from SubAgent tools
            cache = get_result_cache(request.thread_id)
            if cache:
                if cache.sql_result:
                    adapter.sql_result = cache.sql_result
                if cache.viz_result:
                    adapter.viz_result = cache.viz_result

            # Evaluate query result quality
            if adapter.sql_result:
                try:
                    # Get original message from agent state if available
                    original_message = adapter.sql_result.get("user_query", "")
                    eval_result = await evaluate_query_result(
                        user_query=original_message,
                        sql=adapter.sql_result.get("sql", ""),
                        result=adapter.sql_result,
                        target_id=None,  # target_id not available in resume
                        model_name=None,
                    )
                    adapter.llm_score = eval_result.get("score")
                    adapter.evaluation_feedback = eval_result.get("feedback")
                    logger.info(f"[APPROVE V4] Evaluation score: {adapter.llm_score}")
                except Exception as eval_error:
                    logger.warning(f"[APPROVE V4] Evaluation failed: {eval_error}")

            yield adapter.get_complete_event().to_sse()

        except Exception as e:
            logger.error(f"[APPROVE V4] Error: {e}")
            yield adapter.get_error_event(str(e)).to_sse()

    return StreamingResponse(
        safe_stream_wrapper(resume_generator(), request.thread_id),
        media_type="text/event-stream",
    )


@router.post("/chat/approve-plan")
async def approve_plan_v4(request: ApproveV4Request):
    """
    계획 승인 (V3 호환 엔드포인트).

    V3 API와 동일한 인터페이스를 제공합니다.
    내부적으로 /chat/approve를 호출합니다.
    """
    return await approve_v4(request)


@router.post("/chat/approve-sql")
async def approve_sql_v4(request: ApproveV4Request):
    """
    SQL 승인 (V3 호환 엔드포인트).

    V3 API와 동일한 인터페이스를 제공합니다.
    내부적으로 /chat/approve를 호출합니다.
    """
    # Validate SQL if editing
    if request.decision == "edit" and request.edited_sql:
        from app.agents.deep.handlers.approval import get_approval_handler
        approval_handler = get_approval_handler()
        is_valid, error_msg = approval_handler.validate_sql(request.edited_sql)
        if not is_valid:
            return {
                "success": False,
                "message": "SQL 검증 실패",
                "decision": request.decision,
                "validation_error": error_msg,
            }

    return await approve_v4(request)


# =============================================================================
# Status Endpoints
# =============================================================================

@router.get("/chat/sessions/{thread_id}/status")
async def get_session_status_v4(thread_id: str):
    """
    세션 상태 조회.

    현재 세션의 상태를 반환합니다.
    """
    if thread_id not in _agent_cache:
        return {
            "thread_id": thread_id,
            "found": False,
            "status": "not_found",
            "version": "v4",
        }

    return {
        "thread_id": thread_id,
        "found": True,
        "status": "active",
        "version": "v4",
    }


@router.delete("/chat/sessions/{thread_id}")
async def delete_session_v4(thread_id: str):
    """
    세션 삭제.

    에이전트 캐시와 결과 캐시에서 세션을 제거합니다.
    """
    deleted_agent = False
    deleted_cache = False

    if thread_id in _agent_cache:
        del _agent_cache[thread_id]
        deleted_agent = True

    deleted_cache = delete_result_cache(thread_id)

    if deleted_agent or deleted_cache:
        return {
            "thread_id": thread_id,
            "deleted": True,
            "deleted_agent": deleted_agent,
            "deleted_cache": deleted_cache,
        }

    return {
        "thread_id": thread_id,
        "deleted": False,
        "message": "Session not found",
    }


# =============================================================================
# Health Check
# =============================================================================

@router.get("/health")
async def health_check_v4():
    """
    V4 API 상태 확인.
    """
    return {
        "status": "ok",
        "version": "v4",
        "harness": "deepagents",
        "active_sessions": len(_agent_cache),
    }
