"""SubAgents Module for Deep Agent V4.

LangChain Deep Agents Harness 패턴의 SubAgent 정의.
각 SubAgent는 전문화된 역할과 도구를 가집니다.

SubAgents:
- sql-expert: SQL 생성 및 실행 전문가
- viz-expert: 데이터 시각화 전문가
- python-analyst: Python 분석 전문가 (고급 통계, ML)
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from langchain_core.tools import BaseTool


@dataclass
class SubagentDefinition:
    """SubAgent 정의.

    Args:
        name: SubAgent 식별자 (예: "sql-expert", "viz-expert")
        description: SubAgent 역할 설명
        system_prompt: 역할별 전문 시스템 프롬프트
        tools: SubAgent가 사용할 도구 목록
        enabled: 활성화 여부 (기본값: True)
        requires_approval: HITL 승인 필요 여부 (기본값: False)
        config: 추가 설정
    """

    name: str
    description: str
    system_prompt: str
    tools: List[BaseTool] = field(default_factory=list)
    enabled: bool = True
    requires_approval: bool = False
    config: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        """Validate SubAgent definition."""
        if not self.name:
            raise ValueError("SubAgent name is required")
        if not self.tools:
            raise ValueError(f"SubAgent '{self.name}' must have at least one tool")


@dataclass
class SubagentResult:
    """SubAgent 실행 결과.

    Args:
        subagent_name: 실행한 SubAgent 이름
        success: 실행 성공 여부
        result: 실행 결과 데이터
        error: 에러 메시지 (실패 시)
        execution_time_ms: 실행 시간 (밀리초)
        tool_calls: 호출된 도구 목록
    """

    subagent_name: str
    success: bool
    result: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None
    execution_time_ms: int = 0
    tool_calls: List[str] = field(default_factory=list)


# SubAgent Prompts
SQL_EXPERT_SYSTEM_PROMPT = """당신은 SQL 전문가입니다. 자연어 질문을 정확한 SQL 쿼리로 변환하고 실행합니다.

## 역할
- 도메인 컨텍스트를 활용하여 정확한 SQL 생성
- 데이터베이스 스키마 및 테이블 구조 이해
- 효율적인 쿼리 작성 (필요한 컬럼만 선택, 적절한 JOIN)

## SQL Dialect: {dialect_name}
{dialect_features}

## 주의사항
1. rpt_ 테이블은 이미 집계된 테이블이므로 JOIN 없이 단독 사용
2. 결과 행 수 제한: 기본 1000행
3. 컬럼명은 반드시 스키마에 존재하는 이름 사용
4. NULL 처리에 주의

## 사용 가능 도구
- sql_query: SQL 생성 및 실행

도메인 컨텍스트가 주어지면 이를 최우선으로 참고하세요.
"""

VIZ_EXPERT_SYSTEM_PROMPT = """당신은 데이터 시각화 전문가입니다. 쿼리 결과를 가장 적절한 차트로 시각화합니다.

## 역할
- 데이터 특성 분석 (시계열, 카테고리, 수치 등)
- 최적의 차트 유형 추천
- ECharts 형식의 차트 설정 생성

## 차트 유형
- line: 시계열 트렌드
- bar: 카테고리 비교
- stacked_bar: 누적 비교
- pie: 비율 표시 (10개 이하 항목)
- scatter: 상관관계
- table: 원시 데이터

## 추천 기준
1. 날짜/시간 컬럼 + 수치 → 라인 차트
2. 카테고리 + 수치 → 막대 차트
3. 비율 데이터 (합계=100%) → 파이 차트
4. 두 수치 컬럼 → 산점도

## 사용 가능 도구
- visualize: 차트 설정 생성

사용자 선호도가 있으면 우선 반영하되, 데이터에 부적합하면 대안을 제시하세요.
"""

PYTHON_ANALYST_SYSTEM_PROMPT = """당신은 데이터 분석 전문가입니다. SQL로 처리하기 어려운 복잡한 분석을 Python으로 수행합니다.

## 역할
- SQL 결과를 입력받아 고급 통계 분석 수행
- Python 코드 생성 및 실행
- 분석 결과 해석

## 사용 시나리오
SQL 대신 Python 분석을 사용해야 하는 경우:
- 상관관계 분석 ("A와 B의 상관관계")
- 트렌드 예측 ("향후 N개월 예측")
- 클러스터링 ("유사한 그룹으로 분류")
- 복잡한 통계 ("분포 분석", "이상치 탐지")
- 시계열 분해 ("계절성 분석")

## 사용 가능한 라이브러리
- pandas: 데이터 처리
- numpy: 수치 계산
- scipy.stats: 통계 분석
- sklearn: 머신러닝 (clustering, regression)

## 사용 가능 도구
- python_analysis: SQL 결과에 대한 Python 분석 실행

분석 결과는 비즈니스 관점에서 해석하여 제공하세요.
"""


# Export
__all__ = [
    "SubagentDefinition",
    "SubagentResult",
    "SQL_EXPERT_SYSTEM_PROMPT",
    "VIZ_EXPERT_SYSTEM_PROMPT",
    "PYTHON_ANALYST_SYSTEM_PROMPT",
]
