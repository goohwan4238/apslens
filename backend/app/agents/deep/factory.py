"""
Deep SQL Agent Factory.
=======================

LangChain Deep Agents harness 패턴을 따르는 Factory 함수입니다.
Middleware를 조합하여 에이전트를 생성합니다.

주요 기능:
- MiddlewareStack을 통한 기능 조합
- 설정 기반 Middleware 활성화/비활성화
- 확장 가능한 도구 및 프롬프트 통합

사용법:
>>> from app.agents.deep import create_deep_sql_agent
>>> agent = create_deep_sql_agent(
...     enable_planning=True,
...     enable_filesystem=True,
...     interrupt_on=["query_execute"],
... )
"""

import logging
from typing import Any, Dict, List, Optional

from langgraph.graph import END, StateGraph
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langchain_core.tools import BaseTool

from app.agents.deep.state import DeepSQLAgentState, create_deep_initial_state
from app.agents.deep.middleware import (
    BaseMiddleware,
    MiddlewareConfig,
    MiddlewareStack,
    SQLSafetyMiddleware,
    HumanInTheLoopMiddleware,
    TodoListMiddleware,
    SummarizationMiddleware,
    FilesystemMiddleware,
)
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

logger = logging.getLogger(__name__)


# ============================================================================
# 조건부 라우팅 함수
# ============================================================================


def after_execute(state: Dict[str, Any]) -> str:
    """SQL 실행 후 라우팅 결정."""
    if state.get("execution_success", False):
        return "result_evaluate"
    return "error_handler"


def after_error(state: Dict[str, Any]) -> str:
    """에러 처리 후 라우팅 결정."""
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
# Factory Function
# ============================================================================


def create_deep_sql_agent(
    # Middleware 설정
    enable_planning: bool = True,
    enable_filesystem: bool = False,
    enable_summarization: bool = True,
    # HITL 설정
    interrupt_on: Optional[List[str]] = None,
    auto_approve_safe: bool = False,
    # Summarization 설정
    summarization_threshold: int = 100_000,
    # Filesystem 설정
    workspace_path: str = "/exports",
    # LangGraph 설정
    checkpointer: Optional[BaseCheckpointSaver] = None,
    # 확장
    additional_tools: Optional[List[BaseTool]] = None,
    additional_middlewares: Optional[List[BaseMiddleware]] = None,
) -> StateGraph:
    """
    Deep SQL Agent를 생성합니다.

    Middleware를 조합하여 기능을 구성합니다:
    - TodoListMiddleware: 작업 계획 및 진행 추적
    - HumanInTheLoopMiddleware: SQL 실행 전 승인
    - SQLSafetyMiddleware: 위험 SQL 검사
    - SummarizationMiddleware: 컨텍스트 압축
    - FilesystemMiddleware: 파일 내보내기

    Args:
        enable_planning: TodoListMiddleware 활성화 (기본: True)
        enable_filesystem: FilesystemMiddleware 활성화 (기본: False)
        enable_summarization: SummarizationMiddleware 활성화 (기본: True)
        interrupt_on: 승인이 필요한 노드 목록 (기본: ["query_execute"])
        auto_approve_safe: 안전한 쿼리 자동 승인 (기본: False)
        summarization_threshold: 요약 시작 토큰 수 (기본: 100,000)
        workspace_path: 파일 작업 경로 (기본: "/exports")
        checkpointer: 상태 저장 체크포인터 (기본: MemorySaver)
        additional_tools: 추가 도구 목록
        additional_middlewares: 추가 Middleware 목록

    Returns:
        컴파일된 StateGraph 인스턴스

    Example:
        >>> agent = create_deep_sql_agent(
        ...     enable_planning=True,
        ...     interrupt_on=["query_execute"],
        ... )
        >>> config = {"configurable": {"thread_id": "session-1"}}
        >>> async for event in agent.astream(state, config):
        ...     print(event)
    """
    # 기본값 설정
    if interrupt_on is None:
        interrupt_on = ["query_execute"]
    if checkpointer is None:
        checkpointer = MemorySaver()

    # MiddlewareConfig 생성
    middleware_config = MiddlewareConfig(
        enable_planning=enable_planning,
        enable_filesystem=enable_filesystem,
        enable_summarization=enable_summarization,
        interrupt_on=interrupt_on,
        auto_approve_safe=auto_approve_safe,
        summarization_threshold=summarization_threshold,
        workspace_path=workspace_path,
    )

    # MiddlewareStack 구성
    middleware_stack = _build_middleware_stack(middleware_config, additional_middlewares)

    # 도구 수집
    all_tools = middleware_stack.collect_tools()
    if additional_tools:
        all_tools.extend(additional_tools)

    # 시스템 프롬프트 구성
    base_prompt = _get_base_system_prompt()
    system_prompt = middleware_stack.build_system_prompt(base_prompt)

    # StateGraph 생성
    workflow = _build_workflow(middleware_stack, all_tools, system_prompt)

    # 컴파일 (interrupt_before 설정)
    return workflow.compile(
        checkpointer=checkpointer,
        interrupt_before=interrupt_on,
    )


def _build_middleware_stack(
    config: MiddlewareConfig,
    additional: Optional[List[BaseMiddleware]] = None,
) -> MiddlewareStack:
    """
    설정에 따라 MiddlewareStack을 구성합니다.

    Middleware 순서:
    1. SQLSafetyMiddleware - 항상 첫 번째 (위험 SQL 차단)
    2. TodoListMiddleware - 계획 수립
    3. HumanInTheLoopMiddleware - 승인 요청
    4. SummarizationMiddleware - 컨텍스트 관리
    5. FilesystemMiddleware - 파일 내보내기
    """
    stack = MiddlewareStack()

    # SQLSafetyMiddleware는 항상 활성화
    stack.add(SQLSafetyMiddleware(
        auto_approve_low_risk=config.auto_approve_safe,
    ))

    # TodoListMiddleware
    if config.enable_planning:
        stack.add(TodoListMiddleware())

    # HumanInTheLoopMiddleware
    if config.interrupt_on:
        stack.add(HumanInTheLoopMiddleware(
            interrupt_on=config.interrupt_on,
            auto_approve_safe=config.auto_approve_safe,
        ))

    # SummarizationMiddleware
    if config.enable_summarization:
        stack.add(SummarizationMiddleware(
            threshold=config.summarization_threshold,
        ))

    # FilesystemMiddleware
    if config.enable_filesystem:
        stack.add(FilesystemMiddleware(
            workspace_path=config.workspace_path,
        ))

    # 추가 Middleware
    if additional:
        for middleware in additional:
            stack.add(middleware)

    logger.info(
        f"MiddlewareStack configured with {len(stack.middlewares)} middlewares: "
        f"{[m.name for m in stack.middlewares]}"
    )

    return stack


def _build_workflow(
    middleware_stack: MiddlewareStack,
    tools: List[BaseTool],
    system_prompt: str,
) -> StateGraph:
    """
    StateGraph를 구성합니다.

    Args:
        middleware_stack: 구성된 Middleware 스택
        tools: 전체 도구 목록
        system_prompt: 시스템 프롬프트

    Returns:
        컴파일되지 않은 StateGraph
    """
    # DeepSQLAgentState를 사용하는 StateGraph 생성
    workflow = StateGraph(DeepSQLAgentState)

    # 기본 노드 추가
    workflow.add_node("query_rewrite", query_rewrite_node)
    workflow.add_node("glossary_pre_search", glossary_pre_search_node)
    workflow.add_node("schema_search", schema_search_node)
    workflow.add_node("query_generate", query_generate_node)
    workflow.add_node("query_execute", query_execute_node)
    workflow.add_node("result_evaluate", result_evaluate_node)
    workflow.add_node("visualize", visualize_node)
    workflow.add_node("response_generate", response_generate_node)
    workflow.add_node("error_handler", error_handler_node)

    # TODO: Middleware 도구 노드 추가 (Phase 3, 5)
    # 예: write_todos, read_todos, export_result 등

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

    return workflow


def _get_base_system_prompt() -> str:
    """
    기본 시스템 프롬프트를 반환합니다.

    Middleware가 추가 지시사항을 append 합니다.
    """
    return """You are an expert SQL analyst assistant.
Your task is to help users query and analyze data from their database.

Follow these principles:
1. Generate safe, read-only SQL queries (SELECT only)
2. Explain your reasoning and the SQL you generate
3. Provide clear, actionable insights from query results
4. Ask for clarification if the user's request is ambiguous
"""


# ============================================================================
# 편의 함수
# ============================================================================


def get_default_agent(
    checkpointer: Optional[BaseCheckpointSaver] = None,
) -> StateGraph:
    """
    기본 설정의 Deep SQL Agent를 반환합니다.

    - TodoList: 활성화
    - HITL: query_execute에서 승인 요청
    - Summarization: 활성화
    - Filesystem: 비활성화
    """
    return create_deep_sql_agent(
        enable_planning=True,
        enable_filesystem=False,
        enable_summarization=True,
        interrupt_on=["query_execute"],
        checkpointer=checkpointer,
    )


def get_full_featured_agent(
    checkpointer: Optional[BaseCheckpointSaver] = None,
) -> StateGraph:
    """
    모든 기능이 활성화된 Deep SQL Agent를 반환합니다.
    """
    return create_deep_sql_agent(
        enable_planning=True,
        enable_filesystem=True,
        enable_summarization=True,
        interrupt_on=["query_execute"],
        checkpointer=checkpointer,
    )


def get_minimal_agent(
    checkpointer: Optional[BaseCheckpointSaver] = None,
) -> StateGraph:
    """
    최소 기능의 Deep SQL Agent를 반환합니다.

    - 모든 Middleware 비활성화
    - HITL만 활성화
    """
    return create_deep_sql_agent(
        enable_planning=False,
        enable_filesystem=False,
        enable_summarization=False,
        interrupt_on=["query_execute"],
        checkpointer=checkpointer,
    )
