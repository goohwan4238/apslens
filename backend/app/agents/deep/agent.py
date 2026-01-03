"""
Deep Agent for SQL Analysis with Human-in-the-Loop.
====================================================

LangGraph의 interrupt_before 기능을 활용하여 SQL 쿼리 실행 전
사용자 승인을 요청하는 Deep Agent입니다.

주요 기능:
- SQL 쿼리 실행 전 interrupt로 사용자 승인 요청
- 체크포인터를 사용한 상태 저장 및 복구
- 승인/수정/거부 처리 후 재개

사용법:
>>> from app.agents.deep import create_deep_sql_agent
>>> checkpointer = MemorySaver()
>>> agent = create_deep_sql_agent(checkpointer=checkpointer)
>>> config = {"configurable": {"thread_id": "session-1"}}
>>> async for event in agent.astream(state, config):
...     if event.get("__interrupt__"):
...         # 승인 요청 처리
...         pass
"""

import json
import logging
import uuid
from typing import Any, AsyncGenerator, Dict, List, Optional, Union

from langgraph.graph import END, StateGraph
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver

from app.agents.state import AgentState, NodeType, create_initial_state
from app.agents.nodes import (
    error_handler_node,
    glossary_pre_search_node,
    query_execute_node,
    query_generate_node,
    query_rewrite_node,
    response_generate_node,
    result_evaluate_node,
    schema_search_node,
    visualize_node,
)
from app.agents.deep.config import (
    ApprovalDecision,
    ApprovalRequest,
    ApprovalResponse,
    DeepAgentConfig,
    DEFAULT_CONFIG,
)
from app.services.conversation import (
    ConversationTurn,
    get_conversation_store,
    create_result_summary,
)

logger = logging.getLogger(__name__)


# ============================================================================
# 조건부 라우팅 함수
# ============================================================================


def after_execute(state: Dict[str, Any]) -> str:
    """SQL 실행 후 라우팅 결정"""
    if state.get("execution_success", False):
        return "result_evaluate"
    return "error_handler"


def after_error(state: Dict[str, Any]) -> str:
    """에러 처리 후 라우팅 결정"""
    can_retry = state.get("should_retry", False)
    retry_count = state.get("retry_count", 0)
    max_retries = state.get("max_retries", 3)

    if can_retry and retry_count < max_retries:
        error_type = state.get("error_type", "unknown")
        if error_type == "execution_error":
            return "query_generate"
        return "query_rewrite"
    return "response_generate"


# ============================================================================
# Deep Agent 생성
# ============================================================================


def create_deep_sql_agent(
    checkpointer: Optional[BaseCheckpointSaver] = None,
    config: Optional[DeepAgentConfig] = None,
) -> StateGraph:
    """
    Human-in-the-Loop Deep SQL Agent를 생성합니다.

    Args:
        checkpointer: 상태 저장을 위한 체크포인터.
                     None이면 MemorySaver 사용 (개발용)
        config: Deep Agent 설정

    Returns:
        컴파일된 StateGraph 인스턴스

    Example:
        >>> from langgraph.checkpoint.memory import MemorySaver
        >>> checkpointer = MemorySaver()
        >>> agent = create_deep_sql_agent(checkpointer=checkpointer)
        >>> config = {"configurable": {"thread_id": "session-1"}}
        >>> for event in agent.stream(state, config):
        ...     print(event)
    """
    if config is None:
        config = DEFAULT_CONFIG

    if checkpointer is None:
        checkpointer = MemorySaver()

    # StateGraph 생성
    workflow = StateGraph(AgentState)

    # 노드 추가
    workflow.add_node("query_rewrite", query_rewrite_node)
    workflow.add_node("glossary_pre_search", glossary_pre_search_node)
    workflow.add_node("schema_search", schema_search_node)
    workflow.add_node("query_generate", query_generate_node)
    workflow.add_node("query_execute", query_execute_node)
    workflow.add_node("result_evaluate", result_evaluate_node)
    workflow.add_node("visualize", visualize_node)
    workflow.add_node("response_generate", response_generate_node)
    workflow.add_node("error_handler", error_handler_node)

    # 시작점 설정
    workflow.set_entry_point("query_rewrite")

    # 일반 엣지
    workflow.add_edge("query_rewrite", "glossary_pre_search")
    workflow.add_edge("glossary_pre_search", "schema_search")
    workflow.add_edge("schema_search", "query_generate")
    workflow.add_edge("query_generate", "query_execute")

    # 조건부 엣지
    workflow.add_conditional_edges(
        "query_execute",
        after_execute,
        {
            "result_evaluate": "result_evaluate",
            "error_handler": "error_handler",
        },
    )

    # 성공 경로
    workflow.add_edge("result_evaluate", "visualize")
    workflow.add_edge("visualize", "response_generate")
    workflow.add_edge("response_generate", END)

    # 에러 핸들러 라우팅
    workflow.add_conditional_edges(
        "error_handler",
        after_error,
        {
            "query_generate": "query_generate",
            "query_rewrite": "query_rewrite",
            "response_generate": "response_generate",
        },
    )

    # 컴파일 (interrupt_before로 SQL 실행 전 중단)
    interrupt_nodes = []
    if config.require_approval:
        interrupt_nodes = config.approval_tools  # ["query_execute"]

    return workflow.compile(
        checkpointer=checkpointer,
        interrupt_before=interrupt_nodes,
    )


# ============================================================================
# 싱글톤 체크포인터 및 에이전트
# ============================================================================

_checkpointer: Optional[MemorySaver] = None
_deep_agent = None


def get_checkpointer() -> MemorySaver:
    """체크포인터 싱글톤 인스턴스를 반환합니다."""
    global _checkpointer
    if _checkpointer is None:
        _checkpointer = MemorySaver()
    return _checkpointer


def get_deep_sql_agent(config: Optional[DeepAgentConfig] = None) -> StateGraph:
    """Deep SQL Agent 싱글톤 인스턴스를 반환합니다."""
    global _deep_agent
    if _deep_agent is None:
        _deep_agent = create_deep_sql_agent(
            checkpointer=get_checkpointer(),
            config=config,
        )
    return _deep_agent


# ============================================================================
# 에이전트 실행 함수
# ============================================================================


async def run_deep_agent(
    user_query: str,
    session_id: Optional[str] = None,
    llm_model: Optional[str] = None,
    target_id: Optional[str] = None,
    config: Optional[DeepAgentConfig] = None,
) -> Dict[str, Any]:
    """
    Deep Agent를 실행합니다 (non-streaming).

    interrupt 발생 시 approval_request 이벤트를 반환합니다.

    Args:
        user_query: 사용자 질문
        session_id: 세션 ID
        llm_model: LLM 모델명
        target_id: 대상 DB ID
        config: Agent 설정

    Returns:
        실행 결과 또는 승인 요청
    """
    agent = get_deep_sql_agent(config)
    thread_id = session_id or str(uuid.uuid4())

    # 초기 상태 생성
    initial_state = create_initial_state(
        user_query=user_query,
        session_id=session_id,
        llm_model=llm_model,
        target_id=target_id,
    )

    # 대화 컨텍스트 로드
    if session_id:
        store = get_conversation_store()
        history = await store.get(session_id)
        if history:
            from app.services.conversation import format_conversation_context
            initial_state["conversation_context"] = format_conversation_context(history)
            if history:
                last_turn = history[-1]
                initial_state["last_query_context"] = {
                    "user_query": last_turn.user_query,
                    "sql": last_turn.generated_sql,
                    "result_summary": last_turn.result_summary,
                    "success": last_turn.success,
                }
                for turn in reversed(history):
                    if turn.success:
                        initial_state["last_successful_query_context"] = {
                            "user_query": turn.user_query,
                            "sql": turn.generated_sql,
                            "result_summary": turn.result_summary,
                            "success": turn.success,
                        }
                        break

    run_config = {"configurable": {"thread_id": thread_id}}

    # 에이전트 실행
    try:
        result = await agent.ainvoke(initial_state, run_config)

        # Interrupt 체크 (approval_request)
        state = agent.get_state(run_config)
        if state.next:  # 다음에 실행될 노드가 있으면 interrupt 상태
            return _create_approval_request(result, thread_id, state)

        return _format_result(result, session_id)

    except Exception as e:
        logger.error(f"Deep agent error: {e}")
        return {
            "success": False,
            "error": str(e),
            "response": f"오류가 발생했습니다: {e}",
        }


async def run_deep_agent_stream(
    user_query: str,
    session_id: Optional[str] = None,
    llm_model: Optional[str] = None,
    target_id: Optional[str] = None,
    config: Optional[DeepAgentConfig] = None,
) -> AsyncGenerator[Dict[str, Any], None]:
    """
    Deep Agent를 스트리밍 모드로 실행합니다.

    Args:
        user_query: 사용자 질문
        session_id: 세션 ID
        llm_model: LLM 모델명
        target_id: 대상 DB ID
        config: Agent 설정

    Yields:
        각 단계별 이벤트:
        - step_update: 노드 실행 상태
        - approval_request: 승인 요청 (interrupt)
        - complete: 최종 결과
        - error: 에러
    """
    agent = get_deep_sql_agent(config)
    thread_id = session_id or str(uuid.uuid4())

    # 초기 상태 생성
    initial_state = create_initial_state(
        user_query=user_query,
        session_id=session_id,
        llm_model=llm_model,
        target_id=target_id,
    )

    # 대화 컨텍스트 로드
    if session_id:
        store = get_conversation_store()
        history = await store.get(session_id)
        if history:
            from app.services.conversation import format_conversation_context
            initial_state["conversation_context"] = format_conversation_context(history)

    run_config = {"configurable": {"thread_id": thread_id}}

    try:
        current_node = None
        final_state = None

        async for event in agent.astream(initial_state, run_config):
            # 노드 실행 이벤트
            for node_name, node_output in event.items():
                if node_name == "__interrupt__":
                    continue

                current_node = node_name
                final_state = node_output if isinstance(node_output, dict) else None

                yield {
                    "type": "step_update",
                    "node": node_name,
                    "status": "completed",
                    "message": _get_node_message(node_name),
                }

        # Interrupt 체크
        state = agent.get_state(run_config)
        if state.next:  # 다음에 실행될 노드가 있으면 interrupt
            yield _create_approval_request(
                final_state or initial_state,
                thread_id,
                state,
            )
            return

        # 완료
        if final_state:
            result = _format_result(final_state, session_id)
            yield {"type": "complete", **result}

            # 대화 히스토리 저장
            if session_id:
                await _save_conversation(session_id, user_query, final_state)

    except Exception as e:
        logger.error(f"Deep agent stream error: {e}")
        yield {
            "type": "error",
            "error": str(e),
        }


async def resume_deep_agent(
    thread_id: str,
    approval: ApprovalResponse,
    config: Optional[DeepAgentConfig] = None,
) -> AsyncGenerator[Dict[str, Any], None]:
    """
    승인 후 Deep Agent를 재개합니다.

    Args:
        thread_id: 스레드 ID (세션 ID)
        approval: 사용자 승인 응답
        config: Agent 설정

    Yields:
        실행 이벤트
    """
    agent = get_deep_sql_agent(config)
    run_config = {"configurable": {"thread_id": thread_id}}

    try:
        # 현재 상태 가져오기
        state = agent.get_state(run_config)
        current_state = state.values

        if approval.decision == ApprovalDecision.APPROVE:
            # 원본 SQL 그대로 실행
            pass

        elif approval.decision == ApprovalDecision.EDIT:
            # 수정된 SQL로 교체
            if approval.edited_sql:
                # SQL 검증
                is_valid, error_msg = _validate_sql(approval.edited_sql)
                if not is_valid:
                    yield {
                        "type": "validation_error",
                        "error": error_msg,
                        "message": "수정된 SQL이 유효하지 않습니다. 다시 확인해주세요.",
                    }
                    return

                # 상태 업데이트
                await agent.aupdate_state(
                    run_config,
                    {"generated_sql": approval.edited_sql},
                )

        elif approval.decision == ApprovalDecision.REJECT:
            # 거부 - 대안 제시
            yield {
                "type": "alternative_suggestion",
                "reason": approval.feedback or "사용자가 쿼리를 거부했습니다.",
                "suggestions": _generate_alternatives(current_state),
            }
            return

        # 에이전트 재개 (None 전달로 다음 노드 실행)
        async for event in agent.astream(None, run_config):
            for node_name, node_output in event.items():
                if node_name == "__interrupt__":
                    continue

                yield {
                    "type": "step_update",
                    "node": node_name,
                    "status": "completed",
                    "message": _get_node_message(node_name),
                }

                if node_name == "response_generate":
                    result = _format_result(node_output, current_state.get("session_id"))
                    yield {"type": "complete", **result}

    except Exception as e:
        logger.error(f"Resume deep agent error: {e}")
        yield {
            "type": "error",
            "error": str(e),
        }


# ============================================================================
# 헬퍼 함수
# ============================================================================


def _create_approval_request(
    state: Dict[str, Any],
    thread_id: str,
    graph_state: Any,
) -> Dict[str, Any]:
    """승인 요청 이벤트를 생성합니다."""
    next_node = graph_state.next[0] if graph_state.next else None

    return {
        "type": "approval_request",
        "tool": next_node or "query_execute",
        "message": "SQL 쿼리를 실행하시겠습니까?",
        "allowed_decisions": ["approve", "edit", "reject"],
        "details": {
            "sql": state.get("generated_sql", ""),
            "explanation": state.get("sql_explanation", ""),
        },
        "thread_id": thread_id,
    }


def _format_result(state: Dict[str, Any], session_id: Optional[str]) -> Dict[str, Any]:
    """최종 결과를 포맷합니다."""
    return {
        "success": state.get("execution_success", False),
        "response": state.get("final_response", ""),
        "sql": state.get("generated_sql", ""),
        "result": state.get("query_result", {}),
        "visualization": {
            "type": state.get("chart_type"),
            "config": state.get("chart_config", {}),
            "editable": True,
            "downloadable": True,
        },
        "evaluation": {
            "score": state.get("llm_score", 0.0),
            "feedback": state.get("evaluation_feedback", ""),
        },
        "execution_time_ms": state.get("execution_time_ms", 0),
        "session_id": session_id,
    }


def _get_node_message(node_name: str) -> str:
    """노드별 상태 메시지를 반환합니다."""
    messages = {
        "query_rewrite": "질문을 분석하고 있습니다...",
        "glossary_pre_search": "도메인 용어를 검색하고 있습니다...",
        "schema_search": "관련 테이블을 찾고 있습니다...",
        "query_generate": "SQL 쿼리를 생성하고 있습니다...",
        "query_execute": "쿼리를 실행하고 있습니다...",
        "result_evaluate": "결과를 평가하고 있습니다...",
        "visualize": "차트를 생성하고 있습니다...",
        "response_generate": "응답을 생성하고 있습니다...",
        "error_handler": "오류를 처리하고 있습니다...",
    }
    return messages.get(node_name, f"{node_name} 실행 중...")


def _validate_sql(sql: str) -> tuple[bool, Optional[str]]:
    """SQL 검증 (위험한 키워드 체크)"""
    dangerous_keywords = DEFAULT_CONFIG.dangerous_keywords
    sql_upper = sql.upper()

    for keyword in dangerous_keywords:
        if keyword in sql_upper:
            return False, f"위험한 SQL 키워드 '{keyword}'가 포함되어 있습니다."

    return True, None


def _generate_alternatives(state: Dict[str, Any]) -> List[str]:
    """SQL 거부 시 대안을 생성합니다."""
    # MVP에서는 정적 대안 제시
    # 향후 LLM을 사용하여 동적 대안 생성
    return [
        "조건을 변경하여 다시 조회",
        "집계 쿼리로 요약 데이터 조회",
        "특정 기간/조건으로 범위 제한",
    ]


async def _save_conversation(
    session_id: str,
    user_query: str,
    state: Dict[str, Any],
) -> None:
    """대화 히스토리를 저장합니다."""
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
