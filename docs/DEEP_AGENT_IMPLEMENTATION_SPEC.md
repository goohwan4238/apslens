# Deep Agent 구현 스펙

## 개요

기존 ReAct Agent를 LangChain Deep Agents로 전환하여 다음 기능 추가:
- 계획 수립 후 사용자 승인
- 다단계 분석 (복잡한 쿼리 분해)
- 서브에이전트를 통한 전문화
- **확장성을 고려한 아키텍처 설계**

---

## 1. 요구사항

### 1.1 기능 요구사항

| ID | 요구사항 | 우선순위 |
|----|----------|----------|
| FR-01 | 모든 요청에 대해 계획을 먼저 수립하고 표시 | High |
| FR-02 | 사용자가 "실행" 버튼 클릭 시 계획 실행 | High |
| FR-03 | SQL 쿼리 실행 전 사용자 승인 요청 | High |
| FR-04 | 복잡한 분석을 여러 단계로 분해 (계층적 구조) | Medium |
| FR-05 | 각 단계 실행 진행 상황 실시간 스트리밍 표시 | Medium |
| FR-06 | 기존 ReAct 모드와 토글로 선택 가능 | Low |
| FR-07 | 사용자가 계획에 대한 피드백 제공 시 LLM이 계획 재수립 | Medium |
| FR-08 | 승인 대상 도구를 사용자가 설정에서 선택 가능 | Medium |
| FR-09 | 세션 재접속 시 '이어서 진행' vs '새로 시작' 선택지 제공 | Low |
| FR-10 | 질문/분석 패턴을 즐겨찾기로 저장하고 대시보드로 구성 | Low |
| FR-11 | 차트 수정 및 PNG/SVG 다운로드 기능 | Medium |
| FR-12 | 토큰 사용량 세션별 표시 | Low |

### 1.2 비기능 요구사항

| ID | 요구사항 | 기준 |
|----|----------|------|
| NFR-01 | Python 버전 | 3.11+ |
| NFR-02 | 응답 시간 | 계획 생성 < 5초 (초과 시 중간 상태 표시) |
| NFR-03 | 스트리밍 지연 | < 100ms |
| NFR-04 | 대용량 결과 처리 | 자동 제한 (최대 N건 반환, 사용자에게 알림) |
| NFR-05 | 동시성 | 각 사용자마다 독립 에이전트 인스턴스 |
| NFR-06 | 응답 언어 | 한국어 전용 |
| NFR-07 | 모니터링 | LangSmith 통합 |

### 1.3 확장성 요구사항

| ID | 요구사항 | 설명 |
|----|----------|------|
| EX-01 | 다양한 데이터 소스 지원 | Trino, Iceberg 등 다양한 데이터 플랫폼 지원 가능하도록 추상화 |
| EX-02 | LLM 추상화 | OpenAI 외 Claude, Gemini 등 향후 확장 가능하도록 설계 |
| EX-03 | 서브에이전트 확장 | 새로운 서브에이전트 추가가 용이한 구조 |
| EX-04 | SQL Dialect 처리 | 데이터 소스별 dialect를 프롬프트 주입으로 동적 처리 |

---

## 2. 아키텍처

### 2.1 현재 구조 (ReAct Agent)

```
User Query
    ↓
ReActSQLAgent (create_react_agent)
    ↓
Tools: search_glossary → sql_query → visualize
    ↓
즉시 실행 (승인 없음)
    ↓
Result
```

### 2.2 목표 구조 (Deep Agent)

```
User Query
    ↓
DeepSQLAgent (create_deep_agent)
    ↓
write_todos (계획 수립)
    ↓
[UI: 계획 표시 + 피드백/승인]
    ↓ (사용자 승인 또는 피드백 → 재계획)
search_glossary (메인 에이전트)
    ↓
task("sql-expert") → sql_query
    ↓
[UI: SQL 승인 요청 (Monaco Editor)] ← interrupt_on
    ↓ (사용자 승인/수정/거부)
    ↓ (거부 시 → 대안 제시)
task("viz-expert") → visualize
    ↓
[UI: 차트 타입 옵션 제시]
    ↓
Final Result (수정/다운로드 가능)
```

### 2.3 컴포넌트 다이어그램

```
┌─────────────────────────────────────────────────────────────┐
│                         Frontend                             │
├─────────────────────────────────────────────────────────────┤
│  ChatView.vue                                                │
│    ├── ChatInput.vue                                         │
│    ├── ChatMessage.vue                                       │
│    ├── ApprovalDialog.vue (NEW)                              │
│    │     ├── PlanApproval (계획 승인 + 피드백 입력)           │
│    │     └── ToolApproval (도구 실행 승인)                    │
│    │           └── MonacoEditor (SQL 편집)                   │
│    │                 └── SchemaPanel (스키마 트리 + 자동완성) │
│    ├── DeepAgentProgress.vue (NEW)                           │
│    │     └── 체크리스트 형태 진행 상황 표시                   │
│    ├── ChartViewer.vue (ENHANCED)                            │
│    │     └── 차트 수정 + 다운로드 기능                        │
│    ├── SessionRecoveryDialog.vue (NEW)                       │
│    │     └── 이어서 진행 / 새로 시작 선택                     │
│    ├── FavoritesPanel.vue (NEW)                              │
│    │     └── 즐겨찾기 + 대시보드                              │
│    └── SettingsPanel.vue (ENHANCED)                          │
│          └── 승인 대상 도구 설정                              │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼ SSE Stream
┌─────────────────────────────────────────────────────────────┐
│                         Backend API                          │
├─────────────────────────────────────────────────────────────┤
│  /api/chat (POST)                                            │
│    └── Deep Agent 또는 ReAct Agent 선택                      │
│  /api/chat/approve (POST) (NEW)                              │
│    └── 중단된 에이전트 재개                                   │
│  /api/chat/feedback (POST) (NEW)                             │
│    └── 사용자 피드백으로 계획 재수립                          │
│  /api/sessions (GET/POST) (NEW)                              │
│    └── 세션 저장/복구                                         │
│  /api/favorites (CRUD) (NEW)                                 │
│    └── 즐겨찾기 관리                                          │
│  /api/settings/approval (GET/PUT) (NEW)                      │
│    └── 승인 대상 도구 설정                                    │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│                      Deep Agent Layer                        │
├─────────────────────────────────────────────────────────────┤
│  DeepSQLAgent                                                │
│    ├── Main Agent                                            │
│    │     └── Tools: search_glossary, write_todos, task       │
│    ├── Subagent: sql-expert                                  │
│    │     └── Tools: sql_query                                │
│    │     └── Dialect: 데이터소스별 프롬프트 주입              │
│    └── Subagent: viz-expert                                  │
│          └── Tools: visualize                                │
│          └── 차트 타입 대안 제시                              │
│                                                              │
│  Abstractions (확장성)                                        │
│    ├── LLMProvider (OpenAI, Claude, Gemini...)               │
│    ├── DataSourceAdapter (PostgreSQL, Trino, Iceberg...)    │
│    └── SubagentRegistry (동적 서브에이전트 등록)              │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│                       Monitoring                             │
├─────────────────────────────────────────────────────────────┤
│  LangSmith Integration                                       │
│    ├── 트레이싱 (모든 LLM/도구 호출 추적)                     │
│    ├── 디버깅 (문제 발생 지점 시각화)                         │
│    ├── 성능 모니터링 (지연 시간, 토큰 사용량)                 │
│    └── 비용 추적 (API 비용 계산)                              │
│                                                              │
│  Logging (설정으로 간소화 가능)                               │
│    ├── 상세 로깅: 모든 도구 호출, LLM 응답, 사용자 결정       │
│    ├── 성능 메트릭: 응답 시간, 처리량                         │
│    └── 비용 추적: 토큰 사용량, API 호출 횟수                  │
└─────────────────────────────────────────────────────────────┘
```

---

## 3. 상세 설계

### 3.1 Backend: Deep Agent 모듈

#### 3.1.1 파일 구조

```
backend/app/agents/
├── react/                    # 기존 ReAct Agent (유지)
│   ├── agent.py
│   ├── prompts.py
│   └── tools/
├── deep/                     # NEW: Deep Agent
│   ├── __init__.py
│   ├── agent.py              # DeepSQLAgent 정의
│   ├── config.py             # 설정 (interrupt_on 등)
│   ├── prompts.py            # 프롬프트 템플릿
│   └── handlers/             # NEW: 이벤트 핸들러
│       ├── approval.py       # 승인 처리
│       ├── feedback.py       # 피드백 처리
│       └── recovery.py       # 세션 복구
├── abstractions/             # NEW: 추상화 레이어
│   ├── llm_provider.py       # LLM 추상화
│   ├── datasource.py         # 데이터소스 추상화
│   └── subagent_registry.py  # 서브에이전트 레지스트리
└── dialects/                 # NEW: SQL Dialect 템플릿
    ├── postgresql.py
    ├── trino.py
    └── iceberg.py
```

#### 3.1.2 LLM 추상화 레이어

```python
"""backend/app/agents/abstractions/llm_provider.py"""

from abc import ABC, abstractmethod
from typing import Any, Dict, Optional
from langchain.chat_models import init_chat_model

class LLMProvider(ABC):
    """LLM 제공자 추상화 (향후 확장 대비)"""

    @abstractmethod
    def get_model(self, model_name: str, **kwargs) -> Any:
        pass

    @abstractmethod
    def get_available_models(self) -> list[str]:
        pass


class OpenAIProvider(LLMProvider):
    """OpenAI LLM 제공자"""

    def __init__(self, api_key: str):
        self.api_key = api_key

    def get_model(self, model_name: str, **kwargs):
        return init_chat_model(
            f"openai:{model_name}",
            api_key=self.api_key,
            **kwargs
        )

    def get_available_models(self) -> list[str]:
        return ["gpt-4o", "gpt-4o-mini"]


# 향후 확장 예시
# class ClaudeProvider(LLMProvider):
#     def get_model(self, model_name: str, **kwargs):
#         return init_chat_model(f"anthropic:{model_name}", ...)
```

#### 3.1.3 데이터소스 추상화 레이어

```python
"""backend/app/agents/abstractions/datasource.py"""

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

class DataSourceAdapter(ABC):
    """데이터소스 추상화 (Trino, Iceberg 등 확장 대비)"""

    @abstractmethod
    def get_dialect_info(self) -> Dict[str, Any]:
        """SQL dialect 정보 반환 (프롬프트 주입용)"""
        pass

    @abstractmethod
    def get_schema(self) -> Dict[str, Any]:
        """스키마 정보 반환"""
        pass

    @abstractmethod
    def execute_query(self, sql: str) -> Any:
        """쿼리 실행"""
        pass

    @abstractmethod
    def validate_sql(self, sql: str) -> tuple[bool, Optional[str]]:
        """SQL 문법 검증 (성공 여부, 오류 메시지)"""
        pass


class PostgreSQLAdapter(DataSourceAdapter):
    """PostgreSQL 어댑터"""

    def get_dialect_info(self) -> Dict[str, Any]:
        return {
            "name": "PostgreSQL",
            "version": "15+",
            "features": ["CTE", "Window Functions", "JSON"],
            "examples": [
                "SELECT * FROM table WHERE date >= CURRENT_DATE - INTERVAL '7 days'",
                "SELECT json_agg(row_to_json(t)) FROM table t",
            ]
        }

    def validate_sql(self, sql: str) -> tuple[bool, Optional[str]]:
        """SQL 문법 검증"""
        # 위험한 키워드 체크
        dangerous_keywords = ["DROP", "DELETE", "TRUNCATE", "ALTER", "CREATE"]
        sql_upper = sql.upper()
        for keyword in dangerous_keywords:
            if keyword in sql_upper:
                return False, f"위험한 SQL 키워드 '{keyword}'가 포함되어 있습니다."

        # TODO: 실제 문법 검증 (EXPLAIN 등)
        return True, None


class TrinoAdapter(DataSourceAdapter):
    """Trino 어댑터 (향후 구현)"""

    def get_dialect_info(self) -> Dict[str, Any]:
        return {
            "name": "Trino",
            "version": "latest",
            "features": ["Distributed Query", "Federation"],
            "examples": [
                "SELECT * FROM catalog.schema.table",
                "SELECT date_trunc('day', timestamp_column) as day",
            ]
        }
```

#### 3.1.4 서브에이전트 레지스트리

```python
"""backend/app/agents/abstractions/subagent_registry.py"""

from typing import Dict, Any, List, Optional
from dataclasses import dataclass

@dataclass
class SubagentDefinition:
    """서브에이전트 정의"""
    name: str
    description: str
    system_prompt: str
    tools: List[Any]
    enabled: bool = True


class SubagentRegistry:
    """서브에이전트 레지스트리 (확장 가능한 구조)"""

    def __init__(self):
        self._subagents: Dict[str, SubagentDefinition] = {}

    def register(self, subagent: SubagentDefinition):
        """서브에이전트 등록"""
        self._subagents[subagent.name] = subagent

    def get(self, name: str) -> Optional[SubagentDefinition]:
        """서브에이전트 조회"""
        return self._subagents.get(name)

    def get_all_enabled(self) -> List[SubagentDefinition]:
        """활성화된 서브에이전트 목록"""
        return [s for s in self._subagents.values() if s.enabled]

    def to_deep_agent_format(self) -> List[Dict[str, Any]]:
        """Deep Agent 형식으로 변환"""
        return [
            {
                "name": s.name,
                "description": s.description,
                "system_prompt": s.system_prompt,
                "tools": s.tools,
            }
            for s in self.get_all_enabled()
        ]
```

#### 3.1.5 Deep Agent 메인 모듈

```python
"""backend/app/agents/deep/agent.py

Deep Agent for SQL Analysis.
Deep Agents: https://docs.langchain.com/oss/python/deepagents/overview
"""

import logging
from typing import Optional, List, Dict, Any

from deepagents import create_deep_agent

from app.config import get_settings
from app.agents.react.tools import SearchGlossaryTool, SQLQueryTool, VisualizeTool
from app.agents.abstractions.llm_provider import OpenAIProvider
from app.agents.abstractions.datasource import PostgreSQLAdapter, DataSourceAdapter
from app.agents.abstractions.subagent_registry import SubagentRegistry, SubagentDefinition
from app.agents.deep.prompts import (
    MAIN_AGENT_PROMPT,
    SQL_EXPERT_PROMPT,
    VIZ_EXPERT_PROMPT,
)

logger = logging.getLogger(__name__)


def create_sql_expert_subagent(
    datasource: DataSourceAdapter,
    sql_tool: Any,
) -> SubagentDefinition:
    """SQL Expert 서브에이전트 생성"""
    dialect_info = datasource.get_dialect_info()

    # Dialect 정보를 프롬프트에 주입
    prompt = SQL_EXPERT_PROMPT.format(
        dialect_name=dialect_info["name"],
        dialect_features=", ".join(dialect_info["features"]),
        dialect_examples="\n".join(dialect_info["examples"]),
    )

    return SubagentDefinition(
        name="sql-expert",
        description="SQL 쿼리 생성 및 실행 전문가. 도메인 컨텍스트를 기반으로 정확한 SQL을 생성합니다.",
        system_prompt=prompt,
        tools=[sql_tool],
    )


def create_viz_expert_subagent(viz_tool: Any) -> SubagentDefinition:
    """Viz Expert 서브에이전트 생성"""
    return SubagentDefinition(
        name="viz-expert",
        description="데이터 시각화 전문가. 데이터 특성에 맞는 차트를 생성합니다.",
        system_prompt=VIZ_EXPERT_PROMPT,
        tools=[viz_tool],
    )


def get_interrupt_config(user_settings: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """사용자 설정 기반 interrupt 설정 생성"""
    # 기본 설정
    default_config = {
        "sql_query": {
            "allowed_decisions": ["approve", "edit", "reject"],
            "message": "SQL 쿼리를 실행하시겠습니까?",
        },
    }

    # 사용자 설정이 있으면 병합
    if user_settings and "approval_tools" in user_settings:
        # 사용자가 선택한 도구만 interrupt_on에 포함
        enabled_tools = user_settings["approval_tools"]
        return {k: v for k, v in default_config.items() if k in enabled_tools}

    return default_config


def create_sql_deep_agent(
    session_id: str,
    target_id: Optional[str] = None,
    model: str = "gpt-4o",
    require_approval: bool = True,
    user_settings: Optional[Dict[str, Any]] = None,
    datasource: Optional[DataSourceAdapter] = None,
):
    """Create Deep Agent for SQL Analysis.

    Args:
        session_id: Session identifier
        target_id: Target database identifier
        model: LLM model name (e.g., "gpt-4o", "gpt-4o-mini")
        require_approval: Whether to require user approval for SQL execution
        user_settings: User-specific settings (approval tools, etc.)
        datasource: Data source adapter (PostgreSQL, Trino, etc.)

    Returns:
        Compiled LangGraph agent
    """
    settings = get_settings()

    # LLM 추상화
    llm_provider = OpenAIProvider(api_key=settings.openai_api_key)
    llm = llm_provider.get_model(model, temperature=0)

    # 데이터소스 추상화 (기본: PostgreSQL)
    if datasource is None:
        datasource = PostgreSQLAdapter()

    # 기존 도구 인스턴스 생성
    glossary_tool = SearchGlossaryTool(target_id).as_langchain_tool()
    sql_tool = SQLQueryTool(target_id, datasource=datasource).as_langchain_tool()
    viz_tool = VisualizeTool().as_langchain_tool()

    # 서브에이전트 레지스트리
    registry = SubagentRegistry()
    registry.register(create_sql_expert_subagent(datasource, sql_tool))
    registry.register(create_viz_expert_subagent(viz_tool))

    # Interrupt 설정 (사용자 설정 기반)
    interrupt_config = get_interrupt_config(user_settings) if require_approval else {}

    # Deep Agent 생성
    agent = create_deep_agent(
        model=llm,
        system_prompt=MAIN_AGENT_PROMPT,
        tools=[glossary_tool],  # 메인 에이전트 도구
        subagents=registry.to_deep_agent_format(),  # 서브에이전트
        interrupt_on=interrupt_config,
    )

    return agent
```

#### 3.1.6 프롬프트 템플릿

```python
"""backend/app/agents/deep/prompts.py"""

MAIN_AGENT_PROMPT = """당신은 SQL 분석 에이전트입니다.

## 작업 흐름 (반드시 순서대로)
1. **계획 수립**: write_todos로 분석 계획을 작성합니다 (계층적 구조 가능)
2. **용어 검색**: search_glossary로 도메인 용어를 검색합니다
3. **SQL 생성**: sql-expert 서브에이전트를 호출합니다
4. **시각화**: viz-expert 서브에이전트를 호출합니다
5. **결과 정리**: 분석 결과를 요약합니다

## 계획 수립 예시
복잡한 질문 "RTF 90% 이하인 Demand 찾아서 Short 원인 분석"의 경우:
- [ ] 1. 용어 검색
  - [ ] 1.1 RTF, Short 용어 검색
- [ ] 2. 데이터 조회
  - [ ] 2.1 RTF 90% 미만 Demand 조회
  - [ ] 2.2 해당 Demand의 Short 사유 조회
- [ ] 3. 시각화
  - [ ] 3.1 Short 사유별 분포 시각화

## 오류 처리
- 서브에이전트가 실패하면 직접 문제 해결을 시도합니다
- 해결이 어려우면 사용자에게 추가 정보를 요청합니다
- SQL 거부 시 대안적인 접근 방법을 제안합니다

## 자동 재시도
- 예상치 못한 상황 발생 시 (테이블 없음, 데이터 많음 등) 다른 접근법으로 자동 재시도합니다
- 최대 3회 재시도 후 사용자에게 상황을 보고합니다

## 규칙
- 항상 계획을 먼저 수립하세요 (write_todos)
- 각 단계 완료 후 계획을 업데이트하세요 (체크 표시)
- 한국어로 응답하세요
- 이모지는 사용하지 마세요
- 사용자에게 친절하게 설명하세요"""


SQL_EXPERT_PROMPT = """당신은 SQL 쿼리 전문가입니다.

## 데이터베이스 정보
- Dialect: {dialect_name}
- 지원 기능: {dialect_features}

## SQL 예시
{dialect_examples}

## 역할
- 도메인 컨텍스트를 분석하여 정확한 SQL 쿼리 생성
- 테이블 관계 및 컬럼 의미 파악
- 효율적인 쿼리 작성

## 대용량 데이터 처리
- 결과가 10만 행 이상 예상되면 LIMIT을 사용하세요
- 집계 쿼리를 우선 고려하세요

## 규칙
- 항상 쿼리 실행 전 로직을 설명하세요
- 집계, 필터링, 정렬 조건을 명확히 하세요
- 한국어로 설명하세요"""


VIZ_EXPERT_PROMPT = """당신은 데이터 시각화 전문가입니다.

## 역할
- 데이터 특성 분석 (시계열, 범주형, 수치형)
- 적합한 차트 타입 선택
- 시각화 설정 최적화

## 차트 선택 기준
- 시계열 데이터 → Line, Area
- 범주 비교 → Bar, Horizontal Bar
- 부분-전체 관계 → Pie, Donut (10개 미만 카테고리)
- 분포 분석 → Histogram, Box Plot

## 대안 제시
- 카테고리가 많으면 (10개 이상) 여러 차트 타입 옵션을 제시하세요
- 예: "100개 카테고리가 있습니다. 다음 옵션 중 선택해주세요: 1) Top 10 Bar 차트, 2) Treemap, 3) 그룹별 집계"

## 규칙
- 데이터 특성에 맞지 않는 차트는 경고와 함께 대안을 제시하세요
- 한국어로 설명하세요"""
```

#### 3.1.7 설정 모듈

```python
"""backend/app/agents/deep/config.py"""

from typing import Dict, Any
from pydantic import BaseModel
from enum import Enum


class ApprovalDecision(str, Enum):
    APPROVE = "approve"
    EDIT = "edit"
    REJECT = "reject"


class ModelConfig(BaseModel):
    """모델별 설정"""
    temperature: float = 0
    max_tokens: int = 4096


# 모델별 설정
MODEL_CONFIGS: Dict[str, ModelConfig] = {
    "gpt-4o": ModelConfig(temperature=0, max_tokens=4096),
    "gpt-4o-mini": ModelConfig(temperature=0, max_tokens=2048),
}

# 기본 설정
DEFAULT_MODEL = "gpt-4o"
DEFAULT_REQUIRE_APPROVAL = True

# 자동 재시도 설정
MAX_RETRY_ATTEMPTS = 3
RETRY_DELAY_SECONDS = 1

# 대용량 결과 제한
MAX_RESULT_ROWS = 10000

# 세션 복구 타임아웃 (분)
SESSION_RECOVERY_TIMEOUT_MINUTES = 30

# 승인 자동화 설정
class ApprovalAutomation(BaseModel):
    """승인 자동화 설정"""
    session_memory: bool = True  # 세션 내 비슷한 쿼리 자동 승인
    whitelist_enabled: bool = True  # 화이트리스트 패턴 저장
    whitelist_patterns: list[str] = []  # 저장된 쿼리 패턴

# LangSmith 설정
class LangSmithConfig(BaseModel):
    """LangSmith 모니터링 설정"""
    enabled: bool = True
    project_name: str = "aps-lens-deep-agent"
    tracing_v2: bool = True
```

---

### 3.2 Backend: API 수정

#### 3.2.1 승인 핸들러

```python
"""backend/app/agents/deep/handlers/approval.py"""

from typing import Optional, Dict, Any
from app.agents.abstractions.datasource import DataSourceAdapter


class ApprovalHandler:
    """승인 처리 핸들러"""

    def __init__(self, datasource: DataSourceAdapter):
        self.datasource = datasource
        self.session_approved_patterns: list[str] = []  # 세션 내 승인된 패턴

    def validate_edited_sql(self, sql: str) -> tuple[bool, Optional[str]]:
        """수정된 SQL 검증 (검증 + 거부 방식)"""
        return self.datasource.validate_sql(sql)

    def check_session_pattern(self, sql: str) -> bool:
        """세션 내 비슷한 패턴이 이미 승인되었는지 확인"""
        # 간단한 패턴 매칭 (향후 개선 가능)
        sql_normalized = self._normalize_sql(sql)
        for pattern in self.session_approved_patterns:
            if self._is_similar_pattern(sql_normalized, pattern):
                return True
        return False

    def add_approved_pattern(self, sql: str):
        """승인된 패턴 추가"""
        self.session_approved_patterns.append(self._normalize_sql(sql))

    def _normalize_sql(self, sql: str) -> str:
        """SQL 정규화 (리터럴 값 제거 등)"""
        # TODO: 더 정교한 정규화
        import re
        # 문자열 리터럴 제거
        normalized = re.sub(r"'[^']*'", "'?'", sql)
        # 숫자 리터럴 제거
        normalized = re.sub(r"\b\d+\b", "?", normalized)
        return normalized.lower().strip()

    def _is_similar_pattern(self, sql1: str, sql2: str) -> bool:
        """두 SQL이 비슷한 패턴인지 확인"""
        return sql1 == sql2
```

#### 3.2.2 세션 복구 핸들러

```python
"""backend/app/agents/deep/handlers/recovery.py"""

from typing import Optional, Dict, Any
from datetime import datetime, timedelta
from app.agents.deep.config import SESSION_RECOVERY_TIMEOUT_MINUTES


class SessionRecoveryHandler:
    """세션 복구 핸들러"""

    def __init__(self, session_store: Any):
        self.session_store = session_store

    async def check_recoverable_session(
        self,
        session_id: str,
    ) -> Optional[Dict[str, Any]]:
        """복구 가능한 세션 확인"""
        session = await self.session_store.get(session_id)
        if not session:
            return None

        # 타임아웃 체크
        last_activity = session.get("last_activity")
        if last_activity:
            timeout = timedelta(minutes=SESSION_RECOVERY_TIMEOUT_MINUTES)
            if datetime.now() - last_activity > timeout:
                return None

        # 대기 중인 승인이 있는지 확인
        if session.get("pending_approval"):
            return {
                "session_id": session_id,
                "state": session.get("state"),
                "pending_approval": session.get("pending_approval"),
                "last_message": session.get("last_message"),
            }

        return None

    async def get_recovery_options(
        self,
        session_id: str,
    ) -> Dict[str, Any]:
        """복구 옵션 반환"""
        recoverable = await self.check_recoverable_session(session_id)

        if recoverable:
            return {
                "can_resume": True,
                "options": ["continue", "restart"],
                "pending_state": recoverable.get("pending_approval"),
            }
        else:
            return {
                "can_resume": False,
                "options": ["restart"],
            }
```

#### 3.2.3 API 엔드포인트

```python
"""backend/app/api/chat.py 수정사항"""

from app.agents.deep import create_sql_deep_agent
from app.agents.deep.handlers.approval import ApprovalHandler
from app.agents.deep.handlers.recovery import SessionRecoveryHandler
from langgraph.types import Command


class ChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = None
    stream: bool = True
    model: Optional[str] = None
    target_id: Optional[str] = None
    use_react: bool = False
    use_deep_agent: bool = True  # Deep Agent 사용 여부 (기본값: True)


class ApprovalRequest(BaseModel):
    session_id: str
    decision: str  # "approve", "edit", "reject"
    edited_content: Optional[str] = None


class FeedbackRequest(BaseModel):
    session_id: str
    feedback: str  # 사용자 피드백 (계획 재수립용)


class SessionRecoveryRequest(BaseModel):
    session_id: str
    choice: str  # "continue" or "restart"


@router.post("/chat")
async def chat(request: ChatRequest):
    session_id = request.session_id or str(uuid.uuid4())

    # Deep Agent vs ReAct Agent 선택
    if request.use_deep_agent:
        return await handle_deep_agent_chat(request, session_id)
    elif request.use_react:
        return await handle_react_agent_chat(request, session_id)
    else:
        return await handle_langgraph_chat(request, session_id)


@router.post("/chat/approve")
async def approve_chat(request: ApprovalRequest):
    """Resume interrupted Deep Agent with user decision."""
    approval_handler = ApprovalHandler(datasource=get_datasource())

    # 수정된 SQL 검증 (decision이 edit인 경우)
    if request.decision == "edit" and request.edited_content:
        is_valid, error_msg = approval_handler.validate_edited_sql(request.edited_content)
        if not is_valid:
            return JSONResponse(
                status_code=400,
                content={"error": error_msg, "type": "validation_error"}
            )

    # 에이전트 재개
    config = {"configurable": {"thread_id": request.session_id}}
    agent = create_sql_deep_agent(session_id=request.session_id)

    resume_data = {"decision": request.decision}
    if request.decision == "edit" and request.edited_content:
        resume_data["edited_content"] = request.edited_content
        approval_handler.add_approved_pattern(request.edited_content)

    async def stream_generator():
        try:
            async for event in agent.astream(
                Command(resume=resume_data),
                config,
                stream_mode="updates"
            ):
                yield format_sse_event(event)
        except Exception as e:
            logger.error(f"Error resuming agent: {e}")
            yield f"data: {json.dumps({'type': 'error', 'error': str(e)})}\n\n"

    return StreamingResponse(
        stream_generator(),
        media_type="text/event-stream"
    )


@router.post("/chat/feedback")
async def feedback_chat(request: FeedbackRequest):
    """사용자 피드백으로 계획 재수립"""
    config = {"configurable": {"thread_id": request.session_id}}
    agent = create_sql_deep_agent(session_id=request.session_id)

    async def stream_generator():
        try:
            # 피드백을 포함하여 재계획 요청
            async for event in agent.astream(
                Command(resume={
                    "action": "replan",
                    "feedback": request.feedback,
                }),
                config,
                stream_mode="updates"
            ):
                yield format_sse_event(event)
        except Exception as e:
            logger.error(f"Error processing feedback: {e}")
            yield f"data: {json.dumps({'type': 'error', 'error': str(e)})}\n\n"

    return StreamingResponse(
        stream_generator(),
        media_type="text/event-stream"
    )


@router.get("/sessions/{session_id}/recovery")
async def check_session_recovery(session_id: str):
    """세션 복구 가능 여부 확인"""
    recovery_handler = SessionRecoveryHandler(session_store=get_session_store())
    options = await recovery_handler.get_recovery_options(session_id)
    return options


@router.post("/sessions/{session_id}/recovery")
async def recover_session(session_id: str, request: SessionRecoveryRequest):
    """세션 복구 처리"""
    if request.choice == "continue":
        # 기존 세션 상태로 복구
        return await resume_session(session_id)
    else:
        # 새로운 세션 시작
        await clear_session(session_id)
        return {"status": "restarted"}


def format_sse_event(event: Dict[str, Any]) -> str:
    """Convert LangGraph event to SSE format."""
    # Interrupt 이벤트 처리
    if "__interrupt__" in event:
        interrupt_data = event["__interrupt__"]
        return f"data: {json.dumps({
            'type': 'approval_request',
            'tool': interrupt_data.get('tool'),
            'message': interrupt_data.get('message'),
            'allowed_decisions': interrupt_data.get('allowed_decisions', ['approve', 'reject']),
            'details': interrupt_data.get('details'),
        }, ensure_ascii=False)}\n\n"

    # 거부 시 대안 제시 이벤트
    if event.get("type") == "alternative_suggestion":
        return f"data: {json.dumps({
            'type': 'alternative_suggestion',
            'suggestions': event.get('suggestions', []),
            'reason': event.get('reason'),
        }, ensure_ascii=False)}\n\n"

    # 차트 옵션 제시 이벤트
    if event.get("type") == "chart_options":
        return f"data: {json.dumps({
            'type': 'chart_options',
            'options': event.get('options', []),
            'recommendation': event.get('recommendation'),
        }, ensure_ascii=False)}\n\n"

    # 일반 이벤트
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
```

---

### 3.3 Frontend: 상태 관리

#### 3.3.1 `frontend/src/stores/chat.ts` 수정사항

```typescript
// 승인 요청 데이터
interface ApprovalRequest {
  tool: string
  message: string
  allowedDecisions: ('approve' | 'edit' | 'reject')[]
  details?: {
    sql?: string
    explanation?: string
  }
}

// 세션 복구 옵션
interface SessionRecoveryOptions {
  canResume: boolean
  options: ('continue' | 'restart')[]
  pendingState?: any
}

// 차트 옵션
interface ChartOption {
  type: string
  description: string
  preview?: string
}

// Deep Agent 설정
interface DeepAgentConfig {
  enabled: boolean
  requireApproval: boolean
  approvalTools: string[]  // 승인이 필요한 도구 목록
}

// 추가 상태
const useDeepAgent = ref(true)
const currentApprovalRequest = ref<ApprovalRequest | null>(null)
const showApprovalDialog = ref(false)
const isAwaitingApproval = ref(false)
const sessionRecoveryOptions = ref<SessionRecoveryOptions | null>(null)
const showRecoveryDialog = ref(false)
const chartOptions = ref<ChartOption[]>([])
const showChartOptionsDialog = ref(false)
const tokenUsage = ref<{ input: number; output: number }>({ input: 0, output: 0 })

// 승인 대기 중 입력 차단
const isInputBlocked = computed(() => isAwaitingApproval.value)

// 세션 복구 체크
const checkSessionRecovery = async (sessionId: string) => {
  try {
    const response = await fetch(`/api/sessions/${sessionId}/recovery`)
    const data = await response.json()

    if (data.canResume) {
      sessionRecoveryOptions.value = data
      showRecoveryDialog.value = true
    }
  } catch (e) {
    console.error('Failed to check session recovery:', e)
  }
}

// 세션 복구 선택 처리
const handleRecoveryChoice = async (choice: 'continue' | 'restart') => {
  showRecoveryDialog.value = false

  const response = await fetch(`/api/sessions/${sessionId.value}/recovery`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ choice })
  })

  if (choice === 'continue') {
    // 기존 상태로 복구
    await handleSSEStream(response)
  } else {
    // 새로운 세션 시작
    messages.value = []
    sessionRecoveryOptions.value = null
  }
}

// 피드백으로 계획 재수립
const handlePlanFeedback = async (feedback: string) => {
  isProcessing.value = true

  const response = await fetch('/api/chat/feedback', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      session_id: sessionId.value,
      feedback
    })
  })

  await handleSSEStream(response)
}

// 차트 옵션 선택 처리
const handleChartOptionSelect = async (optionType: string) => {
  showChartOptionsDialog.value = false

  // 선택된 차트 타입으로 재생성 요청
  const response = await fetch('/api/chat/approve', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      session_id: sessionId.value,
      decision: 'approve',
      edited_content: JSON.stringify({ chart_type: optionType })
    })
  })

  await handleSSEStream(response)
}

// SSE 이벤트 핸들러 확장
const handleDeepAgentEvent = (event: any) => {
  switch (event.type) {
    case 'approval_request':
      currentApprovalRequest.value = {
        tool: event.tool,
        message: event.message,
        allowedDecisions: event.allowed_decisions || ['approve', 'reject'],
        details: event.details,
      }
      showApprovalDialog.value = true
      isAwaitingApproval.value = true
      isProcessing.value = false
      break

    case 'alternative_suggestion':
      // SQL 거부 시 대안 제시
      messages.value.push({
        type: 'assistant',
        content: `거부하신 쿼리에 대한 대안을 제안합니다:\n${event.suggestions.map((s, i) => `${i + 1}. ${s}`).join('\n')}`,
        timestamp: new Date(),
        suggestions: event.suggestions,
      })
      isProcessing.value = false
      break

    case 'chart_options':
      // 차트 옵션 제시
      chartOptions.value = event.options
      showChartOptionsDialog.value = true
      break

    case 'token_usage':
      // 토큰 사용량 업데이트
      tokenUsage.value = {
        input: tokenUsage.value.input + (event.input || 0),
        output: tokenUsage.value.output + (event.output || 0),
      }
      break

    case 'step_update':
      // 진행 상황 업데이트 (체크리스트)
      // ... 기존 로직
      break

    case 'complete':
      // 완료 처리
      messages.value.push({
        type: 'assistant',
        content: event.content,
        timestamp: new Date(),
        result: event.result,
        visualization: event.visualization,
      })
      isProcessing.value = false
      break

    case 'error':
      console.error('Deep agent error:', event.error)
      isProcessing.value = false
      break
  }
}
```

---

### 3.4 Frontend: 승인 다이얼로그 (Monaco Editor 통합)

#### 3.4.1 `frontend/src/components/ApprovalDialog.vue`

```vue
<script setup lang="ts">
import { computed, ref, onMounted } from 'vue'
import MonacoEditor from 'monaco-editor-vue3'

interface ApprovalRequest {
  tool: string
  message: string
  allowedDecisions: ('approve' | 'edit' | 'reject')[]
  details?: {
    sql?: string
    explanation?: string
  }
}

interface SchemaInfo {
  tables: Array<{
    name: string
    columns: Array<{ name: string; type: string }>
  }>
}

const props = defineProps<{
  request: ApprovalRequest
  show: boolean
  schema?: SchemaInfo
}>()

const emit = defineEmits<{
  decide: [decision: 'approve' | 'edit' | 'reject', editedContent?: string]
  close: []
  feedback: [feedback: string]
}>()

const isEditing = ref(false)
const editedSql = ref('')
const feedbackText = ref('')
const showFeedbackInput = ref(false)
const validationError = ref<string | null>(null)

const toolLabel = computed(() => {
  const labels: Record<string, string> = {
    sql_query: 'SQL 쿼리 실행',
    visualize: '차트 생성',
  }
  return labels[props.request.tool] || props.request.tool
})

const canEdit = computed(() =>
  props.request.allowedDecisions.includes('edit') && props.request.details?.sql
)

// Monaco Editor 옵션
const editorOptions = {
  theme: 'vs-dark',
  language: 'sql',
  minimap: { enabled: false },
  automaticLayout: true,
  fontSize: 13,
  lineNumbers: 'on',
  scrollBeyondLastLine: false,
  wordWrap: 'on',
}

const startEdit = () => {
  editedSql.value = props.request.details?.sql || ''
  isEditing.value = true
  validationError.value = null
}

const cancelEdit = () => {
  isEditing.value = false
  editedSql.value = ''
  validationError.value = null
}

const handleDecision = (decision: 'approve' | 'edit' | 'reject') => {
  if (decision === 'edit' && isEditing.value) {
    emit('decide', 'edit', editedSql.value)
  } else {
    emit('decide', decision)
  }
}

const submitFeedback = () => {
  if (feedbackText.value.trim()) {
    emit('feedback', feedbackText.value)
    feedbackText.value = ''
    showFeedbackInput.value = false
  }
}
</script>

<template>
  <Teleport to="body">
    <div v-if="show" class="approval-overlay">
      <div class="approval-dialog">
        <!-- Header -->
        <div class="dialog-header">
          <h3>{{ toolLabel }} 승인 요청</h3>
          <button @click="emit('close')" class="close-btn">×</button>
        </div>

        <!-- Content -->
        <div class="dialog-content">
          <p class="message">{{ request.message }}</p>

          <!-- SQL 표시/편집 영역 -->
          <div v-if="request.details?.sql" class="sql-container">
            <div class="editor-header">
              <span class="label">SQL 쿼리</span>
              <button
                v-if="canEdit && !isEditing"
                @click="startEdit"
                class="edit-btn"
              >
                수정
              </button>
            </div>

            <!-- Monaco Editor -->
            <div class="editor-wrapper">
              <MonacoEditor
                v-if="isEditing"
                v-model="editedSql"
                :options="editorOptions"
                height="200px"
              />
              <pre v-else class="sql-code">{{ request.details.sql }}</pre>
            </div>

            <!-- 스키마 패널 -->
            <div v-if="isEditing && schema" class="schema-panel">
              <div class="schema-header">스키마</div>
              <div class="schema-tree">
                <div
                  v-for="table in schema.tables"
                  :key="table.name"
                  class="schema-table"
                >
                  <div class="table-name">{{ table.name }}</div>
                  <div
                    v-for="col in table.columns"
                    :key="col.name"
                    class="column-item"
                    @click="editedSql += col.name"
                  >
                    {{ col.name }} <span class="col-type">{{ col.type }}</span>
                  </div>
                </div>
              </div>
            </div>

            <!-- 검증 오류 표시 -->
            <div v-if="validationError" class="validation-error">
              {{ validationError }}
            </div>

            <div v-if="isEditing" class="edit-actions">
              <button @click="cancelEdit" class="btn-cancel">취소</button>
            </div>
          </div>

          <!-- 설명 -->
          <p v-if="request.details?.explanation" class="explanation">
            {{ request.details.explanation }}
          </p>

          <!-- 피드백 입력 (계획 재수립용) -->
          <div v-if="showFeedbackInput" class="feedback-section">
            <textarea
              v-model="feedbackText"
              placeholder="계획에 대한 피드백을 입력하세요..."
              rows="3"
            />
            <div class="feedback-actions">
              <button @click="showFeedbackInput = false" class="btn-cancel">
                취소
              </button>
              <button @click="submitFeedback" class="btn-submit">
                피드백 제출
              </button>
            </div>
          </div>
        </div>

        <!-- Actions -->
        <div class="dialog-actions">
          <button
            v-if="request.allowedDecisions.includes('reject')"
            @click="handleDecision('reject')"
            class="btn btn-reject"
          >
            거부
          </button>
          <button
            v-if="!showFeedbackInput && request.tool === 'plan'"
            @click="showFeedbackInput = true"
            class="btn btn-feedback"
          >
            피드백 제공
          </button>
          <button
            v-if="isEditing"
            @click="handleDecision('edit')"
            class="btn btn-edit"
          >
            수정하여 실행
          </button>
          <button
            v-if="request.allowedDecisions.includes('approve') && !isEditing"
            @click="handleDecision('approve')"
            class="btn btn-approve"
          >
            실행
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
/* ... 기존 스타일 유지 ... */

.editor-wrapper {
  border: 1px solid #e5e7eb;
  border-radius: 4px;
  overflow: hidden;
}

.schema-panel {
  margin-top: 12px;
  border: 1px solid #e5e7eb;
  border-radius: 4px;
  max-height: 150px;
  overflow-y: auto;
}

.schema-header {
  padding: 8px 12px;
  background: #f3f4f6;
  font-size: 12px;
  font-weight: 600;
  color: #6b7280;
}

.schema-tree {
  padding: 8px;
}

.schema-table {
  margin-bottom: 8px;
}

.table-name {
  font-weight: 600;
  font-size: 12px;
  color: #1f2937;
  padding: 4px 0;
}

.column-item {
  font-size: 11px;
  padding: 2px 8px;
  cursor: pointer;
  border-radius: 2px;
}

.column-item:hover {
  background: #eff6ff;
}

.col-type {
  color: #9ca3af;
  font-size: 10px;
}

.validation-error {
  margin-top: 8px;
  padding: 8px 12px;
  background: #fef2f2;
  border: 1px solid #fecaca;
  border-radius: 4px;
  color: #dc2626;
  font-size: 13px;
}

.feedback-section {
  margin-top: 16px;
  padding: 12px;
  background: #f9fafb;
  border-radius: 8px;
}

.feedback-section textarea {
  width: 100%;
  padding: 8px;
  border: 1px solid #e5e7eb;
  border-radius: 4px;
  resize: vertical;
}

.feedback-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 8px;
}

.btn-feedback {
  background: #e0e7ff;
  color: #4338ca;
}

.btn-feedback:hover {
  background: #c7d2fe;
}

.btn-submit {
  background: #4338ca;
  color: white;
  padding: 6px 12px;
  border-radius: 4px;
  border: none;
  cursor: pointer;
}

.btn-submit:hover {
  background: #3730a3;
}
</style>
```

---

### 3.5 Frontend: 세션 복구 다이얼로그

```vue
<!-- frontend/src/components/SessionRecoveryDialog.vue -->
<script setup lang="ts">
interface RecoveryOptions {
  canResume: boolean
  options: ('continue' | 'restart')[]
  pendingState?: {
    tool: string
    message: string
  }
}

const props = defineProps<{
  show: boolean
  options: RecoveryOptions
}>()

const emit = defineEmits<{
  choose: [choice: 'continue' | 'restart']
  close: []
}>()
</script>

<template>
  <Teleport to="body">
    <div v-if="show" class="recovery-overlay">
      <div class="recovery-dialog">
        <div class="dialog-header">
          <h3>이전 세션 복구</h3>
          <button @click="emit('close')" class="close-btn">×</button>
        </div>

        <div class="dialog-content">
          <p>이전 세션에서 중단된 작업이 있습니다.</p>

          <div v-if="options.pendingState" class="pending-info">
            <strong>대기 중인 작업:</strong>
            <p>{{ options.pendingState.message }}</p>
          </div>
        </div>

        <div class="dialog-actions">
          <button
            v-if="options.options.includes('restart')"
            @click="emit('choose', 'restart')"
            class="btn btn-secondary"
          >
            새로 시작
          </button>
          <button
            v-if="options.options.includes('continue')"
            @click="emit('choose', 'continue')"
            class="btn btn-primary"
          >
            이어서 진행
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.recovery-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.5);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
}

.recovery-dialog {
  background: white;
  border-radius: 12px;
  box-shadow: 0 20px 40px rgba(0, 0, 0, 0.2);
  width: 90%;
  max-width: 400px;
  padding: 20px;
}

.dialog-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
}

.dialog-header h3 {
  margin: 0;
  font-size: 18px;
  font-weight: 600;
}

.close-btn {
  background: none;
  border: none;
  font-size: 24px;
  cursor: pointer;
  color: #6b7280;
}

.pending-info {
  margin-top: 12px;
  padding: 12px;
  background: #f9fafb;
  border-radius: 8px;
}

.dialog-actions {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  margin-top: 20px;
}

.btn {
  padding: 10px 20px;
  border-radius: 8px;
  border: none;
  cursor: pointer;
  font-weight: 500;
}

.btn-secondary {
  background: #f3f4f6;
  color: #374151;
}

.btn-primary {
  background: #3b82f6;
  color: white;
}
</style>
```

---

## 4. SSE 이벤트 스키마

### 4.1 이벤트 타입

| 타입 | 설명 | 페이로드 |
|------|------|----------|
| `approval_request` | 사용자 승인 요청 | tool, message, allowed_decisions, details |
| `step_update` | 단계 진행 상황 (체크리스트) | step_number, status, description |
| `todo_update` | 계획 업데이트 | todos (배열, 계층적 구조) |
| `subagent_start` | 서브에이전트 시작 | agent_name, task |
| `subagent_complete` | 서브에이전트 완료 | agent_name, result |
| `alternative_suggestion` | SQL 거부 시 대안 제시 | suggestions, reason |
| `chart_options` | 차트 타입 옵션 제시 | options, recommendation |
| `token_usage` | 토큰 사용량 | input, output |
| `complete` | 전체 완료 | content, result, visualization |
| `error` | 에러 발생 | error |

### 4.2 이벤트 예시

```json
// 승인 요청
{
  "type": "approval_request",
  "tool": "sql_query",
  "message": "SQL 쿼리를 실행하시겠습니까?",
  "allowed_decisions": ["approve", "edit", "reject"],
  "details": {
    "sql": "SELECT * FROM demands WHERE rtf < 0.9",
    "explanation": "RTF 90% 미만인 Demand를 조회합니다."
  }
}

// SQL 거부 시 대안 제시
{
  "type": "alternative_suggestion",
  "reason": "사용자가 원본 쿼리를 거부했습니다.",
  "suggestions": [
    "RTF 80% 미만으로 조건을 변경하여 조회",
    "RTF 구간별 분포를 먼저 확인",
    "특정 제품군에 대해서만 조회"
  ]
}

// 차트 옵션 제시
{
  "type": "chart_options",
  "options": [
    {"type": "bar_top10", "description": "상위 10개 항목 Bar 차트"},
    {"type": "treemap", "description": "전체 분포 Treemap"},
    {"type": "grouped_bar", "description": "그룹별 집계 Bar 차트"}
  ],
  "recommendation": "bar_top10"
}

// 토큰 사용량
{
  "type": "token_usage",
  "input": 1250,
  "output": 850
}

// 완료
{
  "type": "complete",
  "content": "분석이 완료되었습니다. RTF 90% 미만인 Demand 15건 중...",
  "result": {
    "sql": "...",
    "data": [...],
    "row_count": 15
  },
  "visualization": {
    "type": "bar",
    "config": {...},
    "editable": true,
    "downloadable": true
  }
}
```

---

## 5. 테스트 계획

### 5.1 테스트 전략 (혼합 접근)

| 레벨 | 전략 | 도구 | 검증 항목 |
|------|------|------|----------|
| 단위 | Mock LLM | pytest | 도구 연결, 상태 관리, 검증 로직 |
| 통합 | 행동 검증 | pytest + testcontainers | "계획 수립됨", "SQL 생성됨" 등 행동 확인 |
| E2E | Golden Path | Playwright | 대표 시나리오에 대한 기대 결과 비교 |

### 5.2 단위 테스트

| 테스트 | 대상 | 검증 항목 |
|--------|------|----------|
| Deep Agent 생성 | `create_sql_deep_agent()` | 에이전트 인스턴스 생성, 도구 연결 |
| Interrupt 설정 | `get_interrupt_config()` | 사용자 설정 기반 interrupt 구성 |
| 서브에이전트 호출 | `task()` 도구 | sql-expert, viz-expert 호출 |
| SQL 검증 | `ApprovalHandler.validate_edited_sql()` | 위험 키워드 감지, 문법 검증 |
| 세션 패턴 매칭 | `ApprovalHandler.check_session_pattern()` | 비슷한 쿼리 자동 승인 |
| LLM 추상화 | `LLMProvider` | 다양한 LLM 제공자 지원 |
| 데이터소스 추상화 | `DataSourceAdapter` | Dialect 정보 반환, SQL 검증 |

### 5.3 통합 테스트

| 테스트 | 시나리오 | 예상 결과 |
|--------|----------|----------|
| 기본 흐름 | "RTF를 보여줘" | 계획 → 승인 → SQL → 차트 |
| 복잡 분석 | "RTF 90% 이하 원인 분석" | 다단계 계획 (계층적) → 순차 실행 |
| 승인 거부 | SQL 실행 거부 | 대안 제시, 사용자 선택 대기 |
| SQL 수정 | SQL 수정 후 실행 | 검증 통과 → 수정된 SQL로 실행 |
| SQL 수정 실패 | 잘못된 SQL 수정 | 검증 실패 → 오류 메시지 표시 |
| 계획 피드백 | 사용자 피드백 제공 | LLM이 계획 재수립 |
| 세션 복구 | 브라우저 새로고침 | 복구 옵션 제시 → 이어서 진행 |
| 자동 재시도 | 테이블 없음 오류 | 다른 접근법으로 자동 재시도 |
| 대용량 결과 | 10만 행 이상 | 자동 제한 + 사용자 알림 |

### 5.4 E2E 테스트

| 테스트 | 절차 | 검증 |
|--------|------|------|
| 전체 워크플로우 | 질문 → 계획 확인 → SQL 승인 → 결과 확인 | UI 정상 동작 |
| 토글 전환 | Deep Agent ↔ ReAct 전환 | 새 대화 시작, 각 모드 정상 동작 |
| 차트 수정/다운로드 | 차트 생성 → 수정 → 다운로드 | PNG/SVG 파일 생성 |
| Monaco Editor | SQL 편집 → 자동완성 사용 | 스키마 기반 자동완성 동작 |
| 즐겨찾기 | 질문 저장 → 재실행 | 저장된 질문 정상 실행 |

---

## 6. 마이그레이션 가이드

### 6.1 기존 ReAct Agent와의 공존

1. `use_deep_agent` 파라미터로 모드 선택
2. UI에서 토글로 전환 가능 (전환 시 새 대화 시작)
3. 기존 ReAct 코드 유지 (삭제하지 않음)

### 6.2 점진적 전환 (E2E 먼저 접근)

| 단계 | 작업 | 완료 기준 |
|------|------|----------|
| 1단계 | 최소 MVP 구현 | 기본 Deep Agent + 승인 다이얼로그 동작 |
| 2단계 | 핵심 기능 추가 | SQL 수정, 계획 피드백, 세션 복구 |
| 3단계 | UI 개선 | Monaco Editor, 스키마 패널, 차트 수정 |
| 4단계 | 확장 기능 | 즐겨찾기, 대시보드, 토큰 표시 |
| 5단계 | 테스트 및 안정화 | 모든 테스트 통과, 성능 최적화 |
| 6단계 | Deep Agent 기본값 전환 | ReAct 토글은 유지, Deep이 기본 |
| 7단계 | ReAct 코드 제거 (선택) | Deep Agent 충분히 안정화 후 |

### 6.3 LangSmith 설정

```bash
# 환경 변수 설정
export LANGCHAIN_TRACING_V2=true
export LANGCHAIN_API_KEY=your-langsmith-api-key
export LANGCHAIN_PROJECT=aps-lens-deep-agent
```

```python
# 또는 코드에서 설정
from langsmith import Client

client = Client()
```

---

## 7. 확장성 고려사항

### 7.1 새로운 데이터 소스 추가

1. `DataSourceAdapter` 구현
2. `dialects/` 폴더에 dialect 템플릿 추가
3. 설정에 데이터 소스 등록

```python
# 예: Trino 추가
class TrinoAdapter(DataSourceAdapter):
    def get_dialect_info(self):
        return {...}

    def validate_sql(self, sql):
        # Trino 특화 검증
        ...
```

### 7.2 새로운 서브에이전트 추가

1. `SubagentDefinition` 생성
2. `SubagentRegistry`에 등록

```python
# 예: 데이터 검증 전문가 추가
validation_expert = SubagentDefinition(
    name="validation-expert",
    description="데이터 품질 검증 전문가",
    system_prompt="...",
    tools=[validate_data_tool],
)
registry.register(validation_expert)
```

### 7.3 새로운 LLM 추가

1. `LLMProvider` 구현
2. 설정에서 선택 가능하도록

```python
# 예: Claude 추가
class ClaudeProvider(LLMProvider):
    def get_model(self, model_name, **kwargs):
        return init_chat_model(f"anthropic:{model_name}", ...)
```

---

## 8. 참고 자료

- [Deep Agents 공식 문서](https://docs.langchain.com/oss/python/deepagents/overview)
- [Deep Agents GitHub](https://github.com/langchain-ai/deepagents)
- [LangGraph Human-in-the-Loop](https://langchain-ai.github.io/langgraph/how-tos/human_in_the_loop/wait-user-input/)
- [DataCamp Tutorial](https://www.datacamp.com/tutorial/deep-agents)
- [LangSmith 문서](https://docs.smith.langchain.com/)
- [Monaco Editor Vue 3](https://www.npmjs.com/package/monaco-editor-vue3)
