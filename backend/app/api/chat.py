"""Chat API endpoints."""

import json
import sys
import io
import traceback
from contextlib import contextmanager
from typing import Any, AsyncGenerator, Dict, List, Optional
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.agents.graph import run_sql_agent, run_sql_agent_stream
from app.agents.react import run_react_agent
from app.agents.deep import (
    run_deep_agent,
    run_deep_agent_stream,
    resume_deep_agent,
    # V2: Todo-Driven Agent
    run_deep_agent_v2,
    run_deep_agent_v2_stream,
    resume_deep_agent_v2,
    ApprovalDecision,
)
from app.agents.deep.config import ApprovalResponse
from app.agents.deep.handlers.approval import get_approval_handler
from app.services.conversation import get_conversation_store


class SafeOutputStream:
    """Windows cp949 인코딩 에러를 방지하는 출력 스트림 래퍼."""

    def __init__(self, stream):
        self._stream = stream

    def write(self, text):
        try:
            self._stream.write(text)
        except UnicodeEncodeError:
            # 인코딩 실패 시 ASCII로 변환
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
    """
    에러 메시지를 ASCII-safe하게 변환합니다.
    cp949 인코딩 문제를 방지하기 위해 이모지 등 특수문자를 제거합니다.
    """
    try:
        error_str = str(error)
        # ASCII로 인코딩 가능한 문자만 유지
        return error_str.encode('ascii', errors='replace').decode('ascii')
    except Exception:
        return "An error occurred during query processing"


async def safe_stream_wrapper(
    generator: AsyncGenerator[str, None],
    session_id: str
) -> AsyncGenerator[str, None]:
    """
    스트리밍 제너레이터를 래핑하여 에러 핸들링과 인코딩 안전성을 제공합니다.

    Windows cp949 인코딩 에러를 방지하고, 예외 발생 시 SSE 에러 이벤트를 반환합니다.
    """
    try:
        with safe_output():
            async for event in generator:
                yield event
    except UnicodeEncodeError as e:
        # 인코딩 에러 발생 시 SSE 에러 이벤트 반환
        error_event = {
            "type": "error",
            "error": f"Encoding error: {sanitize_error_message(e)}",
            "session_id": session_id,
        }
        yield f"data: {json.dumps(error_event)}\n\n"
    except Exception as e:
        # 기타 예외 발생 시 SSE 에러 이벤트 반환
        tb = traceback.format_exc()
        safe_tb = tb.encode('ascii', errors='replace').decode('ascii')
        print(f"[ERROR] Exception in stream:\n{safe_tb}")

        error_event = {
            "type": "error",
            "error": sanitize_error_message(e),
            "session_id": session_id,
        }
        yield f"data: {json.dumps(error_event)}\n\n"


router = APIRouter()


class ChatRequest(BaseModel):
    """Chat request model."""

    message: str = Field(..., min_length=1, max_length=2000)
    session_id: Optional[str] = Field(default=None)
    stream: bool = Field(default=True)
    model: Optional[str] = Field(
        default=None,
        description="LLM model to use. Options: gpt-4o-mini (default), gpt-4o, o1-mini"
    )
    target_id: Optional[str] = Field(
        default=None,
        description="Target database ID. If not provided, uses the default target."
    )
    use_react: bool = Field(
        default=False,
        description="Use ReAct agent instead of LangGraph pipeline. "
                    "ReAct provides more flexible reasoning with Thought/Action/Observation loop."
    )
    use_deep: bool = Field(
        default=False,
        description="Use Deep agent with human-in-the-loop approval. "
                    "SQL queries require user approval before execution."
    )
    use_deep_v2: bool = Field(
        default=False,
        description="Use Deep Agent V2 (Todo-Driven) with real-time progress tracking. "
                    "Creates a todo list and shows step-by-step execution progress."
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
    query_history_id: Optional[str] = None
    execution_log_id: Optional[str] = None
    # V2: Todo-Driven Agent
    todos: Optional[List[Dict[str, Any]]] = None
    task_summary: Optional[str] = None


@router.post("/chat")
async def chat(request: ChatRequest):
    """
    Process a chat message and generate SQL query.

    If stream=True, returns Server-Sent Events stream.
    If stream=False, returns complete response.
    If use_react=True, uses ReAct agent with Thought/Action/Observation loop.
    """
    session_id = request.session_id or str(uuid4())

    # Debug: 요청 플래그 확인
    print(f"[CHAT API] use_react={request.use_react}, use_deep={request.use_deep}, use_deep_v2={request.use_deep_v2}, stream={request.stream}, model={request.model}")

    # ==========================================================================
    # Deep Agent V2 Mode (Todo-Driven)
    # ==========================================================================
    if request.use_deep_v2:
        if request.stream:
            # Deep Agent V2 스트리밍 모드
            async def deep_v2_stream_generator():
                async for event in run_deep_agent_v2_stream(
                    user_query=request.message,
                    session_id=session_id,
                    llm_model=request.model,
                    target_id=request.target_id,
                ):
                    yield event  # 이미 SSE 형식

            return StreamingResponse(
                safe_stream_wrapper(deep_v2_stream_generator(), session_id),
                media_type="text/event-stream",
            )
        else:
            # Deep Agent V2 비스트리밍 모드
            try:
                with safe_output():
                    result = await run_deep_agent_v2(
                        user_query=request.message,
                        session_id=session_id,
                        llm_model=request.model,
                        target_id=request.target_id,
                    )

                # approval_request인 경우 특별 처리
                if result.get("type") == "approval_request":
                    return result

                return ChatResponseModel(
                    session_id=session_id,
                    response=result.get("response", ""),
                    sql=result.get("sql"),
                    result=result.get("result"),
                    visualization=result.get("visualization"),
                    evaluation=None,
                    execution_time_ms=result.get("execution_time_ms", 0),
                    success=result.get("success", False),
                    todos=result.get("todos"),
                    task_summary=result.get("task_summary"),
                )
            except Exception as e:
                tb = traceback.format_exc()
                safe_tb = tb.encode('ascii', errors='replace').decode('ascii')
                print(f"[ERROR] Exception in Deep Agent V2 chat endpoint:\n{safe_tb}")
                raise HTTPException(status_code=500, detail=sanitize_error_message(e))

    # ==========================================================================
    # Deep Agent Mode (Human-in-the-Loop) - Legacy
    # ==========================================================================
    if request.use_deep:
        if request.stream:
            # Deep Agent 스트리밍 모드
            async def deep_stream_generator():
                async for event in run_deep_agent_stream(
                    user_query=request.message,
                    session_id=session_id,
                    llm_model=request.model,
                    target_id=request.target_id,
                ):
                    yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

            return StreamingResponse(
                safe_stream_wrapper(deep_stream_generator(), session_id),
                media_type="text/event-stream",
            )
        else:
            # Deep Agent 비스트리밍 모드
            try:
                with safe_output():
                    result = await run_deep_agent(
                        user_query=request.message,
                        session_id=session_id,
                        llm_model=request.model,
                        target_id=request.target_id,
                    )

                # approval_request인 경우 특별 처리
                if result.get("type") == "approval_request":
                    return result

                return ChatResponseModel(
                    session_id=session_id,
                    response=result.get("response", ""),
                    sql=result.get("sql"),
                    result=result.get("result"),
                    visualization=result.get("visualization"),
                    evaluation=result.get("evaluation"),
                    execution_time_ms=result.get("execution_time_ms", 0),
                    success=result.get("success", False),
                )
            except Exception as e:
                tb = traceback.format_exc()
                safe_tb = tb.encode('ascii', errors='replace').decode('ascii')
                print(f"[ERROR] Exception in Deep Agent chat endpoint:\n{safe_tb}")
                raise HTTPException(status_code=500, detail=sanitize_error_message(e))

    # ==========================================================================
    # ReAct Agent Mode
    # ==========================================================================
    if request.use_react:
        if request.stream:
            # ReAct 스트리밍 모드
            stream_generator = await run_react_agent(
                user_query=request.message,
                session_id=session_id,
                llm_model=request.model,
                target_id=request.target_id,
                stream=True,
            )
            return StreamingResponse(
                safe_stream_wrapper(stream_generator, session_id),
                media_type="text/event-stream",
            )
        else:
            # ReAct 비스트리밍 모드
            try:
                with safe_output():
                    result = await run_react_agent(
                        user_query=request.message,
                        session_id=session_id,
                        llm_model=request.model,
                        target_id=request.target_id,
                        stream=False,
                    )
                return ChatResponseModel(
                    session_id=session_id,
                    response=result.get("output", ""),
                    sql=result.get("sql"),
                    result={"data": result.get("data"), "columns": result.get("columns"), "row_count": result.get("row_count", 0)} if result.get("data") else None,
                    visualization={"type": result.get("chart_type"), "config": result.get("chart_config")} if result.get("chart_type") else None,
                    evaluation=None,  # ReAct doesn't have separate evaluation
                    execution_time_ms=0,  # TODO: Add timing to ReAct agent
                    success=result.get("success", False),
                    query_history_id=None,  # TODO: Integrate with feedback service
                    execution_log_id=result.get("execution_log", {}).get("execution_id"),
                )
            except Exception as e:
                tb = traceback.format_exc()
                safe_tb = tb.encode('ascii', errors='replace').decode('ascii')
                print(f"[ERROR] Exception in ReAct chat endpoint:\n{safe_tb}")
                raise HTTPException(status_code=500, detail=sanitize_error_message(e))

    # ==========================================================================
    # LangGraph Pipeline Mode (Default)
    # ==========================================================================
    if request.stream:
        # 스트리밍 제너레이터를 safe_stream_wrapper로 래핑하여
        # 인코딩 에러와 예외를 안전하게 처리합니다.
        stream_generator = run_sql_agent_stream(
            user_query=request.message,
            session_id=session_id,
            llm_model=request.model,
            target_id=request.target_id,
        )
        return StreamingResponse(
            safe_stream_wrapper(stream_generator, session_id),
            media_type="text/event-stream",
        )
    else:
        try:
            # safe_output으로 stdout/stderr 래핑하여 인코딩 에러 방지
            with safe_output():
                result = await run_sql_agent(
                    user_query=request.message,
                    session_id=session_id,
                    llm_model=request.model,
                    target_id=request.target_id,
                )
            return ChatResponseModel(
                session_id=session_id,
                response=result.get("response", ""),
                sql=result.get("sql"),
                result=result.get("result"),
                visualization=result.get("visualization"),
                evaluation=result.get("evaluation"),
                execution_time_ms=result.get("execution_time_ms", 0),
                success=result.get("success", False),
                query_history_id=result.get("query_history_id"),
                execution_log_id=result.get("execution_log_id"),
            )
        except Exception as e:
            # 디버깅을 위해 전체 스택 트레이스 출력
            tb = traceback.format_exc()
            # ASCII-safe하게 변환하여 출력
            safe_tb = tb.encode('ascii', errors='replace').decode('ascii')
            print(f"[ERROR] Exception in chat endpoint:\n{safe_tb}")
            raise HTTPException(status_code=500, detail=sanitize_error_message(e))


@router.get("/chat/history/{session_id}")
async def get_chat_history(session_id: str):
    """Get chat history for a session."""
    # TODO: Implement chat history retrieval
    return {"session_id": session_id, "messages": []}


# ============================================================================
# Intent Stack API Endpoints
# ============================================================================


class IntentStackResponse(BaseModel):
    """Intent Stack response model."""

    session_id: str
    intent_stack: Dict[str, Any]
    summary: str
    intent_count: int
    # Phase 2: 대화 상태 및 유사도
    conversation_state: Dict[str, Any] = {}
    query_similarity: float = 1.0


class IntentStackResetResponse(BaseModel):
    """Intent Stack reset response model."""

    session_id: str
    success: bool
    message: str


@router.get("/chat/sessions/{session_id}/intent-stack", response_model=IntentStackResponse)
async def get_intent_stack(session_id: str):
    """
    Get the current Intent Stack for a session.

    Returns the accumulated modification intents for the conversation.
    This allows the frontend to display what intents are being tracked.
    """
    store = get_conversation_store()
    history = await store.get_or_create(session_id)

    intent_stack = history.get_intent_stack()
    summary = history.get_intent_stack_summary()
    intent_count = len(intent_stack.get("intents", [])) if intent_stack else 0

    # Phase 2: 대화 상태 및 유사도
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
    """
    Reset (clear) the Intent Stack for a session.

    This is used when the user wants to start a fresh conversation
    without any accumulated modification intents.
    """
    store = get_conversation_store()
    history = await store.get_or_create(session_id)

    # Clear the intent stack
    history.clear_intent_stack()

    return IntentStackResetResponse(
        session_id=session_id,
        success=True,
        message="Intent stack cleared successfully. 대화 맥락이 초기화되었습니다.",
    )


# ============================================================================
# Deep Agent Approval API Endpoints
# ============================================================================


class ApprovalRequest(BaseModel):
    """SQL 실행 승인 요청 모델."""

    thread_id: str = Field(..., description="Deep Agent 스레드 ID")
    decision: str = Field(
        ...,
        description="승인 결정: approve (승인), edit (수정), reject (거부)"
    )
    edited_sql: Optional[str] = Field(
        default=None,
        description="수정된 SQL (decision='edit'인 경우 필수)"
    )
    feedback: Optional[str] = Field(
        default=None,
        description="사용자 피드백 (선택)"
    )
    save_to_whitelist: bool = Field(
        default=False,
        description="승인된 SQL 패턴을 화이트리스트에 저장할지 여부"
    )


class ApprovalResponseModel(BaseModel):
    """승인 응답 모델."""

    success: bool
    message: str
    decision: str
    validation_error: Optional[str] = None


@router.post("/chat/approve")
async def approve_sql_execution(request: ApprovalRequest):
    """
    Deep Agent의 SQL 실행을 승인/수정/거부합니다.

    Deep Agent가 SQL 쿼리 실행 전 interrupt 상태일 때,
    사용자의 결정에 따라 에이전트를 재개합니다.

    - approve: 원본 SQL 그대로 실행
    - edit: 수정된 SQL로 교체 후 실행
    - reject: SQL 실행 거부, 대안 제시

    Returns:
        SSE 스트림으로 실행 결과 반환
    """
    print(f"[APPROVE API] thread_id={request.thread_id}, decision={request.decision}")

    # 결정 타입 변환
    try:
        decision = ApprovalDecision(request.decision)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid decision: {request.decision}. Must be one of: approve, edit, reject"
        )

    # 승인 핸들러에서 검증
    approval_handler = get_approval_handler()

    # edit인 경우 SQL 검증
    if decision == ApprovalDecision.EDIT:
        if not request.edited_sql:
            raise HTTPException(
                status_code=400,
                detail="edited_sql is required when decision is 'edit'"
            )

        is_valid, error_msg = approval_handler.validate_sql(request.edited_sql)
        if not is_valid:
            return ApprovalResponseModel(
                success=False,
                message="SQL 검증 실패",
                decision=request.decision,
                validation_error=error_msg,
            )

    # 승인 응답 생성
    approval_response = ApprovalResponse(
        decision=decision,
        edited_sql=request.edited_sql,
        feedback=request.feedback,
    )

    # 스트리밍 응답으로 Deep Agent 재개
    async def resume_stream_generator():
        async for event in resume_deep_agent(
            thread_id=request.thread_id,
            approval=approval_response,
        ):
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        safe_stream_wrapper(resume_stream_generator(), request.thread_id),
        media_type="text/event-stream",
    )


class SqlValidationRequest(BaseModel):
    """SQL 검증 요청 모델."""
    sql: str = Field(..., min_length=1)


@router.post("/chat/approve/validate")
async def validate_edited_sql(request: SqlValidationRequest):
    """
    수정된 SQL의 유효성을 검증합니다.

    에디터에서 실시간으로 SQL 검증에 사용됩니다.

    Returns:
        {is_valid: bool, error: str | null}
    """
    approval_handler = get_approval_handler()
    is_valid, error_msg = approval_handler.validate_sql(request.sql)

    return {
        "is_valid": is_valid,
        "error": error_msg,
    }


@router.post("/chat/approve/v2")
async def approve_sql_execution_v2(request: ApprovalRequest):
    """
    Deep Agent V2의 SQL 실행을 승인/수정/거부합니다.

    Deep Agent V2가 SQL 쿼리 실행 전 interrupt 상태일 때,
    사용자의 결정에 따라 에이전트를 재개합니다.

    Returns:
        SSE 스트림으로 실행 결과 반환
    """
    print(f"[APPROVE V2 API] thread_id={request.thread_id}, decision={request.decision}")

    # 결정 타입 변환
    try:
        decision = ApprovalDecision(request.decision)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid decision: {request.decision}. Must be one of: approve, edit, reject"
        )

    # edit인 경우 SQL 검증
    if decision == ApprovalDecision.EDIT:
        if not request.edited_sql:
            raise HTTPException(
                status_code=400,
                detail="edited_sql is required when decision is 'edit'"
            )

        approval_handler = get_approval_handler()
        is_valid, error_msg = approval_handler.validate_sql(request.edited_sql)
        if not is_valid:
            return ApprovalResponseModel(
                success=False,
                message="SQL 검증 실패",
                decision=request.decision,
                validation_error=error_msg,
            )

    # 승인 응답 생성
    approval_response = ApprovalResponse(
        decision=decision,
        edited_sql=request.edited_sql,
        feedback=request.feedback,
    )

    # 스트리밍 응답으로 Deep Agent V2 재개
    async def resume_v2_stream_generator():
        async for event in resume_deep_agent_v2(
            thread_id=request.thread_id,
            approval=approval_response,
        ):
            yield event  # 이미 SSE 형식

    return StreamingResponse(
        safe_stream_wrapper(resume_v2_stream_generator(), request.thread_id),
        media_type="text/event-stream",
    )


# ============================================================================
# Deep Agent TodoList API Endpoints
# ============================================================================


class TodoResponse(BaseModel):
    """Todo 응답 모델."""

    session_id: str
    todos: List[Dict[str, Any]]
    current_plan: str
    progress: Dict[str, Any]


class TodoUpdateRequest(BaseModel):
    """Todo 업데이트 요청 모델."""

    todo_id: str = Field(..., description="업데이트할 Todo ID")
    status: str = Field(
        ...,
        description="새 상태: pending, in_progress, completed, blocked"
    )
    metadata: Optional[Dict[str, Any]] = Field(default=None)


@router.get("/chat/sessions/{session_id}/todos", response_model=TodoResponse)
async def get_session_todos(session_id: str):
    """
    세션의 현재 Todo 목록을 조회합니다.

    Deep Agent가 생성한 작업 계획과 진행 상황을 반환합니다.
    """
    from app.agents.deep.tools.todo_tools import get_todo_state

    todo_state = get_todo_state()

    # 진행 상황 계산
    todos = [t.to_dict() for t in todo_state.todos]
    total = len(todos)
    completed = sum(1 for t in todos if t.get("status") == "completed")
    in_progress = sum(1 for t in todos if t.get("status") == "in_progress")

    return TodoResponse(
        session_id=session_id,
        todos=todos,
        current_plan=todo_state.current_plan,
        progress={
            "total": total,
            "completed": completed,
            "in_progress": in_progress,
            "pending": total - completed - in_progress,
            "progress_percent": (completed * 100 // total) if total > 0 else 0,
        },
    )


@router.post("/chat/sessions/{session_id}/todos/{todo_id}", response_model=TodoResponse)
async def update_session_todo(session_id: str, todo_id: str, request: TodoUpdateRequest):
    """
    특정 Todo의 상태를 업데이트합니다.
    """
    from app.agents.deep.tools.todo_tools import get_todo_state
    from app.agents.deep.state import TodoStatus
    from datetime import datetime

    todo_state = get_todo_state()

    # 작업 찾기
    target_todo = None
    for todo in todo_state.todos:
        if todo.id == todo_id:
            target_todo = todo
            break

    if target_todo is None:
        raise HTTPException(status_code=404, detail=f"Todo not found: {todo_id}")

    # 상태 업데이트
    try:
        new_status = TodoStatus(request.status)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid status: {request.status}. Must be one of: pending, in_progress, completed, blocked"
        )

    target_todo.status = new_status
    if new_status == TodoStatus.COMPLETED:
        target_todo.completed_at = datetime.utcnow()

    if request.metadata:
        target_todo.metadata.update(request.metadata)

    # 응답 생성
    todos = [t.to_dict() for t in todo_state.todos]
    total = len(todos)
    completed = sum(1 for t in todos if t.get("status") == "completed")
    in_progress = sum(1 for t in todos if t.get("status") == "in_progress")

    return TodoResponse(
        session_id=session_id,
        todos=todos,
        current_plan=todo_state.current_plan,
        progress={
            "total": total,
            "completed": completed,
            "in_progress": in_progress,
            "pending": total - completed - in_progress,
            "progress_percent": (completed * 100 // total) if total > 0 else 0,
        },
    )


# ============================================================================
# Deep Agent Export API Endpoints
# ============================================================================


class ExportResponse(BaseModel):
    """Export 응답 모델."""

    session_id: str
    exports: List[Dict[str, Any]]
    total_count: int
    total_size_bytes: int


@router.get("/chat/sessions/{session_id}/exports", response_model=ExportResponse)
async def get_session_exports(session_id: str, format_filter: Optional[str] = None):
    """
    세션에서 내보낸 파일 목록을 조회합니다.

    Deep Agent가 export_result 도구로 생성한 파일들의 메타데이터를 반환합니다.
    """
    from app.agents.deep.tools.filesystem_tools import get_filesystem_state

    fs_state = get_filesystem_state()

    # 필터링
    exports = fs_state.exported_files
    if format_filter:
        exports = [f for f in exports if f.format == format_filter.lower()]

    exports_data = [f.to_dict() for f in exports]
    total_size = sum(f.size_bytes for f in exports)

    return ExportResponse(
        session_id=session_id,
        exports=exports_data,
        total_count=len(exports_data),
        total_size_bytes=total_size,
    )


@router.get("/chat/sessions/{session_id}/exports/{filename}")
async def download_export(session_id: str, filename: str):
    """
    내보낸 파일을 다운로드합니다.
    """
    from fastapi.responses import FileResponse
    from app.agents.deep.tools.filesystem_tools import get_filesystem_state
    import os

    fs_state = get_filesystem_state()

    # 파일 찾기
    target_export = None
    for export in fs_state.exported_files:
        if export.filename == filename:
            target_export = export
            break

    if target_export is None:
        raise HTTPException(status_code=404, detail=f"Export file not found: {filename}")

    # 파일 존재 확인
    if not os.path.exists(target_export.path):
        raise HTTPException(status_code=404, detail=f"File not found on disk: {target_export.path}")

    # 파일 반환
    return FileResponse(
        path=target_export.path,
        filename=target_export.filename,
        media_type="application/octet-stream",
    )
