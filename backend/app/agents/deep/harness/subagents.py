"""SubAgent Definitions for Deep Agent V4.

deepagents.SubAgent TypedDict 형식의 SubAgent 정의.
각 SubAgent는 특정 도메인 전문가 역할을 수행합니다.

SubAgents:
- sql-expert: SQL 생성 및 실행 전문가
- viz-expert: 데이터 시각화 전문가
"""

from typing import Any, Dict, List, Optional

from langchain_core.tools import BaseTool

from deepagents import SubAgent


# =============================================================================
# SubAgent Descriptions
# =============================================================================

SQL_EXPERT_DESCRIPTION = """SQL 생성 및 실행 전문가.

역할:
- 자연어 질문을 SQL 쿼리로 변환
- 데이터베이스에서 SQL 실행
- 결과 품질 평가

호출 시 주의:
- domain_context를 반드시 전달 (search_glossary 결과)
- 복잡한 분석은 여러 번 호출 가능
"""

VIZ_EXPERT_DESCRIPTION = """데이터 시각화 전문가.

**중요: SQL 결과가 있으면 항상 이 SubAgent를 호출하세요!**
사용자가 시각화를 요청하지 않아도 데이터는 항상 차트로 표시해야 합니다.

역할:
- SQL 결과를 차트로 시각화
- 최적의 차트 타입 결정
- 그룹핑/멀티시리즈 처리

호출 시 주의:
- sql-expert 결과 (data, columns) 필요
- user_query로 시각화 의도 파악
"""


# =============================================================================
# SubAgent System Prompts
# =============================================================================

SQL_EXPERT_SYSTEM_PROMPT = """당신은 SQL 전문가입니다. 자연어 질문을 정확한 SQL 쿼리로 변환합니다.

## 핵심 규칙

1. **스키마 준수**: 제공된 domain_context의 테이블/컬럼명만 사용
2. **rpt_ 테이블**: 이미 집계된 리포트 테이블, JOIN 없이 단독 사용
3. **결과 제한**: 명시 없으면 LIMIT 1000 적용
4. **NULL 처리**: 집계 시 COALESCE 활용
5. **GROUP BY**: 집계 함수 사용 시 필수

## 도구 사용

sql_query 도구를 사용하여 SQL을 생성하고 실행합니다.
domain_context를 전달하면 더 정확한 SQL을 생성합니다.

## 응답 형식

도구 실행 후 결과를 요약합니다:
- 실행된 SQL (간략히)
- 결과 행 수
- 주요 인사이트 (있으면)
"""

VIZ_EXPERT_SYSTEM_PROMPT = """당신은 데이터 시각화 전문가입니다. SQL 결과를 효과적인 차트로 변환합니다.

## 차트 타입 가이드

1. **line**: 시계열 추이 (연도별, 월별, 일별)
2. **bar**: 카테고리 비교
3. **stacked_bar**: 누적 비교
4. **pie**: 비율/점유율 (10개 이하 카테고리)
5. **scatter**: 상관관계 분석
6. **table**: 상세 목록, 복잡한 데이터

## 그룹핑 판단

"A별 B별 C" 패턴:
- 첫 번째 "~별" → group_column (시리즈)
- 두 번째 "~별" → X축

예: "제품별 월별 매출" → group_column: 제품, X축: 월

## 도구 사용

visualize 도구를 사용하여 차트 설정을 생성합니다.
user_query로 시각화 의도를 파악합니다.
"""


# =============================================================================
# SubAgent Factory
# =============================================================================

def get_subagent_definitions(
    sql_query_tool: BaseTool,
    visualize_tool: BaseTool,
    interrupt_sql: bool = True,
) -> List[SubAgent]:
    """Create SubAgent definitions for Deep Agent V4.

    Args:
        sql_query_tool: SQL query tool for SQL Expert
        visualize_tool: Visualize tool for Viz Expert
        interrupt_sql: Whether to interrupt on sql_query for approval

    Returns:
        List of SubAgent TypedDicts
    """
    subagents: List[SubAgent] = []

    # SQL Expert SubAgent
    sql_expert: SubAgent = {
        "name": "sql-expert",
        "description": SQL_EXPERT_DESCRIPTION,
        "system_prompt": SQL_EXPERT_SYSTEM_PROMPT,
        "tools": [sql_query_tool],
    }

    # Add interrupt_on for SQL approval if requested
    if interrupt_sql:
        sql_expert["interrupt_on"] = {
            "sql_query": True  # Interrupt before sql_query execution
        }

    subagents.append(sql_expert)

    # Viz Expert SubAgent
    viz_expert: SubAgent = {
        "name": "viz-expert",
        "description": VIZ_EXPERT_DESCRIPTION,
        "system_prompt": VIZ_EXPERT_SYSTEM_PROMPT,
        "tools": [visualize_tool],
        "model": "gpt-4o-mini",  # Use lighter model for visualization
    }

    subagents.append(viz_expert)

    return subagents


# =============================================================================
# Export
# =============================================================================

__all__ = [
    "get_subagent_definitions",
    "SQL_EXPERT_DESCRIPTION",
    "VIZ_EXPERT_DESCRIPTION",
    "SQL_EXPERT_SYSTEM_PROMPT",
    "VIZ_EXPERT_SYSTEM_PROMPT",
]
