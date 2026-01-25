"""Viz Expert V2 SubAgent for Deep Agent V3.

시각화 전용 SubAgent (V2).
기존 규칙 기반 V1과 달리, LLM을 사용하여 차트 타입과 그룹핑을 결정.

주요 변경사항 (V1 대비):
- user_query 파라미터 추가 (LLM이 그룹핑 판단에 사용)
- LLM 기반 차트 추천 (_recommend_chart_with_llm)
- LLM 기반 제목 생성 (_summarize_chart_title)
- grouping_applied 플래그 출력에 포함

LLM 호출:
1. _recommend_chart_with_llm: 차트 타입 + 그룹핑 컬럼 결정
2. _summarize_chart_title: 차트 제목 생성 (긴 질문만)
"""

import json
import logging
import re
import time
from typing import Any, Dict, List, Optional, Tuple

from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

from app.config import get_settings
from app.agents.tools.viz_tools import (
    analyze_data_characteristics,
    generate_chart_config_impl,
    recommend_chart,
    _pivot_data_for_grouped_series,
)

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


def _should_visualize(
    data: List[Dict[str, Any]],
    columns: List[str],
    user_query: str
) -> bool:
    """
    데이터가 차트로 시각화하기 적합한지 판단합니다.

    Returns:
        bool: True if chart visualization is appropriate, False otherwise
    """
    # 1. 데이터 부족: 차트 불가 (2행 미만)
    if len(data) < 2:
        safe_print(f"[VIZ-V2] _should_visualize: False (data rows={len(data)} < 2)")
        return False

    # 2. 컬럼 타입 분석
    sample = data[0] if data else {}
    numeric_cols = []
    for col in columns:
        val = sample.get(col)
        if isinstance(val, (int, float)):
            numeric_cols.append(col)
        elif isinstance(val, str):
            # 문자열이지만 숫자로 파싱 가능한 경우
            try:
                float(val)
                numeric_cols.append(col)
            except (ValueError, TypeError):
                pass

    if len(numeric_cols) == 0:
        safe_print(f"[VIZ-V2] _should_visualize: False (no numeric columns)")
        return False

    # 3. 명시적 테이블 요청
    table_keywords = ['목록', '리스트', 'list', '표로', '테이블', '상세']
    query_lower = user_query.lower()
    if any(kw in query_lower for kw in table_keywords):
        safe_print(f"[VIZ-V2] _should_visualize: False (explicit table request)")
        return False

    # 4. 시각화 요청 키워드
    viz_keywords = ['추이', '변화', '비교', '분포', '그래프', '차트', '시각화', '트렌드', '경향']
    if any(kw in query_lower for kw in viz_keywords):
        safe_print(f"[VIZ-V2] _should_visualize: True (explicit viz request)")
        return True

    # 5. 기본 휴리스틱
    # 5a. 시계열 패턴 (날짜/월/년 컬럼 있음)
    time_patterns = ['년', 'year', '월', 'month', '분기', 'quarter', '일', 'day', 'date', '기간', 'period']
    has_time_column = any(
        any(pattern in col.lower() for pattern in time_patterns)
        for col in columns
    )

    # 5b. 비교 패턴 (카테고리 + 수치) - 데이터 행이 적당히 있어야 함
    has_comparison_pattern = (
        len(columns) >= 2 and
        len(numeric_cols) >= 1 and
        2 <= len(data) <= 50  # 너무 많으면 테이블이 더 적합
    )

    if has_time_column or has_comparison_pattern:
        safe_print(f"[VIZ-V2] _should_visualize: True (heuristic: time={has_time_column}, comparison={has_comparison_pattern})")
        return True

    safe_print(f"[VIZ-V2] _should_visualize: False (no pattern detected)")
    return False


def _detect_one_to_one_columns(
    data: List[Dict[str, Any]],
    columns: List[str],
    column_types: List[str]
) -> Optional[Dict[str, Any]]:
    """
    두 텍스트 컬럼이 1:1 관계인지 감지합니다.

    1:1 관계 예시:
    - 버퍼코드, 버퍼명, 재고량 → 버퍼코드와 버퍼명은 같은 엔티티를 설명

    N:M 관계 예시 (그룹핑 필요):
    - 지역, 제품, 매출 → 지역과 제품은 별개 차원

    Args:
        data: SQL 쿼리 결과 데이터
        columns: 컬럼 목록
        column_types: 각 컬럼의 타입 ('string', 'numeric', 'unknown')

    Returns:
        Dict with:
        - is_one_to_one: True
        - label_column: 더 읽기 좋은 컬럼 (X축으로 사용)
        - code_column: 코드 컬럼 (툴팁용)
        Or None if not 1:1 relationship
    """
    # 텍스트 컬럼 2개 + 숫자 컬럼 1개 이상인지 확인
    text_cols = [col for i, col in enumerate(columns)
                 if i < len(column_types) and column_types[i] == "string"]
    numeric_cols = [col for i, col in enumerate(columns)
                    if i < len(column_types) and column_types[i] == "numeric"]

    if len(text_cols) != 2 or len(numeric_cols) < 1:
        return None

    col1, col2 = text_cols

    # 각 컬럼의 고유값 집합
    unique_col1 = set(row.get(col1) for row in data if row.get(col1) is not None)
    unique_col2 = set(row.get(col2) for row in data if row.get(col2) is not None)

    # 1:1 관계 조건 1: 두 컬럼의 고유값 개수가 같음
    if len(unique_col1) != len(unique_col2):
        return None

    # 1:1 관계 조건 2: 각 col1 값에 대해 col2 값이 하나만 존재
    mapping = {}
    for row in data:
        v1, v2 = row.get(col1), row.get(col2)
        if v1 is None or v2 is None:
            continue
        if v1 in mapping:
            if mapping[v1] != v2:
                return None  # 1:N 관계 발견
        else:
            mapping[v1] = v2

    # 1:1 관계 확인됨 - 더 읽기 좋은 컬럼 선택
    # "코드", "code", "id" 등의 패턴은 코드 컬럼으로 판단
    code_patterns = ['코드', 'code', 'cd', 'id', 'no', 'num', '_cd', '_id']

    col1_is_code = any(p in col1.lower() for p in code_patterns)
    col2_is_code = any(p in col2.lower() for p in code_patterns)

    if col1_is_code and not col2_is_code:
        label_column, code_column = col2, col1
    elif col2_is_code and not col1_is_code:
        label_column, code_column = col1, col2
    else:
        # 둘 다 코드거나 둘 다 아니면, 이름이 더 긴 컬럼을 라벨로 사용
        # (보통 '버퍼명'이 '버퍼코드'보다 데이터 값이 더 설명적)
        label_column, code_column = col2, col1

    return {
        "is_one_to_one": True,
        "label_column": label_column,
        "code_column": code_column,
    }


# =============================================================================
# Input/Output Schemas
# =============================================================================

class VizExpertV2Input(BaseModel):
    """Input schema for Viz Expert V2."""

    user_query: str = Field(description="원본 사용자 질문 (LLM 컨텍스트용)")
    data: List[Dict[str, Any]] = Field(description="SQL 쿼리 결과 데이터")
    columns: List[str] = Field(description="결과 컬럼 목록")
    user_preference: Optional[str] = Field(
        default=None,
        description="사용자가 명시한 차트 타입 선호"
    )


class VizExpertV2Output(BaseModel):
    """Output schema for Viz Expert V2."""

    chart_type: str = Field(description="결정된 차트 타입")
    chart_config: Dict[str, Any] = Field(description="ECharts 설정 객체")
    chart_title: str = Field(default="", description="차트 제목")
    group_column: Optional[str] = Field(default=None, description="그룹핑 컬럼")
    recommendation_reason: str = Field(default="", description="차트 타입 추천 이유")
    data_analysis: Dict[str, Any] = Field(default_factory=dict, description="데이터 분석 결과")
    grouping_applied: bool = Field(default=False, description="그룹핑 적용 여부")
    execution_time_ms: int = Field(default=0, description="실행 시간 (ms)")


# =============================================================================
# Explicit Chart Type Detection
# =============================================================================

def _detect_explicit_chart_request(user_query: str) -> Optional[str]:
    """
    사용자 요청에서 명시적인 차트 타입 요청을 감지합니다.

    Returns:
        chart_type: 명시된 차트 타입 또는 None
    """
    query_lower = user_query.lower()

    # 명시적 차트 타입 키워드 매핑
    explicit_patterns = {
        'stacked_bar': ['누적 막대', '누적막대', '스택 막대', '스택막대', 'stacked bar', 'stacked_bar'],
        'bar': ['막대 차트', '막대차트', '막대 그래프', '막대그래프', 'bar chart', '막대로'],
        'line': ['선 차트', '선차트', '꺾은선', '라인 차트', '라인차트', 'line chart', '선으로', '선그래프', '선 그래프', '멀티라인', '멀티 라인'],
        'pie': ['파이 차트', '파이차트', '원형 차트', '원형차트', 'pie chart', '파이로', '원그래프', '원형으로'],
        'scatter': ['산점도', '분포도', '산포도', 'scatter', 'scatter plot'],
        'table': ['표로', '테이블로', '표 형식', '테이블 형식', '목록으로'],
    }

    # stacked_bar를 먼저 체크 (bar보다 더 구체적)
    for chart_type in ['stacked_bar', 'bar', 'line', 'pie', 'scatter', 'table']:
        patterns = explicit_patterns[chart_type]
        for pattern in patterns:
            if pattern in query_lower:
                return chart_type

    return None


# =============================================================================
# LLM-based Chart Recommendation (LLM Call #1)
# =============================================================================

async def _recommend_chart_with_llm(
    user_query: str,
    columns: List[str],
    column_types: List[str],
    data: List[Dict[str, Any]],
    llm_model: str = "gpt-4o-mini"
) -> Dict[str, Any]:
    """
    LLM을 사용하여 데이터와 사용자 의도에 맞는 최적의 차트 타입과 그룹핑 컬럼을 추천합니다.

    Returns:
        Dict containing:
        - chart_type: 'bar', 'line', 'pie', 'scatter', 'stacked_bar', 'table' 중 하나
        - group_column: 그룹핑할 컬럼명 또는 None
    """
    # 명시적 차트 타입 힌트 확인
    explicit_type = _detect_explicit_chart_request(user_query)
    if explicit_type:
        safe_print(f"[VIZ-V2] Detected explicit chart type: {explicit_type}")

    settings = get_settings()
    llm = ChatOpenAI(
        model=llm_model,
        temperature=0,
        api_key=settings.openai_api_key,
    )

    # 컬럼 정보 구성
    column_info = []
    for i, col in enumerate(columns):
        col_type = column_types[i] if i < len(column_types) else "unknown"
        column_info.append(f"- {col} ({col_type})")

    # 샘플 데이터 (최대 5행)
    sample_data = data[:5] if data else []
    sample_str = json.dumps(sample_data, ensure_ascii=False, indent=2, default=str)

    prompt = f"""당신은 데이터 시각화 전문가입니다. 사용자의 질문과 쿼리 결과를 분석하여 가장 적합한 차트 타입을 추천해주세요.

## 사용자 질문
{user_query}

## 쿼리 결과 컬럼
{chr(10).join(column_info)}

## 샘플 데이터 (총 {len(data)}건 중 최대 5건)
{sample_str}

## 차트 타입 선택 가이드

### 1. bar (막대 차트)
- 카테고리별 값 비교에 적합
- 예: 부서별 매출, 제품별 판매량, 팀별 성과
- X축: 카테고리, Y축: 수치

### 2. stacked_bar (누적 막대 차트)
- 여러 항목의 합계 및 각 구성요소 비율을 동시에 표시
- 예: 연도별 제품군별 매출 비교
- 여러 수치 컬럼이 있고 합계 비교가 필요할 때

### 3. line (선 차트)
- **시계열 데이터의 추이/변화 표시에 필수**
- 예: 연도별 매출 추이, 월별 방문자 수
- **연도, 월, 분기 등 시간 순서가 있는 데이터는 반드시 line 차트**
- X축: 시간, Y축: 수치

### 4. pie (파이 차트)
- 전체 대비 비율/구성 표시
- 예: 점유율, 비중, 분포
- 2~6개 카테고리일 때 적합

### 5. scatter (산점도)
- 두 수치 변수 간의 상관관계 분석
- 시계열 데이터에는 사용하지 않음

### 6. table (표)
- 상세 목록, 다수의 컬럼, ID/코드 포함 데이터
- 차트로 표현하기 어려운 복잡한 데이터

## 중요 규칙
1. "연도별", "월별", "분기별", "추이", "변화" → **line**
2. "비교", "대비" + 카테고리 → **bar**
3. "누적", "스택" → **stacked_bar**
4. "비율", "비중", "점유율" → **pie**
5. 두 수치 컬럼 간 관계 분석 → **scatter**
6. 행이 20개 초과 또는 컬럼이 5개 이상 → **table**

## 그룹핑 (멀티시리즈) 분석

사용자가 특정 컬럼의 값별로 별도 라인/시리즈로 표시하길 원하는지 분석하세요.

### 핵심 패턴: "A별 B별 C" 형태
- **"장비그룹별 월별 가동율"** → group_column: 장비그룹 컬럼
- **"제품별 연도별 매출"** → group_column: 제품 컬럼
- **규칙**: 첫 번째 "~별"이 group_column(시리즈), 두 번째 "~별"이 X축

### 그룹핑 의도 예시:
- "psi_type별로 따로 라인으로" → group_column: psi_type
- "타입별로 멀티라인" → group_column: type 또는 *_type 컬럼
- "카테고리마다 별도 표시" → group_column: category

## 응답 형식 (JSON)
반드시 다음 JSON 형식으로만 응답하세요:
{{"chart_type": "bar|stacked_bar|line|pie|scatter|table", "group_column": "컬럼명 또는 null"}}

예시:
{{"chart_type": "line", "group_column": "psi_type"}}
{{"chart_type": "bar", "group_column": null}}"""

    try:
        response = await llm.ainvoke([HumanMessage(content=prompt)])
        response_text = response.content.strip()

        try:
            # JSON 블록 추출
            if "```" in response_text:
                json_match = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', response_text, re.DOTALL)
                if json_match:
                    response_text = json_match.group(1)

            result = json.loads(response_text)
            chart_type = result.get("chart_type", "table").lower()
            group_column = result.get("group_column")

            # null 문자열 처리
            if group_column in [None, "null", "None", ""]:
                group_column = None

            # group_column이 실제 컬럼에 있는지 확인
            if group_column and group_column not in columns:
                matched_col = None
                for col in columns:
                    if col.lower() == group_column.lower():
                        matched_col = col
                        break
                group_column = matched_col

        except json.JSONDecodeError:
            safe_print(f"[VIZ-V2] JSON parsing failed, extracting chart type from: {response_text[:100]}")
            chart_type = response_text.lower()
            group_column = None

        # 유효한 차트 타입 확인
        valid_types = ['bar', 'stacked_bar', 'line', 'pie', 'scatter', 'table']
        if chart_type not in valid_types:
            for vt in valid_types:
                if vt in chart_type:
                    chart_type = vt
                    break
            else:
                safe_print(f"[VIZ-V2] Invalid chart type: {chart_type}, defaulting to table")
                chart_type = "table"

        safe_print(f"[VIZ-V2] LLM recommendation: chart_type={chart_type}, group_column={group_column}")
        return {"chart_type": chart_type, "group_column": group_column}

    except Exception as e:
        safe_print(f"[VIZ-V2] LLM recommendation failed: {e}, falling back to heuristics")
        # 폴백: 휴리스틱 사용
        fallback_type = recommend_chart.invoke({"columns": columns, "data": data})
        return {"chart_type": fallback_type, "group_column": None}


# =============================================================================
# LLM-based Title Generation (LLM Call #2)
# =============================================================================

async def _summarize_chart_title(
    user_query: str,
    chart_type: str,
    columns: List[str],
    llm_model: str = "gpt-4o-mini"
) -> str:
    """
    LLM을 사용하여 사용자 질문을 간결한 차트 제목으로 요약합니다.

    Returns:
        str: 20자 이내의 간결한 차트 제목
    """
    safe_print(f"[VIZ-V2] Title generation for: '{user_query[:50]}...' (len={len(user_query)})")

    # 질문이 이미 충분히 짧으면 그대로 사용
    if len(user_query) <= 25:
        safe_print(f"[VIZ-V2] Query is short enough, using as-is")
        return user_query

    try:
        settings = get_settings()
        llm = ChatOpenAI(
            model=llm_model,
            temperature=0,
            api_key=settings.openai_api_key,
        )

        prompt = f"""다음 데이터 분석 요청에 대한 간결한 차트 제목을 생성하세요.

요청: {user_query}
차트 유형: {chart_type}
데이터 컬럼: {', '.join(columns[:5])}

규칙:
- 20자 이내로 작성
- 핵심 키워드만 포함
- 기간이 있으면 간략히 표시 (예: 2024년 1월~6월 → 2024 상반기)
- "보여줘", "알려줘", "해줘" 등 요청 어투 제거
- 따옴표 없이 제목만 출력

제목:"""

        response = await llm.ainvoke([HumanMessage(content=prompt)])
        chart_title = response.content.strip().strip('"').strip("'")

        # 제목이 너무 길면 자르기
        if len(chart_title) > 30:
            chart_title = chart_title[:27] + "..."

        safe_print(f"[VIZ-V2] Generated title: {chart_title}")
        return chart_title

    except Exception as e:
        safe_print(f"[VIZ-V2] Title generation failed: {e}, using truncated query")
        if len(user_query) > 25:
            return user_query[:22] + "..."
        return user_query


# =============================================================================
# Main Entry Point
# =============================================================================

async def run_viz_expert_v2(
    user_query: str,
    data: List[Dict[str, Any]],
    columns: List[str],
    user_preference: Optional[str] = None,
    llm_model: Optional[str] = None,
    x_column: Optional[str] = None,
    y_column: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Viz Expert V2 SubAgent 실행.

    LLM을 사용하여 차트 타입과 그룹핑을 결정하는 V2:
    1. _recommend_chart_with_llm (LLM 1회) - 차트 타입 + 그룹핑 결정
    2. generate_chart_config - 설정 생성 (휴리스틱)
    3. _summarize_chart_title (LLM 1회, 긴 질문만) - 제목 생성

    총 LLM 호출: 2회 (V1의 0회 대비 증가, 하지만 정확도 향상)

    Args:
        user_query: 원본 사용자 질문 (LLM 컨텍스트용)
        data: SQL 쿼리 결과 데이터
        columns: 결과 컬럼 목록
        user_preference: 사용자 선호 차트 타입
        llm_model: 사용할 LLM 모델
        x_column: 오케스트레이터가 지정한 X축 컬럼 (scatter 차트용)
        y_column: 오케스트레이터가 지정한 Y축 컬럼 (scatter 차트용)

    Returns:
        Dict with chart_type, chart_config, group_column, grouping_applied, etc.
    """
    safe_print(f"\n{'='*60}")
    safe_print(f"[VIZ-V2] Processing visualization for: {user_query[:80]}...")
    safe_print(f"[VIZ-V2] Data: {len(data)} rows, {len(columns)} columns")
    safe_print(f"{'='*60}")

    start_time = time.time()
    model = llm_model or "gpt-4o-mini"

    # 빈 데이터 처리
    if not data or not columns:
        return {
            "chart_type": "table",
            "chart_config": {"error": "No data to visualize"},
            "chart_title": "데이터 없음",
            "group_column": None,
            "recommendation_reason": "데이터가 비어있습니다",
            "data_analysis": {},
            "grouping_applied": False,
            "execution_time_ms": int((time.time() - start_time) * 1000),
        }

    # 차트 적합성 판단 - 불필요하면 LLM 호출 없이 table 반환
    if not _should_visualize(data, columns, user_query):
        execution_time_ms = int((time.time() - start_time) * 1000)
        chart_title = user_query[:22] + "..." if len(user_query) > 25 else user_query
        return {
            "chart_type": "table",
            "chart_config": {},  # 빈 config - 프론트엔드에서 테이블만 표시
            "chart_title": chart_title,
            "group_column": None,
            "recommendation_reason": "데이터가 차트보다 테이블에 더 적합합니다",
            "data_analysis": {},
            "grouping_applied": False,
            "execution_time_ms": execution_time_ms,
        }

    try:
        # 데이터 분석
        analysis = analyze_data_characteristics(columns, data)

        # 컬럼 타입 추출
        sample = data[0] if data else {}
        column_types = []
        for col in columns:
            val = sample.get(col)
            if isinstance(val, (int, float)):
                column_types.append("numeric")
            elif isinstance(val, str):
                column_types.append("string")
            else:
                column_types.append("unknown")

        # Step 0: 1:1 텍스트 컬럼 관계 감지
        # 버퍼코드-버퍼명처럼 같은 엔티티를 설명하는 컬럼은 그룹핑하지 않음
        one_to_one_info = _detect_one_to_one_columns(data, columns, column_types)
        if one_to_one_info:
            safe_print(f"[VIZ-V2] Detected 1:1 relationship: "
                       f"label={one_to_one_info['label_column']}, "
                       f"code={one_to_one_info['code_column']}")

        # Step 1: LLM 기반 차트 추천 (LLM Call #1)
        recommendation = await _recommend_chart_with_llm(
            user_query=user_query,
            columns=columns,
            column_types=column_types,
            data=data,
            llm_model=model,
        )

        chart_type = recommendation.get("chart_type", "table")
        group_column = recommendation.get("group_column")

        # 1:1 관계가 감지된 경우, 그룹핑 비활성화
        # LLM이 그룹핑을 추천하더라도 1:1 관계에서는 의미가 없으므로 무시
        if one_to_one_info and group_column:
            safe_print(f"[VIZ-V2] Overriding group_column: {group_column} -> None (1:1 relationship detected)")
            group_column = None

        # 사용자 선호 우선
        if user_preference:
            chart_type = user_preference
            safe_print(f"[VIZ-V2] Using user preference: {chart_type}")

        # Step 2: scatter 차트에서 명시적 축 컬럼 처리
        # 오케스트레이터가 x_column, y_column을 지정한 경우 컬럼 순서 재조정
        if chart_type == "scatter" and x_column and y_column:
            safe_print(f"[VIZ-V2] Scatter chart with explicit axes: x={x_column}, y={y_column}")
            # 컬럼 순서 재조정: x_column, y_column 순서로 앞에 배치
            new_columns = []
            if x_column in columns:
                new_columns.append(x_column)
            if y_column in columns:
                new_columns.append(y_column)
            # 나머지 컬럼 추가
            for col in columns:
                if col not in new_columns:
                    new_columns.append(col)
            columns = new_columns
            safe_print(f"[VIZ-V2] Reordered columns for scatter: {columns}")

        # Step 3: 차트 설정 생성 (휴리스틱)
        grouping_info = {"group_column": group_column} if group_column else None

        # Step 3: 제목 생성 (LLM Call #2, 긴 질문만)
        chart_title = await _summarize_chart_title(
            user_query=user_query,
            chart_type=chart_type,
            columns=columns,
            llm_model=model,
        )

        # ECharts 설정 생성
        chart_config = generate_chart_config_impl(
            chart_type=chart_type,
            columns=columns,
            data=data,
            title=chart_title,
            grouping_info=grouping_info,
        )

        # grouping_applied 플래그 추가
        grouping_applied = bool(group_column)
        chart_config["grouping_applied"] = grouping_applied

        execution_time_ms = int((time.time() - start_time) * 1000)

        safe_print(f"[VIZ-V2] Complete! chart_type={chart_type}, group_column={group_column}, "
                   f"grouping_applied={grouping_applied}, {execution_time_ms}ms")

        return {
            "chart_type": chart_type,
            "chart_config": chart_config,
            "chart_title": chart_title,
            "group_column": group_column,
            "recommendation_reason": f"LLM recommended {chart_type}" + (f" with grouping by {group_column}" if group_column else ""),
            "data_analysis": analysis,
            "grouping_applied": grouping_applied,
            "execution_time_ms": execution_time_ms,
        }

    except Exception as e:
        logger.error(f"[VIZ-V2] Error: {e}", exc_info=True)
        execution_time_ms = int((time.time() - start_time) * 1000)

        # 폴백: 기본 테이블
        return {
            "chart_type": "table",
            "chart_config": {"error": str(e)},
            "chart_title": user_query[:25] + "..." if len(user_query) > 25 else user_query,
            "group_column": None,
            "recommendation_reason": f"Error occurred: {str(e)}",
            "data_analysis": {},
            "grouping_applied": False,
            "execution_time_ms": execution_time_ms,
        }


# =============================================================================
# Export
# =============================================================================

__all__ = [
    "run_viz_expert_v2",
    "VizExpertV2Input",
    "VizExpertV2Output",
]
