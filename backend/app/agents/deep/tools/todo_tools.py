"""
Todo Tools for Deep Agent.
==========================

에이전트가 작업 계획을 수립하고 진행 상황을 추적하는 도구입니다.

도구:
- write_todos: 작업 목록 작성
- read_todos: 현재 작업 목록 조회
- update_todo: 개별 작업 상태 업데이트

Usage:
    # 에이전트가 직접 호출
    await write_todos.ainvoke({
        "todos": [
            {"description": "관련 테이블 검색"},
            {"description": "SQL 생성"},
            {"description": "결과 시각화"}
        ]
    })
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional, Type

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field


class TodoStatus(str, Enum):
    """Todo 항목 상태."""
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    BLOCKED = "blocked"


@dataclass
class TodoItem:
    """Todo 항목."""
    id: str
    description: str
    status: TodoStatus = TodoStatus.PENDING
    created_at: datetime = field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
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
        return cls(
            id=data["id"],
            description=data["description"],
            status=TodoStatus(data.get("status", "pending")),
            created_at=datetime.fromisoformat(data["created_at"]) if data.get("created_at") else datetime.utcnow(),
            completed_at=datetime.fromisoformat(data["completed_at"]) if data.get("completed_at") else None,
            metadata=data.get("metadata", {}),
        )


class WriteTodosInput(BaseModel):
    """write_todos 도구 입력 스키마."""

    todos: List[Dict[str, Any]] = Field(
        description="작업 목록. 각 항목은 'description' 필드가 필수입니다. "
        "예: [{'description': '테이블 검색'}, {'description': 'SQL 생성'}]"
    )
    plan_summary: str = Field(
        default="",
        description="전체 계획 요약. 예: '사용자 질문을 분석하여 매출 데이터를 조회합니다.'",
    )


class ReadTodosInput(BaseModel):
    """read_todos 도구 입력 스키마."""

    status_filter: Optional[str] = Field(
        default=None,
        description="필터링할 상태. 'pending', 'in_progress', 'completed', 'blocked' 중 하나. "
        "None이면 전체 조회.",
    )


class UpdateTodoInput(BaseModel):
    """update_todo 도구 입력 스키마."""

    todo_id: str = Field(description="업데이트할 작업 ID")
    status: str = Field(
        description="새 상태. 'pending', 'in_progress', 'completed', 'blocked' 중 하나."
    )
    metadata: Optional[Dict[str, Any]] = Field(
        default=None,
        description="추가 메타데이터. 예: {'result_count': 5}",
    )


class TodoToolsState:
    """
    Todo 도구들이 공유하는 상태.

    싱글톤 패턴으로 에이전트 실행 중 상태를 유지합니다.
    """

    def __init__(self):
        self.todos: List[TodoItem] = []
        self.current_plan: str = ""

    def reset(self):
        """상태 초기화."""
        self.todos = []
        self.current_plan = ""

    def to_state_dict(self) -> Dict[str, Any]:
        """상태를 딕셔너리로 변환."""
        return {
            "todos": [t.to_dict() for t in self.todos],
            "current_plan": self.current_plan,
        }

    def from_state_dict(self, state: Dict[str, Any]):
        """딕셔너리에서 상태 복원."""
        self.todos = [
            TodoItem.from_dict(t) for t in state.get("todos", [])
        ]
        self.current_plan = state.get("current_plan", "")


# 싱글톤 인스턴스
_todo_state: Optional[TodoToolsState] = None


def get_todo_state() -> TodoToolsState:
    """Todo 상태 싱글톤 인스턴스를 반환합니다."""
    global _todo_state
    if _todo_state is None:
        _todo_state = TodoToolsState()
    return _todo_state


def _write_todos(todos: List[Dict[str, Any]], plan_summary: str = "") -> str:
    """
    작업 목록을 작성합니다.

    기존 목록을 대체합니다. 각 작업에는 고유 ID가 부여됩니다.

    Args:
        todos: 작업 목록
        plan_summary: 계획 요약

    Returns:
        작성된 작업 목록 요약
    """
    state = get_todo_state()
    now = datetime.utcnow()

    # 새 Todo 항목 생성
    new_todos = []
    for i, todo_data in enumerate(todos):
        todo = TodoItem(
            id=f"todo_{uuid.uuid4().hex[:8]}",
            description=todo_data.get("description", f"Task {i + 1}"),
            status=TodoStatus(todo_data.get("status", "pending")),
            created_at=now,
            metadata=todo_data.get("metadata", {}),
        )
        new_todos.append(todo)

    state.todos = new_todos
    state.current_plan = plan_summary

    # 요약 반환
    todo_list = "\n".join(
        f"  [{i + 1}] {t.description} (ID: {t.id})"
        for i, t in enumerate(state.todos)
    )

    return f"""작업 계획이 등록되었습니다.

계획: {plan_summary or '(계획 요약 없음)'}

작업 목록 ({len(state.todos)}개):
{todo_list}

'update_todo' 도구로 각 작업의 상태를 업데이트하세요."""


def _read_todos(status_filter: Optional[str] = None) -> str:
    """
    현재 작업 목록을 조회합니다.

    Args:
        status_filter: 필터링할 상태 (선택적)

    Returns:
        작업 목록 문자열
    """
    state = get_todo_state()

    if not state.todos:
        return "등록된 작업이 없습니다. 'write_todos' 도구로 작업 계획을 등록하세요."

    # 필터링
    todos = state.todos
    if status_filter:
        try:
            filter_status = TodoStatus(status_filter)
            todos = [t for t in todos if t.status == filter_status]
        except ValueError:
            return f"잘못된 상태 값입니다: {status_filter}. " \
                   f"'pending', 'in_progress', 'completed', 'blocked' 중 하나를 사용하세요."

    if not todos:
        return f"'{status_filter}' 상태의 작업이 없습니다."

    # 상태별 아이콘
    status_icons = {
        TodoStatus.PENDING: "⏳",
        TodoStatus.IN_PROGRESS: "🔄",
        TodoStatus.COMPLETED: "✅",
        TodoStatus.BLOCKED: "🚫",
    }

    # 작업 목록 포맷
    lines = []
    for todo in todos:
        icon = status_icons.get(todo.status, "•")
        meta = f" ({todo.metadata})" if todo.metadata else ""
        lines.append(f"  {icon} [{todo.id}] {todo.description}{meta}")

    # 통계
    total = len(state.todos)
    completed = sum(1 for t in state.todos if t.status == TodoStatus.COMPLETED)
    in_progress = sum(1 for t in state.todos if t.status == TodoStatus.IN_PROGRESS)

    return f"""현재 계획: {state.current_plan or '(계획 요약 없음)'}

진행 상황: {completed}/{total} 완료, {in_progress}개 진행 중

작업 목록:
{chr(10).join(lines)}"""


def _update_todo(
    todo_id: str,
    status: str,
    metadata: Optional[Dict[str, Any]] = None,
) -> str:
    """
    작업 상태를 업데이트합니다.

    Args:
        todo_id: 작업 ID
        status: 새 상태
        metadata: 추가 메타데이터

    Returns:
        업데이트 결과
    """
    state = get_todo_state()

    # 작업 찾기
    target_todo = None
    for todo in state.todos:
        if todo.id == todo_id:
            target_todo = todo
            break

    if target_todo is None:
        available_ids = [t.id for t in state.todos]
        return f"작업을 찾을 수 없습니다: {todo_id}\n사용 가능한 ID: {available_ids}"

    # 상태 업데이트
    try:
        new_status = TodoStatus(status)
    except ValueError:
        return f"잘못된 상태 값입니다: {status}. " \
               f"'pending', 'in_progress', 'completed', 'blocked' 중 하나를 사용하세요."

    old_status = target_todo.status
    target_todo.status = new_status

    # 완료 시간 기록
    if new_status == TodoStatus.COMPLETED:
        target_todo.completed_at = datetime.utcnow()

    # 메타데이터 업데이트
    if metadata:
        target_todo.metadata.update(metadata)

    # 진행 상황 계산
    total = len(state.todos)
    completed = sum(1 for t in state.todos if t.status == TodoStatus.COMPLETED)

    return f"""작업 상태가 업데이트되었습니다.

ID: {todo_id}
설명: {target_todo.description}
상태: {old_status.value} → {new_status.value}

전체 진행: {completed}/{total} 완료 ({completed * 100 // total}%)"""


# 도구 인스턴스 생성
write_todos_tool = StructuredTool.from_function(
    func=_write_todos,
    name="write_todos",
    description="작업 계획을 등록합니다. 사용자 질문을 해결하기 위한 단계별 작업 목록을 작성하세요. "
    "예: 테이블 검색 → SQL 생성 → 결과 분석 → 시각화",
    args_schema=WriteTodosInput,
    return_direct=False,
)

read_todos_tool = StructuredTool.from_function(
    func=_read_todos,
    name="read_todos",
    description="현재 작업 목록과 진행 상황을 조회합니다. "
    "특정 상태만 조회하려면 status_filter를 사용하세요.",
    args_schema=ReadTodosInput,
    return_direct=False,
)

update_todo_tool = StructuredTool.from_function(
    func=_update_todo,
    name="update_todo",
    description="개별 작업의 상태를 업데이트합니다. "
    "작업 시작 시 'in_progress', 완료 시 'completed'로 변경하세요.",
    args_schema=UpdateTodoInput,
    return_direct=False,
)


def create_todo_tools() -> List[BaseTool]:
    """
    Todo 관련 도구 목록을 반환합니다.

    Returns:
        [write_todos, read_todos, update_todo] 도구 리스트
    """
    return [write_todos_tool, read_todos_tool, update_todo_tool]


def sync_todos_with_state(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    에이전트 상태와 Todo 상태를 동기화합니다.

    Args:
        state: 에이전트 상태

    Returns:
        업데이트된 상태
    """
    todo_state = get_todo_state()
    return {
        **state,
        "todos": [t.to_dict() for t in todo_state.todos],
        "current_plan": todo_state.current_plan,
    }


def load_todos_from_state(state: Dict[str, Any]):
    """
    에이전트 상태에서 Todo를 로드합니다.

    Args:
        state: 에이전트 상태
    """
    todo_state = get_todo_state()
    todo_state.from_state_dict(state)
