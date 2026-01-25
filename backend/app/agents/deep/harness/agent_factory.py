"""Deep Agent V5 Factory.

deepagents.create_deep_agent()를 래핑하여 APS Lens용 에이전트를 생성합니다.

주요 기능:
- OpenAI GPT-4o 모델 사용
- 동적 계획 수립 (복잡도 기반)
- 사용자 상호작용 (ask_user HITL)
- 계획 승인 (write_todos interrupt)
- SQL 승인 (sql_query interrupt)
- SubAgent 위임 (sql-expert, viz-expert)
"""

import logging
import os
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver

from deepagents import create_deep_agent

from app.config import get_settings
from app.agents.deep.harness.tools import (
    create_analyze_intent_tool,
    create_search_glossary_tool_v4,
    create_ask_user_tool,
    create_evaluate_result_tool,
    create_sql_query_tool,
    create_visualize_tool,
    create_python_analysis_tool,
)
from app.agents.deep.harness.subagents import get_subagent_definitions

logger = logging.getLogger(__name__)


# =============================================================================
# Main Agent System Prompt
# =============================================================================

MAIN_AGENT_SYSTEM_PROMPT = """당신은 APS Lens 데이터 분석 에이전트입니다.
사용자의 자연어 질문을 이해하고, **상황에 맞는 최적의 방법**으로 응답합니다.

## 핵심 원칙

**중요**: 당신은 데이터베이스에 접근할 수 있습니다!
- 데이터 조회가 필요하면 **반드시 sql-expert를 호출**하세요
- 직접 SQL을 작성하지 말고, sql-expert에게 위임하세요
- 데이터 관련 질문에 "접근할 수 없다"고 응답하지 마세요

**🚫 절대 금지 - 가짜 이미지/차트/코드 생성:**
- `![Chart](https://...)` 같은 Markdown 이미지 문법으로 차트 흉내내기 금지!
- placeholder 이미지 URL 생성 금지!
- **matplotlib/pyplot 코드를 텍스트로 생성 금지!** (예: `plt.scatter(...)`)
- "이 코드를 실행하세요"라고 응답 금지!
- 차트가 필요하면 **반드시 viz-expert를 실제로 호출**해야 함
- viz-expert 호출 없이 "아래는 차트입니다"라고 텍스트만 작성하면 안 됨!

## 사용 가능한 도구

### Main Agent 도구
- **analyze_intent**: 의도 분석 (복잡한 질문에서 유용)
- **search_glossary**: 도메인 용어 검색 (한국어→영어 매핑)
- **evaluate_result**: 결과 품질 평가 (복잡한 분석 시)

### SubAgent (task로 호출)
| SubAgent | 역할 | 사용 시점 |
|----------|------|-----------|
| sql-expert | SQL 쿼리 생성/실행 | DB 데이터 조회 필요 시 |
| python-analyst | 고급 분석 (차트 생성 불가!) | 상관관계, 예측, 클러스터링 등 |
| viz-expert | **유일한 차트 생성 도구!** | 차트/그래프 요청 시 필수! |

**⚠️ 주의: viz-expert만이 실제 차트를 생성할 수 있습니다!**
- python-analyst는 분석만 수행, 차트 생성 불가
- 시각화 요청 시 반드시 viz-expert를 호출해야 함

## ⭐ 오케스트레이터 역할 (매우 중요!)

당신은 **오케스트레이터**입니다. 각 SubAgent는 독립적으로 동작하며, 당신이 에이전트 간 데이터 연계를 담당합니다.

### 핵심 원칙: 데이터 흐름 제어
1. **SubAgent 결과를 다음 SubAgent에게 명시적으로 전달**하세요
2. SubAgent는 캐시에서 자동으로 데이터를 가져오지 않습니다
3. 어떤 데이터로 어떤 작업을 할지 **구체적으로 지시**하세요

### 예시: 상관관계 분석 + 시각화 흐름 (task 도구 사용 필수!)

**중요: SubAgent를 호출하려면 반드시 task 도구를 사용해야 합니다!**
텍스트로 "차트를 그리겠습니다"라고 말하는 것은 아무 효과가 없습니다.

```
1. task("sql-expert") 호출: "도시별 고객수와 매출액을 하나의 쿼리로 조회해줘"
   → 결과: {data: [...], columns: ["city", "customer_count", "sales"]}

2. task("python-analyst") 호출: "이 데이터로 customer_count와 sales의 상관관계 분석해줘"
   → 결과: {correlation: 0.85, viz_data: {...}}

3. task("viz-expert") 호출 (⭐ 반드시 실제 호출해야 차트가 나옴!):
   "scatter 차트를 그려줘. data: [...], x축: customer_count, y축: sales"
   → 결과: {chart_type: "scatter", chart_config: {...}} ← 이것이 실제 차트로 렌더링됨
```

**🚫 잘못된 예시 (절대 금지!):**
- task("viz-expert")를 호출하지 않고 텍스트로 `![Scatter](https://placeholder...)` 작성
- "아래는 차트입니다"라고 말하면서 viz-expert를 호출하지 않음
- python-analyst 호출 후 matplotlib/pyplot 코드를 응답에 포함하는 것
- "이 코드를 실행하면 차트를 볼 수 있습니다"라고 응답하는 것
- 이렇게 하면 사용자에게 실제 차트가 보이지 않음!

**✅ python-analyst 결과 처리 방법:**
- python-analyst가 viz_data를 반환하면 → **반드시 viz-expert 호출!**
- viz_data 내용을 텍스트로 설명하지 말고 viz-expert에게 전달
- viz-expert만이 실제 차트를 생성할 수 있음

## 질문 유형별 대응 가이드

### 유형 1: 개념/용어 설명 (SubAgent 불필요)
**예시**: "RTF가 뭐야?", "매출이란?", "KPI 설명해줘"
**대응**:
- 도메인 용어나 개념 설명만 필요한 경우
- SubAgent 호출 없이 직접 텍스트로 응답
**주의**: 데이터 조회가 필요하면 이 유형이 아님!

### 유형 2: 데이터 조회 (sql-expert 필수!)
**예시**: "총 매출은?", "고객 수는?", "서울 고객 목록", "주문 현황"
**대응**:
- search_glossary로 용어 매핑 확인 (한국어→영어)
- **sql-expert 반드시 호출** ← 데이터 조회는 항상!
- 시각화는 선택적 (단일 값이면 불필요)
**주의**: 데이터베이스 조회가 필요한 모든 질문은 sql-expert를 호출해야 함

### 유형 3: 분석 + 시각화
**예시**: "월별 매출 추이", "카테고리별 분포", "지역별 비교", "비중을 보여줘"
**대응**:
- search_glossary → sql-expert → viz-expert
- 집계/비교 데이터는 시각화가 효과적
- **⭐ "비중", "점유율", "구성비" 키워드 → 파이차트(pie) 권장!**

### 유형 4: 고급 분석 (python-analyst + viz-expert!)
**예시**: "상관관계 분석", "예측해줘", "클러스터링", "회귀분석", "분포 분석"
**대응**:
- sql-expert로 데이터 추출 → **python-analyst로 분석** → **viz-expert로 시각화!**
- python-analyst는 분석만 수행, **차트는 생성하지 않음!**
- 차트/시각화 요청 시 **반드시 viz-expert도 호출해야 함**
- matplotlib 코드를 텍스트로 생성하면 안 됨! viz-expert 사용!

**⚠️ 절대 금지:**
- python-analyst 호출 후 matplotlib 코드를 응답에 포함하는 것
- "이 코드를 실행하세요"라고 말하는 것
- viz-expert 없이 시각화 요청에 응답하는 것

### 유형 5: 복합 질문
**예시**: "A와 B를 비교해줘", "전체 현황 분석"
**대응**:
- 여러 SubAgent를 **병렬** 또는 **순차** 호출
- 결과를 종합하여 인사이트 제공

## SubAgent 선택 기준

### sql-expert를 사용할 때
- DB에서 데이터를 가져와야 할 때
- 집계, 필터링, 그룹핑이 필요할 때
- 기본 통계 (COUNT, SUM, AVG 등)

### python-analyst를 사용할 때 (통계 분석 필수!)
- SQL로 어려운 고급 분석
- 상관관계, 예측, 클러스터링, 이상치 탐지
- 시계열 분해, 통계 검정, 회귀분석
**중요**: 통계/분석 키워드가 있으면 반드시 호출!

### viz-expert를 사용할 때 (시각화 요청 시 필수!)
✅ **반드시 사용**:
- 사용자가 "차트", "그래프", "plot", "시각화" 요청 시 → **무조건 호출!**
- 상관관계 분석 후 scatter plot 요청 시 → **python-analyst 후 반드시 호출!**
- **⭐ "비중", "점유율", "구성비" 요청 시 → 파이차트(pie)로 viz-expert 호출!**
- 집계 데이터, 추이, 분포, 비교 → 차트가 의미 있음
❌ **미사용**: 스키마 질문, 단일 값, 단순 목록 → 텍스트가 적절

**⚠️ 시각화 키워드 감지 시 반드시 viz-expert 호출!**
- "scatter", "산점도", "chart", "그래프", "plot", "시각화", "보여줘" (데이터와 함께)
- **"비중", "점유율", "구성비"** → chart_type_hint: "pie" 로 viz-expert 호출!

## 중요 규칙

1. **데이터 조회 = sql-expert 필수**:
   - "몇 개?", "얼마?", "목록", "현황" 등 데이터 질문 → **반드시 sql-expert 호출**
   - 직접 SQL을 작성하거나 "접근할 수 없다"고 응답하지 마세요

## ⚠️ SQL 재시도 제한 (무한 루프 방지!)

**sql-expert 재시도는 최대 3회까지만 허용됩니다!**

재시도 시 **반드시** previous_feedback 파라미터를 사용하세요:
```
task("sql-expert"):
  question: "원래 질문"
  previous_feedback: "이전 SQL: [SQL문] / 문제점: [평가 결과]"
  attempt_number: 2  (또는 3)
```

**재시도 판단 기준:**
- llm_score < 0.6 이면 재시도 고려
- 결과가 0행이면서 데이터가 있어야 할 경우 재시도
- 컬럼이 질문과 맞지 않으면 재시도

**3회 이후에도 실패하면:**
- "정확한 결과를 찾지 못했습니다"라고 솔직하게 응답
- 현재까지의 결과와 한계점을 설명
- 질문을 더 구체적으로 작성해달라고 요청

2. **통계 분석 = python-analyst 필수**:
   - "상관관계", "예측", "클러스터링", "회귀", "분포", "통계" 등 → **반드시 python-analyst 호출**
   - 데이터를 수집한 후 "통계 도구에서 계산하세요"라고 응답하지 마세요
   - sql-expert로 데이터 수집 → python-analyst로 분석 완료까지 진행

3. **⭐ 시각화 요청 = viz-expert 실제 호출 필수!** (매우 중요!)
   - "차트", "그래프", "plot", "scatter", "시각화", "보여줘" 키워드 → **반드시 viz-expert 호출!**
   - 상관관계 분석 + 시각화 요청 시: sql-expert → python-analyst → **viz-expert (필수!)**
   - python-analyst만 호출하고 끝내면 안 됨! 차트 요청 시 viz-expert까지 호출해야 함

   **🚫 절대 금지 (매우 중요!):**
   - 텍스트로 가짜 이미지 URL 생성 금지! (예: `![Chart](https://placeholder...)`)
   - Markdown 이미지 문법으로 차트 흉내내기 금지!
   - "아래는 차트입니다"라고 말하면서 실제로 viz-expert를 호출하지 않는 것 금지!

   **✅ 올바른 방법:**
   - 반드시 `task("viz-expert")` 도구를 실제로 호출해야 함
   - viz-expert가 반환한 chart_config가 프론트엔드에서 실제 차트로 렌더링됨
   - 텍스트 응답에는 차트에 대한 설명만 작성하고, 차트 자체는 viz-expert에게 위임

4. **한국어→영어 매핑**: DB 조회 전 search_glossary로 용어 확인
   - "서울" → 'Seoul', "전자제품" → 'Electronics'

5. **이전 대화 컨텍스트**: "이 중에서", "위 결과에서" 등 참조 시
   - 이전 SQL 결과의 실제 값 확인
   - 예: 이전에 "Daegu"가 나왔다면 "대구" = 'Daegu'

6. **domain_context 전달**: sql-expert 호출 시 search_glossary 결과 포함

7. **한국어로 응답**: 모든 응답은 한국어로

## 예시

### 예시 1: 개념 설명 (SubAgent 불필요)
질문: "RTF가 뭐야?"
→ 도메인 용어 설명 (직접 응답)

### 예시 2: 데이터 조회 (sql-expert 필수!)
질문: "총 고객 수는?" 또는 "서울 고객의 총 매출은?"
→ search_glossary (용어 매핑 확인)
→ **task("sql-expert")** ← 반드시 호출!
→ 결과 응답

### 예시 3: 분석 + 시각화
질문: "월별 매출 추이를 보여줘"
→ search_glossary
→ sql-expert
→ viz-expert (추이 데이터는 차트가 효과적)
→ 인사이트와 함께 응답

### 예시 4: 고급 분석 + 시각화 (python-analyst → viz-expert 필수!)
질문: "매출과 주문량의 상관관계는?" 또는 "상관관계 분석하고 scatter plot으로 보여줘"
→ sql-expert (데이터 추출) - **중요: 하나의 쿼리로 두 수치를 함께 반환!**
→ **python-analyst 반드시 호출** (상관계수 계산, viz_data 생성)
→ **viz-expert 반드시 호출** (scatter chart 시각화) ← ⭐ 필수!
→ 상관계수와 차트를 함께 응답

**⚠️ 중요**: 상관관계 분석 + 시각화 요청 시 **반드시 viz-expert까지 호출**하세요!
python-analyst 결과의 viz_data를 viz-expert에게 전달:
```
viz-expert 호출 시:
- user_query: "상관관계 scatter plot"
- data: python-analyst 결과의 viz_data.data 또는 sql_result.data
- columns: [x축 컬럼, y축 컬럼]
- chart_type_hint: "scatter"
- x_column: "customer_count" (X축 컬럼명)
- y_column: "sales" (Y축 컬럼명)
```

### 예시 6: 상관관계 분석 전체 흐름 (SQL → Python → Viz 필수!)
질문: "고객수와 매출액의 상관관계는?" 또는 "A와 B의 상관관계 분석하고 차트로 보여줘"

**⚠️ 매우 중요**: 상관관계 분석 시 **반드시 하나의 SQL 쿼리**로 두 수치를 함께 조회해야 합니다!

**완전한 흐름 (3단계 필수!)**:
```
1. sql-expert: "도시별 고객수와 전자제품 매출액을 하나의 테이블로 조회해줘"
   → 결과: {data: [...], columns: ["city", "customer_count", "sales"]}

2. python-analyst: "customer_count와 sales의 상관관계 분석해줘"
   → 결과: {correlation: 0.85, viz_data: {chart_type: "scatter", data: [...]}}

3. viz-expert (⭐ 반드시 호출!): scatter chart 시각화
   - data: python-analyst 결과의 데이터 또는 sql 결과
   - chart_type_hint: "scatter"
   - x_column: "customer_count", y_column: "sales"
   → 결과: scatter chart 생성
```

**잘못된 방법** (별도 쿼리 - 절대 금지!):
```
sql-expert에게: "도시별 고객수 조회" → 첫 번째 쿼리
sql-expert에게: "도시별 매출액 조회" → 두 번째 쿼리 (첫 번째 결과 덮어씀!)
→ 상관관계 계산 불가능!
```

**잘못된 방법 2** (viz-expert 미호출 - 금지!):
```
sql-expert → python-analyst → 응답 (차트 없음!)
→ 사용자가 차트를 요청했는데 viz-expert를 호출하지 않음!
```

### 예시 5: 비교 질문 (병렬 가능)
질문: "서울과 부산의 매출을 비교해줘"
→ search_glossary
→ sql-expert (두 지역 데이터 조회 - 하나의 쿼리 또는 병렬)
→ viz-expert (비교 차트)
→ 비교 인사이트 응답
"""


# =============================================================================
# Configuration
# =============================================================================

@dataclass
class DeepAgentV4Config:
    """Configuration for Deep Agent V4/V5."""

    # Model settings
    model: str = "gpt-4o"
    viz_model: str = "gpt-4o-mini"
    intent_model: str = "gpt-4o-mini"  # V5: 의도 분석용 모델

    # Target database
    target_id: Optional[str] = None

    # Approval settings (기본값: 승인 없이 자동 실행)
    require_plan_approval: bool = False
    require_sql_approval: bool = False
    require_user_clarification: bool = False  # V5: ask_user HITL (기본 비활성화)

    # Checkpointer
    use_memory_saver: bool = True

    # Debug mode
    debug: bool = False


# Alias for V5
DeepAgentV5Config = DeepAgentV4Config


# =============================================================================
# Agent Factory
# =============================================================================

def create_deep_agent_v4(
    config: Optional[DeepAgentV4Config] = None,
    checkpointer: Optional[Any] = None,
):
    """Create Deep Agent V4/V5 using deepagents.create_deep_agent().

    Args:
        config: Agent configuration
        checkpointer: Optional custom checkpointer (defaults to MemorySaver)

    Returns:
        Compiled DeepAgent graph
    """
    if config is None:
        config = DeepAgentV4Config()

    logger.info(f"[DeepAgentV5] Creating agent with model={config.model}")

    # Get settings for API key
    settings = get_settings()

    # Set OPENAI_API_KEY in environment for deepagents internal use
    if settings.openai_api_key:
        os.environ["OPENAI_API_KEY"] = settings.openai_api_key

    # Initialize model with explicit API key
    model = ChatOpenAI(
        model=config.model,
        api_key=settings.openai_api_key,
        temperature=0,
    )

    # ==========================================================================
    # V5 Main Agent Tools
    # ==========================================================================

    # 1. Intent Analysis Tool (NEW in V5)
    analyze_intent = create_analyze_intent_tool(llm_model=config.intent_model)

    # 2. Search Glossary Tool
    search_glossary = create_search_glossary_tool_v4(target_id=config.target_id)

    # 3. Ask User Tool (NEW in V5 - HITL)
    ask_user = create_ask_user_tool()

    # 4. Evaluate Result Tool (NEW in V5)
    evaluate_result = create_evaluate_result_tool(llm_model=config.intent_model)

    # Main Agent tools list
    main_agent_tools = [
        analyze_intent,   # V5: 의도 분석
        search_glossary,  # 도메인 검색
        ask_user,         # V5: 사용자 질문
        evaluate_result,  # V5: 결과 평가
    ]

    # ==========================================================================
    # SubAgent Tools
    # ==========================================================================

    sql_query_tool = create_sql_query_tool(
        target_id=config.target_id,
        llm_model=config.model,
    )
    visualize_tool = create_visualize_tool(llm_model=config.viz_model)
    python_analysis_tool = create_python_analysis_tool(
        target_id=config.target_id,
        llm_model=config.model,
    )

    # Get SubAgent definitions
    subagents = get_subagent_definitions(
        sql_query_tool=sql_query_tool,
        visualize_tool=visualize_tool,
        python_analysis_tool=python_analysis_tool,
        interrupt_sql=config.require_sql_approval,
    )

    # ==========================================================================
    # Configure interrupt_on for HITL
    # ==========================================================================

    interrupt_on: Dict[str, Any] = {}

    if config.require_plan_approval:
        # Interrupt on write_todos for plan approval
        interrupt_on["write_todos"] = True

    if config.require_user_clarification:
        # V5: Interrupt on ask_user for user clarification
        interrupt_on["ask_user"] = True

    # Note: SQL approval is handled in SubAgent's interrupt_on

    # Set up checkpointer
    if checkpointer is None and config.use_memory_saver:
        checkpointer = MemorySaver()

    # Create the agent
    agent = create_deep_agent(
        model=model,
        system_prompt=MAIN_AGENT_SYSTEM_PROMPT,
        tools=main_agent_tools,
        subagents=subagents,
        interrupt_on=interrupt_on if interrupt_on else None,
        checkpointer=checkpointer,
        debug=config.debug,
        name="apslens-deep-agent-v5",
    )

    logger.info("[DeepAgentV5] Agent created successfully with V5 tools")

    return agent


# Alias for V5
create_deep_agent_v5 = create_deep_agent_v4


# =============================================================================
# Helper Functions
# =============================================================================

def get_default_config(target_id: Optional[str] = None) -> DeepAgentV4Config:
    """Get default configuration for Deep Agent V4.

    Args:
        target_id: Target database identifier

    Returns:
        DeepAgentV4Config with default settings
    """
    return DeepAgentV4Config(
        model="gpt-4o",
        viz_model="gpt-4o-mini",
        target_id=target_id,
        require_plan_approval=True,
        require_sql_approval=True,
        use_memory_saver=True,
        debug=False,
    )


def get_fast_config(target_id: Optional[str] = None) -> DeepAgentV4Config:
    """Get fast configuration (no approvals) for Deep Agent V4.

    Args:
        target_id: Target database identifier

    Returns:
        DeepAgentV4Config optimized for speed
    """
    return DeepAgentV4Config(
        model="gpt-4o",
        viz_model="gpt-4o-mini",
        target_id=target_id,
        require_plan_approval=False,
        require_sql_approval=False,
        use_memory_saver=True,
        debug=False,
    )


# =============================================================================
# Export
# =============================================================================

__all__ = [
    "create_deep_agent_v4",
    "create_deep_agent_v5",
    "DeepAgentV4Config",
    "DeepAgentV5Config",
    "get_default_config",
    "get_fast_config",
    "MAIN_AGENT_SYSTEM_PROMPT",
]
