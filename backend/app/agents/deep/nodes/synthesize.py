"""
Synthesize Results Node for Todo-Driven Deep Agent.
===================================================

모든 작업 결과를 종합하여 최종 응답을 생성합니다.
"""

import logging
from typing import Any, Dict, List, Optional

from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, SystemMessage

from app.config import get_settings

logger = logging.getLogger(__name__)


SYNTHESIZE_SYSTEM_PROMPT = """당신은 SQL 분석 결과를 요약하는 AI 어시스턴트입니다.
실행된 SQL 쿼리와 결과를 바탕으로 사용자에게 친절하고 명확한 답변을 제공합니다.

## 응답 형식:
1. 먼저 사용자 질문에 대한 직접적인 답변을 제공
2. 필요시 데이터 요약 또는 인사이트 제공
3. 추가 분석이 필요하면 제안

## 주의사항:
- 결과가 없거나 에러가 발생한 경우 명확히 설명
- 기술적 용어는 가능한 쉽게 풀어서 설명
- 숫자 데이터는 의미 있는 형식으로 포맷 (예: 천 단위 구분)
"""


async def synthesize_results_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    모든 작업 결과를 종합하여 최종 응답을 생성합니다.

    Args:
        state: 현재 상태 (todos, query_result, generated_sql 등)

    Returns:
        업데이트할 상태 (final_response)
    """
    user_query = state.get("user_query", "")
    todos = state.get("todos", [])
    query_result = state.get("query_result", {})
    generated_sql = state.get("generated_sql", "")
    execution_success = state.get("execution_success", False)
    chart_type = state.get("chart_type")
    glossary_results = state.get("glossary_results", {})

    logger.info(f"[Synthesize] Creating final response for: {user_query[:50]}")

    try:
        # 작업 요약 생성
        task_summary = _create_task_summary(todos)

        # 결과 요약 생성
        result_summary = _create_result_summary(
            query_result=query_result,
            execution_success=execution_success,
            chart_type=chart_type,
        )

        # LLM으로 최종 응답 생성
        settings = get_settings()
        llm = ChatOpenAI(
            model=state.get("llm_model") or "gpt-4o",
            temperature=0.3,
            api_key=settings.openai_api_key,
        )

        context = f"""
## 사용자 질문
{user_query}

## 실행된 SQL
{generated_sql if generated_sql else "(SQL 생성되지 않음)"}

## 쿼리 결과
{result_summary}

## 차트
{"차트 유형: " + chart_type if chart_type else "차트 없음"}

## 작업 요약
{task_summary}
"""

        messages = [
            SystemMessage(content=SYNTHESIZE_SYSTEM_PROMPT),
            HumanMessage(content=f"다음 정보를 바탕으로 사용자에게 답변하세요:\n{context}"),
        ]

        response = await llm.ainvoke(messages)
        final_response = response.content.strip()

        logger.info(f"[Synthesize] Generated response: {final_response[:100]}...")

        return {
            "final_response": final_response,
            "task_summary": task_summary,
            "result_summary": result_summary,
        }

    except Exception as e:
        logger.error(f"[Synthesize] Error: {e}", exc_info=True)

        # 에러 시 기본 응답
        if execution_success and query_result.get("data"):
            row_count = query_result.get("row_count", len(query_result.get("data", [])))
            return {
                "final_response": f"쿼리가 성공적으로 실행되어 {row_count}개의 결과를 조회했습니다.",
                "task_summary": _create_task_summary(todos),
            }
        else:
            return {
                "final_response": "요청을 처리하는 중 오류가 발생했습니다. 다시 시도해 주세요.",
                "error": str(e),
            }


def _create_task_summary(todos: List[Dict[str, Any]]) -> str:
    """작업 요약 생성"""
    if not todos:
        return "작업 없음"

    lines = []
    for todo in todos:
        status = todo.get("status", "pending")
        content = todo.get("content", "")
        status_emoji = {
            "pending": "⏳",
            "in_progress": "🔄",
            "completed": "✅",
            "cancelled": "❌",
        }.get(status, "❓")

        lines.append(f"{status_emoji} {content}")

    return "\n".join(lines)


def _create_result_summary(
    query_result: Dict[str, Any],
    execution_success: bool,
    chart_type: Optional[str],
) -> str:
    """결과 요약 생성"""
    if not execution_success:
        return "쿼리 실행 실패"

    data = query_result.get("data", [])
    columns = query_result.get("columns", [])
    row_count = query_result.get("row_count", len(data))

    if not data:
        return "결과 없음 (0개 행)"

    # 첫 3행 샘플
    sample_rows = data[:3]
    sample_str = "\n".join([str(row) for row in sample_rows])

    return f"""결과: {row_count}개 행, {len(columns)}개 컬럼
컬럼: {', '.join(columns[:10])}{'...' if len(columns) > 10 else ''}

샘플 데이터:
{sample_str}
{'...' if row_count > 3 else ''}"""
