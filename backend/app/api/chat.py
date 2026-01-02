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
    print(f"[CHAT API] use_react={request.use_react}, stream={request.stream}, model={request.model}")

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
