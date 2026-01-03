"""
DeepSQLAgentState Schema Definition.

LangChain Deep Agents harness 패턴을 따르는 확장된 상태 스키마입니다.
기존 AgentState의 모든 필드를 포함하며 Middleware 기능을 위한 추가 필드를 정의합니다.

확장 섹션:
-----------
[17] TodoList - 작업 계획 및 진행 추적
[18] Filesystem - 파일 내보내기
[19] Summarization - 컨텍스트 압축
[20] Human-in-the-Loop - SQL 실행 승인

Example:
    >>> from app.agents.deep.state import create_deep_initial_state
    >>> state = create_deep_initial_state("월별 매출 보여줘", session_id="abc123")
    >>> # state에는 todos, exported_files, pending_approval 등 추가 필드 포함
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from app.agents.state import AgentState, NodeProgress, NodeType, create_initial_state


class TodoStatus(str, Enum):
    """
    Todo 항목의 상태.

    Deep Agents TodoListMiddleware에서 작업 진행 추적에 사용됩니다.
    """

    PENDING = "pending"
    """아직 시작하지 않음"""

    IN_PROGRESS = "in_progress"
    """현재 진행 중"""

    COMPLETED = "completed"
    """완료됨"""

    BLOCKED = "blocked"
    """차단됨 (외부 의존성 대기)"""


@dataclass
class TodoItem:
    """
    개별 작업 항목.

    에이전트가 계획한 작업 단위를 추적합니다.
    TodoListMiddleware의 write_todos 도구로 생성됩니다.

    Attributes:
        id: 고유 식별자 (자동 생성)
        description: 작업 설명
        status: 현재 상태
        created_at: 생성 시간
        completed_at: 완료 시간
        metadata: 추가 메타데이터 (예: SQL, 결과 요약)
    """

    id: str
    description: str
    status: TodoStatus = TodoStatus.PENDING
    created_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """딕셔너리로 변환."""
        return {
            "id": self.id,
            "description": self.description,
            "status": self.status.value,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "TodoItem":
        """딕셔너리에서 생성."""
        return cls(
            id=data["id"],
            description=data["description"],
            status=TodoStatus(data.get("status", "pending")),
            created_at=(
                datetime.fromisoformat(data["created_at"])
                if data.get("created_at")
                else None
            ),
            completed_at=(
                datetime.fromisoformat(data["completed_at"])
                if data.get("completed_at")
                else None
            ),
            metadata=data.get("metadata", {}),
        )


@dataclass
class ExportedFile:
    """
    내보낸 파일 정보.

    FilesystemMiddleware의 export_result/write_file 도구로 생성된
    파일의 메타데이터를 추적합니다.

    Attributes:
        filename: 파일명
        path: 전체 경로
        format: 파일 형식 (csv, xlsx, json 등)
        size_bytes: 파일 크기
        created_at: 생성 시간
        row_count: 데이터 행 수 (해당되는 경우)
        description: 파일 설명
    """

    filename: str
    path: str
    format: str
    size_bytes: int = 0
    created_at: Optional[datetime] = None
    row_count: Optional[int] = None
    description: str = ""

    def to_dict(self) -> Dict[str, Any]:
        """딕셔너리로 변환."""
        return {
            "filename": self.filename,
            "path": self.path,
            "format": self.format,
            "size_bytes": self.size_bytes,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "row_count": self.row_count,
            "description": self.description,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ExportedFile":
        """딕셔너리에서 생성."""
        return cls(
            filename=data["filename"],
            path=data["path"],
            format=data["format"],
            size_bytes=data.get("size_bytes", 0),
            created_at=(
                datetime.fromisoformat(data["created_at"])
                if data.get("created_at")
                else None
            ),
            row_count=data.get("row_count"),
            description=data.get("description", ""),
        )


class ApprovalDecision(str, Enum):
    """
    승인 결정 유형.

    Human-in-the-Loop에서 사용자의 결정을 나타냅니다.
    """

    APPROVED = "approved"
    """승인: 원래 SQL 그대로 실행"""

    EDITED = "edited"
    """수정 후 승인: 사용자가 SQL 수정"""

    REJECTED = "rejected"
    """거절: 실행하지 않음"""


@dataclass
class ApprovalRequest:
    """
    SQL 실행 승인 요청.

    HumanInTheLoopMiddleware가 query_execute 전에 생성합니다.
    사용자 승인을 기다리는 동안 상태에 저장됩니다.

    Attributes:
        sql: 실행 대기 중인 SQL
        explanation: SQL 설명
        risk_level: 위험 수준 (low, medium, high)
        risk_factors: 감지된 위험 요소들
        created_at: 요청 생성 시간
        request_id: 고유 요청 ID
    """

    sql: str
    explanation: str = ""
    risk_level: str = "low"
    risk_factors: List[str] = field(default_factory=list)
    created_at: Optional[datetime] = None
    request_id: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """딕셔너리로 변환."""
        return {
            "sql": self.sql,
            "explanation": self.explanation,
            "risk_level": self.risk_level,
            "risk_factors": self.risk_factors,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "request_id": self.request_id,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ApprovalRequest":
        """딕셔너리에서 생성."""
        return cls(
            sql=data["sql"],
            explanation=data.get("explanation", ""),
            risk_level=data.get("risk_level", "low"),
            risk_factors=data.get("risk_factors", []),
            created_at=(
                datetime.fromisoformat(data["created_at"])
                if data.get("created_at")
                else None
            ),
            request_id=data.get("request_id"),
        )


@dataclass
class ApprovalHistoryItem:
    """
    승인 이력 항목.

    과거 승인 결정을 기록합니다.
    """

    request: ApprovalRequest
    decision: ApprovalDecision
    edited_sql: Optional[str] = None
    feedback: str = ""
    decided_at: Optional[datetime] = None

    def to_dict(self) -> Dict[str, Any]:
        """딕셔너리로 변환."""
        return {
            "request": self.request.to_dict(),
            "decision": self.decision.value,
            "edited_sql": self.edited_sql,
            "feedback": self.feedback,
            "decided_at": self.decided_at.isoformat() if self.decided_at else None,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ApprovalHistoryItem":
        """딕셔너리에서 생성."""
        return cls(
            request=ApprovalRequest.from_dict(data["request"]),
            decision=ApprovalDecision(data["decision"]),
            edited_sql=data.get("edited_sql"),
            feedback=data.get("feedback", ""),
            decided_at=(
                datetime.fromisoformat(data["decided_at"])
                if data.get("decided_at")
                else None
            ),
        )


class DeepSQLAgentState(AgentState):
    """
    Deep SQL Agent의 확장된 상태.

    기존 AgentState의 모든 필드를 상속하고,
    Deep Agents Middleware를 위한 추가 필드를 정의합니다.

    추가 카테고리:

    [17] TodoList - 작업 계획
    --------------------------
    - todos: 작업 항목 목록
    - current_plan: 현재 계획 요약

    [18] Filesystem - 파일 관리
    ---------------------------
    - exported_files: 내보낸 파일 목록
    - workspace_path: 작업 디렉토리

    [19] Summarization - 컨텍스트 관리
    -----------------------------------
    - conversation_summary: 압축된 대화 요약
    - total_tokens_used: 사용된 총 토큰 수
    - summarization_count: 압축 횟수

    [20] Human-in-the-Loop - 승인 관리
    -----------------------------------
    - pending_approval: 대기 중인 승인 요청
    - approval_history: 승인 이력
    - auto_approve_enabled: 자동 승인 활성화 여부
    """

    # ========================================
    # [17] TodoList (작업 계획)
    # ========================================
    todos: List[Dict[str, Any]] = []
    """
    작업 항목 목록 (직렬화된 TodoItem).

    에이전트가 계획한 작업들을 추적합니다.
    TodoListMiddleware의 write_todos 도구로 관리됩니다.

    구조:
    [
        {
            "id": "todo_1",
            "description": "관련 테이블 검색",
            "status": "completed",
            "created_at": "2024-01-15T10:00:00",
            "completed_at": "2024-01-15T10:00:05",
            "metadata": {"tables_found": 3}
        },
        ...
    ]
    """

    current_plan: str = ""
    """
    현재 계획 요약.

    에이전트가 사용자 질문을 해결하기 위한 전체 계획을 자연어로 설명.
    예: "1. 매출 테이블 검색 2. 월별 집계 SQL 생성 3. 결과 시각화"
    """

    # ========================================
    # [18] Filesystem (파일 관리)
    # ========================================
    exported_files: List[Dict[str, Any]] = []
    """
    내보낸 파일 목록 (직렬화된 ExportedFile).

    FilesystemMiddleware로 생성된 파일들을 추적합니다.

    구조:
    [
        {
            "filename": "monthly_sales.csv",
            "path": "/exports/monthly_sales.csv",
            "format": "csv",
            "size_bytes": 1024,
            "row_count": 12
        }
    ]
    """

    workspace_path: str = ""
    """
    파일 작업 디렉토리.

    FilesystemMiddleware가 파일을 생성하는 기본 경로.
    """

    # ========================================
    # [19] Summarization (컨텍스트 관리)
    # ========================================
    conversation_summary: str = ""
    """
    압축된 대화 요약.

    SummarizationMiddleware가 토큰 한도에 도달했을 때
    이전 대화를 요약하여 저장합니다.

    예: "사용자는 2024년 월별 매출을 조회했고,
        특히 서울 지역과 전자제품 카테고리에 관심을 보였습니다."
    """

    total_tokens_used: int = 0
    """
    현재 대화에서 사용된 총 토큰 수 추정치.

    SummarizationMiddleware가 압축 시점을 결정하는 데 사용.
    """

    summarization_count: int = 0
    """
    대화 중 수행된 요약 횟수.

    디버깅 및 모니터링 용도.
    """

    # ========================================
    # [20] Human-in-the-Loop (승인 관리)
    # ========================================
    pending_approval: Optional[Dict[str, Any]] = None
    """
    대기 중인 승인 요청 (직렬화된 ApprovalRequest).

    HumanInTheLoopMiddleware가 query_execute 전에 설정합니다.
    사용자가 승인/수정/거절할 때까지 에이전트가 일시 중지됩니다.

    구조:
    {
        "sql": "SELECT * FROM sales WHERE date >= '2024-01-01'",
        "explanation": "2024년 이후 매출 데이터 조회",
        "risk_level": "low",
        "risk_factors": [],
        "request_id": "req_abc123"
    }
    """

    approval_history: List[Dict[str, Any]] = []
    """
    승인 이력 (직렬화된 ApprovalHistoryItem 목록).

    이 세션에서의 모든 승인 결정을 기록합니다.

    구조:
    [
        {
            "request": {...},
            "decision": "approved",
            "edited_sql": null,
            "feedback": "",
            "decided_at": "2024-01-15T10:00:10"
        }
    ]
    """

    auto_approve_enabled: bool = False
    """
    안전한 쿼리 자동 승인 활성화 여부.

    True면 risk_level이 "low"인 쿼리는 사용자 확인 없이 실행.
    MiddlewareConfig.auto_approve_safe로 설정됩니다.
    """


def create_deep_initial_state(
    user_query: str,
    session_id: Optional[str] = None,
    llm_model: Optional[str] = None,
    target_id: Optional[str] = None,
    domain_context_override: Optional[str] = None,
    workspace_path: str = "/exports",
    auto_approve_safe: bool = False,
) -> Dict[str, Any]:
    """
    Deep SQL Agent를 위한 초기 상태를 생성합니다.

    기존 create_initial_state를 호출하고 Middleware 확장 필드를 추가합니다.

    Args:
        user_query: 사용자가 입력한 자연어 질문
        session_id: 선택적 세션 식별자
        llm_model: 사용할 LLM 모델명
        target_id: 대상 데이터베이스 ID
        domain_context_override: ReAct 에이전트에서 전달된 도메인 컨텍스트
        workspace_path: 파일 작업 디렉토리 (기본: /exports)
        auto_approve_safe: 안전한 쿼리 자동 승인 여부

    Returns:
        Dict: DeepSQLAgentState 필드를 포함하는 딕셔너리

    Example:
        >>> state = create_deep_initial_state(
        ...     "월별 매출 보여줘",
        ...     session_id="abc123",
        ...     auto_approve_safe=True
        ... )
        >>> deep_agent.invoke(state)
    """
    # 기존 초기 상태 생성
    base_state = create_initial_state(
        user_query=user_query,
        session_id=session_id,
        llm_model=llm_model,
        target_id=target_id,
        domain_context_override=domain_context_override,
    )

    # Middleware 확장 필드 추가
    deep_extensions = {
        # TodoList
        "todos": [],
        "current_plan": "",
        # Filesystem
        "exported_files": [],
        "workspace_path": workspace_path,
        # Summarization
        "conversation_summary": "",
        "total_tokens_used": 0,
        "summarization_count": 0,
        # Human-in-the-Loop
        "pending_approval": None,
        "approval_history": [],
        "auto_approve_enabled": auto_approve_safe,
    }

    return {**base_state, **deep_extensions}


# =============================================================================
# V3 Extensions for SubAgent-based Architecture
# =============================================================================

class SubagentStatus(str, Enum):
    """SubAgent 실행 상태."""

    PENDING = "pending"
    """대기 중"""

    RUNNING = "running"
    """실행 중"""

    COMPLETED = "completed"
    """완료됨"""

    FAILED = "failed"
    """실패"""

    WAITING_APPROVAL = "waiting_approval"
    """승인 대기 중"""


@dataclass
class SubagentExecution:
    """SubAgent 실행 정보."""

    subagent_name: str
    status: SubagentStatus
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    result: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "subagent_name": self.subagent_name,
            "status": self.status.value,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "result": self.result,
            "error": self.error,
        }


def create_deep_initial_state_v3(
    user_query: str,
    session_id: Optional[str] = None,
    llm_model: Optional[str] = None,
    target_id: Optional[str] = None,
    domain_context_override: Optional[str] = None,
    workspace_path: str = "/exports",
    auto_approve_safe: bool = False,
) -> Dict[str, Any]:
    """
    Deep SQL Agent V3를 위한 초기 상태를 생성합니다.

    V2 상태에 SubAgent 관련 필드를 추가합니다.

    Args:
        user_query: 사용자가 입력한 자연어 질문
        session_id: 선택적 세션 식별자
        llm_model: 사용할 LLM 모델명
        target_id: 대상 데이터베이스 ID
        domain_context_override: 도메인 컨텍스트
        workspace_path: 파일 작업 디렉토리
        auto_approve_safe: 안전한 쿼리 자동 승인 여부

    Returns:
        Dict: V3 상태 필드를 포함하는 딕셔너리
    """
    # V2 상태 생성
    base_state = create_deep_initial_state(
        user_query=user_query,
        session_id=session_id,
        llm_model=llm_model,
        target_id=target_id,
        domain_context_override=domain_context_override,
        workspace_path=workspace_path,
        auto_approve_safe=auto_approve_safe,
    )

    # V3 확장 필드 추가
    v3_extensions = {
        # Plan Approval (FR-02)
        "plan_approved": False,
        "plan_feedback": None,

        # SubAgent Results
        "glossary_result": None,
        "sql_result": None,
        "viz_result": None,

        # SubAgent Execution Tracking
        "current_subagent": None,
        "subagent_history": [],

        # Current Todo Index (for sequential execution)
        "current_todo_index": 0,

        # Execution Control
        "interrupted": False,
        "interrupt_reason": None,
    }

    return {**base_state, **v3_extensions}
