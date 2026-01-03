"""
Deep Agents Middleware System.

LangChain Deep Agents harness 패턴을 따르는 Middleware 아키텍처입니다.

Middleware Stack:
- SQLSafetyMiddleware: 위험 SQL 검사 (항상 활성화)
- HumanInTheLoopMiddleware: SQL 실행 전 승인
- TodoListMiddleware: 작업 계획 및 진행 추적
- SummarizationMiddleware: 컨텍스트 압축
- FilesystemMiddleware: 파일 내보내기

Usage:
    from app.agents.deep.middleware import (
        AgentMiddleware,
        BaseMiddleware,
        MiddlewareStack,
        SQLSafetyMiddleware,
        HumanInTheLoopMiddleware,
    )

    # Middleware 스택 구성
    stack = MiddlewareStack()
    stack.add(SQLSafetyMiddleware())
    stack.add(HumanInTheLoopMiddleware(interrupt_on=["query_execute"]))

    # 도구 및 프롬프트 수집
    tools = stack.collect_tools()
    prompt = stack.build_system_prompt(base_prompt)
"""

from app.agents.deep.middleware.protocol import AgentMiddleware, MiddlewareConfig
from app.agents.deep.middleware.base import BaseMiddleware, MiddlewareStack
from app.agents.deep.middleware.sql_safety import (
    SQLSafetyMiddleware,
    RiskLevel,
    get_sql_safety_middleware,
)
from app.agents.deep.middleware.human_in_the_loop import (
    HumanInTheLoopMiddleware,
    create_approval_response,
    get_hitl_middleware,
)
from app.agents.deep.middleware.todo_list import (
    TodoListMiddleware,
    get_todo_list_middleware,
)
from app.agents.deep.middleware.summarization import (
    SummarizationMiddleware,
    get_summarization_middleware,
)
from app.agents.deep.middleware.filesystem import (
    FilesystemMiddleware,
    get_filesystem_middleware,
)

__all__ = [
    # Protocol & Base
    "AgentMiddleware",
    "MiddlewareConfig",
    "BaseMiddleware",
    "MiddlewareStack",
    # SQL Safety
    "SQLSafetyMiddleware",
    "RiskLevel",
    "get_sql_safety_middleware",
    # Human-in-the-Loop
    "HumanInTheLoopMiddleware",
    "create_approval_response",
    "get_hitl_middleware",
    # TodoList
    "TodoListMiddleware",
    "get_todo_list_middleware",
    # Summarization
    "SummarizationMiddleware",
    "get_summarization_middleware",
    # Filesystem
    "FilesystemMiddleware",
    "get_filesystem_middleware",
]
