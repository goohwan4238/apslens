"""
Task Executor Node for Todo-Driven Deep Agent.
==============================================

TodoList의 각 작업을 도구를 사용하여 실행합니다.
"""

import logging
from typing import Any, Dict, List, Optional

from app.agents.deep.state import TodoStatus
from app.agents.react.tools import SearchGlossaryTool, SQLQueryTool, VisualizeTool

logger = logging.getLogger(__name__)


# Tool 인스턴스 캐시
_tools_cache: Dict[str, Any] = {}


def get_tool(tool_name: str, target_id: Optional[str] = None) -> Any:
    """도구 인스턴스를 가져옵니다."""
    cache_key = f"{tool_name}_{target_id or 'default'}"

    if cache_key not in _tools_cache:
        if tool_name == "search_glossary":
            _tools_cache[cache_key] = SearchGlossaryTool(target_id=target_id)
        elif tool_name == "sql_query":
            _tools_cache[cache_key] = SQLQueryTool(target_id=target_id)
        elif tool_name == "visualize":
            _tools_cache[cache_key] = VisualizeTool()
        else:
            raise ValueError(f"Unknown tool: {tool_name}")

    return _tools_cache[cache_key]


async def execute_task_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    현재 Todo를 실행합니다.

    이 노드는 한 번 호출될 때마다 하나의 Todo를 실행하고,
    다음 Todo로 이동합니다.

    Args:
        state: 현재 상태 (todos, current_todo_index 필수)

    Returns:
        업데이트할 상태
    """
    todos = state.get("todos", [])
    current_index = state.get("current_todo_index", 0)
    target_id = state.get("target_id")
    user_query = state.get("user_query", "")

    if current_index >= len(todos):
        logger.info("[ExecuteTask] All todos completed")
        return {"all_todos_completed": True}

    current_todo = todos[current_index]
    tool_name = current_todo.get("metadata", {}).get("tool", "")
    todo_id = current_todo.get("id", f"todo_{current_index}")

    logger.info(f"[ExecuteTask] Executing todo {todo_id}: {tool_name}")

    # Todo 상태 업데이트: in_progress
    updated_todos = _update_todo_status(todos, current_index, TodoStatus.IN_PROGRESS)

    try:
        # 도구 실행
        result = await _execute_tool(
            tool_name=tool_name,
            state=state,
            target_id=target_id,
            user_query=user_query,
        )

        # Todo 상태 업데이트: completed
        updated_todos = _update_todo_status(
            updated_todos,
            current_index,
            TodoStatus.COMPLETED,
            result=result
        )

        # 결과를 상태에 저장
        state_updates = {
            "todos": updated_todos,
            "current_todo_index": current_index + 1,
            "last_tool_result": result,
            "last_tool_name": tool_name,
        }

        # 도구별 특수 처리
        if tool_name == "search_glossary":
            state_updates["domain_context"] = result.get("domain_context", "")
            state_updates["glossary_results"] = result

        elif tool_name == "sql_query":
            state_updates["generated_sql"] = result.get("sql", "")
            state_updates["query_result"] = {
                "data": result.get("data", []),
                "columns": result.get("columns", []),
                "row_count": result.get("row_count", 0),
            }
            state_updates["execution_success"] = result.get("success", False)
            state_updates["sql_explanation"] = result.get("explanation", "")

        elif tool_name == "visualize":
            state_updates["chart_type"] = result.get("chart_type", "table")
            state_updates["chart_config"] = result.get("chart_config", {})

        logger.info(f"[ExecuteTask] Completed todo {todo_id}")
        return state_updates

    except Exception as e:
        logger.error(f"[ExecuteTask] Error executing {tool_name}: {e}", exc_info=True)

        # Todo 상태 업데이트: failed (cancelled로 대체)
        updated_todos = _update_todo_status(
            updated_todos,
            current_index,
            TodoStatus.CANCELLED,
            error=str(e)
        )

        return {
            "todos": updated_todos,
            "current_todo_index": current_index + 1,  # 실패해도 다음으로
            "last_tool_error": str(e),
            "last_tool_name": tool_name,
        }


async def _execute_tool(
    tool_name: str,
    state: Dict[str, Any],
    target_id: Optional[str],
    user_query: str,
) -> Dict[str, Any]:
    """도구를 실행합니다."""
    tool = get_tool(tool_name, target_id)

    if tool_name == "search_glossary":
        return await tool.execute(
            query=user_query,
            limit=10
        )

    elif tool_name == "sql_query":
        domain_context = state.get("domain_context", "")
        return await tool.execute(
            question=user_query,
            domain_context=domain_context
        )

    elif tool_name == "visualize":
        query_result = state.get("query_result", {})
        data = query_result.get("data", [])
        columns = query_result.get("columns", [])

        # 데이터가 없으면 기본 결과 반환
        if not data:
            return {
                "chart_type": "table",
                "chart_config": {"data": [], "columns": columns},
                "recommendation_reason": "데이터가 없습니다.",
            }

        return await tool.execute(
            data=data,
            columns=columns,
            user_preference=_detect_chart_preference(user_query),
        )

    else:
        raise ValueError(f"Unknown tool: {tool_name}")


def _update_todo_status(
    todos: List[Dict[str, Any]],
    index: int,
    status: TodoStatus,
    result: Optional[Dict] = None,
    error: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Todo 상태를 업데이트합니다."""
    updated = [todo.copy() for todo in todos]

    if index < len(updated):
        updated[index]["status"] = status.value
        if result:
            updated[index]["result"] = result
        if error:
            updated[index]["error"] = error

    return updated


def _detect_chart_preference(user_query: str) -> Optional[str]:
    """사용자 질문에서 차트 선호도를 감지합니다."""
    query_lower = user_query.lower()

    chart_keywords = {
        "line": ["라인", "추세", "트렌드", "시계열", "line"],
        "bar": ["막대", "바", "bar", "비교"],
        "pie": ["파이", "원형", "비율", "pie"],
        "scatter": ["산점도", "scatter", "상관"],
        "table": ["테이블", "표", "table"],
    }

    for chart_type, keywords in chart_keywords.items():
        for keyword in keywords:
            if keyword in query_lower:
                return chart_type

    return None
