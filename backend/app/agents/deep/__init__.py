"""
Deep Agent Module - V4 Only.
============================

LangChain Deep Agents harness 패턴을 따르는 SQL 분석 에이전트입니다.
deepagents 패키지를 사용한 공식 V4 구현만 제공합니다.

주요 기능:
- write_todos 도구로 계획 수립
- task() 도구로 SubAgent 위임
- interrupt_on으로 Human-in-the-Loop 처리
- SSE 스트리밍 지원

사용법:
>>> from app.agents.deep import create_deep_agent_v4, DeepAgentV4Config
>>> config = DeepAgentV4Config(
...     model="gpt-4o",
...     require_plan_approval=True,
...     require_sql_approval=True,
... )
>>> agent = create_deep_agent_v4(config)
"""

# Deep Agents Harness V4 (Official deepagents package)
from app.agents.deep.harness import (
    create_deep_agent_v4,
    DeepAgentV4Config,
    SSEAdapter,
    SSEEvent,
    SSEEventType,
    format_sse,
)

# 설정 (ApprovalDecision for validation)
from app.agents.deep.config import (
    ApprovalDecision,
    ApprovalResponse,
)

__all__ = [
    # Deep Agents Harness V4
    "create_deep_agent_v4",
    "DeepAgentV4Config",
    "SSEAdapter",
    "SSEEvent",
    "SSEEventType",
    "format_sse",
    # 설정
    "ApprovalDecision",
    "ApprovalResponse",
]
