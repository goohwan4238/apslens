"""SQL Expert V2 SubAgent for Deep Agent V3.

SQL 생성 및 실행 전용 SubAgent (V2).
기존 run_sql_agent() 래핑 방식을 탈피하여 필요한 노드만 직접 실행.

주요 변경사항 (V1 대비):
- query_rewrite_node 제거 (Deep V3 plan_node에서 처리)
- visualize_node 제거 (Viz Expert V2로 이동)
- response_generate_node 제거 (Main Agent synthesize로 이동)
- LLM 호출 2회로 최적화: query_generate + result_evaluate

LLM 호출:
1. query_generate: NL -> SQL 변환 (핵심)
2. result_evaluate: 결과 품질 평가
"""

import logging
import time
import json
import re
from typing import Any, Dict, List, Optional, Tuple

from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

from app.config import get_settings
from app.services.vector_store import VectorStoreService
from app.services.database import execute_query_on_target
from app.services.prompt_service import get_prompt_service
from app.services.feedback_service import get_feedback_service
from app.services.keyword_mapping_service import get_keyword_mapping_service
from app.services.fk_relationship_service import get_referenced_tables_async
from app.services.static_examples import find_relevant_examples, format_static_examples_for_prompt

logger = logging.getLogger(__name__)


# =============================================================================
# Helper Functions
# =============================================================================

def safe_print(msg: str) -> None:
    """Windows 콘솔(cp949)에서 Unicode 문자를 안전하게 출력합니다."""
    try:
        print(msg)
    except UnicodeEncodeError:
        print(msg.encode('ascii', errors='replace').decode('ascii'))


# =============================================================================
# Input/Output Schemas
# =============================================================================

class SQLExpertV2Input(BaseModel):
    """Input schema for SQL Expert V2."""

    question: str = Field(description="SQL로 변환할 자연어 질문")
    domain_context: Optional[str] = Field(
        default=None,
        description="search_glossary에서 얻은 도메인 컨텍스트"
    )
    target_id: Optional[str] = Field(
        default=None,
        description="타겟 데이터베이스 ID"
    )
    session_id: Optional[str] = Field(
        default=None,
        description="세션 ID (히스토리 로드용)"
    )


class SQLExpertV2Output(BaseModel):
    """Output schema for SQL Expert V2."""

    sql: str = Field(default="", description="생성된 SQL 쿼리")
    explanation: str = Field(default="", description="SQL 설명")
    data: List[Dict[str, Any]] = Field(default_factory=list, description="쿼리 결과 데이터")
    columns: List[str] = Field(default_factory=list, description="결과 컬럼 목록")
    row_count: int = Field(default=0, description="결과 행 수")
    success: bool = Field(default=False, description="실행 성공 여부")
    error: Optional[str] = Field(default=None, description="에러 메시지")
    llm_score: float = Field(default=0.0, description="LLM 평가 점수")
    evaluation_feedback: str = Field(default="", description="평가 피드백")
    execution_time_ms: int = Field(default=0, description="실행 시간 (ms)")


# =============================================================================
# Schema Search (No LLM)
# =============================================================================

async def _search_schema(
    user_query: str,
    domain_context: Optional[str],
    target_id: Optional[str],
) -> Tuple[List[Dict], str, List[Dict]]:
    """
    스키마 검색을 수행합니다 (LLM 호출 없음).

    Returns:
        Tuple of (relevant_tables, schema_context, similar_queries)
    """
    safe_print(f"\n[SQL-V2] Schema search for: {user_query[:80]}...")

    # Glossary related tables 추출 (domain_context에서)
    glossary_related_tables = []
    if domain_context:
        # domain_context에서 테이블명 추출 시도
        import re
        table_matches = re.findall(r'관련 테이블[:\s]*([^\n]+)', domain_context)
        for match in table_matches:
            tables = [t.strip() for t in match.split(',')]
            glossary_related_tables.extend(tables)

    # Tri-Hybrid 검색 수행
    keyword_service = get_keyword_mapping_service()
    hybrid_results = await keyword_service.hybrid_search(
        query=user_query,
        glossary_weight=0.4,
        keyword_weight=0.3,
        vector_weight=0.3,
        top_k=5,
        target_id=target_id,
        glossary_tables=glossary_related_tables,
    )

    # 결과 변환
    results = [
        {
            "table_name": r.table_name,
            "content": r.content or f"Table: {r.table_name}",
            "similarity": r.combined_score,
            "metadata": {
                "glossary_score": r.glossary_score,
                "keyword_score": r.keyword_score,
                "vector_score": r.vector_score,
                "matched_keywords": r.matched_keywords,
                "is_glossary_match": r.is_glossary_match,
            },
        }
        for r in hybrid_results
    ]

    safe_print(f"[SQL-V2] Found {len(results)} tables via tri-hybrid search")
    for i, r in enumerate(results[:3]):
        safe_print(f"  [{i+1}] {r['table_name']} (score: {r['similarity']:.3f})")

    # FK 참조 테이블 추가
    primary_table_names = [r["table_name"] for r in results]
    referenced_table_names = await get_referenced_tables_async(primary_table_names)
    new_referenced_tables = [t for t in referenced_table_names if t not in primary_table_names]

    if new_referenced_tables:
        from app.services.target_database_service import get_target_database_service
        target_service = get_target_database_service()
        target = await target_service.get_target(target_id) if target_id else await target_service.get_default_target()
        target_name = target.name if target else None
        vector_service = VectorStoreService(target_name=target_name)
        referenced_results = await vector_service.get_tables_by_names(new_referenced_tables)

        for ref_result in referenced_results:
            ref_result["metadata"]["is_fk_referenced"] = True
            results.append(ref_result)

        safe_print(f"[SQL-V2] Added {len(referenced_results)} FK-referenced tables")

    # Schema context 포맷팅
    from app.agents.tools.schema_tools import format_schema_context
    schema_context = format_schema_context(results)

    # Golden Examples 조회
    similar_queries = []
    try:
        feedback_service = get_feedback_service()
        similar_queries = await feedback_service.get_similar_golden_examples(
            user_query=user_query,
            limit=3,
            min_similarity=0.5,
        )
        if similar_queries:
            safe_print(f"[SQL-V2] Found {len(similar_queries)} golden examples")
    except Exception as e:
        logger.warning(f"Failed to get golden examples: {e}")

    return results, schema_context, similar_queries


# =============================================================================
# Query Generate (LLM Call #1)
# =============================================================================

async def _generate_sql(
    user_query: str,
    schema_context: str,
    domain_context: Optional[str],
    similar_queries: List[Dict],
    target_id: Optional[str],
    llm_model: Optional[str] = None,
    previous_feedback: Optional[str] = None,
) -> Tuple[str, str]:
    """
    LLM을 사용하여 SQL을 생성합니다.

    Returns:
        Tuple of (generated_sql, explanation)
    """
    settings = get_settings()
    model_name = llm_model or settings.llm_model

    # 프롬프트 서비스에서 동적 프롬프트 로드
    prompt_service = get_prompt_service(target_id=target_id)
    prompt_data = await prompt_service.get_prompt("sql_generation")
    temperature = prompt_data.temperature if prompt_data else 0.0

    llm = ChatOpenAI(
        model=model_name,
        api_key=settings.openai_api_key,
        temperature=temperature,
    )

    # 도메인 지식 컨텍스트 구성
    domain_knowledge_context = ""
    if domain_context:
        domain_knowledge_context = f"""
## 도메인 지식 컨텍스트 (search_glossary 결과)
{domain_context}

⚠️ **중요: 한국어 → 영어 매핑**
위 "컬럼 값 코드" 섹션에 한국어-영어 매핑이 있으면 **반드시** 영어 값을 사용하세요!
- "서울" → WHERE city = 'Seoul'
- "대구" → WHERE city = 'Daegu'
- "전자제품" → WHERE category = 'Electronics'
- "배송완료" → WHERE status = 'delivered'

절대로 WHERE city = '대구' 처럼 한국어를 SQL에 직접 사용하지 마세요!
"""

    # 이전 시도 피드백 (재시도 시)
    retry_context = ""
    if previous_feedback:
        retry_context = f"""
## ⚠️ 이전 시도 피드백 (매우 중요! 반드시 참고하세요!)

이전 시도에서 문제가 발생했습니다. **같은 실수를 반복하지 마세요!**

{previous_feedback}

**개선 방향:**
- 이전 SQL의 문제점을 분석하고 다른 접근법을 사용하세요
- "그룹별 최대/최소" 패턴이면 윈도우 함수(ROW_NUMBER)나 서브쿼리를 사용하세요
- 결과가 예상과 다르면 WHERE 조건이나 JOIN을 점검하세요
"""
        safe_print(f"[SQL-V2] Retry with feedback: {previous_feedback[:100]}...")

    # Few-shot 예시 구성
    few_shot_examples = ""
    if similar_queries:
        examples_list = []
        for sq in similar_queries[:3]:
            sql_to_use = sq.get("corrected_sql") or sq.get("generated_sql", "")
            correction_reason = sq.get("correction_reason", "")
            examples_list.append(f"""
### 질문: {sq['user_query']}
```sql
{sql_to_use}
```
{f"수정 이유: {correction_reason}" if correction_reason else ""}
""")
        few_shot_examples = "\n## 유사 질문 예시 (참고용)\n" + "\n".join(examples_list)
    else:
        # Static examples fallback
        static_examples = find_relevant_examples(user_query)
        if static_examples:
            few_shot_examples = "\n## 참고 예시\n" + format_static_examples_for_prompt(static_examples[:2])

    # 프롬프트 구성
    prompt_template = prompt_data.content if prompt_data else """다음 스키마와 사용자 질문을 바탕으로 SQL 쿼리를 생성하세요.

## 데이터베이스 스키마
{schema_context}
{domain_knowledge_context}
{few_shot_examples}
{retry_context}

## 주의사항
1. rpt_ 테이블은 이미 집계된 테이블이므로 JOIN 없이 단독 사용
2. 결과 행 수 제한: 기본 1000행
3. 컬럼명은 반드시 스키마에 존재하는 이름 사용
4. 집계 쿼리에서는 반드시 GROUP BY 절 사용
5. NULL 처리에 COALESCE 활용
6. **"그룹별 가장 큰/작은 X"** 패턴은 ROW_NUMBER() 윈도우 함수 또는 서브쿼리 사용!

## 사용자 질문
{user_query}

위 질문에 대한 SQL 쿼리만 출력하세요. 설명은 필요 없습니다.
```sql
"""

    prompt = prompt_template.format(
        schema_context=schema_context,
        domain_knowledge_context=domain_knowledge_context,
        few_shot_examples=few_shot_examples,
        retry_context=retry_context,
        user_query=user_query,
    )

    safe_print(f"[SQL-V2] Generating SQL with {model_name}...")

    try:
        response = await llm.ainvoke([HumanMessage(content=prompt)])
        sql_text = response.content

        # SQL 추출
        if "```sql" in sql_text:
            sql_text = sql_text.split("```sql")[1].split("```")[0]
        elif "```" in sql_text:
            sql_text = sql_text.split("```")[1].split("```")[0]

        sql = sql_text.strip()
        safe_print(f"[SQL-V2] Generated SQL: {sql[:100]}...")

        return sql, response.content

    except Exception as e:
        logger.error(f"SQL generation failed: {e}")
        raise


# =============================================================================
# Query Execute (No LLM)
# =============================================================================

async def _execute_sql(
    sql: str,
    target_id: Optional[str],
) -> Tuple[Dict[str, Any], int]:
    """
    SQL을 실행합니다.

    Returns:
        Tuple of (result_dict, execution_time_ms)
    """
    safe_print(f"[SQL-V2] Executing SQL...")

    start_time = time.time()

    # target_id 없으면 기본 타겟 사용
    if not target_id:
        from app.services.target_database_service import get_target_database_service
        target_service = get_target_database_service()
        default_target = await target_service.get_default_target()
        if default_target:
            target_id = str(default_target.id)

    result = await execute_query_on_target(sql, target_id)
    execution_time_ms = int((time.time() - start_time) * 1000)

    safe_print(f"[SQL-V2] Returned {result['row_count']} rows in {execution_time_ms}ms")

    return result, execution_time_ms


# =============================================================================
# Result Evaluate (LLM Call #2)
# =============================================================================

async def _evaluate_result(
    user_query: str,
    sql: str,
    result: Dict[str, Any],
    target_id: Optional[str],
    llm_model: Optional[str] = None,
) -> Tuple[float, str]:
    """
    LLM을 사용하여 결과 품질을 평가합니다.

    Returns:
        Tuple of (score, feedback)
    """
    settings = get_settings()
    model_name = llm_model or settings.llm_model

    # 프롬프트 서비스에서 동적 프롬프트 로드
    prompt_service = get_prompt_service(target_id=target_id)
    prompt_data = await prompt_service.get_prompt("result_evaluation")
    temperature = prompt_data.temperature if prompt_data else 0.0

    llm = ChatOpenAI(
        model=model_name,
        api_key=settings.openai_api_key,
        temperature=temperature,
    )

    row_count = result.get("row_count", 0)
    columns = result.get("columns", [])
    sample_data = result.get("data", [])[:5]

    prompt = f"""Evaluate this SQL query result for the user's question.

User Question: {user_query}

Generated SQL: {sql}

Result: {row_count} rows with columns: {columns}
Sample data: {json.dumps(sample_data, ensure_ascii=False, default=str)[:1000]}

Rate the query quality from 0.0 to 1.0 and provide brief feedback.
Consider:
1. Does the query answer the user's question?
2. Is the result set reasonable (not empty when data expected)?
3. Are the right columns selected?

Respond in JSON format:
{{"score": 0.0-1.0, "feedback": "brief explanation"}}
"""

    try:
        response = await llm.ainvoke([HumanMessage(content=prompt)])
        raw_content = response.content.strip()

        score = 0.5
        feedback = ""

        try:
            # JSON 파싱
            json_match = re.search(r'```(?:json)?\s*([\s\S]*?)```', raw_content)
            if json_match:
                json_str = json_match.group(1).strip()
            else:
                json_obj_match = re.search(r'\{[^{}]*"score"[^{}]*\}', raw_content)
                if json_obj_match:
                    json_str = json_obj_match.group(0)
                else:
                    json_str = raw_content

            eval_result = json.loads(json_str)
            score = float(eval_result.get("score", 0.5))
            feedback = eval_result.get("feedback", "")
            score = max(0.0, min(1.0, score))

        except (json.JSONDecodeError, ValueError) as e:
            score_match = re.search(r'(?:score|점수)[:\s]*([0-9]*\.?[0-9]+)', raw_content, re.IGNORECASE)
            if score_match:
                extracted_score = float(score_match.group(1))
                score = extracted_score if extracted_score <= 1.0 else extracted_score / 100.0
                score = max(0.0, min(1.0, score))
            feedback = raw_content

        safe_print(f"[SQL-V2] Evaluation score: {score:.2f}")
        return score, feedback

    except Exception as e:
        logger.warning(f"Result evaluation failed: {e}")
        return 0.5, f"Evaluation error: {str(e)}"


# =============================================================================
# Main Entry Point
# =============================================================================

async def run_sql_expert_v2(
    question: str,
    domain_context: Optional[str] = None,
    target_id: Optional[str] = None,
    session_id: Optional[str] = None,
    llm_model: Optional[str] = None,
    previous_feedback: Optional[str] = None,
) -> Dict[str, Any]:
    """
    SQL Expert V2 SubAgent 실행.

    전체 파이프라인을 래핑하는 V1과 달리, 필요한 노드만 직접 실행:
    1. schema_search (벡터 검색, LLM 없음)
    2. query_generate (LLM 1회)
    3. query_execute (DB 실행)
    4. result_evaluate (LLM 1회)

    총 LLM 호출: 2회 (V1의 8+회 대비 75% 감소)

    Args:
        question: 자연어 질문
        domain_context: search_glossary에서 얻은 도메인 컨텍스트
        target_id: 타겟 데이터베이스 ID
        session_id: 세션 ID (미래 확장용)
        llm_model: 사용할 LLM 모델
        previous_feedback: 이전 시도의 피드백 (재시도 시)
            예: "이전 SQL: SELECT... / 문제: 그룹별 최대값이 아닌 전체 최대값 반환"

    Returns:
        Dict with sql, data, columns, success, error, llm_score, etc.
    """
    safe_print(f"\n{'='*60}")
    safe_print(f"[SQL-V2] Processing: {question[:80]}...")
    safe_print(f"{'='*60}")

    start_time = time.time()

    try:
        # Step 1: Schema Search (No LLM)
        relevant_tables, schema_context, similar_queries = await _search_schema(
            user_query=question,
            domain_context=domain_context,
            target_id=target_id,
        )

        # Step 2: Query Generate (LLM Call #1)
        sql, explanation = await _generate_sql(
            user_query=question,
            schema_context=schema_context,
            domain_context=domain_context,
            similar_queries=similar_queries,
            target_id=target_id,
            llm_model=llm_model,
            previous_feedback=previous_feedback,
        )

        # Step 3: Query Execute (No LLM)
        result, execution_time_ms = await _execute_sql(
            sql=sql,
            target_id=target_id,
        )

        # Step 4: Result Evaluate (LLM Call #2)
        score, feedback = await _evaluate_result(
            user_query=question,
            sql=sql,
            result=result,
            target_id=target_id,
            llm_model=llm_model,
        )

        # Extract columns
        columns_raw = result.get("columns", [])
        columns = [c["name"] if isinstance(c, dict) else c for c in columns_raw]

        total_time_ms = int((time.time() - start_time) * 1000)

        safe_print(f"[SQL-V2] Success! {result['row_count']} rows, score={score:.2f}, {total_time_ms}ms")

        return {
            "sql": sql,
            "explanation": explanation,
            "data": result.get("data", []),
            "columns": columns,
            "row_count": result.get("row_count", 0),
            "success": True,
            "error": None,
            "llm_score": score,
            "evaluation_feedback": feedback,
            "execution_time_ms": total_time_ms,
        }

    except Exception as e:
        logger.error(f"[SQL-V2] Error: {e}", exc_info=True)
        total_time_ms = int((time.time() - start_time) * 1000)

        return {
            "sql": "",
            "explanation": "",
            "data": [],
            "columns": [],
            "row_count": 0,
            "success": False,
            "error": str(e),
            "llm_score": 0.0,
            "evaluation_feedback": "",
            "execution_time_ms": total_time_ms,
        }


# =============================================================================
# Export
# =============================================================================

__all__ = [
    "run_sql_expert_v2",
    "SQLExpertV2Input",
    "SQLExpertV2Output",
]
