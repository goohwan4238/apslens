# APSLens - Product Requirements Document

## 1. Executive Summary

### 1.1 프로젝트 개요
- **프로젝트명**: APSLens
- **목적**: 자연어 기반 SQL 쿼리 생성 및 데이터 시각화 시스템
- **핵심 가치**: 비개발자도 자연어로 데이터베이스를 조회하고 분석 결과를 시각적으로 확인

### 1.2 주요 기능
1. DB 스키마 정보를 Vector DB로 구성하여 의미 기반 검색
2. 자연어 질문을 SQL 쿼리로 변환 (LangGraph Agentic 워크플로우)
3. 쿼리 실행 결과를 차트, 표 등으로 시각화
4. 쿼리 품질 평가 및 프롬프트 개선 체계

---

## 2. Tech Stack

| Layer | Technology | Version |
|-------|------------|---------|
| **Frontend** | Vue 3 + @aivue/chatbot | Vue 3.4+, @aivue/chatbot latest |
| **Backend** | FastAPI | Python 3.11+ |
| **Database** | PostgreSQL | 14+ |
| **LLM** | OpenAI API | GPT-4 / GPT-4o |
| **Agent Framework** | LangGraph + LangChain | LangGraph 0.2+, LangChain 0.3+ |
| **Vector DB** | ChromaDB | 0.5+ |
| **Visualization** | ECharts / Chart.js | ECharts 5.x |
| **Embedding** | OpenAI Embeddings | text-embedding-3-small |

---

## 3. System Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                       Vue 3 Frontend                             │
│                  (@aivue/chatbot + ECharts)                      │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────┐   │
│  │ Chat UI      │  │ Chart View   │  │ Table View           │   │
│  │ (Streaming)  │  │ (ECharts)    │  │ (Data Grid)          │   │
│  └──────────────┘  └──────────────┘  └──────────────────────┘   │
└─────────────────────────────┬───────────────────────────────────┘
                              │ REST API / WebSocket (Streaming)
┌─────────────────────────────▼───────────────────────────────────┐
│                        FastAPI Backend                           │
│  ┌────────────────────────────────────────────────────────────┐ │
│  │                    LangGraph Agent                          │ │
│  │                                                             │ │
│  │  ┌─────────────┐    ┌─────────────┐    ┌─────────────┐     │ │
│  │  │   Schema    │ →  │   Query     │ →  │   Query     │     │ │
│  │  │   Search    │    │   Generate  │    │   Validate  │     │ │
│  │  └─────────────┘    └─────────────┘    └──────┬──────┘     │ │
│  │        ↑                                      │             │ │
│  │        │                                      ▼             │ │
│  │        │              ┌────────────────────────────┐        │ │
│  │        │              │     Conditional Edge       │        │ │
│  │        │              │   (Pass / Fail Check)      │        │ │
│  │        │              └─────────┬──────────────────┘        │ │
│  │        │                        │                           │ │
│  │        │         ┌──────────────┴──────────────┐            │ │
│  │        │         │                             │            │ │
│  │        │      [Fail]                        [Pass]          │ │
│  │        │         │                             │            │ │
│  │        │         ▼                             ▼            │ │
│  │  ┌─────┴───────────────┐           ┌─────────────────┐     │ │
│  │  │  Schema Re-search   │           │  Query Execute  │     │ │
│  │  │  (Alternative Path) │           │  (PostgreSQL)   │     │ │
│  │  └─────────────────────┘           └────────┬────────┘     │ │
│  │                                             │               │ │
│  │                                             ▼               │ │
│  │                                   ┌─────────────────┐      │ │
│  │                                   │   Visualize     │      │ │
│  │                                   │ (Chart/Table)   │      │ │
│  │                                   └─────────────────┘      │ │
│  └────────────────────────────────────────────────────────────┘ │
│                                                                  │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────┐  │
│  │ Schema Sync  │  │ Evaluation   │  │ Prompt Management    │  │
│  │ Service      │  │ Service      │  │ Service              │  │
│  └──────────────┘  └──────────────┘  └──────────────────────┘  │
└──────────┬────────────────────────────────────┬─────────────────┘
           │                                    │
   ┌───────▼───────┐                    ┌───────▼───────┐
   │   ChromaDB    │                    │  PostgreSQL   │
   │ (Schema Vec)  │                    │   (Data)      │
   └───────────────┘                    └───────────────┘
```

---

## 4. Core Features

### 4.1 Schema Vectorization

#### 기능 설명
PostgreSQL 데이터베이스의 메타데이터를 추출하여 ChromaDB에 벡터화하여 저장

#### 상세 요구사항
| ID | 요구사항 | 우선순위 |
|----|----------|----------|
| SV-001 | 테이블 정보 추출 (테이블명, 설명, 행 수) | P0 |
| SV-002 | 컬럼 정보 추출 (컬럼명, 타입, nullable, 설명) | P0 |
| SV-003 | 관계 정보 추출 (PK, FK, 참조 테이블) | P0 |
| SV-004 | 인덱스 정보 추출 | P1 |
| SV-005 | 스키마 변경 감지 및 자동 동기화 | P1 |
| SV-006 | 테이블/컬럼별 비즈니스 설명 추가 기능 | P2 |

#### 임베딩 구조
```python
{
    "id": "table_orders",
    "content": "orders 테이블: 주문 정보를 저장. 컬럼: order_id(PK), customer_id(FK→customers), order_date, total_amount, status",
    "metadata": {
        "type": "table",
        "table_name": "orders",
        "columns": ["order_id", "customer_id", "order_date", "total_amount", "status"],
        "relations": ["customers"]
    }
}
```

---

### 4.2 Agentic Query Generation (LangGraph)

#### 노드 유형 및 역할

| 노드 유형 | 역할 | 설명 |
|-----------|------|------|
| **Entry Node** | 입력 검증 | 사용자 쿼리 파싱 및 안전성 검사 |
| **Schema Node** | 스키마 검색 | Vector DB에서 관련 테이블/컬럼 검색 |
| **Generation Node** | 쿼리 생성 | LLM을 통한 SQL 쿼리 생성 |
| **Validation Node** | 쿼리 검증 | 문법, 안전성, 실행 가능성 검증 |
| **Critique Node** | 쿼리 평가 | LLM 기반 쿼리 품질 자체 평가 |
| **Execution Node** | 쿼리 실행 | PostgreSQL에서 쿼리 실행 |
| **Visualization Node** | 결과 시각화 | 차트/표 설정 생성 |
| **Error Node** | 오류 처리 | 재시도 또는 사용자 피드백 요청 |

#### 상세 워크플로우

```
                              ┌─────────────────────────────────────┐
                              │           USER QUERY                │
                              │   "지난 달 매출 상위 10개 제품은?"    │
                              └──────────────┬──────────────────────┘
                                             │
                                             ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│ STEP 1: ENTRY & VALIDATION                                    [📥 입력 처리 중] │
│ ┌─────────────────────────────────────────────────────────────────────────────┐ │
│ │  • 입력 쿼리 파싱                                                           │ │
│ │  • 질문 유형 분류 (조회/집계/비교 등)                                        │ │
│ │  • 악의적 입력 필터링                                                       │ │
│ └─────────────────────────────────────────────────────────────────────────────┘ │
└──────────────────────────────────┬──────────────────────────────────────────────┘
                                   │
                                   ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│ STEP 2: SCHEMA SEARCH                                        [🔍 스키마 검색 중] │
│ ┌─────────────────────────────────────────────────────────────────────────────┐ │
│ │  ChromaDB 시맨틱 검색                                                       │ │
│ │  ┌───────────┐  ┌───────────┐  ┌───────────┐                               │ │
│ │  │ products  │  │  orders   │  │order_items│  → 관련 테이블 3개 발견        │ │
│ │  │ (0.92)    │  │  (0.89)   │  │  (0.87)   │                               │ │
│ │  └───────────┘  └───────────┘  └───────────┘                               │ │
│ │                                                                             │ │
│ │  DDL 추출: CREATE TABLE products (id, name, price, category_id...)         │ │
│ └─────────────────────────────────────────────────────────────────────────────┘ │
└──────────────────────────────────┬──────────────────────────────────────────────┘
                                   │
                                   ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│ STEP 3: QUERY GENERATION                                       [⚙️ 쿼리 생성 중] │
│ ┌─────────────────────────────────────────────────────────────────────────────┐ │
│ │  Few-shot Prompting + Schema Context                                        │ │
│ │                                                                             │ │
│ │  Generated SQL:                                                             │ │
│ │  ┌─────────────────────────────────────────────────────────────────────┐   │ │
│ │  │ SELECT p.name, SUM(oi.quantity * oi.price) as total_sales           │   │ │
│ │  │ FROM products p                                                      │   │ │
│ │  │ JOIN order_items oi ON p.id = oi.product_id                         │   │ │
│ │  │ JOIN orders o ON oi.order_id = o.id                                 │   │ │
│ │  │ WHERE o.order_date >= DATE_TRUNC('month', CURRENT_DATE - INTERVAL   │   │ │
│ │  │       '1 month')                                                     │   │ │
│ │  │ GROUP BY p.id, p.name                                               │   │ │
│ │  │ ORDER BY total_sales DESC LIMIT 10                                  │   │ │
│ │  └─────────────────────────────────────────────────────────────────────┘   │ │
│ └─────────────────────────────────────────────────────────────────────────────┘ │
└──────────────────────────────────┬──────────────────────────────────────────────┘
                                   │
                                   ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│ STEP 4: MULTI-LAYER VALIDATION                                 [✅ 검증 중]     │
│ ┌─────────────────────────────────────────────────────────────────────────────┐ │
│ │                                                                             │ │
│ │  Layer 1: Safety Check          [✓] DML 문 없음                            │ │
│ │  ─────────────────────────────────────────────────────────                 │ │
│ │  Layer 2: Syntax Validation     [✓] EXPLAIN 성공                           │ │
│ │  ─────────────────────────────────────────────────────────                 │ │
│ │  Layer 3: Execution Test        [✓] 실행 가능 (0.23초)                      │ │
│ │  ─────────────────────────────────────────────────────────                 │ │
│ │  Layer 4: Result Validation     [✓] 결과 10행 반환                          │ │
│ │                                                                             │ │
│ └─────────────────────────────────────────────────────────────────────────────┘ │
└──────────────────────────────────┬──────────────────────────────────────────────┘
                                   │
                    ┌──────────────┴──────────────┐
                    │      Conditional Edge       │
                    │   (validation_passed?)      │
                    └──────────────┬──────────────┘
                                   │
              ┌────────────────────┼────────────────────┐
              │                    │                    │
           [FAIL]              [NEEDS_REVIEW]        [PASS]
              │                    │                    │
              ▼                    ▼                    ▼
┌─────────────────────┐  ┌─────────────────────┐  ┌─────────────────────┐
│   CRITIQUE NODE     │  │  HUMAN-IN-THE-LOOP  │  │   EXECUTION NODE    │
│  ┌───────────────┐  │  │  ┌───────────────┐  │  │  ┌───────────────┐  │
│  │ • 오류 분석    │  │  │  │ • 사용자 확인  │  │  │  │ • 쿼리 실행   │  │
│  │ • 대안 전략    │  │  │  │ • 쿼리 수정    │  │  │  │ • 결과 수집   │  │
│  │ • 재검색 결정  │  │  │  │ • 승인/거부    │  │  │  │ • 성능 측정   │  │
│  └───────────────┘  │  │  └───────────────┘  │  │  └───────────────┘  │
└──────────┬──────────┘  └──────────┬──────────┘  └──────────┬──────────┘
           │                       │                        │
           │         retry_count < max_retries?             │
           │                       │                        │
           ▼                       ▼                        ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│ STEP 5: VISUALIZATION                                       [📊 시각화 생성 중] │
│ ┌─────────────────────────────────────────────────────────────────────────────┐ │
│ │  자동 차트 타입 결정: 카테고리 + 수치 → Bar Chart                           │ │
│ │                                                                             │ │
│ │  ┌─────────────────────────────────────────────────────────────┐           │ │
│ │  │  📊 상위 10개 제품 매출                                      │           │ │
│ │  │  ████████████████████ 제품 A  ₩12,500,000                   │           │ │
│ │  │  ██████████████████   제품 B  ₩11,200,000                   │           │ │
│ │  │  ████████████████     제품 C  ₩9,800,000                    │           │ │
│ │  │  ...                                                        │           │ │
│ │  └─────────────────────────────────────────────────────────────┘           │ │
│ └─────────────────────────────────────────────────────────────────────────────┘ │
└──────────────────────────────────┬──────────────────────────────────────────────┘
                                   │
                                   ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│ STEP 6: EVALUATION & RESPONSE                                 [📝 평가 완료]    │
│ ┌─────────────────────────────────────────────────────────────────────────────┐ │
│ │  Quality Score: 0.92                                                        │ │
│ │  ├─ Execution: ✓ (30%)                                                      │ │
│ │  ├─ Accuracy: 0.95 (35%)                                                    │ │
│ │  ├─ Performance: 0.88 (15%)                                                 │ │
│ │  └─ LLM Assessment: 0.90 (20%)                                              │ │
│ │                                                                             │ │
│ │  → 결과를 사용자에게 스트리밍 전송                                           │ │
│ └─────────────────────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────────────────────┘
```

#### 재시도 전략 (Retry with Reflection)

```
┌─────────────────────────────────────────────────────────────────┐
│                    RETRY STRATEGY                                │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  Attempt 1: 기본 스키마 검색 + 쿼리 생성                         │
│      │                                                           │
│      └─→ [실패] 테이블 조인 오류                                 │
│                                                                  │
│  Attempt 2: 확장 스키마 검색 (관계 정보 포함)                    │
│      │      + Few-shot 예제 추가                                 │
│      │                                                           │
│      └─→ [실패] 날짜 필터 오류                                   │
│                                                                  │
│  Attempt 3: 전체 DDL 제공 + 오류 피드백 프롬프트                 │
│      │      + 유사 쿼리 예제                                     │
│      │                                                           │
│      └─→ [성공] 쿼리 실행 완료                                   │
│                                                                  │
│  ────────────────────────────────────────────────────────────── │
│  Max Retries: 3 | Backoff: exponential | Timeout: 60s           │
└─────────────────────────────────────────────────────────────────┘
```

#### LangGraph State 정의

```python
from typing import TypedDict, List, Optional, Literal, Annotated
from langgraph.graph.message import add_messages
from pydantic import BaseModel
from enum import Enum

class StepStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"

class ProgressStep(BaseModel):
    """단계별 진행 상태"""
    step_id: str
    step_name: str
    status: StepStatus
    message: str
    started_at: Optional[float] = None
    completed_at: Optional[float] = None
    details: Optional[dict] = None

class ValidationLayer(BaseModel):
    """검증 레이어 결과"""
    layer_name: str
    passed: bool
    message: str
    duration_ms: int

class AgentState(TypedDict):
    # ═══════════════════════════════════════════════════════════
    # 메시지 히스토리 (대화 컨텍스트 유지)
    # ═══════════════════════════════════════════════════════════
    messages: Annotated[list, add_messages]

    # ═══════════════════════════════════════════════════════════
    # 입력 정보
    # ═══════════════════════════════════════════════════════════
    user_query: str                          # 원본 사용자 질문
    query_type: Literal["select", "aggregate", "compare", "trend"]
    is_safe_input: bool                      # 입력 안전성 검증 결과

    # ═══════════════════════════════════════════════════════════
    # 스키마 검색 결과
    # ═══════════════════════════════════════════════════════════
    relevant_tables: List[str]               # 관련 테이블 목록
    relevant_columns: List[dict]             # 관련 컬럼 정보
    table_ddls: dict[str, str]               # 테이블별 DDL
    schema_context: str                      # LLM 프롬프트용 스키마 컨텍스트
    schema_search_strategy: Literal["semantic", "expanded", "full"]

    # ═══════════════════════════════════════════════════════════
    # 쿼리 생성 결과
    # ═══════════════════════════════════════════════════════════
    generated_sql: str                       # 생성된 SQL
    sql_explanation: str                     # SQL 설명
    generation_reasoning: str                # 생성 과정 추론

    # ═══════════════════════════════════════════════════════════
    # 다층 검증 결과
    # ═══════════════════════════════════════════════════════════
    validation_layers: List[ValidationLayer] # 각 검증 레이어 결과
    is_valid: bool                           # 최종 검증 통과 여부
    validation_errors: List[str]             # 검증 오류 목록
    needs_human_review: bool                 # Human-in-the-loop 필요 여부

    # ═══════════════════════════════════════════════════════════
    # 실행 결과
    # ═══════════════════════════════════════════════════════════
    query_result: Optional[List[dict]]       # 쿼리 결과 데이터
    result_columns: List[dict]               # 결과 컬럼 메타데이터
    execution_time_ms: int                   # 실행 시간
    row_count: int                           # 결과 행 수

    # ═══════════════════════════════════════════════════════════
    # 시각화 설정
    # ═══════════════════════════════════════════════════════════
    chart_type: Literal["bar", "line", "pie", "scatter", "table", "none"]
    chart_config: dict                       # ECharts 설정
    visualization_reasoning: str             # 차트 선택 이유

    # ═══════════════════════════════════════════════════════════
    # 평가 및 품질 점수
    # ═══════════════════════════════════════════════════════════
    quality_score: float                     # 종합 품질 점수 (0-1)
    accuracy_score: float                    # 정확성 점수
    performance_score: float                 # 성능 점수
    llm_assessment: str                      # LLM 자체 평가 피드백
    improvement_suggestions: List[str]       # 개선 제안

    # ═══════════════════════════════════════════════════════════
    # 재시도 관리
    # ═══════════════════════════════════════════════════════════
    retry_count: int                         # 현재 재시도 횟수
    max_retries: int                         # 최대 재시도 (기본: 3)
    retry_strategy: Literal["same", "expanded", "full_context"]
    last_error: Optional[str]                # 마지막 오류 메시지

    # ═══════════════════════════════════════════════════════════
    # 진행 상태 추적 (UI 스트리밍용)
    # ═══════════════════════════════════════════════════════════
    current_step: str                        # 현재 실행 중인 단계
    progress_steps: List[ProgressStep]       # 전체 진행 단계 목록
    progress_percentage: int                 # 전체 진행률 (0-100)
```

#### 진행 상태 스트리밍 구조

```python
# ═══════════════════════════════════════════════════════════════════════
# 스트리밍 이벤트 타입 정의
# ═══════════════════════════════════════════════════════════════════════

class StreamEventType(str, Enum):
    # 진행 상태
    STEP_START = "step_start"           # 단계 시작
    STEP_PROGRESS = "step_progress"     # 단계 진행 중 (세부 업데이트)
    STEP_COMPLETE = "step_complete"     # 단계 완료
    STEP_ERROR = "step_error"           # 단계 오류

    # 콘텐츠 스트리밍
    SQL_TOKEN = "sql_token"             # SQL 토큰 스트리밍
    THINKING = "thinking"               # LLM 사고 과정

    # 결과
    RESULT_READY = "result_ready"       # 쿼리 결과 준비 완료
    CHART_READY = "chart_ready"         # 차트 설정 준비 완료

    # 사용자 상호작용
    NEEDS_INPUT = "needs_input"         # 사용자 입력 필요
    RETRY_NOTICE = "retry_notice"       # 재시도 알림

class StreamEvent(BaseModel):
    """스트리밍 이벤트"""
    event_type: StreamEventType
    step_id: str
    timestamp: float
    data: dict

# ═══════════════════════════════════════════════════════════════════════
# 스트리밍 이벤트 예시
# ═══════════════════════════════════════════════════════════════════════

# Step 시작 이벤트
{
    "event_type": "step_start",
    "step_id": "schema_search",
    "timestamp": 1703123456.789,
    "data": {
        "step_name": "스키마 검색",
        "step_number": 2,
        "total_steps": 6,
        "message": "관련 테이블을 검색하고 있습니다...",
        "icon": "🔍"
    }
}

# Step 진행 이벤트 (세부 업데이트)
{
    "event_type": "step_progress",
    "step_id": "schema_search",
    "timestamp": 1703123457.123,
    "data": {
        "sub_step": "vector_search",
        "message": "ChromaDB에서 3개 테이블 발견",
        "details": {
            "tables_found": ["products", "orders", "order_items"],
            "similarity_scores": [0.92, 0.89, 0.87]
        }
    }
}

# SQL 토큰 스트리밍 (실시간 SQL 생성 표시)
{
    "event_type": "sql_token",
    "step_id": "query_generation",
    "timestamp": 1703123458.456,
    "data": {
        "token": "SELECT ",
        "accumulated": "SELECT ",
        "is_complete": false
    }
}

# 검증 결과 스트리밍
{
    "event_type": "step_progress",
    "step_id": "validation",
    "timestamp": 1703123460.789,
    "data": {
        "layer": "syntax_check",
        "layer_number": 2,
        "total_layers": 4,
        "passed": true,
        "message": "SQL 문법 검증 통과",
        "icon": "✓"
    }
}

# 재시도 알림
{
    "event_type": "retry_notice",
    "step_id": "retry",
    "timestamp": 1703123465.123,
    "data": {
        "attempt": 2,
        "max_attempts": 3,
        "reason": "조인 조건 오류",
        "strategy": "확장 스키마 검색으로 재시도",
        "message": "쿼리를 개선하고 있습니다 (2/3)..."
    }
}
```

#### 노드 구현 패턴 (진행 상태 포함)

```python
from langgraph.types import StreamWriter

async def schema_search_node(
    state: AgentState,
    writer: StreamWriter
) -> AgentState:
    """스키마 검색 노드 - 진행 상태 스트리밍 포함"""

    # Step 시작 알림
    writer({
        "event_type": "step_start",
        "step_id": "schema_search",
        "data": {
            "step_name": "스키마 검색",
            "message": "관련 테이블을 검색하고 있습니다...",
            "icon": "🔍"
        }
    })

    # Vector DB 검색 수행
    results = await vector_store.similarity_search(
        query=state["user_query"],
        k=5
    )

    # 진행 상태 업데이트
    writer({
        "event_type": "step_progress",
        "step_id": "schema_search",
        "data": {
            "message": f"{len(results)}개 관련 테이블 발견",
            "tables": [r.metadata["table_name"] for r in results]
        }
    })

    # DDL 추출
    table_ddls = {}
    for result in results:
        table_name = result.metadata["table_name"]
        ddl = await get_table_ddl(table_name)
        table_ddls[table_name] = ddl

        writer({
            "event_type": "step_progress",
            "step_id": "schema_search",
            "data": {
                "sub_step": "ddl_extraction",
                "message": f"{table_name} DDL 추출 완료"
            }
        })

    # Step 완료 알림
    writer({
        "event_type": "step_complete",
        "step_id": "schema_search",
        "data": {
            "message": "스키마 검색 완료",
            "tables_found": len(results),
            "icon": "✅"
        }
    })

    return {
        **state,
        "relevant_tables": [r.metadata["table_name"] for r in results],
        "table_ddls": table_ddls,
        "schema_context": build_schema_context(results, table_ddls)
    }
```

#### LangGraph 그래프 정의

```python
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver

def create_sql_agent_graph() -> StateGraph:
    """SQL Agent 그래프 생성"""

    graph = StateGraph(AgentState)

    # ═══════════════════════════════════════════════════════════
    # 노드 추가
    # ═══════════════════════════════════════════════════════════
    graph.add_node("entry", entry_node)
    graph.add_node("schema_search", schema_search_node)
    graph.add_node("query_generate", query_generation_node)
    graph.add_node("validate", validation_node)
    graph.add_node("critique", critique_node)
    graph.add_node("execute", execution_node)
    graph.add_node("visualize", visualization_node)
    graph.add_node("evaluate", evaluation_node)
    graph.add_node("error_handler", error_handler_node)

    # ═══════════════════════════════════════════════════════════
    # 엣지 정의
    # ═══════════════════════════════════════════════════════════
    graph.add_edge("entry", "schema_search")
    graph.add_edge("schema_search", "query_generate")
    graph.add_edge("query_generate", "validate")

    # 조건부 엣지: 검증 결과에 따른 분기
    graph.add_conditional_edges(
        "validate",
        validation_router,
        {
            "passed": "execute",
            "needs_review": "critique",  # Human-in-the-loop
            "failed": "critique"
        }
    )

    # Critique 노드 후 분기
    graph.add_conditional_edges(
        "critique",
        retry_router,
        {
            "retry": "schema_search",    # 재시도
            "abort": "error_handler",    # 최대 재시도 초과
            "execute": "execute"         # 사용자 승인 후 실행
        }
    )

    graph.add_edge("execute", "visualize")
    graph.add_edge("visualize", "evaluate")
    graph.add_edge("evaluate", END)
    graph.add_edge("error_handler", END)

    # ═══════════════════════════════════════════════════════════
    # 시작점 및 체크포인터 설정
    # ═══════════════════════════════════════════════════════════
    graph.set_entry_point("entry")

    # 메모리 체크포인터 (대화 지속성)
    memory = MemorySaver()

    return graph.compile(checkpointer=memory)

def validation_router(state: AgentState) -> str:
    """검증 결과에 따른 라우팅"""
    if state["is_valid"]:
        return "passed"
    elif state["needs_human_review"]:
        return "needs_review"
    else:
        return "failed"

def retry_router(state: AgentState) -> str:
    """재시도 라우팅"""
    if state["retry_count"] >= state["max_retries"]:
        return "abort"
    if state.get("user_approved"):
        return "execute"
    return "retry"
```

---

### 4.3 Query Evaluation System

#### 평가 기준

| 평가 항목 | 설명 | 가중치 |
|-----------|------|--------|
| **실행 성공** | SQL 문법 오류 없이 실행 가능 | 30% |
| **결과 정확성** | 사용자 의도에 맞는 결과 반환 | 35% |
| **성능** | 실행 시간, 리소스 사용량 | 15% |
| **LLM 자체 평가** | 쿼리 품질 점수 (1-10) | 20% |

#### 평가 프로세스
```python
class QueryEvaluation:
    execution_success: bool       # 실행 성공 여부
    execution_time_ms: int        # 실행 시간 (ms)
    row_count: int                # 결과 행 수
    accuracy_score: float         # 정확성 점수 (0-1)
    performance_score: float      # 성능 점수 (0-1)
    llm_quality_score: float      # LLM 평가 점수 (0-1)
    total_score: float            # 종합 점수
    feedback: str                 # 개선 피드백
    improved_prompt: Optional[str] # 개선된 프롬프트 제안
```

#### 재시도 로직
```
if total_score < 0.6:
    if retry_count < max_retries:
        → Re-search with different strategy
        → Regenerate query
    else:
        → Return partial result with explanation
```

---

### 4.4 Data Visualization

#### 자동 차트 타입 추천

| 데이터 패턴 | 추천 차트 |
|-------------|-----------|
| 시계열 데이터 (날짜 + 수치) | Line Chart |
| 카테고리별 비교 | Bar Chart |
| 비율/구성 | Pie Chart |
| 2개 이상 수치 컬럼 | Multi-line / Grouped Bar |
| 상관관계 | Scatter Plot |
| 대량 데이터 (>100 rows) | Table with Pagination |

#### 시각화 컴포넌트
```typescript
interface ChartConfig {
  type: 'bar' | 'line' | 'pie' | 'scatter' | 'table';
  title: string;
  xAxis?: { field: string; label: string };
  yAxis?: { field: string; label: string };
  series: Array<{
    name: string;
    field: string;
    color?: string;
  }>;
  options?: {
    showLegend: boolean;
    enableZoom: boolean;
    enableDownload: boolean;
  };
}
```

---

### 4.5 Query History & Feedback Learning System

사용자 피드백을 수집하고 학습하여 유사 질문에 대한 쿼리 품질을 지속적으로 개선하는 시스템

#### 시스템 개요

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                        FEEDBACK LEARNING LOOP                                    │
│                                                                                  │
│  ┌──────────┐    ┌──────────┐    ┌──────────┐    ┌──────────┐                  │
│  │  Query   │ →  │  User    │ →  │ Feedback │ →  │  Golden  │                  │
│  │ Execute  │    │ Feedback │    │ Process  │    │ Examples │                  │
│  └──────────┘    └──────────┘    └──────────┘    └──────────┘                  │
│       │                                               │                         │
│       │                                               │                         │
│       │         ┌─────────────────────────────────────┘                         │
│       │         │                                                               │
│       │         ▼                                                               │
│       │    ┌──────────┐    ┌──────────┐    ┌──────────┐                        │
│       └──→ │  New     │ →  │ Similar  │ →  │ Enhanced │                        │
│            │  Query   │    │  Query   │    │  Prompt  │                        │
│            │          │    │ Retrieval│    │ + Query  │                        │
│            └──────────┘    └──────────┘    └──────────┘                        │
│                                                                                  │
└─────────────────────────────────────────────────────────────────────────────────┘
```

#### 4.5.1 Query History Storage

##### 데이터베이스 스키마

```sql
-- 쿼리 실행 이력 테이블
CREATE TABLE query_history (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id VARCHAR(100) NOT NULL,
    user_id VARCHAR(100),

    -- 입력 정보
    user_query TEXT NOT NULL,                    -- 원본 자연어 질문
    user_query_embedding VECTOR(1536),           -- 질문 임베딩 (검색용)
    query_type VARCHAR(50),                      -- select, aggregate, compare, trend

    -- 생성된 쿼리
    generated_sql TEXT NOT NULL,                 -- 생성된 SQL
    sql_explanation TEXT,                        -- SQL 설명

    -- 사용된 스키마 정보
    used_tables JSONB,                           -- 사용된 테이블 목록
    used_columns JSONB,                          -- 사용된 컬럼 목록
    schema_context TEXT,                         -- 제공된 스키마 컨텍스트

    -- 실행 결과
    execution_success BOOLEAN NOT NULL,
    execution_time_ms INTEGER,
    row_count INTEGER,
    result_sample JSONB,                         -- 결과 샘플 (최대 10행)
    error_message TEXT,

    -- 시스템 평가
    system_quality_score FLOAT,                  -- 시스템 자동 평가 점수 (0-1)

    -- 메타데이터
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    retry_count INTEGER DEFAULT 0,

    INDEX idx_query_history_session (session_id),
    INDEX idx_query_history_user (user_id),
    INDEX idx_query_history_created (created_at)
);

-- 사용자 피드백 테이블
CREATE TABLE user_feedback (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    query_history_id UUID REFERENCES query_history(id),
    user_id VARCHAR(100),

    -- 피드백 유형
    feedback_type VARCHAR(20) NOT NULL,          -- 'rating', 'correction', 'comment'

    -- 평가 점수 (1-5 별점)
    rating INTEGER CHECK (rating >= 1 AND rating <= 5),

    -- 세부 평가 (선택적)
    accuracy_rating INTEGER,                     -- 결과 정확성 (1-5)
    relevance_rating INTEGER,                    -- 질문 관련성 (1-5)
    usefulness_rating INTEGER,                   -- 유용성 (1-5)

    -- 수정 제안
    corrected_sql TEXT,                          -- 사용자가 수정한 SQL
    correction_reason TEXT,                      -- 수정 이유

    -- 코멘트
    comment TEXT,                                -- 자유 형식 피드백

    -- 처리 상태
    is_processed BOOLEAN DEFAULT FALSE,          -- 학습에 반영됨 여부
    processed_at TIMESTAMP,

    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    INDEX idx_feedback_query (query_history_id),
    INDEX idx_feedback_processed (is_processed)
);

-- Golden Examples 테이블 (고품질 예제)
CREATE TABLE golden_examples (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    query_history_id UUID REFERENCES query_history(id),

    -- 질문-쿼리 쌍
    user_query TEXT NOT NULL,
    user_query_embedding VECTOR(1536),
    generated_sql TEXT NOT NULL,
    sql_explanation TEXT,

    -- 분류 정보
    query_category VARCHAR(100),                 -- 매출분석, 재고조회, 고객분석 등
    difficulty_level VARCHAR(20),                -- easy, medium, hard
    query_patterns JSONB,                        -- JOIN, GROUP BY, WINDOW 등

    -- 품질 지표
    quality_score FLOAT NOT NULL,                -- 최종 품질 점수
    user_rating_avg FLOAT,                       -- 평균 사용자 평점
    usage_count INTEGER DEFAULT 0,               -- 참조 횟수
    success_rate FLOAT,                          -- 참조 시 성공률

    -- 메타데이터
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    is_active BOOLEAN DEFAULT TRUE,

    INDEX idx_golden_category (query_category),
    INDEX idx_golden_quality (quality_score DESC)
);

-- pgvector 확장 (벡터 유사도 검색용)
CREATE EXTENSION IF NOT EXISTS vector;
CREATE INDEX idx_query_history_embedding ON query_history
    USING ivfflat (user_query_embedding vector_cosine_ops);
CREATE INDEX idx_golden_embedding ON golden_examples
    USING ivfflat (user_query_embedding vector_cosine_ops);
```

#### 4.5.2 User Feedback Collection (UI)

##### 피드백 UI 컴포넌트

```typescript
// 피드백 수집 타입
interface FeedbackData {
  queryHistoryId: string;
  feedbackType: 'rating' | 'correction' | 'comment';

  // 별점 평가
  rating?: number;                    // 1-5
  accuracyRating?: number;            // 결과 정확성
  relevanceRating?: number;           // 질문 관련성
  usefulnessRating?: number;          // 유용성

  // SQL 수정
  correctedSql?: string;
  correctionReason?: string;

  // 코멘트
  comment?: string;
}

// Vue 컴포넌트: 인라인 피드백
interface InlineFeedbackProps {
  queryHistoryId: string;
  initialRating?: number;
}
```

##### 피드백 UI 흐름

```
┌─────────────────────────────────────────────────────────────────────┐
│                        QUERY RESULT VIEW                             │
├─────────────────────────────────────────────────────────────────────┤
│                                                                      │
│  📊 쿼리 결과: 상위 10개 제품 매출                                   │
│  ┌─────────────────────────────────────────────────────────────┐    │
│  │  [Chart/Table 표시 영역]                                     │    │
│  └─────────────────────────────────────────────────────────────┘    │
│                                                                      │
│  ─────────────────────────────────────────────────────────────────  │
│                                                                      │
│  💬 이 결과가 도움이 되었나요?                                       │
│                                                                      │
│  ┌─────────────────────────────────────────────────────────────┐    │
│  │                                                              │    │
│  │    ⭐ ⭐ ⭐ ⭐ ⭐     [👍 좋아요]  [👎 개선필요]              │    │
│  │                                                              │    │
│  │    ┌─────────────────────────────────────────────────────┐  │    │
│  │    │ [SQL 수정하기]  [코멘트 남기기]  [상세 평가]         │  │    │
│  │    └─────────────────────────────────────────────────────┘  │    │
│  │                                                              │    │
│  └─────────────────────────────────────────────────────────────┘    │
│                                                                      │
└─────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────┐
│                     SQL CORRECTION MODAL                             │
├─────────────────────────────────────────────────────────────────────┤
│                                                                      │
│  원본 SQL:                                                           │
│  ┌─────────────────────────────────────────────────────────────┐    │
│  │ SELECT p.name, SUM(oi.quantity * oi.price)                  │    │
│  │ FROM products p JOIN order_items oi ON p.id = oi.product_id │    │
│  │ ...                                                          │    │
│  └─────────────────────────────────────────────────────────────┘    │
│                                                                      │
│  수정된 SQL:                                                         │
│  ┌─────────────────────────────────────────────────────────────┐    │
│  │ [편집 가능한 SQL 에디터]                                     │    │
│  │                                                              │    │
│  └─────────────────────────────────────────────────────────────┘    │
│                                                                      │
│  수정 이유:                                                          │
│  ┌─────────────────────────────────────────────────────────────┐    │
│  │ [텍스트 입력]                                                │    │
│  └─────────────────────────────────────────────────────────────┘    │
│                                                                      │
│  [실행 테스트]                    [취소]  [제출]                     │
│                                                                      │
└─────────────────────────────────────────────────────────────────────┘
```

#### 4.5.3 Feedback Processing Pipeline

##### 배치 처리 워크플로우

```python
from datetime import datetime, timedelta
from typing import List
import asyncio

class FeedbackProcessor:
    """
    피드백 처리 파이프라인
    - 주기: 매일 자정 또는 피드백 100건 누적 시
    """

    async def process_feedback_batch(self) -> ProcessingResult:
        """미처리 피드백 일괄 처리"""

        # 1. 미처리 피드백 조회
        unprocessed = await self.get_unprocessed_feedback()

        results = []
        for feedback in unprocessed:
            result = await self.process_single_feedback(feedback)
            results.append(result)

        # 2. Golden Examples 업데이트
        await self.update_golden_examples()

        # 3. 처리 완료 표시
        await self.mark_as_processed(unprocessed)

        return ProcessingResult(
            processed_count=len(results),
            new_golden_examples=sum(1 for r in results if r.became_golden),
            updated_examples=sum(1 for r in results if r.updated_existing)
        )

    async def process_single_feedback(self, feedback: UserFeedback) -> FeedbackResult:
        """개별 피드백 처리"""

        query_history = await self.get_query_history(feedback.query_history_id)

        # 품질 점수 계산
        quality_score = self.calculate_quality_score(
            system_score=query_history.system_quality_score,
            user_rating=feedback.rating,
            accuracy=feedback.accuracy_rating,
            relevance=feedback.relevance_rating,
            has_correction=feedback.corrected_sql is not None
        )

        # Golden Example 후보 판단
        if quality_score >= 0.8 and feedback.rating >= 4:
            return await self.create_or_update_golden_example(
                query_history=query_history,
                feedback=feedback,
                quality_score=quality_score
            )

        # 부정적 피드백 → 안티 패턴 기록
        if quality_score < 0.4 or feedback.rating <= 2:
            await self.record_anti_pattern(query_history, feedback)

        return FeedbackResult(processed=True)

    def calculate_quality_score(
        self,
        system_score: float,
        user_rating: int,
        accuracy: int = None,
        relevance: int = None,
        has_correction: bool = False
    ) -> float:
        """최종 품질 점수 계산"""

        # 가중치
        weights = {
            'system': 0.3,      # 시스템 자동 평가
            'user_rating': 0.4, # 사용자 별점
            'accuracy': 0.15,   # 정확성
            'relevance': 0.15   # 관련성
        }

        # 정규화 (1-5 → 0-1)
        normalized_rating = (user_rating - 1) / 4
        normalized_accuracy = ((accuracy or 3) - 1) / 4
        normalized_relevance = ((relevance or 3) - 1) / 4

        score = (
            weights['system'] * system_score +
            weights['user_rating'] * normalized_rating +
            weights['accuracy'] * normalized_accuracy +
            weights['relevance'] * normalized_relevance
        )

        # 수정이 있으면 페널티 (원본이 완벽하지 않았음)
        if has_correction:
            score *= 0.7

        return score


class GoldenExampleManager:
    """Golden Example 관리"""

    async def create_golden_example(
        self,
        query_history: QueryHistory,
        quality_score: float
    ) -> GoldenExample:
        """새 Golden Example 생성"""

        # 질문 임베딩 생성
        embedding = await self.embedding_service.embed(query_history.user_query)

        # 쿼리 패턴 분석
        patterns = self.analyze_sql_patterns(query_history.generated_sql)

        # 카테고리 자동 분류
        category = await self.classify_query_category(query_history.user_query)

        return await self.repository.create(GoldenExample(
            query_history_id=query_history.id,
            user_query=query_history.user_query,
            user_query_embedding=embedding,
            generated_sql=query_history.generated_sql,
            sql_explanation=query_history.sql_explanation,
            query_category=category,
            difficulty_level=self.assess_difficulty(patterns),
            query_patterns=patterns,
            quality_score=quality_score
        ))

    def analyze_sql_patterns(self, sql: str) -> dict:
        """SQL 패턴 분석"""
        patterns = {
            'has_join': 'JOIN' in sql.upper(),
            'has_subquery': 'SELECT' in sql.upper().split('FROM')[1] if 'FROM' in sql.upper() else False,
            'has_group_by': 'GROUP BY' in sql.upper(),
            'has_window_function': any(fn in sql.upper() for fn in ['OVER(', 'ROW_NUMBER', 'RANK', 'DENSE_RANK']),
            'has_cte': 'WITH' in sql.upper().split('SELECT')[0] if 'SELECT' in sql.upper() else False,
            'aggregations': [fn for fn in ['SUM', 'COUNT', 'AVG', 'MAX', 'MIN'] if fn in sql.upper()],
            'join_count': sql.upper().count('JOIN')
        }
        return patterns
```

##### 처리 스케줄

```yaml
feedback_processing_schedule:
  # 정기 배치 처리
  daily_batch:
    cron: "0 0 * * *"           # 매일 자정
    tasks:
      - process_unprocessed_feedback
      - update_golden_examples
      - cleanup_old_history      # 90일 이상 된 이력 정리
      - generate_analytics_report

  # 실시간 처리 (높은 품질 피드백)
  realtime_trigger:
    conditions:
      - rating >= 5              # 만점 평가
      - has_correction: true     # SQL 수정 제공
    action: immediate_processing

  # 임계치 기반 트리거
  threshold_trigger:
    unprocessed_count: 100       # 100건 누적 시 즉시 처리
```

#### 4.5.4 Similar Query Retrieval

##### 유사 쿼리 검색 서비스

```python
from typing import List, Tuple
import numpy as np

class SimilarQueryService:
    """유사 쿼리 검색 서비스"""

    def __init__(
        self,
        embedding_service: EmbeddingService,
        vector_store: VectorStore,
        min_similarity: float = 0.75,
        max_results: int = 5
    ):
        self.embedding_service = embedding_service
        self.vector_store = vector_store
        self.min_similarity = min_similarity
        self.max_results = max_results

    async def find_similar_queries(
        self,
        user_query: str,
        include_history: bool = True,
        include_golden: bool = True,
        min_quality_score: float = 0.7
    ) -> List[SimilarQueryResult]:
        """
        유사 쿼리 검색

        Args:
            user_query: 새로운 사용자 질문
            include_history: 이력에서도 검색할지
            include_golden: Golden Examples에서 검색할지
            min_quality_score: 최소 품질 점수

        Returns:
            유사도 순으로 정렬된 쿼리 목록
        """

        # 1. 쿼리 임베딩 생성
        query_embedding = await self.embedding_service.embed(user_query)

        results = []

        # 2. Golden Examples에서 검색 (우선)
        if include_golden:
            golden_results = await self.search_golden_examples(
                embedding=query_embedding,
                min_quality=min_quality_score
            )
            results.extend(golden_results)

        # 3. 히스토리에서 검색 (보조)
        if include_history and len(results) < self.max_results:
            history_results = await self.search_history(
                embedding=query_embedding,
                min_quality=min_quality_score,
                exclude_ids=[r.id for r in results]
            )
            results.extend(history_results)

        # 4. 유사도 순 정렬 및 필터링
        results = sorted(results, key=lambda x: x.similarity_score, reverse=True)
        results = [r for r in results if r.similarity_score >= self.min_similarity]

        return results[:self.max_results]

    async def search_golden_examples(
        self,
        embedding: List[float],
        min_quality: float
    ) -> List[SimilarQueryResult]:
        """Golden Examples 벡터 검색"""

        # pgvector 코사인 유사도 검색
        sql = """
        SELECT
            id,
            user_query,
            generated_sql,
            sql_explanation,
            query_category,
            quality_score,
            1 - (user_query_embedding <=> $1::vector) as similarity
        FROM golden_examples
        WHERE is_active = true
          AND quality_score >= $2
        ORDER BY user_query_embedding <=> $1::vector
        LIMIT $3
        """

        rows = await self.db.fetch(sql, embedding, min_quality, self.max_results)

        return [
            SimilarQueryResult(
                id=row['id'],
                source='golden',
                user_query=row['user_query'],
                generated_sql=row['generated_sql'],
                sql_explanation=row['sql_explanation'],
                category=row['query_category'],
                quality_score=row['quality_score'],
                similarity_score=row['similarity']
            )
            for row in rows
        ]


class SimilarQueryResult:
    """유사 쿼리 검색 결과"""
    id: str
    source: Literal['golden', 'history']
    user_query: str
    generated_sql: str
    sql_explanation: str
    category: str
    quality_score: float
    similarity_score: float
```

#### 4.5.5 Agent Integration (Few-shot from History)

##### 향상된 Query Generation Node

```python
async def query_generation_node_with_examples(
    state: AgentState,
    writer: StreamWriter
) -> AgentState:
    """
    유사 쿼리 예제를 활용한 쿼리 생성 노드
    """

    writer({
        "event_type": "step_start",
        "step_id": "query_generation",
        "data": {"message": "유사 쿼리를 검색하고 있습니다...", "icon": "🔍"}
    })

    # 1. 유사 쿼리 검색
    similar_queries = await similar_query_service.find_similar_queries(
        user_query=state["user_query"],
        min_quality_score=0.7
    )

    writer({
        "event_type": "step_progress",
        "step_id": "query_generation",
        "data": {
            "message": f"{len(similar_queries)}개 유사 쿼리 발견",
            "examples_found": len(similar_queries)
        }
    })

    # 2. Few-shot 프롬프트 구성
    few_shot_examples = build_few_shot_examples(similar_queries)

    # 3. 향상된 프롬프트로 쿼리 생성
    prompt = f"""당신은 PostgreSQL 전문가입니다. 사용자의 자연어 질문을 SQL로 변환합니다.

## 데이터베이스 스키마
{state["schema_context"]}

## 유사 질문 예시 (참고용)
{few_shot_examples}

## 사용자 질문
{state["user_query"]}

## 지침
1. 위 유사 예시의 패턴을 참고하되, 현재 질문에 맞게 조정하세요
2. 반드시 SELECT 문만 사용하세요
3. 결과는 관련성 높은 컬럼만 포함하세요
4. ORDER BY를 사용하여 의미 있는 순서로 정렬하세요

## 응답 형식
```sql
[SQL 쿼리]
```

설명: [쿼리에 대한 간단한 설명]
"""

    # 4. LLM 호출 (스트리밍)
    generated_sql = ""
    async for token in llm.astream(prompt):
        generated_sql += token
        writer({
            "event_type": "sql_token",
            "step_id": "query_generation",
            "data": {"token": token, "accumulated": generated_sql}
        })

    # 5. SQL 파싱 및 정리
    sql, explanation = parse_sql_response(generated_sql)

    writer({
        "event_type": "step_complete",
        "step_id": "query_generation",
        "data": {
            "message": "쿼리 생성 완료",
            "used_examples": len(similar_queries),
            "icon": "✅"
        }
    })

    return {
        **state,
        "generated_sql": sql,
        "sql_explanation": explanation,
        "similar_queries_used": [q.id for q in similar_queries],
        "generation_strategy": "few_shot_from_history"
    }


def build_few_shot_examples(similar_queries: List[SimilarQueryResult]) -> str:
    """Few-shot 예제 문자열 생성"""

    if not similar_queries:
        return "유사한 예시가 없습니다."

    examples = []
    for i, query in enumerate(similar_queries[:3], 1):  # 최대 3개
        example = f"""
### 예시 {i} (유사도: {query.similarity_score:.0%})
질문: {query.user_query}
```sql
{query.generated_sql}
```
설명: {query.sql_explanation}
"""
        examples.append(example)

    return "\n".join(examples)
```

##### 수정된 Agent 워크플로우

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                    ENHANCED QUERY GENERATION FLOW                                │
├─────────────────────────────────────────────────────────────────────────────────┤
│                                                                                  │
│  [User Query]                                                                    │
│       │                                                                          │
│       ▼                                                                          │
│  ┌─────────────────────────────────────────────────────────────────────────┐    │
│  │  STEP 2.5: SIMILAR QUERY RETRIEVAL (NEW!)                               │    │
│  │  ┌───────────────────────────────────────────────────────────────────┐  │    │
│  │  │                                                                    │  │    │
│  │  │  1. 사용자 질문 임베딩 생성                                        │  │    │
│  │  │  2. Golden Examples 벡터 검색                                      │  │    │
│  │  │  3. 유사도 ≥ 75% 필터링                                            │  │    │
│  │  │  4. 상위 3개 예제 선택                                             │  │    │
│  │  │                                                                    │  │    │
│  │  │  Found Examples:                                                   │  │    │
│  │  │  ┌─────────────────────────────────────────────────────────────┐  │  │    │
│  │  │  │ 📌 "지난 주 매출 상위 5개 제품" (유사도: 92%)                 │  │  │    │
│  │  │  │ 📌 "이번 달 카테고리별 매출 현황" (유사도: 85%)               │  │  │    │
│  │  │  │ 📌 "최근 한 달 베스트셀러" (유사도: 78%)                      │  │  │    │
│  │  │  └─────────────────────────────────────────────────────────────┘  │  │    │
│  │  │                                                                    │  │    │
│  │  └───────────────────────────────────────────────────────────────────┘  │    │
│  └─────────────────────────────────────────────────────────────────────────┘    │
│       │                                                                          │
│       ▼                                                                          │
│  ┌─────────────────────────────────────────────────────────────────────────┐    │
│  │  STEP 3: QUERY GENERATION (ENHANCED)                                    │    │
│  │  ┌───────────────────────────────────────────────────────────────────┐  │    │
│  │  │                                                                    │  │    │
│  │  │  Prompt Structure:                                                 │  │    │
│  │  │  ┌─────────────────────────────────────────────────────────────┐  │  │    │
│  │  │  │ 1. System Instructions                                       │  │  │    │
│  │  │  │ 2. Schema Context (from Step 2)                             │  │  │    │
│  │  │  │ 3. ⭐ Few-shot Examples (from Step 2.5) ← NEW!               │  │  │    │
│  │  │  │ 4. User Query                                                │  │  │    │
│  │  │  │ 5. Output Format Instructions                                │  │  │    │
│  │  │  └─────────────────────────────────────────────────────────────┘  │  │    │
│  │  │                                                                    │  │    │
│  │  └───────────────────────────────────────────────────────────────────┘  │    │
│  └─────────────────────────────────────────────────────────────────────────┘    │
│                                                                                  │
└─────────────────────────────────────────────────────────────────────────────────┘
```

#### 4.5.6 Feedback API Endpoints

```yaml
# 피드백 API
POST /api/feedback:
  description: 사용자 피드백 제출
  request:
    body:
      query_history_id: string (required)
      feedback_type: "rating" | "correction" | "comment"
      rating: integer (1-5)
      accuracy_rating: integer (1-5, optional)
      relevance_rating: integer (1-5, optional)
      usefulness_rating: integer (1-5, optional)
      corrected_sql: string (optional)
      correction_reason: string (optional)
      comment: string (optional)
  response:
    feedback_id: string
    message: string

GET /api/feedback/{query_history_id}:
  description: 특정 쿼리에 대한 피드백 조회
  response:
    feedbacks: List[FeedbackResponse]

# 유사 쿼리 API
GET /api/similar-queries:
  description: 유사 쿼리 검색 (디버깅/테스트용)
  params:
    query: string
    min_similarity: float (default: 0.75)
    limit: integer (default: 5)
  response:
    results: List[SimilarQueryResult]

# Golden Examples 관리 API (관리자용)
GET /api/admin/golden-examples:
  description: Golden Examples 목록 조회
  params:
    category: string (optional)
    min_quality: float (optional)
    limit: integer (default: 50)
  response:
    examples: List[GoldenExample]
    total_count: integer

PUT /api/admin/golden-examples/{id}:
  description: Golden Example 수정
  request:
    is_active: boolean
    quality_score: float
    query_category: string
  response:
    updated: GoldenExample

DELETE /api/admin/golden-examples/{id}:
  description: Golden Example 비활성화
  response:
    success: boolean

# 분석 API
GET /api/analytics/feedback:
  description: 피드백 분석 통계
  params:
    start_date: date
    end_date: date
  response:
    total_feedbacks: integer
    avg_rating: float
    rating_distribution: dict
    correction_rate: float
    golden_examples_created: integer
```

#### 4.5.7 성능 지표 및 모니터링

```yaml
feedback_metrics:
  collection:
    - feedback_submission_rate       # 피드백 제출률
    - avg_rating_per_day             # 일평균 평점
    - correction_submission_rate     # SQL 수정 제출률
    - time_to_feedback               # 결과 확인 후 피드백까지 시간

  processing:
    - feedback_processing_latency    # 피드백 처리 시간
    - golden_example_creation_rate   # Golden Example 생성률
    - batch_processing_duration      # 배치 처리 소요 시간

  quality_improvement:
    - query_success_rate_trend       # 쿼리 성공률 추이
    - avg_quality_score_trend        # 평균 품질 점수 추이
    - similar_query_hit_rate         # 유사 쿼리 검색 적중률
    - few_shot_improvement_rate      # Few-shot 적용 시 품질 향상률

monitoring_alerts:
  - condition: "avg_rating < 3.0 for 24h"
    action: "notify_admin"
    severity: "warning"

  - condition: "feedback_processing_queue > 500"
    action: "trigger_immediate_processing"
    severity: "info"

  - condition: "golden_examples_count < 50"
    action: "notify_admin"
    severity: "info"
```

---

## 5. LangGraph Tools

### 5.1 Tool Definitions

| Tool Name | Input | Output | Description |
|-----------|-------|--------|-------------|
| `schema_search` | query: str, top_k: int | List[SchemaDoc] | ChromaDB에서 관련 스키마 검색 |
| `query_generator` | context: str, user_query: str | SQLResult | SQL 쿼리 생성 (few-shot) |
| `query_validator` | sql: str | ValidationResult | 문법 검증 + DML 차단 |
| `query_executor` | sql: str, timeout: int | QueryResult | PostgreSQL 쿼리 실행 |
| `data_visualizer` | data: List[dict], hint: str | ChartConfig | 차트 설정 생성 |
| `query_evaluator` | sql: str, result: QueryResult, user_query: str | EvaluationResult | 쿼리 품질 평가 |

### 5.2 Tool Implementation Examples

```python
@tool
def schema_search(query: str, top_k: int = 5) -> List[SchemaDoc]:
    """
    ChromaDB에서 사용자 쿼리와 관련된 테이블/컬럼 정보를 검색합니다.

    Args:
        query: 사용자의 자연어 질문
        top_k: 반환할 최대 결과 수

    Returns:
        관련 스키마 문서 리스트
    """
    results = chroma_client.query(
        query_texts=[query],
        n_results=top_k
    )
    return [SchemaDoc(**doc) for doc in results]

@tool
def query_validator(sql: str) -> ValidationResult:
    """
    SQL 쿼리의 문법과 안전성을 검증합니다.
    DML 문(INSERT, UPDATE, DELETE, DROP)은 차단됩니다.
    """
    # DML 차단
    dangerous_keywords = ['INSERT', 'UPDATE', 'DELETE', 'DROP', 'TRUNCATE', 'ALTER']
    sql_upper = sql.upper()

    for keyword in dangerous_keywords:
        if keyword in sql_upper:
            return ValidationResult(
                is_valid=False,
                errors=[f"DML statement '{keyword}' is not allowed"]
            )

    # 문법 검증 (EXPLAIN으로 테스트)
    try:
        with db.connect() as conn:
            conn.execute(f"EXPLAIN {sql}")
        return ValidationResult(is_valid=True, errors=[])
    except Exception as e:
        return ValidationResult(is_valid=False, errors=[str(e)])
```

---

## 6. API Endpoints

### 6.1 Chat API

```yaml
POST /api/chat:
  description: 채팅 메시지 처리 (스트리밍 지원)
  request:
    body:
      message: string
      session_id: string
      stream: boolean (default: true)
  response:
    stream: true
    content:
      - type: "thinking" | "sql" | "result" | "chart" | "error"
        data: object

GET /api/chat/history/{session_id}:
  description: 채팅 이력 조회
  response:
    messages: List[ChatMessage]
```

### 6.2 Schema API

```yaml
POST /api/schema/sync:
  description: DB 스키마 동기화 (전체)
  response:
    synced_tables: int
    synced_columns: int
    duration_ms: int

GET /api/schema/search:
  description: 스키마 검색
  params:
    q: string
    top_k: int (default: 5)
  response:
    results: List[SchemaDoc]

GET /api/schema/tables:
  description: 전체 테이블 목록
  response:
    tables: List[TableInfo]
```

### 6.3 Query API

```yaml
POST /api/query/execute:
  description: SQL 쿼리 직접 실행 (관리자용)
  request:
    sql: string
    timeout_sec: int (default: 30)
  response:
    data: List[dict]
    columns: List[ColumnInfo]
    row_count: int
    execution_time_ms: int

POST /api/query/explain:
  description: 쿼리 실행 계획 조회
  request:
    sql: string
  response:
    plan: string
    estimated_cost: float
```

### 6.4 Evaluation API

```yaml
GET /api/eval/history:
  description: 평가 이력 조회
  params:
    limit: int (default: 50)
    min_score: float
  response:
    evaluations: List[EvaluationRecord]

GET /api/eval/stats:
  description: 평가 통계
  response:
    avg_score: float
    success_rate: float
    avg_execution_time_ms: int
    total_queries: int
```

---

## 7. Security Considerations

### 7.1 Query Safety

| 보안 항목 | 구현 방법 |
|-----------|-----------|
| DML 차단 | INSERT, UPDATE, DELETE, DROP, TRUNCATE, ALTER 키워드 필터링 |
| 실행 타임아웃 | 기본 30초, 최대 60초 |
| Row Limit | 기본 1000행, 최대 10000행 |
| 쿼리 로깅 | 모든 쿼리 실행 기록 및 감사 로그 |

### 7.2 API Security

| 보안 항목 | 구현 방법 |
|-----------|-----------|
| 인증 | JWT 토큰 기반 인증 |
| Rate Limiting | 분당 60 요청 제한 |
| CORS | 허용된 도메인만 접근 |
| Input Validation | Pydantic 모델 기반 검증 |

### 7.3 Data Protection

| 보안 항목 | 구현 방법 |
|-----------|-----------|
| 민감 데이터 마스킹 | PII 컬럼 자동 감지 및 마스킹 |
| 접근 제어 | 테이블/컬럼 단위 접근 권한 설정 |
| 암호화 | TLS 통신, DB 연결 암호화 |

---

## 8. Project Structure

```
apslens/
├── docs/
│   └── PRD.md
├── backend/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py                 # FastAPI 앱 엔트리포인트
│   │   ├── config.py               # 설정 관리
│   │   ├── api/
│   │   │   ├── __init__.py
│   │   │   ├── chat.py             # 채팅 API
│   │   │   ├── schema.py           # 스키마 API
│   │   │   ├── query.py            # 쿼리 API
│   │   │   └── evaluation.py       # 평가 API
│   │   ├── agents/
│   │   │   ├── __init__.py
│   │   │   ├── graph.py            # LangGraph 워크플로우
│   │   │   ├── nodes.py            # 그래프 노드 정의
│   │   │   ├── state.py            # State 정의
│   │   │   └── tools/
│   │   │       ├── __init__.py
│   │   │       ├── schema_search.py
│   │   │       ├── query_generator.py
│   │   │       ├── query_validator.py
│   │   │       ├── query_executor.py
│   │   │       ├── data_visualizer.py
│   │   │       └── query_evaluator.py
│   │   ├── services/
│   │   │   ├── __init__.py
│   │   │   ├── schema_sync.py      # 스키마 동기화
│   │   │   ├── vector_store.py     # ChromaDB 관리
│   │   │   └── database.py         # PostgreSQL 연결
│   │   └── models/
│   │       ├── __init__.py
│   │       ├── chat.py
│   │       ├── schema.py
│   │       └── evaluation.py
│   ├── tests/
│   ├── pyproject.toml
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── App.vue
│   │   ├── main.ts
│   │   ├── components/
│   │   │   ├── ChatWindow.vue
│   │   │   ├── ChartView.vue
│   │   │   ├── TableView.vue
│   │   │   └── SqlDisplay.vue
│   │   ├── composables/
│   │   │   ├── useChat.ts
│   │   │   └── useChart.ts
│   │   └── types/
│   │       └── index.ts
│   ├── package.json
│   ├── vite.config.ts
│   └── Dockerfile
├── docker-compose.yml
├── .env.example
└── README.md
```

---

## 9. Development Phases

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                           DEVELOPMENT ROADMAP                                    │
├─────────────────────────────────────────────────────────────────────────────────┤
│                                                                                  │
│  Phase 1          Phase 2          Phase 3          Phase 4          Phase 5    │
│  Foundation       Agent Core       Feedback         Learning         Production │
│  ─────────        ──────────       Loop             System           Ready      │
│                                                                                  │
│  [████████]  →   [████████]  →   [████████]  →   [████████]  →   [████████]    │
│                                                                                  │
│  • 프로젝트 설정   • 다층 검증      • UI 피드백      • Golden Examples • 보안      │
│  • 스키마 벡터화   • 재시도 로직    • 이력 저장      • 유사 쿼리 검색   • 모니터링   │
│  • 기본 Agent     • 시각화         • 피드백 API     • Few-shot 통합   • 배포      │
│  • 기본 UI        • 스트리밍       • 평가 시스템    • 배치 처리       • 문서화    │
│                                                                                  │
└─────────────────────────────────────────────────────────────────────────────────┘
```

---

### Phase 1: Foundation (MVP)
> **목표**: 기본 동작하는 NL2SQL 시스템 구축
> **예상 산출물**: 자연어 → SQL 변환 → 결과 표시 가능한 프로토타입

#### 1.1 프로젝트 구조 설정
- [ ] 모노레포 구조 설정 (backend/, frontend/)
- [ ] Python 환경 설정 (pyproject.toml, Poetry/uv)
- [ ] Vue 3 프로젝트 설정 (Vite, TypeScript)
- [ ] Docker Compose 기본 설정 (PostgreSQL, ChromaDB)
- [ ] 환경 변수 관리 (.env.example)

#### 1.2 스키마 벡터화 시스템
- [ ] PostgreSQL 메타데이터 추출 서비스
  - [ ] 테이블/컬럼 정보 추출
  - [ ] FK 관계 추출
  - [ ] 인덱스 정보 추출
- [ ] ChromaDB 연동
  - [ ] 스키마 임베딩 생성 (OpenAI text-embedding-3-small)
  - [ ] 벡터 저장 및 검색
- [ ] 스키마 동기화 API (`POST /api/schema/sync`)

#### 1.3 기본 LangGraph Agent
- [ ] AgentState 정의
- [ ] 기본 노드 구현
  - [ ] Entry Node (입력 검증)
  - [ ] Schema Search Node (벡터 검색)
  - [ ] Query Generation Node (LLM 호출)
  - [ ] Execution Node (PostgreSQL 실행)
- [ ] 기본 그래프 구성 (선형 플로우)
- [ ] OpenAI API 연동

#### 1.4 FastAPI 백엔드
- [ ] 프로젝트 구조 (app/, api/, services/, models/)
- [ ] Chat API 기본 엔드포인트 (`POST /api/chat`)
- [ ] Schema API (`GET /api/schema/tables`, `GET /api/schema/search`)
- [ ] CORS 설정
- [ ] 에러 핸들링

#### 1.5 Vue 3 기본 UI
- [ ] @aivue/chatbot 통합
- [ ] 채팅 입력/출력 기본 UI
- [ ] SQL 결과 테이블 표시 (기본)
- [ ] API 연동 (Axios/Fetch)

**✅ Phase 1 완료 기준**:
- 자연어 질문 입력 → SQL 생성 → 실행 → 결과 테이블 표시 가능

---

### Phase 2: Agent Core Features
> **목표**: 견고한 Agent 워크플로우 및 사용자 경험 향상
> **예상 산출물**: 검증/재시도/시각화가 포함된 완성된 Agent

#### 2.1 다층 검증 시스템 (Validation Node)
- [ ] Layer 1: Safety Check (DML 차단)
- [ ] Layer 2: Syntax Validation (EXPLAIN)
- [ ] Layer 3: Execution Test (LIMIT 1 테스트)
- [ ] Layer 4: Result Validation (결과 검증)
- [ ] ValidationLayer 모델 구현

#### 2.2 Critique & 재시도 로직
- [ ] Critique Node 구현 (LLM 자체 평가)
- [ ] 조건부 엣지 구현 (Pass/Fail/NeedsReview)
- [ ] 재시도 전략 구현
  - [ ] Semantic 검색 → Expanded 검색 → Full Context
- [ ] 최대 재시도 횟수 관리 (기본 3회)
- [ ] Error Handler Node 구현

#### 2.3 진행 상태 스트리밍
- [ ] StreamWriter 통합
- [ ] StreamEvent 타입 정의
- [ ] 단계별 진행 상태 이벤트 발행
  - [ ] step_start, step_progress, step_complete, step_error
- [ ] SQL 토큰 스트리밍 (sql_token)
- [ ] FastAPI SSE (Server-Sent Events) 엔드포인트

#### 2.4 데이터 시각화
- [ ] Visualization Node 구현
- [ ] 자동 차트 타입 추천 로직
- [ ] ECharts 통합 (Vue)
- [ ] ChartConfig 생성 로직
- [ ] 차트 컴포넌트 (Bar, Line, Pie, Table)

#### 2.5 프론트엔드 개선
- [ ] 진행 상태 UI 컴포넌트 (StepIndicator)
- [ ] SQL 코드 하이라이팅 (Prism.js/Shiki)
- [ ] 차트 뷰어 컴포넌트
- [ ] 테이블 뷰어 (페이지네이션, 정렬)
- [ ] 에러 표시 UI

**✅ Phase 2 완료 기준**:
- 쿼리 검증 실패 시 자동 재시도
- 실시간 진행 상태 표시
- 결과를 차트/표로 시각화

---

### Phase 3: Feedback Collection & Evaluation
> **목표**: 사용자 피드백 수집 및 쿼리 품질 평가 체계 구축
> **예상 산출물**: 피드백 수집 UI, 이력 저장, 평가 시스템

#### 3.1 Query History 저장
- [ ] query_history 테이블 생성
- [ ] pgvector 확장 설치 및 설정
- [ ] 쿼리 임베딩 저장 로직
- [ ] 이력 저장 서비스 구현
- [ ] 이력 조회 API

#### 3.2 사용자 피드백 UI
- [ ] user_feedback 테이블 생성
- [ ] 인라인 피드백 컴포넌트
  - [ ] 별점 (1-5)
  - [ ] 좋아요/개선필요 버튼
- [ ] SQL 수정 모달
  - [ ] SQL 에디터 (Monaco Editor/CodeMirror)
  - [ ] 수정 이유 입력
  - [ ] 실행 테스트 기능
- [ ] 상세 평가 폼 (정확성, 관련성, 유용성)

#### 3.3 피드백 API
- [ ] `POST /api/feedback` - 피드백 제출
- [ ] `GET /api/feedback/{query_history_id}` - 피드백 조회
- [ ] 피드백 유효성 검증

#### 3.4 시스템 평가 (Evaluation Node)
- [ ] Evaluation Node 구현
- [ ] 품질 점수 계산 로직
  - [ ] 실행 성공 (30%)
  - [ ] 결과 정확성 (35%)
  - [ ] 성능 (15%)
  - [ ] LLM 자체 평가 (20%)
- [ ] QueryEvaluation 모델 구현
- [ ] 평가 결과 저장

#### 3.5 평가 대시보드 (관리자용)
- [ ] 평가 통계 API (`GET /api/analytics/feedback`)
- [ ] 대시보드 UI
  - [ ] 일별/주별 성공률 추이
  - [ ] 평균 품질 점수 그래프
  - [ ] 피드백 분포 차트

**✅ Phase 3 완료 기준**:
- 사용자가 쿼리 결과에 피드백 제출 가능
- 모든 쿼리 이력이 저장됨
- 관리자 대시보드에서 품질 지표 확인 가능

---

### Phase 4: Feedback Learning System
> **목표**: 피드백 기반 학습으로 쿼리 품질 지속 개선
> **예상 산출물**: Golden Examples, 유사 쿼리 검색, Few-shot 통합

#### 4.1 Golden Examples 시스템
- [ ] golden_examples 테이블 생성
- [ ] GoldenExampleManager 구현
- [ ] 품질 점수 계산 로직 (시스템 + 사용자 피드백)
- [ ] Golden Example 승격 조건 (score ≥ 0.8, rating ≥ 4)
- [ ] SQL 패턴 분석 (JOIN, GROUP BY, CTE 등)
- [ ] 카테고리 자동 분류

#### 4.2 피드백 배치 처리
- [ ] FeedbackProcessor 구현
- [ ] 배치 스케줄러 설정 (매일 자정)
- [ ] 임계치 기반 트리거 (100건 누적)
- [ ] 실시간 처리 (만점 평가, SQL 수정)
- [ ] 안티 패턴 기록

#### 4.3 유사 쿼리 검색
- [ ] SimilarQueryService 구현
- [ ] pgvector 코사인 유사도 검색
- [ ] Golden Examples 우선 검색
- [ ] 유사도 임계값 필터링 (≥ 75%)
- [ ] 검색 결과 캐싱

#### 4.4 Few-shot 프롬프트 통합
- [ ] Query Generation Node 개선
- [ ] build_few_shot_examples 함수 구현
- [ ] 동적 프롬프트 구성
- [ ] 유사 쿼리 사용 로깅

#### 4.5 Golden Examples 관리 API
- [ ] `GET /api/admin/golden-examples` - 목록 조회
- [ ] `PUT /api/admin/golden-examples/{id}` - 수정
- [ ] `DELETE /api/admin/golden-examples/{id}` - 비활성화
- [ ] 관리자 UI (Golden Examples CRUD)

#### 4.6 성능 지표 모니터링
- [ ] few_shot_improvement_rate 측정
- [ ] similar_query_hit_rate 측정
- [ ] 품질 향상 추이 대시보드

**✅ Phase 4 완료 기준**:
- 고품질 쿼리가 Golden Examples로 자동 승격
- 새 쿼리 시 유사 예제가 Few-shot으로 활용됨
- 시간이 지날수록 쿼리 품질 향상 확인 가능

---

### Phase 5: Production Ready
> **목표**: 프로덕션 배포 준비 완료
> **예상 산출물**: 보안, 모니터링, 배포 파이프라인 완비

#### 5.1 보안 강화
- [ ] JWT 인증 구현
- [ ] API Rate Limiting
- [ ] CORS 설정 강화
- [ ] 입력 검증 강화 (Pydantic)
- [ ] SQL Injection 방어 (이미 SELECT만 허용)
- [ ] 민감 데이터 마스킹
- [ ] 감사 로그 (Audit Log)

#### 5.2 모니터링 및 로깅
- [ ] 구조화된 로깅 (structlog)
- [ ] 메트릭 수집 (Prometheus)
- [ ] 대시보드 (Grafana)
- [ ] 알림 설정 (Slack/Email)
- [ ] 에러 트래킹 (Sentry)

#### 5.3 성능 최적화
- [ ] 응답 캐싱 (Redis)
- [ ] 커넥션 풀링 최적화
- [ ] 벡터 검색 인덱스 튜닝
- [ ] 프론트엔드 번들 최적화

#### 5.4 배포
- [ ] Dockerfile 최적화 (멀티스테이지)
- [ ] docker-compose.prod.yml
- [ ] CI/CD 파이프라인 (GitHub Actions)
- [ ] 환경별 설정 관리
- [ ] 헬스체크 엔드포인트

#### 5.5 문서화
- [ ] API 문서 (OpenAPI/Swagger)
- [ ] 사용자 가이드
- [ ] 관리자 가이드
- [ ] 개발자 문서
- [ ] README 업데이트

**✅ Phase 5 완료 기준**:
- 프로덕션 환경에 안전하게 배포 가능
- 모니터링 및 알림 시스템 가동
- 문서화 완료

---

### Phase Summary

| Phase | 주요 목표 | 핵심 산출물 | 의존성 |
|-------|----------|-------------|--------|
| **Phase 1** | 기본 동작 | MVP 프로토타입 | - |
| **Phase 2** | Agent 완성 | 검증/재시도/시각화 | Phase 1 |
| **Phase 3** | 피드백 수집 | UI, 이력, 평가 | Phase 2 |
| **Phase 4** | 학습 시스템 | Golden Examples, Few-shot | Phase 3 |
| **Phase 5** | 프로덕션 | 보안, 모니터링, 배포 | Phase 4 |

---

## 10. Success Metrics

| 지표 | 목표 |
|------|------|
| 쿼리 성공률 | > 85% |
| 평균 응답 시간 | < 5초 |
| 사용자 만족도 (쿼리 정확성) | > 80% |
| 시스템 가용성 | > 99.5% |

---

## Appendix

### A. References
- [@aivue/chatbot](https://www.npmjs.com/package/@aivue/chatbot) - Vue Chatbot UI
- [LangGraph Documentation](https://langchain-ai.github.io/langgraph/)
- [NL2SQL with LangGraph Reflection](https://medium.com/ibm-data-ai/nl2sql-with-langgraph-reflection-agent-generating-and-critiquing-mysql-queries-8f68a2af5bb9)
- [Building SQL Agents with LangGraph](https://www.enablerminds.com/post/building-intelligent-sql-query-agents-with-langgraph-a-practical-guide)

### B. Glossary
- **NL2SQL**: Natural Language to SQL
- **Vector DB**: 벡터 임베딩 저장소
- **LangGraph**: LangChain의 상태 기반 에이전트 프레임워크
- **ChromaDB**: 오픈소스 벡터 데이터베이스
