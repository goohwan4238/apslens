"""Tool Factory Functions for Deep Agent V4.

deepagents의 create_deep_agent에서 사용할 커스텀 도구들을 생성합니다.
기존 sql_expert_v2.py, viz_expert_v2.py의 핵심 함수들을 재사용합니다.

도구 목록:
- search_glossary: 도메인 용어집 검색 (Main Agent 도구)
- sql_query: SQL 생성 및 실행 (SQL Expert SubAgent 도구)
- visualize: 차트 설정 생성 (Viz Expert SubAgent 도구)
"""

import logging
from typing import Any, Dict, List, Optional

from langchain_core.tools import tool

logger = logging.getLogger(__name__)


# =============================================================================
# Search Glossary Tool (Main Agent)
# =============================================================================

def create_search_glossary_tool_v4(target_id: Optional[str] = None):
    """Create search_glossary tool for Main Agent.

    도메인 용어집 검색 도구. sql-expert 호출 전 필수 실행.

    Args:
        target_id: Target database identifier

    Returns:
        LangChain tool function
    """
    @tool
    async def search_glossary(
        query: str,
        limit: int = 10
    ) -> Dict[str, Any]:
        """도메인 용어집에서 비즈니스 용어를 검색하고 관련 테이블을 찾습니다.

        사용 시점:
        - SQL 생성 전에 반드시 사용하여 도메인 용어 이해
        - RTF, PSI, OEE, BOH 등 약어의 의미 확인
        - 관련 테이블과 컬럼 정보 획득

        Args:
            query: 검색할 도메인 용어 또는 사용자 질문 (예: "RTF 90% 제품")
            limit: 반환할 최대 용어 수 (기본값: 10)

        Returns:
            Dict with matched_terms, related_tables, domain_context

        주의: sql-expert 호출 시 domain_context를 반드시 전달하세요!
        """
        from app.agents.deep.tools.search_glossary import SearchGlossaryTool

        glossary_tool = SearchGlossaryTool(target_id=target_id)
        result = await glossary_tool.execute(query, limit)

        return result

    return search_glossary


# =============================================================================
# SQL Query Tool (SQL Expert SubAgent)
# =============================================================================

def create_sql_query_tool(
    target_id: Optional[str] = None,
    llm_model: Optional[str] = None
):
    """Create sql_query tool for SQL Expert SubAgent.

    SQL 생성 및 실행 도구. domain_context가 권장됩니다.

    Args:
        target_id: Target database identifier
        llm_model: LLM model to use

    Returns:
        LangChain tool function
    """
    @tool
    async def sql_query(
        question: str,
        domain_context: Optional[str] = None
    ) -> Dict[str, Any]:
        """SQL 쿼리를 생성하고 실행합니다.

        도메인 컨텍스트가 제공되면 더 정확한 SQL을 생성합니다.
        search_glossary 도구의 domain_context 출력을 전달하세요.

        Args:
            question: SQL로 변환할 자연어 질문
            domain_context: search_glossary에서 얻은 도메인 컨텍스트 (권장)

        Returns:
            Dict with:
            - sql: 생성된 SQL 쿼리
            - data: 쿼리 결과 데이터
            - columns: 결과 컬럼 목록
            - row_count: 결과 행 수
            - success: 실행 성공 여부
            - error: 에러 메시지 (실패 시)
            - llm_score: LLM 평가 점수
        """
        from app.agents.deep.subagents.sql_expert_v2 import run_sql_expert_v2
        from app.agents.deep.harness.result_cache import get_current_cache

        result = await run_sql_expert_v2(
            question=question,
            domain_context=domain_context,
            target_id=target_id,
            llm_model=llm_model,
        )

        # Cache the result for the complete event
        cache = get_current_cache()
        if cache:
            cache.set_sql_result(result)
            logger.info(f"[sql_query] Result cached: {result.get('row_count', 0)} rows")
        else:
            logger.warning("[sql_query] No cache context - result not cached")

        return result

    return sql_query


# =============================================================================
# Visualize Tool (Viz Expert SubAgent)
# =============================================================================

def create_visualize_tool(llm_model: str = "gpt-4o-mini"):
    """Create visualize tool for Viz Expert SubAgent.

    데이터 시각화 설정을 생성합니다.

    Args:
        llm_model: LLM model to use (defaults to gpt-4o-mini for efficiency)

    Returns:
        LangChain tool function
    """
    @tool
    async def visualize(
        user_query: str,
        data: Optional[List[Dict[str, Any]]] = None,
        columns: Optional[List[str]] = None,
        user_preference: Optional[str] = None
    ) -> Dict[str, Any]:
        """SQL 결과를 시각화하기 위한 차트 설정을 생성합니다.

        사용자 질문과 데이터를 분석하여 최적의 차트 타입을 결정합니다.
        data와 columns가 제공되지 않으면 캐시된 SQL 결과를 사용합니다.

        Args:
            user_query: 원본 사용자 질문 (차트 타입 결정에 사용)
            data: SQL 쿼리 결과 데이터 (없으면 캐시에서 가져옴)
            columns: 결과 컬럼 목록 (없으면 캐시에서 가져옴)
            user_preference: 사용자가 명시한 차트 타입 (예: "bar", "line", "pie")

        Returns:
            Dict with:
            - chart_type: 결정된 차트 타입
            - chart_config: ECharts 설정 객체
            - chart_title: 차트 제목
            - group_column: 그룹핑 컬럼 (멀티시리즈용)
            - grouping_applied: 그룹핑 적용 여부
        """
        from app.agents.deep.subagents.viz_expert_v2 import run_viz_expert_v2
        from app.agents.deep.harness.result_cache import get_current_cache

        # If data/columns not provided, try to get from cache
        cache = get_current_cache()
        if cache and cache.sql_result:
            if data is None:
                data = cache.sql_result.get("data", [])
                logger.info(f"[visualize] Using cached SQL data: {len(data)} rows")
            if columns is None:
                columns = cache.sql_result.get("columns", [])
                logger.info(f"[visualize] Using cached SQL columns: {columns}")

        # Validate we have data
        if not data or not columns:
            logger.error("[visualize] No data or columns available for visualization")
            return {
                "chart_type": "table",
                "chart_config": None,
                "chart_title": "데이터 없음",
                "error": "시각화할 데이터가 없습니다. SQL 쿼리를 먼저 실행해주세요.",
                "grouping_applied": False,
            }

        result = await run_viz_expert_v2(
            user_query=user_query,
            data=data,
            columns=columns,
            user_preference=user_preference,
            llm_model=llm_model,
        )

        # Cache the result for the complete event
        if cache:
            cache.set_viz_result(result)
            logger.info(f"[visualize] Result cached: {result.get('chart_type', 'unknown')}")
        else:
            logger.warning("[visualize] No cache context - result not cached")

        return result

    return visualize


# =============================================================================
# Export
# =============================================================================

__all__ = [
    "create_search_glossary_tool_v4",
    "create_sql_query_tool",
    "create_visualize_tool",
]
