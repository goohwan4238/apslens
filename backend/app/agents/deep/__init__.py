"""
Deep Agent Module for SQL Analysis with Human-in-the-Loop.
==========================================================

LangChain Deep Agents harness 패턴을 따르는 SQL 분석 에이전트입니다.
Middleware 아키텍처로 기능을 조합하여 확장 가능한 에이전트를 제공합니다.

주요 기능:
- Middleware 기반 기능 조합 (TodoList, HITL, Filesystem, Summarization)
- SQL 쿼리 실행 전 사용자 승인 (Human-in-the-Loop)
- 작업 계획 및 진행 추적 (TodoList)
- 결과 내보내기 (Filesystem)
- 컨텍스트 압축 (Summarization)

사용법:
>>> from app.agents.deep import create_deep_sql_agent, run_deep_agent
>>> agent = create_deep_sql_agent(
...     enable_planning=True,
...     interrupt_on=["query_execute"],
... )
>>> async for event in run_deep_agent_stream("RTF 90% 이하 조회"):
...     print(event)
"""

# 기존 Agent (호환성 유지)
from app.agents.deep.agent import (
    create_deep_sql_agent,
    run_deep_agent,
    run_deep_agent_stream,
    resume_deep_agent,
)

# Todo-Driven Agent V2 (새 아키텍처)
from app.agents.deep.agent_v2 import (
    run_deep_agent_v2,
    run_deep_agent_v2_stream,
    resume_deep_agent_v2,
)

# SubAgent-based Agent V3 (Deep Agent Harness)
from app.agents.deep.agent_v3 import (
    run_deep_agent_v3_stream,
    resume_deep_agent_v3,
    DeepAgentV3Config,
)

# Deep Agents Harness V4 (Official deepagents package)
from app.agents.deep.harness import (
    create_deep_agent_v4,
    DeepAgentV4Config,
    SSEAdapter,
    SSEEvent,
)

# Factory (새 아키텍처)
from app.agents.deep.factory import (
    create_deep_sql_agent as create_deep_sql_agent_v2,
    get_default_agent,
    get_full_featured_agent,
    get_minimal_agent,
)

# 설정
from app.agents.deep.config import (
    ApprovalDecision,
    DeepAgentConfig,
    DEFAULT_CONFIG,
)

# Middleware
from app.agents.deep.middleware import (
    AgentMiddleware,
    BaseMiddleware,
    MiddlewareConfig,
    MiddlewareStack,
    SQLSafetyMiddleware,
    HumanInTheLoopMiddleware,
    TodoListMiddleware,
    SummarizationMiddleware,
    FilesystemMiddleware,
)

# State
from app.agents.deep.state import (
    DeepSQLAgentState,
    TodoItem,
    TodoStatus,
    ExportedFile,
    ApprovalRequest,
    ApprovalDecision as ApprovalDecisionEnum,
    ApprovalHistoryItem,
    create_deep_initial_state,
)

__all__ = [
    # 기존 Agent
    "create_deep_sql_agent",
    "run_deep_agent",
    "run_deep_agent_stream",
    "resume_deep_agent",
    # Todo-Driven Agent V2
    "run_deep_agent_v2",
    "run_deep_agent_v2_stream",
    "resume_deep_agent_v2",
    # SubAgent-based Agent V3
    "run_deep_agent_v3_stream",
    "resume_deep_agent_v3",
    "DeepAgentV3Config",
    # Deep Agents Harness V4 (Official deepagents package)
    "create_deep_agent_v4",
    "DeepAgentV4Config",
    "SSEAdapter",
    "SSEEvent",
    # Factory (Middleware 아키텍처)
    "create_deep_sql_agent_v2",
    "get_default_agent",
    "get_full_featured_agent",
    "get_minimal_agent",
    # 설정
    "ApprovalDecision",
    "DeepAgentConfig",
    "DEFAULT_CONFIG",
    # Middleware
    "AgentMiddleware",
    "BaseMiddleware",
    "MiddlewareConfig",
    "MiddlewareStack",
    "SQLSafetyMiddleware",
    "HumanInTheLoopMiddleware",
    "TodoListMiddleware",
    "SummarizationMiddleware",
    "FilesystemMiddleware",
    # State
    "DeepSQLAgentState",
    "TodoItem",
    "TodoStatus",
    "ExportedFile",
    "ApprovalRequest",
    "ApprovalDecisionEnum",
    "ApprovalHistoryItem",
    "create_deep_initial_state",
]
