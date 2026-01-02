"""
LangGraph SQL Agent Graph Definition.
=====================================

이 모듈은 LangGraph를 사용하여 SQL 에이전트의 실행 그래프를 정의합니다.

LangGraph 핵심 개념
------------------
1. **StateGraph**: 상태(State)를 기반으로 동작하는 방향성 그래프
2. **Node (노드)**: 그래프의 각 단계에서 실행되는 함수
3. **Edge (엣지)**: 노드 간의 연결, 실행 순서를 정의
4. **Conditional Edge**: 조건에 따라 다른 노드로 분기하는 엣지

그래프 구조 (Phase 2)
-------------------
                         ┌──────────────────────────────────────────────────────────┐
                         │                    정상 실행 흐름                          │
                         │                                                          │
    ┌─────────────┐     │  ┌─────────────┐    ┌─────────────┐    ┌─────────────┐  │
    │ query       │─────┼─>│ schema      │───>│ query       │───>│ query       │  │
    │ rewrite     │     │  │ search      │    │ generate    │    │ validate    │  │
    └─────────────┘     │  └──────┬──────┘    └─────────────┘    └──────┬──────┘  │
          ^             │         │                                     │         │
          │             │         │ (reuse_schema=true면 캐시 사용)      │         │
          │             │         v                                     │         │
          │             │  ┌─────────────┐                              │         │
          │             │  │ query       │                              │         │
          │             │  │ execute     │                              │         │
          │             │  └──────┬──────┘                              │         │
          │             │         │                                     │         │
          │             │  ┌──────┴─────────────────────────────────────┘         │
          │             │  │                                                      │
          │             │  v                                                      │
          │             │ ┌─────────────┐                                         │
          │             │ │ error       │ (안전성 위반 또는 재시도 한도 초과)        │
          │             │ │ handler     │                                         │
          │             │ └──────┬──────┘                                         │
          │             │        │                                                │
          │             │        │ should_retry?                                  │
          └─────────────┼────────┘ (예: 다시 query_rewrite부터)                    │
                        │        │                                                │
                        │        │ (아니오: 최종 응답)                              │
                        │        v                                                │
                        │ ┌─────────────┐    ┌─────────────┐    ┌─────────────┐  │
                        │ │ result      │───>│ visualize   │───>│ response    │──┼──> END
                        │ │ evaluate    │    │             │    │ generate    │  │
                        └─┴─────────────┘    └─────────────┘    └─────────────┘──┘

실행 흐름 예시 (Phase 2)
---------------------
1. 사용자: "서울 고객 목록 보여줘"
2. query_rewrite: 새 질문으로 판단, 정제 불필요
3. schema_search: ChromaDB에서 "customers" 테이블 정보 검색
4. query_generate: LLM이 "SELECT * FROM customers WHERE city='서울'" 생성
5. query_validate: SQL 구문 및 안전성 검증 통과
6. query_execute: PostgreSQL에서 쿼리 실행, 5개 행 반환
7. result_evaluate: LLM이 결과 품질 0.9점 평가
8. visualize: 데이터 특성 분석, "table" 타입 추천
9. response_generate: "서울에 거주하는 5명의 고객을 찾았습니다" 생성
10. END: 결과 반환

후속 질문 흐름 예시 (Phase 2 - 스키마 캐싱)
-----------------------------------------
1. 사용자: "부산도 추가해줘"
2. query_rewrite: 후속 질문으로 판단, reuse_schema=True 설정
3. schema_search: 캐시된 스키마 재사용 (검색 스킵)
4. query_generate: 이전 SQL 수정하여 새 SQL 생성
5. 이하 동일...
"""

import json
from typing import Any, AsyncGenerator, Dict, Optional

from langgraph.graph import END, StateGraph

from app.agents.nodes import (
    error_handler_node,
    glossary_pre_search_node,  # Domain knowledge pre-search
    query_execute_node,
    query_generate_node,
    query_rewrite_node,
    # query_validate_node,  # REMOVED: validation 노드 제거 - DB 실행 에러로 대체
    response_generate_node,
    result_evaluate_node,
    schema_search_node,
    visualize_node,
)
from app.agents.state import AgentState, NodeType, create_initial_state
from app.services.conversation import (
    ConversationTurn,
    get_conversation_store,
    create_result_summary,
)
from app.services.feedback_service import get_feedback_service
from app.services.step_logger import StepLogger, store_execution_log, safe_print


# ============================================================================
# 조건부 라우팅 함수 (Conditional Edge Functions)
# ============================================================================
# 이 함수들은 노드 실행 후 다음에 어느 노드로 이동할지 결정합니다.
# LangGraph의 add_conditional_edges()에서 사용됩니다.
# ============================================================================


# REMOVED: should_retry 함수 제거 - validation 노드 제거로 더 이상 필요 없음
# SQL 생성 후 바로 실행하고, DB 에러 발생 시 error_handler에서 처리


def after_execute(state: Dict[str, Any]) -> str:
    """
    SQL 실행(query_execute) 후 라우팅을 결정하는 함수.

    실행 성공 여부에 따라 다음 단계를 결정합니다:

    Args:
        state: 현재 에이전트 상태

    Returns:
        str: 다음 노드 이름
              - "result_evaluate": 실행 성공, 결과 평가 진행
              - "error_handler": 실행 실패, 에러 처리

    Flow:
        실행 성공? ──── 예 ────> result_evaluate (결과 평가)
              │
              └── 아니오 ─────> error_handler (에러 처리)
    """
    if state.get("execution_success", False):
        return "result_evaluate"
    return "error_handler"


def after_error(state: Dict[str, Any]) -> str:
    """
    에러 처리(error_handler) 후 라우팅을 결정하는 함수.

    재시도 가능 여부와 에러 유형에 따라 다음 단계를 결정합니다:

    Args:
        state: 현재 에이전트 상태

    Returns:
        str: 다음 노드 이름
              - "query_generate": 실행 에러로 SQL 수정 필요
              - "query_rewrite": 스키마 관련 재시도 필요 (Phase 2: Entry Point)
              - "response_generate": 재시도 불가, 에러 응답 생성

    Flow:
        재시도 가능? (should_retry=True AND retry_count < max_retries)
              │
              ├── 예 ─── 실행 에러? ─── 예 ────> query_generate (SQL 수정)
              │             │
              │             └── 아니오 ─────────> query_rewrite (처음부터)
              │
              └── 아니오 ───────────────────────> response_generate (에러 응답)
    """
    can_retry = state.get("should_retry", False)
    retry_count = state.get("retry_count", 0)
    max_retries = state.get("max_retries", 3)

    if can_retry and retry_count < max_retries:
        # 실행 에러인 경우 SQL 수정만 하면 됨 (query_generate로)
        # 스키마 관련 에러인 경우 처음부터 (query_rewrite로 - Phase 2 Entry Point)
        error_type = state.get("error_type", "unknown")
        if error_type == "execution_error":
            return "query_generate"
        return "query_rewrite"
    return "response_generate"


# ============================================================================
# 그래프 생성 함수
# ============================================================================


def create_sql_agent() -> StateGraph:
    """
    SQL 에이전트 그래프를 생성합니다.

    LangGraph의 StateGraph를 사용하여 노드와 엣지를 정의합니다.

    그래프 구조 (Phase 2):
    ---------------------
    [메인 흐름 - 성공 경로]
    query_rewrite → schema_search → query_generate → query_validate → query_execute
                          ↓ (캐시)                          ↓
                    result_evaluate → visualize → response_generate → END

    [에러 처리 흐름]
    - query_validate 실패 (구문 오류) → query_generate (재시도)
    - query_validate 실패 (안전성 위반) → error_handler
    - query_execute 실패 → error_handler
    - error_handler → query_rewrite (재시도) 또는 response_generate (포기)

    Returns:
        컴파일된 StateGraph 인스턴스

    Example:
        >>> agent = create_sql_agent()
        >>> result = await agent.ainvoke(create_initial_state("고객 목록 보여줘"))
    """
    # ========================================================================
    # 1. StateGraph 생성
    # ========================================================================
    # AgentState 클래스를 상태 스키마로 사용하는 그래프 생성
    workflow = StateGraph(AgentState)

    # ========================================================================
    # 2. 노드 추가 (Add Nodes)
    # ========================================================================
    # 각 노드는 (노드명, 실행 함수) 쌍으로 등록됩니다.
    # 노드 함수는 state를 받아서 업데이트할 필드를 반환합니다.

    # 메인 처리 노드들
    workflow.add_node("query_rewrite", query_rewrite_node)            # 1. 질문 정제
    workflow.add_node("glossary_pre_search", glossary_pre_search_node)  # 2. 도메인 용어 선행 검색 (NEW)
    workflow.add_node("schema_search", schema_search_node)            # 3. 스키마 검색
    workflow.add_node("query_generate", query_generate_node)          # 4. SQL 생성
    # REMOVED: query_validate 노드 제거 - DB 실행 에러로 검증 대체
    # workflow.add_node("query_validate", query_validate_node)        # 5. SQL 검증
    workflow.add_node("query_execute", query_execute_node)            # 5. SQL 실행 (이전 6번)
    workflow.add_node("result_evaluate", result_evaluate_node)        # 6. 결과 평가 (이전 7번)
    workflow.add_node("visualize", visualize_node)                    # 7. 시각화 (이전 8번)
    workflow.add_node("response_generate", response_generate_node)    # 8. 응답 생성 (이전 9번)

    # 에러 처리 노드
    workflow.add_node("error_handler", error_handler_node)

    # ========================================================================
    # 3. 시작점 설정 (Set Entry Point)
    # ========================================================================
    # 그래프 실행 시 첫 번째로 실행될 노드를 지정합니다.
    # Phase 2: query_rewrite를 먼저 실행하여 새 질문/후속 질문 판단
    workflow.set_entry_point("query_rewrite")

    # ========================================================================
    # 4. 일반 엣지 추가 (Add Normal Edges)
    # ========================================================================
    # 조건 없이 항상 다음 노드로 진행하는 엣지들

    # Phase 2: query_rewrite → glossary_pre_search: 질문 분석 후 도메인 용어 선행 검색
    workflow.add_edge("query_rewrite", "glossary_pre_search")

    # glossary_pre_search → schema_search: 도메인 용어 검색 후 스키마 검색
    # (glossary에서 추출한 관련 테이블 힌트 활용)
    workflow.add_edge("glossary_pre_search", "schema_search")

    # schema_search → query_generate: 스키마 검색 후 SQL 생성으로
    # (후속 질문이면 schema_search에서 캐시 사용)
    workflow.add_edge("schema_search", "query_generate")

    # query_generate → query_execute: SQL 생성 후 바로 실행
    # CHANGED: validation 노드 제거 - DB 실행 에러로 검증 대체
    workflow.add_edge("query_generate", "query_execute")

    # ========================================================================
    # 5. 조건부 엣지 추가 (Add Conditional Edges)
    # ========================================================================
    # 상태에 따라 다른 노드로 분기하는 엣지들

    # REMOVED: query_validate 조건부 엣지 제거
    # validation 없이 바로 실행하고, DB 에러 발생 시 error_handler에서 처리

    # [분기점 1] query_execute 후
    # - 성공 → result_evaluate
    # - 실패 → error_handler
    workflow.add_conditional_edges(
        "query_execute",
        after_execute,  # 라우팅 결정 함수
        {
            "result_evaluate": "result_evaluate",
            "error_handler": "error_handler",
        },
    )

    # ========================================================================
    # 6. 성공 경로 엣지 (Success Path Edges)
    # ========================================================================
    # 쿼리 실행 성공 후의 순차 처리

    # result_evaluate → visualize: 평가 후 시각화
    workflow.add_edge("result_evaluate", "visualize")

    # visualize → response_generate: 시각화 설정 후 응답 생성
    workflow.add_edge("visualize", "response_generate")

    # response_generate → END: 응답 생성 후 그래프 종료
    workflow.add_edge("response_generate", END)

    # ========================================================================
    # 7. 에러 핸들러 라우팅 (Error Handler Routing)
    # ========================================================================
    # [분기점 3] error_handler 후
    # - 실행 에러 재시도 → query_generate (SQL 수정)
    # - 스키마 재시도 → query_rewrite (처음부터 - Phase 2 Entry Point)
    # - 재시도 불가 → response_generate (에러 응답)
    workflow.add_conditional_edges(
        "error_handler",
        after_error,  # 라우팅 결정 함수
        {
            "query_generate": "query_generate",  # 실행 에러: SQL 수정
            "query_rewrite": "query_rewrite",    # 스키마 에러: 처음부터 (Phase 2)
            "response_generate": "response_generate",
        },
    )

    # ========================================================================
    # 8. 그래프 컴파일 및 반환
    # ========================================================================
    # compile()은 그래프를 실행 가능한 형태로 변환합니다.
    return workflow.compile()


# ============================================================================
# 싱글톤 에이전트 인스턴스
# ============================================================================
# 그래프 생성 비용을 줄이기 위해 한 번 생성된 에이전트를 재사용합니다.

_agent = None


def get_sql_agent():
    """
    SQL 에이전트 싱글톤 인스턴스를 반환합니다.

    그래프가 이미 생성되어 있으면 재사용하고,
    없으면 새로 생성합니다.

    Returns:
        컴파일된 StateGraph 인스턴스

    Note:
        - 그래프 컴파일은 비용이 있으므로 싱글톤 패턴 사용
        - 애플리케이션 시작 시 한 번만 생성됨
    """
    global _agent
    if _agent is None:
        _agent = create_sql_agent()
    return _agent


# ============================================================================
# 에이전트 실행 함수들
# ============================================================================


async def run_sql_agent(
    user_query: str,
    session_id: Optional[str] = None,
    llm_model: Optional[str] = None,
    target_id: Optional[str] = None,
    domain_context_override: Optional[str] = None,
) -> Dict[str, Any]:
    """
    SQL 에이전트를 동기적으로 실행합니다.

    전체 워크플로우가 완료될 때까지 기다린 후 결과를 반환합니다.
    간단한 API 호출에 적합합니다.

    대화 컨텍스트 처리:
    ------------------
    1. session_id가 있으면 이전 대화 히스토리를 로드
    2. 대화 컨텍스트를 초기 상태에 추가
    3. 실행 완료 후 현재 대화를 히스토리에 저장

    Args:
        user_query: 사용자의 자연어 질문
                    예: "서울에 있는 고객 목록을 보여줘"
        session_id: 선택적 세션 식별자
                    대화 히스토리 관리에 사용
        llm_model: 사용할 LLM 모델명 (선택)
        target_id: 대상 데이터베이스 ID (선택)
        domain_context_override: ReAct 에이전트에서 전달된 도메인 컨텍스트 (선택)
                    이 값이 있으면 glossary_pre_search 결과 대신 사용됨

    Returns:
        Dict 형태의 결과:
        {
            "response": str,       # 자연어 응답
            "sql": str,            # 생성된 SQL 쿼리
            "result": {            # 쿼리 실행 결과
                "data": [...],
                "columns": [...],
                "row_count": int
            },
            "visualization": {     # 시각화 설정
                "type": str,       # "bar", "line", "pie", "table" 등
                "config": {...}    # ECharts 설정 객체
            },
            "evaluation": {        # LLM 평가 결과
                "score": float,    # 0.0 ~ 1.0
                "feedback": str
            },
            "execution_time_ms": int,
            "success": bool
        }

    Example:
        >>> result = await run_sql_agent("고객 수를 알려줘")
        >>> print(result["response"])
        "총 10명의 고객이 등록되어 있습니다."
        >>> print(result["sql"])
        "SELECT COUNT(*) as customer_count FROM customers"
    """
    agent = get_sql_agent()
    initial_state = create_initial_state(
        user_query, session_id, llm_model, target_id, domain_context_override
    )

    # ========================================================================
    # StepLogger 생성 및 상태에 추가
    # ========================================================================
    step_logger = StepLogger(session_id=session_id or "anonymous", user_query=user_query)
    initial_state["step_logger"] = step_logger
    initial_state["execution_log_id"] = step_logger.execution_id

    # ========================================================================
    # 대화 컨텍스트 로드 (세션이 있는 경우)
    # ========================================================================
    history = None
    if session_id:
        store = get_conversation_store()
        history = await store.get_or_create(session_id)

        # 이전 대화 컨텍스트 추가
        initial_state["conversation_context"] = history.get_context_for_prompt()
        initial_state["last_query_context"] = history.get_last_query_context() or {}
        initial_state["last_successful_query_context"] = history.get_last_successful_query_context() or {}

        # Intent Stack 로드 (세션 간 누적 의도 유지)
        initial_state["intent_stack"] = history.get_intent_stack()

        # 대화 상태 및 유사도 로드 (Phase 2)
        initial_state["conversation_state"] = history.get_conversation_state()
        initial_state["query_similarity"] = history.get_query_similarity()

    # 그래프 실행 (전체 완료까지 대기)
    final_state = await agent.ainvoke(initial_state)

    # ========================================================================
    # 대화 히스토리에 현재 턴 저장
    # ========================================================================
    if session_id and history:
        query_result = final_state.get("query_result", {})
        turn = ConversationTurn(
            user_query=user_query,
            generated_sql=final_state.get("generated_sql", ""),
            response=final_state.get("final_response", ""),
            result_summary=create_result_summary(query_result) if query_result else "",
            success=final_state.get("execution_success", False),
        )
        history.add_turn(turn)

        # Intent Stack 저장 (세션 간 누적 의도 유지)
        intent_stack_data = final_state.get("intent_stack", {})
        if intent_stack_data:
            history.set_intent_stack(intent_stack_data)

        # 대화 상태 및 유사도 저장 (Phase 2)
        conversation_state_data = final_state.get("conversation_state", {})
        if conversation_state_data:
            history.set_conversation_state(conversation_state_data)
        query_similarity = final_state.get("query_similarity", 1.0)
        history.set_query_similarity(query_similarity)

    # ========================================================================
    # 쿼리 실행 기록을 DB에 저장 (Phase 3: Feedback)
    # ========================================================================
    query_history_id = None
    try:
        feedback_service = get_feedback_service()
        query_result = final_state.get("query_result", {})
        query_history_id = await feedback_service.record_query(
            session_id=session_id,
            user_query=user_query,
            generated_sql=final_state.get("generated_sql", ""),
            execution_success=final_state.get("execution_success", False),
            result_count=query_result.get("row_count", 0) if query_result else 0,
            execution_time_ms=final_state.get("execution_time_ms", 0),
            llm_score=final_state.get("llm_score", 0.0),
            error_message=final_state.get("error_message"),
            metadata={
                "chart_type": final_state.get("chart_type", "table"),
                "validation_errors": final_state.get("validation_errors", []),
                "retry_count": final_state.get("retry_count", 0),
            },
            target_id=target_id,
        )
    except Exception as e:
        # 피드백 저장 실패는 쿼리 결과에 영향을 주지 않음
        safe_print(f"Failed to record query history: {e}")

    # ========================================================================
    # 실행 로그 저장
    # ========================================================================
    execution_log = step_logger.get_execution_log()
    store_execution_log(execution_log)

    # 결과 구조화
    return {
        "response": final_state.get("final_response", ""),
        "sql": final_state.get("generated_sql", ""),
        "result": final_state.get("query_result", {}),
        "visualization": {
            "type": final_state.get("chart_type", "table"),
            "config": final_state.get("chart_config", {}),
        },
        "evaluation": {
            "score": final_state.get("llm_score", 0),
            "feedback": final_state.get("evaluation_feedback", ""),
        },
        "execution_time_ms": final_state.get("execution_time_ms", 0),
        "success": final_state.get("execution_success", False),
        "query_history_id": query_history_id,  # For feedback submission
        "execution_log_id": step_logger.execution_id,  # For step logs viewing
    }


async def run_sql_agent_stream(
    user_query: str,
    session_id: Optional[str] = None,
    llm_model: Optional[str] = None,
    target_id: Optional[str] = None,
    domain_context_override: Optional[str] = None,
) -> AsyncGenerator[str, None]:
    """
    SQL 에이전트를 스트리밍 모드로 실행합니다.

    각 노드 완료 시마다 Server-Sent Events(SSE) 형식으로
    진행 상황을 실시간으로 전송합니다.
    프론트엔드에서 실시간 진행 표시에 사용됩니다.

    대화 컨텍스트 처리:
    ------------------
    1. session_id가 있으면 이전 대화 히스토리를 로드
    2. 대화 컨텍스트를 초기 상태에 추가
    3. 실행 완료 후 현재 대화를 히스토리에 저장

    Args:
        user_query: 사용자의 자연어 질문
        session_id: 선택적 세션 식별자

    Yields:
        SSE 형식의 문자열 스트림:

        [진행 이벤트 - 각 노드 완료 시]
        "data: {
            "type": "progress",
            "node": "schema_search",
            "status": "completed",
            "data": {
                "tables_found": 3
            }
        }\n\n"

        [완료 이벤트 - 모든 처리 완료 시]
        "data: {
            "type": "complete",
            "data": {
                "response": "서울 고객 5명을 찾았습니다.",
                "sql": "SELECT * FROM customers WHERE city='서울'",
                "success": true,
                "result": {...},
                "visualization": {...}
            }
        }\n\n"

    SSE 이벤트 타입:
    ----------------
    1. progress: 노드 처리 완료 알림
       - node: 완료된 노드명
       - status: "completed"
       - data: 노드별 상세 정보
         * schema_search: {tables_found: int}
         * query_generate: {sql: str}
         * query_validate: {is_valid: bool, errors: []}
         * query_execute: {success: bool, row_count: int, execution_time_ms: int}
         * result_evaluate: {score: float}
         * visualize: {chart_type: str}
         * response_generate: {response: str}

    2. complete: 전체 처리 완료
       - data: 최종 결과 객체

    Example:
        >>> async for event in run_sql_agent_stream("고객 목록"):
        ...     print(event)
        data: {"type": "progress", "node": "schema_search", ...}
        data: {"type": "progress", "node": "query_generate", ...}
        ...
        data: {"type": "complete", "data": {...}}
    """
    agent = get_sql_agent()
    initial_state = create_initial_state(
        user_query, session_id, llm_model, target_id, domain_context_override
    )

    # ========================================================================
    # StepLogger 생성 및 상태에 추가
    # ========================================================================
    step_logger = StepLogger(session_id=session_id or "anonymous", user_query=user_query)
    initial_state["step_logger"] = step_logger
    initial_state["execution_log_id"] = step_logger.execution_id

    # ========================================================================
    # 대화 컨텍스트 로드 (세션이 있는 경우)
    # ========================================================================
    history = None
    if session_id:
        store = get_conversation_store()
        history = await store.get_or_create(session_id)

        # 이전 대화 컨텍스트 추가
        initial_state["conversation_context"] = history.get_context_for_prompt()
        initial_state["last_query_context"] = history.get_last_query_context() or {}
        initial_state["last_successful_query_context"] = history.get_last_successful_query_context() or {}

        # Intent Stack 로드 (세션 간 누적 의도 유지)
        initial_state["intent_stack"] = history.get_intent_stack()

        # 대화 상태 및 유사도 로드 (Phase 2)
        initial_state["conversation_state"] = history.get_conversation_state()
        initial_state["query_similarity"] = history.get_query_similarity()

    # 스트림에서 누적된 최종 상태를 추적
    # 각 노드 실행 결과가 이 딕셔너리에 병합됩니다
    final_state = {}

    # ========================================================================
    # 그래프 스트리밍 실행
    # ========================================================================
    # astream()은 각 노드 완료 시마다 이벤트를 생성합니다.
    # 이벤트 형식: {노드명: 해당 노드가 반환한 상태 업데이트}

    async for event in agent.astream(initial_state):
        # 각 이벤트에서 노드명과 상태 추출
        for node_name, node_state in event.items():
            # "__end__"는 그래프 종료를 나타내는 특수 이벤트
            if node_name != "__end__":
                # 노드 출력을 최종 상태에 병합
                final_state.update(node_state)

                # SSE 진행 이벤트 생성
                progress_event = {
                    "type": "progress",
                    "node": node_name,
                    "status": "completed",
                }

                # ============================================================
                # 노드별 상세 데이터 추가
                # ============================================================
                # 각 노드의 특성에 맞는 정보를 프론트엔드에 전달

                if node_name == "glossary_pre_search":
                    # 도메인 용어 선행 검색: 매칭된 용어 및 관련 테이블
                    progress_event["data"] = {
                        "matched_terms": len(node_state.get("glossary_matches", [])),
                        "related_tables": node_state.get("glossary_related_tables", []),
                        "enhanced_query": node_state.get("enhanced_search_query", "")[:100],
                    }

                elif node_name == "schema_search":
                    # 스키마 검색: 발견된 테이블 수
                    progress_event["data"] = {
                        "tables_found": len(node_state.get("relevant_tables", [])),
                    }

                elif node_name == "query_rewrite":
                    # 질문 정제: 후속 질문 여부 및 정제 결과
                    progress_event["data"] = {
                        "is_followup": node_state.get("is_followup_query", False),
                        "reasoning": node_state.get("rewrite_reasoning", ""),
                        "rewritten_query": node_state.get("rewritten_query", "")[:200],
                    }

                elif node_name == "query_generate":
                    # SQL 생성: 생성된 SQL 쿼리
                    progress_event["data"] = {
                        "sql": node_state.get("generated_sql", ""),
                    }

                elif node_name == "query_validate":
                    # SQL 검증: 유효성 및 오류 목록
                    progress_event["data"] = {
                        "is_valid": node_state.get("is_valid", False),
                        "errors": node_state.get("validation_errors", []),
                    }

                elif node_name == "query_execute":
                    # SQL 실행: 성공 여부, 행 수, 실행 시간
                    progress_event["data"] = {
                        "success": node_state.get("execution_success", False),
                        "row_count": node_state.get("query_result", {}).get("row_count", 0),
                        "execution_time_ms": node_state.get("execution_time_ms", 0),
                    }

                elif node_name == "result_evaluate":
                    # 결과 평가: LLM 점수
                    progress_event["data"] = {
                        "score": node_state.get("llm_score", 0),
                    }

                elif node_name == "visualize":
                    # 시각화: 추천 차트 타입
                    progress_event["data"] = {
                        "chart_type": node_state.get("chart_type", "table"),
                    }

                elif node_name == "response_generate":
                    # 응답 생성: 자연어 응답
                    progress_event["data"] = {
                        "response": node_state.get("final_response", ""),
                    }

                # SSE 형식으로 yield
                # 형식: "data: {JSON}\n\n"
                yield f"data: {json.dumps(progress_event)}\n\n"

    # ========================================================================
    # 쿼리 실행 기록을 DB에 저장 (Phase 3: Feedback)
    # ========================================================================
    query_history_id = None
    try:
        feedback_service = get_feedback_service()
        query_result = final_state.get("query_result", {})
        query_history_id = await feedback_service.record_query(
            session_id=session_id,
            user_query=user_query,
            generated_sql=final_state.get("generated_sql", ""),
            execution_success=final_state.get("execution_success", False),
            result_count=query_result.get("row_count", 0) if query_result else 0,
            execution_time_ms=final_state.get("execution_time_ms", 0),
            llm_score=final_state.get("llm_score", 0.0),
            error_message=final_state.get("error_message"),
            metadata={
                "chart_type": final_state.get("chart_type", "table"),
                "validation_errors": final_state.get("validation_errors", []),
                "retry_count": final_state.get("retry_count", 0),
            },
            target_id=target_id,
        )
    except Exception as e:
        # 피드백 저장 실패는 쿼리 결과에 영향을 주지 않음
        safe_print(f"Failed to record query history: {e}")

    # ========================================================================
    # 실행 로그 저장
    # ========================================================================
    execution_log = step_logger.get_execution_log()
    store_execution_log(execution_log)

    # ========================================================================
    # 최종 완료 이벤트 전송
    # ========================================================================
    # 모든 노드 처리가 완료되면 누적된 최종 상태를 전송
    final_event = {
        "type": "complete",
        "data": {
            "response": final_state.get("final_response", "Query completed."),
            "sql": final_state.get("generated_sql", ""),
            "success": final_state.get("execution_success", False),
            "result": final_state.get("query_result"),
            "visualization": {
                "type": final_state.get("chart_type", "table"),
                "config": final_state.get("chart_config", {}),
            },
            "query_history_id": query_history_id,  # For feedback submission
            "execution_log_id": step_logger.execution_id,  # For step logs viewing
        },
    }
    yield f"data: {json.dumps(final_event)}\n\n"

    # ========================================================================
    # 대화 히스토리에 현재 턴 저장
    # ========================================================================
    # 스트리밍이 완료된 후 대화 기록을 저장합니다.
    # 이를 통해 다음 질문에서 이전 대화 컨텍스트를 사용할 수 있습니다.
    if session_id and history:
        query_result = final_state.get("query_result", {})
        turn = ConversationTurn(
            user_query=user_query,
            generated_sql=final_state.get("generated_sql", ""),
            response=final_state.get("final_response", ""),
            result_summary=create_result_summary(query_result) if query_result else "",
            success=final_state.get("execution_success", False),
        )
        history.add_turn(turn)

        # Intent Stack 저장 (세션 간 누적 의도 유지)
        intent_stack_data = final_state.get("intent_stack", {})
        if intent_stack_data:
            history.set_intent_stack(intent_stack_data)

        # 대화 상태 및 유사도 저장 (Phase 2)
        conversation_state_data = final_state.get("conversation_state", {})
        if conversation_state_data:
            history.set_conversation_state(conversation_state_data)
        query_similarity = final_state.get("query_similarity", 1.0)
        history.set_query_similarity(query_similarity)
