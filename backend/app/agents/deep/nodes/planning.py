"""
Planning Node for Todo-Driven Deep Agent.
=========================================

사용자 질문을 분석하여 실행 계획(TodoList)을 생성합니다.
"""

import logging
from typing import Any, Dict, List, Optional

from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, SystemMessage

from app.agents.deep.state import TodoItem, TodoStatus
from app.config import get_settings

logger = logging.getLogger(__name__)


PLANNING_SYSTEM_PROMPT = """당신은 SQL 분석 작업을 계획하는 AI 어시스턴트입니다.
사용자의 질문을 분석하고, 필요한 작업 단계를 TodoList로 생성합니다.

## 사용 가능한 도구:
1. **search_glossary**: 도메인 용어집에서 비즈니스 용어를 검색하고 관련 테이블을 찾습니다.
   - RTF, PSI, OEE, BOH 등 약어의 의미 확인
   - 관련 테이블과 컬럼 정보 획득

2. **sql_query**: 자연어 질문을 SQL로 변환하고 데이터베이스에서 실행합니다.
   - search_glossary로 도메인 컨텍스트를 얻은 후 사용하면 더 정확
   - 데이터베이스에서 데이터를 조회

3. **visualize**: sql_query 결과를 차트로 시각화합니다.
   - line, bar, pie, scatter, table 등 차트 유형 지원
   - 데이터 특성에 맞는 차트 자동 추천

## 작업 계획 규칙:
1. 항상 search_glossary로 시작하여 도메인 컨텍스트를 먼저 파악
2. sql_query로 데이터를 조회
3. 시각화 요청이 있거나 데이터가 시각화에 적합하면 visualize 추가
4. 각 작업은 명확하고 구체적인 설명을 포함

## 응답 형식 (JSON):
[
  {"tool": "search_glossary", "description": "RTF 관련 용어 및 테이블 검색"},
  {"tool": "sql_query", "description": "RTF 90% 이하 제품 조회"},
  {"tool": "visualize", "description": "결과를 막대 차트로 시각화"}
]

주의: JSON 배열만 반환하세요. 다른 텍스트 없이 순수 JSON만 출력합니다.
"""


async def plan_tasks_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    사용자 질문을 분석하여 TodoList를 생성합니다.

    Args:
        state: 현재 상태 (user_query 필수)

    Returns:
        업데이트할 상태 (todos, current_plan)
    """
    user_query = state.get("user_query", "")
    logger.info(f"[PlanTasks] Planning for: {user_query[:100]}")

    try:
        # LLM으로 작업 계획 생성
        settings = get_settings()
        llm = ChatOpenAI(
            model=state.get("llm_model") or "gpt-4o",
            temperature=0,
            api_key=settings.openai_api_key,
        )

        messages = [
            SystemMessage(content=PLANNING_SYSTEM_PROMPT),
            HumanMessage(content=f"사용자 질문: {user_query}\n\n작업 계획을 JSON으로 생성하세요."),
        ]

        response = await llm.ainvoke(messages)
        content = response.content.strip()

        # JSON 파싱
        todos = _parse_plan_response(content, user_query)

        logger.info(f"[PlanTasks] Created {len(todos)} todos")

        return {
            "todos": todos,
            "current_plan": f"총 {len(todos)}개 작업 계획됨",
            "current_todo_index": 0,
        }

    except Exception as e:
        logger.error(f"[PlanTasks] Error: {e}", exc_info=True)
        # 기본 계획으로 폴백
        return {
            "todos": _create_default_plan(user_query),
            "current_plan": "기본 계획으로 실행",
            "current_todo_index": 0,
        }


def _parse_plan_response(content: str, user_query: str) -> List[Dict[str, Any]]:
    """LLM 응답을 파싱하여 TodoList 생성"""
    import json

    # JSON 추출 (코드 블록 제거)
    if "```json" in content:
        content = content.split("```json")[1].split("```")[0]
    elif "```" in content:
        content = content.split("```")[1].split("```")[0]

    content = content.strip()

    try:
        plan_items = json.loads(content)
    except json.JSONDecodeError:
        logger.warning(f"[PlanTasks] Failed to parse JSON: {content[:200]}")
        return _create_default_plan(user_query)

    if not isinstance(plan_items, list):
        return _create_default_plan(user_query)

    todos = []
    for i, item in enumerate(plan_items):
        tool = item.get("tool", "")
        description = item.get("description", f"작업 {i + 1}")

        todo = TodoItem(
            id=f"todo_{i + 1}",
            content=description,
            status=TodoStatus.PENDING,
            priority=i + 1,
            metadata={
                "tool": tool,
                "user_query": user_query,
            }
        )
        todos.append(todo.to_dict())

    return todos


def _create_default_plan(user_query: str) -> List[Dict[str, Any]]:
    """기본 작업 계획 생성"""
    default_todos = [
        TodoItem(
            id="todo_1",
            content="도메인 용어 및 관련 테이블 검색",
            status=TodoStatus.PENDING,
            priority=1,
            metadata={"tool": "search_glossary", "user_query": user_query}
        ),
        TodoItem(
            id="todo_2",
            content="SQL 쿼리 생성 및 실행",
            status=TodoStatus.PENDING,
            priority=2,
            metadata={"tool": "sql_query", "user_query": user_query}
        ),
        TodoItem(
            id="todo_3",
            content="결과 시각화",
            status=TodoStatus.PENDING,
            priority=3,
            metadata={"tool": "visualize", "user_query": user_query}
        ),
    ]
    return [todo.to_dict() for todo in default_todos]
