"""Query Result Evaluation Service.

LLM 기반 쿼리 결과 품질 평가 및 자연어 응답 생성 서비스.
Deep Agent V4에서 사용하기 위해 nodes.py에서 추출된 로직.
"""

import json
import logging
import re
from typing import Any, Dict, Optional

from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI

from app.config import get_settings
from app.services.prompt_service import get_prompt_service

logger = logging.getLogger(__name__)


async def evaluate_query_result(
    user_query: str,
    sql: str,
    result: Dict[str, Any],
    target_id: Optional[str] = None,
    model_name: Optional[str] = None,
) -> Dict[str, Any]:
    """LLM 기반 쿼리 결과 품질 평가.

    Args:
        user_query: 원본 사용자 질문
        sql: 생성된 SQL 쿼리
        result: 쿼리 실행 결과 (row_count, columns, data 포함)
        target_id: 타겟 데이터베이스 ID (프롬프트 로드용)
        model_name: 사용할 LLM 모델명 (None이면 기본값 사용)

    Returns:
        Dict with:
            - score: float (0.0 ~ 1.0)
            - feedback: str (평가 피드백)
    """
    settings = get_settings()
    model = model_name or settings.llm_model

    # 프롬프트 서비스에서 동적 프롬프트 로드
    prompt_service = get_prompt_service(target_id=target_id)
    prompt_data = await prompt_service.get_prompt("result_evaluation")
    temperature = prompt_data.temperature if prompt_data else 0.0

    llm = ChatOpenAI(
        model=model,
        api_key=settings.openai_api_key,
        temperature=temperature,
    )

    row_count = result.get("row_count", 0)
    columns = result.get("columns", [])
    sample_data = result.get("data", [])[:5]  # 평가용 샘플 (최대 5행)

    # 평가 프롬프트 구성
    prompt_template = prompt_data.content if prompt_data else """Evaluate this SQL query result for the user's question.

User Question: {user_query}

Generated SQL: {sql}

Result: {row_count} rows with columns: {columns}
Sample data: {sample_data}

Rate the query quality from 0.0 to 1.0 and provide brief feedback.
Consider:
1. Does the query answer the user's question?
2. Is the result set reasonable (not empty when data expected)?
3. Are the right columns selected?

Respond in JSON format:
{{"score": 0.0-1.0, "feedback": "brief explanation"}}
"""

    prompt = prompt_template.format(
        user_query=user_query,
        sql=sql,
        row_count=row_count,
        columns=columns,
        sample_data=sample_data,
    )

    try:
        response = await llm.ainvoke([HumanMessage(content=prompt)])

        raw_content = response.content.strip()
        score = 0.5
        feedback = ""

        try:
            # 마크다운 코드 블록 제거
            json_match = re.search(r'```(?:json)?\s*([\s\S]*?)```', raw_content)
            if json_match:
                json_str = json_match.group(1).strip()
            else:
                # JSON 객체 직접 추출 시도
                json_obj_match = re.search(r'\{[^{}]*"score"[^{}]*\}', raw_content)
                if json_obj_match:
                    json_str = json_obj_match.group(0)
                else:
                    json_str = raw_content

            eval_result = json.loads(json_str)
            score = float(eval_result.get("score", 0.5))
            feedback = eval_result.get("feedback", "")

            # Score 범위 검증 (0.0 ~ 1.0)
            score = max(0.0, min(1.0, score))

        except (json.JSONDecodeError, ValueError, AttributeError) as parse_error:
            # JSON 파싱 실패 시 텍스트에서 숫자 추출 시도
            score_match = re.search(r'(?:score|점수)[:\s]*([0-9]*\.?[0-9]+)', raw_content, re.IGNORECASE)
            if score_match:
                try:
                    extracted_score = float(score_match.group(1))
                    score = extracted_score if extracted_score <= 1.0 else extracted_score / 100.0
                    score = max(0.0, min(1.0, score))
                except ValueError:
                    pass
            feedback = raw_content
            logger.warning(f"JSON parse failed, extracted score: {score}, error: {parse_error}")

        return {
            "score": score,
            "feedback": feedback,
        }

    except Exception as e:
        logger.error(f"Evaluation error: {e}")
        return {
            "score": 0.5,
            "feedback": f"Evaluation error: {str(e)}",
        }


async def generate_response_summary(
    user_query: str,
    result: Dict[str, Any],
    execution_time_ms: int = 0,
    target_id: Optional[str] = None,
    model_name: Optional[str] = None,
) -> str:
    """자연어 응답 요약 생성.

    Args:
        user_query: 원본 사용자 질문
        result: 쿼리 실행 결과 (row_count, data 포함)
        execution_time_ms: 실행 시간 (밀리초)
        target_id: 타겟 데이터베이스 ID (프롬프트 로드용)
        model_name: 사용할 LLM 모델명

    Returns:
        str: 자연어 응답 요약
    """
    settings = get_settings()
    model = model_name or settings.llm_model

    # 프롬프트 서비스에서 동적 프롬프트 로드
    prompt_service = get_prompt_service(target_id=target_id)
    prompt_data = await prompt_service.get_prompt("response_generation")
    temperature = prompt_data.temperature if prompt_data else 0.3

    llm = ChatOpenAI(
        model=model,
        api_key=settings.openai_api_key,
        temperature=temperature,
    )

    row_count = result.get("row_count", 0)
    sample_data = result.get("data", [])[:3]

    prompt_template = prompt_data.content if prompt_data else """Generate a brief, friendly response summarizing these query results.

User Question: {user_query}
Results: {row_count} rows returned in {execution_time}ms
Sample: {sample_data}

Keep it concise (2-3 sentences). Mention key insights from the data.
"""

    prompt = prompt_template.format(
        user_query=user_query,
        row_count=row_count,
        execution_time=execution_time_ms,
        sample_data=sample_data,
    )

    try:
        response = await llm.ainvoke([HumanMessage(content=prompt)])
        return response.content

    except Exception as e:
        logger.error(f"Response generation error: {e}")
        return f"Query completed. Found {row_count} results."


# Singleton-style getter for consistency with other services
_evaluation_service_instance = None


def get_evaluation_service():
    """Get evaluation service functions.

    Returns a dict of evaluation functions for easy import.
    """
    return {
        "evaluate_query_result": evaluate_query_result,
        "generate_response_summary": generate_response_summary,
    }
