"""Python Analyst SubAgent for Deep Agent V3.

SQL로 처리하기 어려운 복잡한 분석을 Python 코드로 수행합니다.

사용 시나리오:
- 상관관계 분석
- 트렌드 분석 및 예측
- 클러스터링/분류
- 이상치 탐지
- 복잡한 통계 분석

LLM 호출:
1. generate_code: 분석 코드 생성
2. interpret_result: 결과 해석
"""

import logging
import time
import json
import re
from typing import Any, Dict, List, Optional

from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

from app.config import get_settings
from app.agents.deep.sandbox import execute_in_sandbox, validate_code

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

class PythonAnalystInput(BaseModel):
    """Input schema for Python Analyst."""

    question: str = Field(description="분석 질문")
    sql_result: Dict[str, Any] = Field(
        description="SQL 결과 (data, columns, row_count)"
    )
    analysis_type: Optional[str] = Field(
        default=None,
        description="분석 유형 힌트: correlation, trend, cluster, outlier 등"
    )
    target_id: Optional[str] = Field(
        default=None,
        description="타겟 데이터베이스 ID"
    )


class PythonAnalystOutput(BaseModel):
    """Output schema for Python Analyst."""

    code: str = Field(default="", description="생성된 Python 코드")
    result: Any = Field(default=None, description="분석 결과")
    interpretation: str = Field(default="", description="결과 해석")
    success: bool = Field(default=False, description="실행 성공 여부")
    error: Optional[str] = Field(default=None, description="에러 메시지")
    execution_time_ms: int = Field(default=0, description="실행 시간 (ms)")
    visualization_data: Optional[Dict] = Field(
        default=None, description="시각화용 데이터"
    )


# =============================================================================
# Analysis Type Detection
# =============================================================================

ANALYSIS_TYPE_KEYWORDS = {
    "correlation": ["상관관계", "상관", "correlation", "연관성", "관계"],
    "trend": ["추이", "트렌드", "trend", "변화", "추세", "시계열"],
    "prediction": ["예측", "predict", "forecast", "향후", "전망"],
    "cluster": ["클러스터", "그룹화", "cluster", "분류", "유사"],
    "outlier": ["이상치", "이상", "outlier", "anomaly", "비정상"],
    "distribution": ["분포", "distribution", "히스토그램", "빈도"],
    "statistics": ["통계", "평균", "표준편차", "분산", "stats"],
    "comparison": ["비교", "compare", "차이", "대비"],
}


def detect_analysis_type(question: str) -> str:
    """질문에서 분석 유형을 감지합니다."""
    question_lower = question.lower()

    for analysis_type, keywords in ANALYSIS_TYPE_KEYWORDS.items():
        for keyword in keywords:
            if keyword in question_lower:
                return analysis_type

    return "general"


# =============================================================================
# Code Generation (LLM Call #1)
# =============================================================================

PYTHON_ANALYST_PROMPT = """당신은 데이터 분석 전문가입니다. SQL 결과를 입력받아 Python 분석 코드를 생성합니다.

## 사용 가능한 라이브러리
- pandas (pd): 데이터 처리
- numpy (np): 수치 계산
- scipy.stats (stats): 통계 분석
- sklearn: 머신러닝

## 입력 변수
- df: pandas DataFrame (SQL 결과)
- data: 원본 데이터 리스트

## 출력 변수 (반드시 저장)
- result: 분석 결과 (숫자, 딕셔너리, 리스트 등)
- viz_data: 시각화용 데이터 딕셔너리 (선택)

## 분석 유형별 예시

### 상관관계 분석
```python
from scipy import stats
# 상관관계 분석할 두 수치형 컬럼 찾기
numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
if len(numeric_cols) >= 2:
    col1, col2 = numeric_cols[0], numeric_cols[1]
    # 결측치 제거
    clean_df = df[[col1, col2]].dropna()
    if len(clean_df) >= 2:
        corr, p_value = stats.pearsonr(clean_df[col1], clean_df[col2])
        # 상관관계 해석
        if abs(corr) > 0.7:
            strength = '강한'
        elif abs(corr) > 0.4:
            strength = '보통'
        else:
            strength = '약한'
        direction = '양의' if corr > 0 else '음의'
        result = {
            'correlation': round(corr, 4),
            'p_value': round(p_value, 4),
            'x_column': col1,
            'y_column': col2,
            'interpretation': f'{strength} {direction} 상관관계 (r={corr:.3f})'
        }
        # 산점도용 데이터 (반드시 포함!)
        viz_data = {
            'chart_type': 'scatter',
            'x': clean_df[col1].tolist(),
            'y': clean_df[col2].tolist(),
            'x_label': col1,
            'y_label': col2,
            'data': [{'x': row[col1], 'y': row[col2]} for _, row in clean_df.iterrows()]
        }
    else:
        result = {'error': '상관관계 분석에 충분한 데이터가 없습니다'}
else:
    result = {'error': '상관관계 분석을 위해 최소 2개의 수치형 컬럼이 필요합니다'}
```

### 트렌드 분석
```python
# 이동평균으로 트렌드 분석
df['trend'] = df['value'].rolling(window=3).mean()
result = {
    'trend_direction': 'increasing' if df['trend'].iloc[-1] > df['trend'].iloc[0] else 'decreasing',
    'growth_rate': round((df['value'].iloc[-1] / df['value'].iloc[0] - 1) * 100, 2)
}
viz_data = {
    'x': df['date'].tolist(),
    'y': df['value'].tolist(),
    'trend': df['trend'].tolist()
}
```

### 이상치 탐지
```python
from scipy import stats
z_scores = np.abs(stats.zscore(df['value']))
outliers = df[z_scores > 2]
result = {
    'outlier_count': len(outliers),
    'outlier_indices': outliers.index.tolist(),
    'threshold': 2
}
```

### 클러스터링
```python
from sklearn.cluster import KMeans
from sklearn.preprocessing import StandardScaler

features = df[['col1', 'col2']].values
scaler = StandardScaler()
features_scaled = scaler.fit_transform(features)

kmeans = KMeans(n_clusters=3, random_state=42)
df['cluster'] = kmeans.fit_predict(features_scaled)

result = {
    'n_clusters': 3,
    'cluster_sizes': df['cluster'].value_counts().to_dict()
}
viz_data = {
    'x': df['col1'].tolist(),
    'y': df['col2'].tolist(),
    'cluster': df['cluster'].tolist()
}
```

## 규칙
1. 코드는 반드시 result 변수에 결과 저장
2. 시각화가 필요하면 viz_data에 차트 데이터 저장
3. 에러 처리 포함
4. 컬럼명은 입력 데이터의 실제 컬럼명 사용
5. 한글 주석 사용
"""


async def _generate_analysis_code(
    question: str,
    sql_result: Dict[str, Any],
    analysis_type: Optional[str] = None,
    llm_model: Optional[str] = None,
) -> str:
    """
    LLM을 사용하여 분석 코드를 생성합니다.
    """
    settings = get_settings()
    model_name = llm_model or settings.llm_model

    llm = ChatOpenAI(
        model=model_name,
        api_key=settings.openai_api_key,
        temperature=0.0,
    )

    # 분석 유형 감지
    if not analysis_type:
        analysis_type = detect_analysis_type(question)

    # 입력 데이터 정보
    columns = sql_result.get("columns", [])
    row_count = sql_result.get("row_count", 0)
    sample_data = sql_result.get("data", [])[:5]

    prompt = f"""{PYTHON_ANALYST_PROMPT}

## 현재 데이터 정보
- 컬럼: {columns}
- 행 수: {row_count}
- 샘플 데이터:
```json
{json.dumps(sample_data, ensure_ascii=False, default=str)[:2000]}
```

## 분석 유형
{analysis_type}

## 사용자 질문
{question}

위 질문에 대한 Python 분석 코드만 출력하세요. 설명 없이 코드만 출력합니다.
```python
"""

    safe_print(f"\n[Python-Analyst] Generating code for: {question[:50]}...")
    safe_print(f"[Python-Analyst] Analysis type: {analysis_type}")

    try:
        response = await llm.ainvoke([HumanMessage(content=prompt)])
        code_text = response.content

        # 코드 추출
        if "```python" in code_text:
            code_text = code_text.split("```python")[1].split("```")[0]
        elif "```" in code_text:
            code_text = code_text.split("```")[1].split("```")[0]

        code = code_text.strip()
        safe_print(f"[Python-Analyst] Generated code: {len(code)} chars")

        return code

    except Exception as e:
        logger.error(f"Code generation failed: {e}")
        raise


# =============================================================================
# Result Interpretation (LLM Call #2)
# =============================================================================

async def _interpret_result(
    question: str,
    result: Any,
    analysis_type: str,
    llm_model: Optional[str] = None,
) -> str:
    """
    LLM을 사용하여 분석 결과를 해석합니다.
    """
    settings = get_settings()
    model_name = llm_model or settings.llm_model

    llm = ChatOpenAI(
        model=model_name,
        api_key=settings.openai_api_key,
        temperature=0.0,
    )

    prompt = f"""다음 데이터 분석 결과를 한국어로 해석해주세요.

## 사용자 질문
{question}

## 분석 유형
{analysis_type}

## 분석 결과
{json.dumps(result, ensure_ascii=False, default=str)[:2000]}

## 규칙
1. 비즈니스 관점에서 해석
2. 핵심 인사이트 강조
3. 수치는 구체적으로 언급
4. 2-3문장으로 간결하게
5. 이모지 사용 금지

해석:"""

    try:
        response = await llm.ainvoke([HumanMessage(content=prompt)])
        interpretation = response.content.strip()
        safe_print(f"[Python-Analyst] Interpretation: {interpretation[:100]}...")
        return interpretation

    except Exception as e:
        logger.warning(f"Result interpretation failed: {e}")
        return f"분석 결과: {json.dumps(result, ensure_ascii=False, default=str)[:500]}"


# =============================================================================
# Main Entry Point
# =============================================================================

async def run_python_analyst(
    question: str,
    sql_result: Dict[str, Any],
    analysis_type: Optional[str] = None,
    target_id: Optional[str] = None,
    llm_model: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Python Analyst SubAgent 실행.

    파이프라인:
    1. 분석 코드 생성 (LLM)
    2. 샌드박스 실행
    3. 결과 해석 (LLM)

    Args:
        question: 분석 질문
        sql_result: SQL 결과 (data, columns, row_count)
        analysis_type: 분석 유형 힌트
        target_id: 타겟 ID (미사용, 향후 확장용)
        llm_model: 사용할 LLM 모델

    Returns:
        Dict with code, result, interpretation, success, error, etc.
    """
    safe_print(f"\n{'='*60}")
    safe_print(f"[Python-Analyst] Processing: {question[:80]}...")
    safe_print(f"{'='*60}")

    start_time = time.time()

    # 데이터 검증
    input_data = sql_result.get("data", [])
    if not input_data:
        return {
            "code": "",
            "result": None,
            "interpretation": "분석할 데이터가 없습니다.",
            "success": False,
            "error": "입력 데이터가 비어있습니다.",
            "execution_time_ms": 0,
            "visualization_data": None,
        }

    try:
        # Step 1: 분석 코드 생성 (LLM Call #1)
        code = await _generate_analysis_code(
            question=question,
            sql_result=sql_result,
            analysis_type=analysis_type,
            llm_model=llm_model,
        )

        # 코드 검증
        validation = validate_code(code)
        if not validation["safe"]:
            return {
                "code": code,
                "result": None,
                "interpretation": f"생성된 코드가 안전하지 않습니다: {validation['reason']}",
                "success": False,
                "error": validation["reason"],
                "execution_time_ms": int((time.time() - start_time) * 1000),
                "visualization_data": None,
            }

        # Step 2: 샌드박스 실행
        exec_result = await execute_in_sandbox(
            code=code,
            input_data=input_data,
            timeout_seconds=30,
        )

        if not exec_result["success"]:
            return {
                "code": code,
                "result": None,
                "interpretation": f"코드 실행 중 오류가 발생했습니다: {exec_result['error']}",
                "success": False,
                "error": exec_result["error"],
                "execution_time_ms": exec_result["execution_time_ms"],
                "visualization_data": None,
            }

        result = exec_result.get("result")
        viz_data = exec_result.get("viz_data", {})

        # Step 3: 결과 해석 (LLM Call #2)
        detected_type = analysis_type or detect_analysis_type(question)
        interpretation = await _interpret_result(
            question=question,
            result=result,
            analysis_type=detected_type,
            llm_model=llm_model,
        )

        total_time_ms = int((time.time() - start_time) * 1000)

        safe_print(f"[Python-Analyst] Success! Result type: {type(result).__name__}, {total_time_ms}ms")

        return {
            "code": code,
            "result": result,
            "interpretation": interpretation,
            "success": True,
            "error": None,
            "execution_time_ms": total_time_ms,
            "visualization_data": viz_data if viz_data else None,
        }

    except Exception as e:
        logger.error(f"[Python-Analyst] Error: {e}", exc_info=True)
        total_time_ms = int((time.time() - start_time) * 1000)

        return {
            "code": "",
            "result": None,
            "interpretation": "",
            "success": False,
            "error": str(e),
            "execution_time_ms": total_time_ms,
            "visualization_data": None,
        }


# =============================================================================
# Export
# =============================================================================

__all__ = [
    "run_python_analyst",
    "PythonAnalystInput",
    "PythonAnalystOutput",
    "detect_analysis_type",
]
