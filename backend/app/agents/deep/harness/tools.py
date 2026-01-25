"""Tool Factory Functions for Deep Agent V5.

deepagents의 create_deep_agent에서 사용할 커스텀 도구들을 생성합니다.
기존 sql_expert_v2.py, viz_expert_v2.py의 핵심 함수들을 재사용합니다.

도구 목록:
- analyze_intent: 의도 분석 및 복잡도 평가 (Main Agent 도구)
- search_glossary: 도메인 용어집 검색 (Main Agent 도구)
- ask_user: 사용자에게 질문하기 (Main Agent 도구)
- evaluate_result: 결과 평가 (Main Agent 도구)
- sql_query: SQL 생성 및 실행 (SQL Expert SubAgent 도구)
- visualize: 차트 설정 생성 (Viz Expert SubAgent 도구)
- python_analysis: Python 분석 실행 (Python Analyst SubAgent 도구)
"""

import logging
from typing import Any, Dict, List, Optional
from enum import Enum

from langchain_core.tools import tool
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


# =============================================================================
# Intent Types and Complexity Definitions
# =============================================================================

class IntentType(str, Enum):
    """Query intent types."""
    SIMPLE_QUERY = "simple_query"      # 단순 조회 (예: "지난달 매출은?")
    ANALYSIS = "analysis"              # 분석 요청 (예: "매출 추이 분석")
    COMPARISON = "comparison"          # 비교 분석 (예: "지역별 매출 비교")
    TREND = "trend"                    # 트렌드 분석 (예: "월별 성장률")
    INVESTIGATION = "investigation"    # 원인 조사 (예: "매출 하락 원인")


class ComplexityLevel(int, Enum):
    """Query complexity levels (1-5)."""
    TRIVIAL = 1      # 단순 조회, 2단계 계획
    SIMPLE = 2       # 약간의 조건, 2단계 계획
    MODERATE = 3     # 집계/그룹핑, 3단계 계획
    COMPLEX = 4      # 다중 조건/분석, 4단계 계획
    ADVANCED = 5     # 복합 분석/원인 조사, 5단계 계획


# =============================================================================
# Analyze Intent Tool (Main Agent - V5)
# =============================================================================

def create_analyze_intent_tool(llm_model: str = "gpt-4o-mini"):
    """Create analyze_intent tool for Main Agent.

    사용자 질문의 의도와 복잡도를 분석합니다.

    Args:
        llm_model: LLM model to use for analysis

    Returns:
        LangChain tool function
    """
    @tool
    async def analyze_intent(
        user_query: str,
    ) -> Dict[str, Any]:
        """사용자 질문의 의도와 복잡도를 분석합니다.

        **주의**: 이 도구를 먼저 호출하여 적절한 계획 깊이를 결정하세요.

        분석 결과:
        - intent_type: 질문 유형 (simple_query, analysis, comparison, trend, investigation, schema_inquiry)
        - complexity: 복잡도 (1-5, 1=단순조회, 5=복합분석)
        - suggested_steps: 권장 실행 단계 목록
        - clarification_needed: 명확화 필요 여부
        - clarification_questions: 명확화 필요시 질문 목록
        - requires_visualization: 시각화 필요 여부 (스키마 질문은 false)

        Args:
            user_query: 사용자의 원본 질문

        Returns:
            Dict with intent_type, complexity, suggested_steps, clarification_needed,
            clarification_questions, requires_visualization
        """
        from langchain_openai import ChatOpenAI
        from langchain_core.messages import HumanMessage, SystemMessage
        import json
        import os

        from app.config import get_settings

        settings = get_settings()

        # Initialize LLM
        llm = ChatOpenAI(
            model=llm_model,
            api_key=settings.openai_api_key,
            temperature=0,
        )

        analysis_prompt = """당신은 데이터 분석 질문을 분석하는 전문가입니다.

사용자 질문을 분석하여 다음 JSON 형식으로 응답하세요:

{
    "intent_type": "simple_query | analysis | comparison | trend | investigation | schema_inquiry",
    "complexity": 1-5,
    "suggested_steps": ["단계1", "단계2", ...],
    "clarification_needed": true | false,
    "clarification_questions": ["질문1", "질문2", ...],
    "requires_visualization": true | false,
    "reasoning": "분석 근거 설명"
}

## 의도 유형 (intent_type)
- simple_query: 단순 조회 (예: "지난달 총 매출은?", "현재 재고 수량")
- analysis: 분석 요청 (예: "매출 추이 분석해줘", "성과 분석", "매출 분석해줘")
- comparison: 비교 분석 (예: "지역별 매출 비교", "제품간 성능 비교")
- trend: 트렌드/추세 (예: "월별 성장률", "연간 변화 추이")
- investigation: 원인 조사 (예: "매출 하락 원인", "불량률 급증 이유")
- schema_inquiry: 스키마/메타데이터 질문 (예: "어떤 컬럼이 있어?", "테이블 구조", "어떤 속성들이 있어?")

## 복잡도 기준 (complexity)
- 1: 단순 값 조회, 조건 없음, 스키마/메타데이터 질문
- 2: 단일 조건 조회, 간단한 필터
- 3: 집계/그룹핑, 시간 범위 조건
- 4: 다중 조건, JOIN 필요, 기본 분석
- 5: 복합 분석, 다중 쿼리, 원인 조사

## 계획 단계 가이드
- 복잡도 1-2: ["SQL 쿼리 실행", "결과 반환"]
- 복잡도 3: ["도메인 검색", "SQL 쿼리 실행", "시각화"]
- 복잡도 4: ["도메인 검색", "SQL 쿼리 실행", "결과 분석", "시각화"]
- 복잡도 5: ["도메인 검색", "탐색적 쿼리", "심층 분석 쿼리", "결과 분석", "인사이트 도출"]
- schema_inquiry: ["스키마 정보 조회", "텍스트 응답"] (시각화 불필요)

## 시각화 필요 여부 (requires_visualization)
**중요**: 시각화가 의미 있는 경우에만 true로 설정하세요!

- requires_visualization=true:
  - 집계 데이터 (GROUP BY 결과)
  - 비교 분석 (지역별, 카테고리별)
  - 추이/트렌드 (월별, 연도별 변화)
  - 분포 분석 (비율, 점유율)
  - 사용자가 "차트", "그래프", "시각화" 요청

- requires_visualization=false:
  - 스키마/메타데이터 질문 ("어떤 컬럼이 있어?", "테이블 구조")
  - 단일 값 조회 ("총 매출액은?")
  - 단순 목록 조회 ("고객 목록 보여줘")
  - 설명/정의 질문 ("RTF가 뭐야?")

## 명확화 필요 기준 (매우 엄격하게 적용!)
**중요**: clarification_needed는 거의 항상 false여야 합니다!

다음 경우에만 clarification_needed=true로 설정하세요:
- 질문이 완전히 이해 불가능한 경우 (예: "그거 해줘", "뭐 좀 보여줘")
- 서로 충돌하는 요구사항이 있는 경우

다음 경우는 clarification_needed=false로 설정하고 합리적으로 추론하세요:
- "매출 분석해줘" → 전체 매출 분석으로 처리 (clarification_needed=false)
- "주문 보여줘" → 최근 주문 조회로 처리 (clarification_needed=false)
- "실적 보고서" → 종합 실적 분석으로 처리 (clarification_needed=false)
- 기간 미지정 → 최근 데이터로 처리 (clarification_needed=false)
- 대상 미지정 → 전체 대상으로 처리 (clarification_needed=false)

**원칙**: 모호함이 있어도 합리적 기본값으로 진행하고, 필요시 결과와 함께 설명을 제공합니다.

JSON만 응답하세요. 다른 텍스트 없이."""

        messages = [
            SystemMessage(content=analysis_prompt),
            HumanMessage(content=f"사용자 질문: {user_query}")
        ]

        try:
            response = await llm.ainvoke(messages)
            content = response.content.strip()

            # Parse JSON response
            if content.startswith("```"):
                content = content.split("```")[1]
                if content.startswith("json"):
                    content = content[4:]

            result = json.loads(content)

            # Validate and normalize
            result["intent_type"] = result.get("intent_type", "simple_query")
            result["complexity"] = min(5, max(1, int(result.get("complexity", 3))))
            result["suggested_steps"] = result.get("suggested_steps", ["SQL 쿼리 실행", "결과 반환"])
            result["clarification_needed"] = result.get("clarification_needed", False)
            result["clarification_questions"] = result.get("clarification_questions", [])

            # requires_visualization 기본값 설정
            # schema_inquiry나 simple_query (단일 값)의 경우 기본적으로 false
            if "requires_visualization" not in result:
                if result["intent_type"] == "schema_inquiry":
                    result["requires_visualization"] = False
                elif result["intent_type"] == "simple_query" and result["complexity"] <= 1:
                    result["requires_visualization"] = False
                else:
                    result["requires_visualization"] = result["complexity"] >= 3

            result["requires_visualization"] = result.get("requires_visualization", True)

            logger.info(f"[analyze_intent] Query: '{user_query[:50]}...' → "
                       f"type={result['intent_type']}, complexity={result['complexity']}, "
                       f"requires_viz={result['requires_visualization']}, "
                       f"clarification_needed={result['clarification_needed']}")

            return result

        except json.JSONDecodeError as e:
            logger.warning(f"[analyze_intent] JSON parse error: {e}, raw: {content[:200]}")
            # Fallback to moderate complexity
            return {
                "intent_type": "analysis",
                "complexity": 3,
                "suggested_steps": ["도메인 검색", "SQL 쿼리 실행", "시각화"],
                "clarification_needed": False,
                "clarification_questions": [],
                "requires_visualization": True,
                "reasoning": "JSON 파싱 실패로 기본값 사용",
            }
        except Exception as e:
            logger.error(f"[analyze_intent] Error: {e}")
            return {
                "intent_type": "simple_query",
                "complexity": 2,
                "suggested_steps": ["SQL 쿼리 실행", "결과 반환"],
                "clarification_needed": False,
                "clarification_questions": [],
                "requires_visualization": False,
                "error": str(e),
            }

    return analyze_intent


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
        domain_context: Optional[str] = None,
        previous_feedback: Optional[str] = None,
        attempt_number: int = 1,
    ) -> Dict[str, Any]:
        """SQL 쿼리를 생성하고 실행합니다.

        도메인 컨텍스트가 제공되면 더 정확한 SQL을 생성합니다.
        search_glossary 도구의 domain_context 출력을 전달하세요.

        **재시도 시 피드백 전달**:
        이전 시도가 실패했거나 결과가 부정확한 경우,
        previous_feedback에 이전 SQL과 문제점을 전달하면 개선된 SQL을 생성합니다.

        Args:
            question: SQL로 변환할 자연어 질문
            domain_context: search_glossary에서 얻은 도메인 컨텍스트 (권장)
            previous_feedback: 이전 시도의 피드백 (재시도 시 필수!)
                예: "이전 SQL: SELECT... / 문제: 그룹별 최대값이 아닌 전체 최대값 반환"
            attempt_number: 현재 시도 횟수 (1부터 시작, 최대 3회)

        Returns:
            Dict with:
            - sql: 생성된 SQL 쿼리
            - data: 쿼리 결과 데이터
            - columns: 결과 컬럼 목록
            - row_count: 결과 행 수
            - success: 실행 성공 여부
            - error: 에러 메시지 (실패 시)
            - llm_score: LLM 평가 점수
            - attempt_number: 현재 시도 횟수
        """
        from app.agents.deep.subagents.sql_expert_v2 import run_sql_expert_v2
        from app.agents.deep.harness.result_cache import get_current_cache

        # 재시도 횟수 제한 (최대 3회)
        if attempt_number > 3:
            logger.warning(f"[sql_query] Max attempts (3) reached. Returning last result.")
            return {
                "sql": "",
                "data": [],
                "columns": [],
                "row_count": 0,
                "success": False,
                "error": "최대 재시도 횟수(3회)를 초과했습니다. 질문을 더 구체적으로 작성해주세요.",
                "llm_score": 0.0,
                "attempt_number": attempt_number,
            }

        if previous_feedback:
            logger.info(f"[sql_query] Attempt #{attempt_number} with feedback: {previous_feedback[:100]}...")

        result = await run_sql_expert_v2(
            question=question,
            domain_context=domain_context,
            target_id=target_id,
            llm_model=llm_model,
            previous_feedback=previous_feedback,
        )

        # 시도 횟수 추가
        result["attempt_number"] = attempt_number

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
        user_preference: Optional[str] = None,
        chart_type_hint: Optional[str] = None,
        x_column: Optional[str] = None,
        y_column: Optional[str] = None,
    ) -> Dict[str, Any]:
        """데이터를 시각화하기 위한 차트 설정을 생성합니다.

        ⭐ 중요: 오케스트레이터가 data, columns를 명시적으로 전달해야 합니다!
        캐시 자동 사용은 fallback일 뿐, 기본 동작이 아닙니다.

        오케스트레이터 호출 예시:
        - "python-analyst 결과의 viz_data로 scatter 차트를 그려줘"
        - data=[{customer_count: 100, sales: 5000}, ...], chart_type_hint="scatter"

        Args:
            user_query: 시각화 의도를 담은 설명 (예: "상관관계 산점도")
            data: 시각화할 데이터 (오케스트레이터가 명시적으로 전달!)
            columns: 데이터 컬럼 목록 (오케스트레이터가 명시적으로 전달!)
            user_preference: 사용자가 명시한 차트 타입 (예: "bar", "line", "pie")
            chart_type_hint: 오케스트레이터가 지정하는 차트 타입 힌트
            x_column: X축으로 사용할 컬럼 (scatter 차트 등에서 명시적 지정)
            y_column: Y축으로 사용할 컬럼 (scatter 차트 등에서 명시적 지정)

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

        # Get cache for data retrieval (fallback only)
        cache = get_current_cache()

        # Log what was provided by orchestrator
        logger.info(f"[visualize] Orchestrator provided: data={data is not None}, columns={columns}, "
                   f"chart_type_hint={chart_type_hint}, x_column={x_column}, y_column={y_column}")

        # Priority 1: Use orchestrator-provided data (preferred!)
        if data is not None and columns is not None:
            logger.info(f"[visualize] Using orchestrator-provided data: {len(data)} rows, columns={columns}")

            # If orchestrator specifies chart type and axis columns, use them
            if chart_type_hint == "scatter" and x_column and y_column:
                logger.info(f"[visualize] Orchestrator specified scatter chart: x={x_column}, y={y_column}")
                user_preference = "scatter"

        # Priority 2: Check if Python Analyst produced visualization data
        # This is important for correlation/scatter charts where the axes are computed
        elif cache and cache.python_result:
            python_viz_data = cache.python_result.get("visualization_data")
            if python_viz_data:
                logger.info(f"[visualize] Found Python Analyst viz_data: {python_viz_data.get('chart_type', 'unknown')}")

                # If Python Analyst specifies a chart type, use it
                if python_viz_data.get("chart_type") == "scatter" and python_viz_data.get("data"):
                    # Correlation scatter chart - use Python's computed x/y data
                    scatter_data = python_viz_data.get("data", [])
                    x_label = python_viz_data.get("x_label", "X")
                    y_label = python_viz_data.get("y_label", "Y")

                    # Convert to format expected by viz_expert
                    if scatter_data and isinstance(scatter_data[0], dict) and "x" in scatter_data[0]:
                        data = scatter_data
                        columns = ["x", "y"]
                        # Rename columns to actual labels for display
                        for row in data:
                            if "x" in row and x_label != "x":
                                row[x_label] = row.pop("x")
                            if "y" in row and y_label != "y":
                                row[y_label] = row.pop("y")
                        columns = [x_label, y_label]
                        x_column = x_column or x_label
                        y_column = y_column or y_label
                        user_preference = "scatter"
                        logger.info(f"[visualize] Using Python scatter data: {len(data)} points, columns={columns}")

        # Priority 3 (fallback): Use SQL cache if nothing else provided
        if data is None and cache and cache.sql_result:
            data = cache.sql_result.get("data", [])
            logger.info(f"[visualize] FALLBACK: Using cached SQL data: {len(data)} rows")
        if columns is None and cache and cache.sql_result:
            columns = cache.sql_result.get("columns", [])
            logger.info(f"[visualize] FALLBACK: Using cached SQL columns: {columns}")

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
            user_preference=user_preference or chart_type_hint,
            llm_model=llm_model,
            x_column=x_column,
            y_column=y_column,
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
# Ask User Tool (Main Agent - V5 HITL)
# =============================================================================

def create_ask_user_tool():
    """Create ask_user tool for Main Agent.

    사용자에게 명확화 질문을 하는 도구입니다.
    이 도구가 호출되면 에이전트가 일시 정지되고 사용자 응답을 기다립니다.

    Returns:
        LangChain tool function
    """
    @tool
    async def ask_user(
        question_type: str,
        question: str,
        options: Optional[List[str]] = None,
        context: Optional[str] = None,
    ) -> Dict[str, Any]:
        """사용자에게 질문하여 명확화를 요청합니다.

        **주의**: 이 도구 호출 시 에이전트가 일시 정지됩니다.
        사용자 응답 후 에이전트가 재개됩니다.

        질문 유형:
        - clarification: 모호한 부분 명확화 (예: "어떤 기간의 데이터를 원하시나요?")
        - confirmation: 해석 확인 (예: "매출을 총액 기준으로 계산할까요?")
        - choice: 선택지 제시 (예: "다음 중 어떤 분석을 원하시나요?")

        Args:
            question_type: 질문 유형 ('clarification', 'confirmation', 'choice')
            question: 사용자에게 보여줄 질문
            options: 선택지 목록 (choice 타입일 때 필수)
            context: 질문 맥락 설명 (선택사항)

        Returns:
            Dict with question details (사용자 응답은 resume 시 전달됨)
        """
        result = {
            "question_type": question_type,
            "question": question,
            "options": options or [],
            "context": context,
            "status": "waiting_for_user",
        }

        logger.info(f"[ask_user] Type: {question_type}, Question: {question[:50]}...")

        # This return value will be captured by the interrupt handler
        # The actual user response will be provided when the agent resumes
        return result

    return ask_user


# =============================================================================
# Evaluate Result Tool (Main Agent - V5)
# =============================================================================

def create_evaluate_result_tool(llm_model: str = "gpt-4o-mini"):
    """Create evaluate_result tool for Main Agent.

    분석 결과의 품질을 평가하고 추가 분석 필요 여부를 결정합니다.

    Args:
        llm_model: LLM model to use for evaluation

    Returns:
        LangChain tool function
    """
    @tool
    async def evaluate_result(
        original_query: str,
        current_result: str,
        plan_step: int = 0,
    ) -> Dict[str, Any]:
        """현재까지의 분석 결과를 평가하고 추가 분석 필요 여부를 판단합니다.

        **주의**: SQL 실행 후 또는 분석 단계 완료 후 호출하세요.

        평가 기준:
        - 원본 질문에 대한 답변 완성도
        - 데이터 품질 및 충분성
        - 추가 분석 필요 여부

        Args:
            original_query: 사용자의 원본 질문
            current_result: 현재까지의 결과 (JSON 문자열 또는 요약)
            plan_step: 현재 실행 중인 계획 단계 (0부터 시작)

        Returns:
            Dict with:
            - quality_score: 0.0-1.0 품질 점수
            - is_complete: 분석 완료 여부
            - missing_aspects: 누락된 분석 항목
            - suggested_next_steps: 다음 단계 제안
        """
        from langchain_openai import ChatOpenAI
        from langchain_core.messages import HumanMessage, SystemMessage
        import json

        from app.config import get_settings

        settings = get_settings()

        llm = ChatOpenAI(
            model=llm_model,
            api_key=settings.openai_api_key,
            temperature=0,
        )

        evaluation_prompt = """당신은 데이터 분석 결과를 평가하는 전문가입니다.

사용자의 원본 질문과 현재 결과를 비교하여 다음 JSON 형식으로 평가하세요:

{
    "quality_score": 0.0-1.0,
    "is_complete": true | false,
    "missing_aspects": ["누락된 항목1", "누락된 항목2"],
    "suggested_next_steps": ["다음 단계1", "다음 단계2"],
    "evaluation_summary": "평가 요약"
}

## 품질 점수 기준 (quality_score)
- 0.0-0.3: 질문에 대한 답변이 거의 없음
- 0.4-0.6: 부분적 답변, 주요 정보 누락
- 0.7-0.8: 대부분 답변됨, 세부사항 보완 필요
- 0.9-1.0: 완전한 답변, 추가 분석 불필요

## 완료 판단 기준 (is_complete)
- true: quality_score >= 0.8 이고 핵심 질문에 답변됨
- false: 추가 분석이 필요함

## 누락 항목 (missing_aspects)
- 사용자 질문에서 아직 다루지 않은 측면
- 데이터 검증 필요 사항
- 추가 분석 필요 영역

## 다음 단계 제안 (suggested_next_steps)
- is_complete=false일 때만 제안
- 구체적이고 실행 가능한 단계

JSON만 응답하세요."""

        messages = [
            SystemMessage(content=evaluation_prompt),
            HumanMessage(content=f"""원본 질문: {original_query}

현재 계획 단계: {plan_step}

현재 결과:
{current_result[:2000]}""")
        ]

        try:
            response = await llm.ainvoke(messages)
            content = response.content.strip()

            if content.startswith("```"):
                content = content.split("```")[1]
                if content.startswith("json"):
                    content = content[4:]

            result = json.loads(content)

            # Normalize
            result["quality_score"] = min(1.0, max(0.0, float(result.get("quality_score", 0.5))))
            result["is_complete"] = result.get("is_complete", False)
            result["missing_aspects"] = result.get("missing_aspects", [])
            result["suggested_next_steps"] = result.get("suggested_next_steps", [])

            logger.info(f"[evaluate_result] Score: {result['quality_score']:.2f}, "
                       f"Complete: {result['is_complete']}")

            return result

        except json.JSONDecodeError as e:
            logger.warning(f"[evaluate_result] JSON parse error: {e}")
            return {
                "quality_score": 0.7,
                "is_complete": True,
                "missing_aspects": [],
                "suggested_next_steps": [],
                "evaluation_summary": "평가 중 오류 발생, 기본값 사용",
            }
        except Exception as e:
            logger.error(f"[evaluate_result] Error: {e}")
            return {
                "quality_score": 0.5,
                "is_complete": False,
                "missing_aspects": ["평가 실패"],
                "suggested_next_steps": ["수동 검토 필요"],
                "error": str(e),
            }

    return evaluate_result


# =============================================================================
# Python Analysis Tool (Python Analyst SubAgent)
# =============================================================================

def create_python_analysis_tool(
    target_id: Optional[str] = None,
    llm_model: Optional[str] = None,
):
    """Create python_analysis tool for Python Analyst SubAgent.

    SQL로 처리하기 어려운 복잡한 분석을 Python으로 수행합니다.

    Args:
        target_id: Target database identifier (for future use)
        llm_model: LLM model to use

    Returns:
        LangChain tool function
    """
    @tool
    async def python_analysis(
        question: str,
        data: Optional[List[Dict[str, Any]]] = None,
        columns: Optional[List[str]] = None,
        analysis_type: Optional[str] = None,
    ) -> Dict[str, Any]:
        """SQL 결과에 대해 Python 분석을 수행합니다.

        SQL로 처리하기 어려운 복잡한 분석에 사용합니다:
        - 상관관계 분석
        - 트렌드 예측
        - 클러스터링
        - 이상치 탐지
        - 복잡한 통계 분석

        Args:
            question: 분석 질문 (예: "매출과 광고비의 상관관계는?")
            data: SQL 쿼리 결과 데이터 (없으면 캐시에서 가져옴)
            columns: 결과 컬럼 목록 (없으면 캐시에서 가져옴)
            analysis_type: 분석 유형 힌트 (correlation, trend, cluster, outlier 등)

        Returns:
            Dict with:
            - code: 생성된 Python 코드
            - result: 분석 결과
            - interpretation: 결과 해석
            - success: 실행 성공 여부
            - error: 에러 메시지 (실패 시)
            - visualization_data: 시각화용 데이터 (있으면)
        """
        from app.agents.deep.subagents.python_analyst import run_python_analyst
        from app.agents.deep.harness.result_cache import get_current_cache

        # If data/columns not provided, try to get from cache
        cache = get_current_cache()
        if cache and cache.sql_result:
            if data is None:
                data = cache.sql_result.get("data", [])
                logger.info(f"[python_analysis] Using cached SQL data: {len(data)} rows")
            if columns is None:
                columns = cache.sql_result.get("columns", [])
                logger.info(f"[python_analysis] Using cached SQL columns: {columns}")

        # Validate we have data
        if not data:
            logger.error("[python_analysis] No data available for analysis")
            return {
                "code": "",
                "result": None,
                "interpretation": "분석할 데이터가 없습니다. SQL 쿼리를 먼저 실행해주세요.",
                "success": False,
                "error": "입력 데이터가 비어있습니다.",
                "execution_time_ms": 0,
                "visualization_data": None,
            }

        # Build sql_result format for python_analyst
        sql_result = {
            "data": data,
            "columns": columns or [],
            "row_count": len(data),
        }

        result = await run_python_analyst(
            question=question,
            sql_result=sql_result,
            analysis_type=analysis_type,
            target_id=target_id,
            llm_model=llm_model,
        )

        # Cache the result for the complete event
        if cache and result.get("success"):
            cache.set_python_result(result)
            logger.info(f"[python_analysis] Result cached: success={result.get('success')}")
        else:
            logger.warning("[python_analysis] No cache context or analysis failed - result not cached")

        return result

    return python_analysis


# =============================================================================
# Export
# =============================================================================

__all__ = [
    "create_analyze_intent_tool",
    "create_search_glossary_tool_v4",
    "create_ask_user_tool",
    "create_evaluate_result_tool",
    "create_sql_query_tool",
    "create_visualize_tool",
    "create_python_analysis_tool",
    "IntentType",
    "ComplexityLevel",
]
