"""
Deep SQL Agent State Module.

DeepSQLAgentState는 기존 AgentState를 확장하여 Middleware 기능을 지원합니다.

확장 필드:
- TodoList: 작업 계획 및 진행 추적
- Filesystem: 파일 내보내기 기록
- Summarization: 대화 요약
- HITL: 승인 요청 및 이력

Usage:
    from app.agents.deep.state import (
        DeepSQLAgentState,
        TodoItem,
        TodoStatus,
        ExportedFile,
        ApprovalRequest,
        ApprovalDecision,
        ApprovalHistoryItem,
        create_deep_initial_state,
    )
"""

from app.agents.deep.state.schema import (
    DeepSQLAgentState,
    TodoItem,
    TodoStatus,
    ExportedFile,
    ApprovalRequest,
    ApprovalDecision,
    ApprovalHistoryItem,
    create_deep_initial_state,
)

__all__ = [
    "DeepSQLAgentState",
    "TodoItem",
    "TodoStatus",
    "ExportedFile",
    "ApprovalRequest",
    "ApprovalDecision",
    "ApprovalHistoryItem",
    "create_deep_initial_state",
]
