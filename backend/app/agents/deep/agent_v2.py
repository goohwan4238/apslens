"""
Deep Agent V2: Todo-Driven SQL Analysis Agent.
==============================================

TodoList 기반으로 작업을 계획하고 실행하는 새로운 Deep Agent입니다.

주요 기능:
- LLM이 사용자 질문을 분석하여 작업 계획(TodoList) 생성
- 각 Todo를 순차적으로 실행하며 SSE로 진행 상황 전송
- Human-in-the-Loop: SQL 실행 전 승인 요청 (선택적)
- 모든 결과를 종합하여 최종 응답 생성

사용법:
>>> async for event in run_deep_agent_v2_stream("RTF 90% 이하 제품 조회"):
...     print(event)
"""

import json
import logging
import uuid
from typing import Any, AsyncGenerator, Dict, List, Optional

from app.agents.deep.nodes.planning import plan_tasks_node
from app.agents.deep.nodes.executor import execute_task_node
from app.agents.deep.nodes.synthesize import synthesize_results_node
from app.agents.deep.state import (
    DeepSQLAgentState,
    TodoStatus,
    create_deep_initial_state,
)
from app.agents.deep.config import (
    ApprovalDecision,
    ApprovalResponse,
    DeepAgentConfig,
    DEFAULT_CONFIG,
)
from app.agents.deep.middleware import (
    SQLSafetyMiddleware,
    get_sql_safety_middleware,
)
from app.services.conversation import (
    ConversationTurn,
    get_conversation_store,
    create_result_summary,
)

logger = logging.getLogger(__name__)


# ============================================================================
# SSE Event Types
# ============================================================================

class EventType:
    """SSE 이벤트 타입"""
    START = "start"
    TODO_UPDATE = "todo_update"
    STEP_UPDATE = "step_update"
    APPROVAL_REQUEST = "approval_request"
    COMPLETE = "complete"
    ERROR = "error"


def _format_sse(data: Dict[str, Any]) -> str:
    """SSE 형식으로 데이터 포맷"""
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


# ============================================================================
# Todo-Driven Agent Runner
# ============================================================================


async def run_deep_agent_v2(
    user_query: str,
    session_id: Optional[str] = None,
    llm_model: Optional[str] = None,
    target_id: Optional[str] = None,
    config: Optional[DeepAgentConfig] = None,
) -> Dict[str, Any]:
    """
    Deep Agent V2를 실행합니다 (non-streaming).

    Args:
        user_query: 사용자 질문
        session_id: 세션 ID
        llm_model: LLM 모델명
        target_id: 대상 DB ID
        config: Agent 설정

    Returns:
        실행 결과
    """
    if config is None:
        config = DEFAULT_CONFIG

    # 초기 상태 생성
    state = create_deep_initial_state(
        user_query=user_query,
        session_id=session_id,
        llm_model=llm_model,
        target_id=target_id,
    )

    try:
        # 1. 작업 계획 생성
        plan_updates = await plan_tasks_node(state)
        state.update(plan_updates)

        # 2. 각 Todo 실행
        while state.get("current_todo_index", 0) < len(state.get("todos", [])):
            # HITL 체크 (sql_query 전에 승인 필요)
            current_todo = state["todos"][state["current_todo_index"]]
            tool_name = current_todo.get("metadata", {}).get("tool", "")

            if config.require_approval and tool_name == "sql_query":
                # 승인 필요 - approval_request 반환
                return _create_approval_request_v2(state)

            # Todo 실행
            exec_updates = await execute_task_node(state)
            state.update(exec_updates)

        # 3. 결과 종합
        synth_updates = await synthesize_results_node(state)
        state.update(synth_updates)

        # 4. 대화 히스토리 저장
        if session_id:
            await _save_conversation(session_id, user_query, state)

        return _format_final_result(state)

    except Exception as e:
        logger.error(f"Deep agent v2 error: {e}", exc_info=True)
        return {
            "success": False,
            "error": str(e),
            "response": f"오류가 발생했습니다: {e}",
        }


async def run_deep_agent_v2_stream(
    user_query: str,
    session_id: Optional[str] = None,
    llm_model: Optional[str] = None,
    target_id: Optional[str] = None,
    config: Optional[DeepAgentConfig] = None,
) -> AsyncGenerator[str, None]:
    """
    Deep Agent V2를 스트리밍 모드로 실행합니다.

    Args:
        user_query: 사용자 질문
        session_id: 세션 ID
        llm_model: LLM 모델명
        target_id: 대상 DB ID
        config: Agent 설정

    Yields:
        SSE 형식의 이벤트
    """
    if config is None:
        config = DEFAULT_CONFIG

    execution_id = str(uuid.uuid4())[:8]
    thread_id = session_id or str(uuid.uuid4())

    # 초기 상태 생성
    state = create_deep_initial_state(
        user_query=user_query,
        session_id=session_id,
        llm_model=llm_model,
        target_id=target_id,
    )
    state["execution_id"] = execution_id
    state["thread_id"] = thread_id

    # 대화 컨텍스트 로드
    if session_id:
        try:
            store = get_conversation_store()
            history = await store.get(session_id)
            if history:
                from app.services.conversation import format_conversation_context
                state["conversation_context"] = format_conversation_context(history)
        except Exception as e:
            logger.warning(f"Failed to load conversation context: {e}")

    # Start 이벤트
    yield _format_sse({
        "type": EventType.START,
        "data": {
            "execution_id": execution_id,
            "query": user_query,
            "session_id": session_id,
        }
    })

    try:
        # 1. 작업 계획 생성
        yield _format_sse({
            "type": EventType.STEP_UPDATE,
            "data": {
                "node": "plan_tasks",
                "status": "running",
                "message": "작업 계획을 수립하고 있습니다...",
            }
        })

        plan_updates = await plan_tasks_node(state)
        state.update(plan_updates)

        # Plan 완료 및 Todo 리스트 전송
        yield _format_sse({
            "type": EventType.STEP_UPDATE,
            "data": {
                "node": "plan_tasks",
                "status": "completed",
                "message": f"{len(state.get('todos', []))}개 작업이 계획되었습니다",
            }
        })

        yield _format_sse({
            "type": EventType.TODO_UPDATE,
            "data": {
                "todos": state.get("todos", []),
                "current_plan": state.get("current_plan", ""),
            }
        })

        # 2. 각 Todo 실행
        while state.get("current_todo_index", 0) < len(state.get("todos", [])):
            current_index = state["current_todo_index"]
            current_todo = state["todos"][current_index]
            tool_name = current_todo.get("metadata", {}).get("tool", "")
            todo_id = current_todo.get("id", f"todo_{current_index}")

            # Todo 시작 이벤트
            yield _format_sse({
                "type": EventType.TODO_UPDATE,
                "data": {
                    "todo_id": todo_id,
                    "status": TodoStatus.IN_PROGRESS.value,
                    "tool": tool_name,
                    "message": f"실행 중: {current_todo.get('content', '')}",
                }
            })

            # HITL 체크 (sql_query 전에 승인 필요)
            if config.require_approval and tool_name == "sql_query":
                # sql_query 전에 먼저 glossary 결과로 SQL 생성 시뮬레이션이 필요
                # 실제로는 executor가 SQL을 생성하므로, 여기서 interrupt
                approval_event = _create_approval_request_v2(state, thread_id)
                yield _format_sse(approval_event)

                # 상태 저장 후 반환 (클라이언트가 resume 호출해야 함)
                _pending_states[thread_id] = state
                return

            # Todo 실행
            exec_updates = await execute_task_node(state)
            state.update(exec_updates)

            # Todo 완료 이벤트
            yield _format_sse({
                "type": EventType.TODO_UPDATE,
                "data": {
                    "todo_id": todo_id,
                    "status": TodoStatus.COMPLETED.value,
                    "tool": tool_name,
                    "message": f"완료: {current_todo.get('content', '')}",
                    "result_preview": _get_result_preview(state, tool_name),
                }
            })

            # 전체 Todo 리스트 업데이트
            yield _format_sse({
                "type": EventType.TODO_UPDATE,
                "data": {
                    "todos": state.get("todos", []),
                }
            })

        # 3. 결과 종합
        yield _format_sse({
            "type": EventType.STEP_UPDATE,
            "data": {
                "node": "synthesize",
                "status": "running",
                "message": "결과를 종합하고 있습니다...",
            }
        })

        synth_updates = await synthesize_results_node(state)
        state.update(synth_updates)

        yield _format_sse({
            "type": EventType.STEP_UPDATE,
            "data": {
                "node": "synthesize",
                "status": "completed",
                "message": "응답이 생성되었습니다",
            }
        })

        # 4. 대화 히스토리 저장
        if session_id:
            await _save_conversation(session_id, user_query, state)

        # Complete 이벤트
        yield _format_sse({
            "type": EventType.COMPLETE,
            "data": _format_final_result(state),
        })

    except Exception as e:
        logger.error(f"Deep agent v2 stream error: {e}", exc_info=True)
        yield _format_sse({
            "type": EventType.ERROR,
            "data": {"error": str(e)},
        })


# 승인 대기 중인 상태 저장 (메모리 - 실제 운영에서는 Redis 등 사용)
_pending_states: Dict[str, Dict[str, Any]] = {}


async def resume_deep_agent_v2(
    thread_id: str,
    approval: ApprovalResponse,
    config: Optional[DeepAgentConfig] = None,
) -> AsyncGenerator[str, None]:
    """
    승인 후 Deep Agent V2를 재개합니다.

    Args:
        thread_id: 스레드 ID
        approval: 사용자 승인 응답
        config: Agent 설정

    Yields:
        SSE 형식의 이벤트
    """
    if config is None:
        config = DEFAULT_CONFIG

    # 저장된 상태 복원
    if thread_id not in _pending_states:
        yield _format_sse({
            "type": EventType.ERROR,
            "data": {"error": "세션을 찾을 수 없습니다. 처음부터 다시 시도해주세요."},
        })
        return

    state = _pending_states.pop(thread_id)

    try:
        if approval.decision == ApprovalDecision.REJECT:
            yield _format_sse({
                "type": EventType.COMPLETE,
                "data": {
                    "success": False,
                    "response": "사용자가 쿼리 실행을 거부했습니다.",
                    "reason": approval.feedback,
                },
            })
            return

        if approval.decision == ApprovalDecision.EDIT and approval.edited_sql:
            # 수정된 SQL로 업데이트 (sql_query 실행 시 적용)
            state["edited_sql"] = approval.edited_sql

        # 나머지 Todo 실행 계속
        while state.get("current_todo_index", 0) < len(state.get("todos", [])):
            current_index = state["current_todo_index"]
            current_todo = state["todos"][current_index]
            tool_name = current_todo.get("metadata", {}).get("tool", "")
            todo_id = current_todo.get("id", f"todo_{current_index}")

            yield _format_sse({
                "type": EventType.TODO_UPDATE,
                "data": {
                    "todo_id": todo_id,
                    "status": TodoStatus.IN_PROGRESS.value,
                    "tool": tool_name,
                    "message": f"실행 중: {current_todo.get('content', '')}",
                }
            })

            exec_updates = await execute_task_node(state)
            state.update(exec_updates)

            yield _format_sse({
                "type": EventType.TODO_UPDATE,
                "data": {
                    "todo_id": todo_id,
                    "status": TodoStatus.COMPLETED.value,
                    "tool": tool_name,
                    "message": f"완료: {current_todo.get('content', '')}",
                    "result_preview": _get_result_preview(state, tool_name),
                }
            })

            yield _format_sse({
                "type": EventType.TODO_UPDATE,
                "data": {
                    "todos": state.get("todos", []),
                }
            })

        # 결과 종합
        synth_updates = await synthesize_results_node(state)
        state.update(synth_updates)

        # 대화 히스토리 저장
        session_id = state.get("session_id")
        if session_id:
            await _save_conversation(session_id, state.get("user_query", ""), state)

        yield _format_sse({
            "type": EventType.COMPLETE,
            "data": _format_final_result(state),
        })

    except Exception as e:
        logger.error(f"Resume deep agent v2 error: {e}", exc_info=True)
        yield _format_sse({
            "type": EventType.ERROR,
            "data": {"error": str(e)},
        })


# ============================================================================
# Helper Functions
# ============================================================================


def _create_approval_request_v2(
    state: Dict[str, Any],
    thread_id: Optional[str] = None,
) -> Dict[str, Any]:
    """승인 요청 이벤트 생성"""
    current_index = state.get("current_todo_index", 0)
    todos = state.get("todos", [])

    # SQL Safety 검사
    sql = state.get("generated_sql", "")
    safety_middleware = get_sql_safety_middleware()
    is_safe, safety_info = safety_middleware.analyze_sql(sql)

    return {
        "type": EventType.APPROVAL_REQUEST,
        "data": {
            "tool": "sql_query",
            "message": "SQL 쿼리를 실행하시겠습니까?",
            "allowed_decisions": ["approve", "edit", "reject"],
            "details": {
                "sql": sql,
                "explanation": state.get("sql_explanation", ""),
                "safety": safety_info,
            },
            "thread_id": thread_id or state.get("thread_id", ""),
            "current_todo": todos[current_index] if current_index < len(todos) else None,
        },
    }


def _format_final_result(state: Dict[str, Any]) -> Dict[str, Any]:
    """최종 결과 포맷"""
    query_result = state.get("query_result", {})

    return {
        "success": state.get("execution_success", False),
        "response": state.get("final_response", ""),
        "sql": state.get("generated_sql", ""),
        "result": query_result,
        "visualization": {
            "type": state.get("chart_type"),
            "config": state.get("chart_config", {}),
            "editable": True,
            "downloadable": True,
        },
        "todos": state.get("todos", []),
        "task_summary": state.get("task_summary", ""),
        "execution_time_ms": state.get("execution_time_ms", 0),
        "session_id": state.get("session_id"),
    }


def _get_result_preview(state: Dict[str, Any], tool_name: str) -> Optional[str]:
    """도구 실행 결과 미리보기 생성"""
    if tool_name == "search_glossary":
        glossary = state.get("glossary_results", {})
        terms = glossary.get("matched_terms", [])
        tables = glossary.get("related_tables", [])
        return f"{len(terms)}개 용어, {len(tables)}개 테이블 발견"

    elif tool_name == "sql_query":
        result = state.get("query_result", {})
        row_count = result.get("row_count", 0)
        success = state.get("execution_success", False)
        if success:
            return f"{row_count}개 결과 조회"
        else:
            return "쿼리 실행 실패"

    elif tool_name == "visualize":
        chart_type = state.get("chart_type", "table")
        return f"{chart_type} 차트 생성"

    return None


async def _save_conversation(
    session_id: str,
    user_query: str,
    state: Dict[str, Any],
) -> None:
    """대화 히스토리 저장"""
    try:
        store = get_conversation_store()
        history = await store.get_or_create(session_id)
        turn = ConversationTurn(
            user_query=user_query,
            generated_sql=state.get("generated_sql", ""),
            result_summary=create_result_summary(state.get("query_result", {})),
            success=state.get("execution_success", False),
        )
        history.add_turn(turn)
    except Exception as e:
        logger.warning(f"Failed to save conversation: {e}")
