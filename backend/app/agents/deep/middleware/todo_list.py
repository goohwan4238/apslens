"""
TodoList Middleware.
====================

에이전트가 작업 계획을 수립하고 진행 상황을 추적하는 Middleware입니다.

기능:
- write_todos: 작업 계획 등록
- read_todos: 현재 작업 목록 조회
- update_todo: 작업 상태 업데이트
- 자동 상태 동기화

Usage:
    >>> middleware = TodoListMiddleware()
    >>> tools = middleware.tools  # [write_todos, read_todos, update_todo]
    >>> prompt_addition = middleware.system_prompt_addition
"""

from typing import Any, Dict, List, Optional, Tuple

from langchain_core.tools import BaseTool

from app.agents.deep.middleware.base import BaseMiddleware
from app.agents.deep.tools.todo_tools import (
    create_todo_tools,
    get_todo_state,
    sync_todos_with_state,
    load_todos_from_state,
)


class TodoListMiddleware(BaseMiddleware):
    """
    TodoList Middleware.

    에이전트에게 작업 계획 및 추적 기능을 제공합니다.
    Deep Agents harness의 Planning 패턴을 구현합니다.

    Attributes:
        require_plan: 작업 시작 전 계획 필수 여부
        auto_sync: 상태 자동 동기화 여부
    """

    def __init__(
        self,
        require_plan: bool = False,
        auto_sync: bool = True,
    ):
        """
        TodoListMiddleware 초기화.

        Args:
            require_plan: 작업 전 계획 필수 (기본: False)
            auto_sync: 에이전트 상태와 자동 동기화 (기본: True)
        """
        self.require_plan = require_plan
        self.auto_sync = auto_sync
        self._tools = create_todo_tools()

    @property
    def name(self) -> str:
        """Middleware 이름."""
        return "todo_list"

    @property
    def tools(self) -> List[BaseTool]:
        """제공하는 도구 목록."""
        return self._tools

    @property
    def system_prompt_addition(self) -> str:
        """시스템 프롬프트 추가."""
        base_prompt = """
## Task Planning
You have access to task planning tools:

1. **write_todos**: Register your work plan
   - Break down the user's request into clear steps
   - Example steps: "Search tables" → "Generate SQL" → "Analyze results" → "Create visualization"

2. **read_todos**: Check current progress
   - View all tasks or filter by status
   - Statuses: pending, in_progress, completed, blocked

3. **update_todo**: Update task status
   - Mark 'in_progress' when starting
   - Mark 'completed' when done
   - Add metadata for important results

Best Practices:
- Create a plan before starting complex queries
- Update status as you progress
- Include relevant metadata (e.g., table count, row count)
"""
        if self.require_plan:
            base_prompt += """
IMPORTANT: You MUST create a plan using write_todos before executing any SQL query.
"""
        return base_prompt

    @property
    def state_schema_additions(self) -> Dict[str, Any]:
        """상태 스키마 추가."""
        return {
            "todos": [],
            "current_plan": "",
        }

    async def before_agent(
        self,
        state: Dict[str, Any],
        config: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        """
        에이전트 실행 전 Todo 상태 로드.

        체크포인터에서 복구된 상태가 있으면 로드합니다.
        """
        if self.auto_sync:
            # 기존 상태에서 Todo 로드
            load_todos_from_state(state)
        return None

    async def wrap_tool_call(
        self,
        state: Dict[str, Any],
        tool_name: str,
        tool_input: Any,
        tool_output: Any,
    ) -> Tuple[Any, Optional[Dict[str, Any]]]:
        """
        도구 호출 후 Todo 상태 동기화.

        Todo 도구 호출 후 에이전트 상태를 업데이트합니다.
        """
        if self.auto_sync and tool_name in ["write_todos", "update_todo"]:
            # Todo 상태를 에이전트 상태에 동기화
            todo_state = get_todo_state()
            state_update = {
                "todos": [t.to_dict() for t in todo_state.todos],
                "current_plan": todo_state.current_plan,
            }
            return tool_output, state_update

        return tool_output, None

    def check_plan_exists(self, state: Dict[str, Any]) -> bool:
        """
        계획이 등록되어 있는지 확인합니다.

        Args:
            state: 에이전트 상태

        Returns:
            계획 존재 여부
        """
        todos = state.get("todos", [])
        return len(todos) > 0

    def get_progress_summary(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """
        현재 진행 상황 요약을 반환합니다.

        Args:
            state: 에이전트 상태

        Returns:
            진행 상황 요약 딕셔너리
        """
        todos = state.get("todos", [])
        if not todos:
            return {
                "total": 0,
                "completed": 0,
                "in_progress": 0,
                "pending": 0,
                "blocked": 0,
                "progress_percent": 0,
            }

        completed = sum(1 for t in todos if t.get("status") == "completed")
        in_progress = sum(1 for t in todos if t.get("status") == "in_progress")
        pending = sum(1 for t in todos if t.get("status") == "pending")
        blocked = sum(1 for t in todos if t.get("status") == "blocked")
        total = len(todos)

        return {
            "total": total,
            "completed": completed,
            "in_progress": in_progress,
            "pending": pending,
            "blocked": blocked,
            "progress_percent": (completed * 100 // total) if total > 0 else 0,
        }


# 싱글톤 인스턴스
_todo_list_middleware: Optional[TodoListMiddleware] = None


def get_todo_list_middleware(
    require_plan: bool = False,
    auto_sync: bool = True,
) -> TodoListMiddleware:
    """
    TodoList Middleware 인스턴스를 반환합니다.
    """
    global _todo_list_middleware
    if _todo_list_middleware is None:
        _todo_list_middleware = TodoListMiddleware(
            require_plan=require_plan,
            auto_sync=auto_sync,
        )
    return _todo_list_middleware
