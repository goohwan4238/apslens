# Deep Agent V5 아키텍처 문서

## 1. 전체 시스템 구조

```
┌─────────────────────────────────────────────────────────────────────────┐
│                           Frontend (Vue.js)                             │
│  ┌──────────────┐  ┌───────────────┐  ┌─────────────────────────────┐  │
│  │ DeepChatView │  │ deepChat.ts   │  │ ResultViewer / ChatMessage  │  │
│  │   (UI)       │  │ (Pinia Store) │  │ (결과 표시 컴포넌트)         │  │
│  └──────┬───────┘  └───────┬───────┘  └─────────────────────────────┘  │
│         │                  │                                            │
│         │    SSE 스트림    │                                            │
└─────────┼──────────────────┼────────────────────────────────────────────┘
          │                  │
          ▼                  ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                         Backend (FastAPI)                               │
│                                                                         │
│  ┌─────────────────────────────────────────────────────────────────┐   │
│  │                    SSE Adapter (sse_adapter.py)                  │   │
│  │  - deepagents 이벤트 → V3 호환 SSE 이벤트 변환                   │   │
│  │  - 상태 추적 (todos, sql_result, viz_result 등)                  │   │
│  │  - complete 이벤트 생성 (모든 결과 포함)                         │   │
│  └──────────────────────────────┬──────────────────────────────────┘   │
│                                 │                                       │
│  ┌──────────────────────────────▼──────────────────────────────────┐   │
│  │              Deep Agent (LangGraph + deepagents)                 │   │
│  │                                                                  │   │
│  │   ┌────────────────────────────────────────────────────────┐    │   │
│  │   │                    Main Agent                           │    │   │
│  │   │  시스템 프롬프트: MAIN_AGENT_SYSTEM_PROMPT              │    │   │
│  │   │                                                         │    │   │
│  │   │  도구:                                                  │    │   │
│  │   │  - analyze_intent: 의도 분석 및 복잡도 평가             │    │   │
│  │   │  - search_glossary: 도메인 용어집 검색                  │    │   │
│  │   │  - ask_user: 사용자에게 질문 (HITL)                     │    │   │
│  │   │  - evaluate_result: 결과 품질 평가                      │    │   │
│  │   │  - write_todos: 작업 계획 수립                          │    │   │
│  │   │  - task(): SubAgent 위임                                │    │   │
│  │   └────────────────────────────────────────────────────────┘    │   │
│  │                           │                                      │   │
│  │                           │ task() 호출                          │   │
│  │                           ▼                                      │   │
│  │   ┌────────────────────────────────────────────────────────┐    │   │
│  │   │                    SubAgents                            │    │   │
│  │   │                                                         │    │   │
│  │   │  ┌─────────────────┐  ┌─────────────────┐              │    │   │
│  │   │  │   sql-expert    │  │   viz-expert    │              │    │   │
│  │   │  │                 │  │                 │              │    │   │
│  │   │  │ 도구:           │  │ 도구:           │              │    │   │
│  │   │  │ - sql_query     │  │ - visualize     │              │    │   │
│  │   │  └─────────────────┘  └─────────────────┘              │    │   │
│  │   │                                                         │    │   │
│  │   │  ┌─────────────────┐                                   │    │   │
│  │   │  │ python-analyst  │                                   │    │   │
│  │   │  │                 │                                   │    │   │
│  │   │  │ 도구:           │                                   │    │   │
│  │   │  │ - python_analysis│                                  │    │   │
│  │   │  └─────────────────┘                                   │    │   │
│  │   └────────────────────────────────────────────────────────┘    │   │
│  └──────────────────────────────────────────────────────────────────┘   │
│                                                                         │
│  ┌─────────────────────────────────────────────────────────────────┐   │
│  │                    서비스 계층                                   │   │
│  │                                                                  │   │
│  │  - DomainKnowledgeService: 도메인 용어집/컬럼 코드 관리          │   │
│  │  - KeywordMappingService: 키워드 매핑 (하이브리드 검색)          │   │
│  │  - Database Service: 타겟 DB 연결 및 쿼리 실행                   │   │
│  └─────────────────────────────────────────────────────────────────┘   │
│                                                                         │
└─────────────────────────────────────────────────────────────────────────┘
```

## 2. 주요 파일 구조

```
backend/app/agents/deep/
├── harness/
│   ├── agent_factory.py      # Deep Agent 생성 (시스템 프롬프트 포함)
│   ├── sse_adapter.py        # SSE 이벤트 변환 및 상태 관리
│   ├── tools.py              # 도구 팩토리 함수들
│   ├── subagents.py          # SubAgent 정의 및 시스템 프롬프트
│   └── result_cache.py       # 결과 캐싱
├── subagents/
│   ├── sql_expert_v2.py      # SQL 생성 및 실행 로직
│   ├── viz_expert_v2.py      # 차트 설정 생성 로직
│   └── python_analyst.py     # Python 분석 실행 로직
├── tools/
│   └── search_glossary.py    # 도메인 용어집 검색 도구
└── handlers/
    ├── approval.py           # 승인 핸들러
    └── clarification.py      # 명확화 핸들러

frontend/src/
├── stores/
│   └── deepChat.ts           # Pinia 스토어 (SSE 처리, 상태 관리)
├── views/
│   └── DeepChatView.vue      # 채팅 UI
└── components/
    ├── ResultViewer.vue      # 결과/차트 표시
    └── deep/
        ├── DeepAgentProgress.vue  # 진행 상황 표시
        └── PlanApprovalPanel.vue  # 계획 승인 패널
```

## 3. 실행 흐름 (Flow)

### 3.1 기본 질문 처리 흐름

```
사용자: "대구지역 제품카테고리별 구매비중을 보여줘"
                    │
                    ▼
┌─────────────────────────────────────────────────────────────────┐
│ 1. Frontend → Backend API 호출                                  │
│    POST /api/deep/chat/stream                                   │
│    Body: { message, thread_id, session_id }                     │
└────────────────────────────┬────────────────────────────────────┘
                             │
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│ 2. SSEAdapter 초기화                                            │
│    - thread_id, session_id 설정                                 │
│    - 상태 초기화 (todos=[], sql_result=None, viz_result=None)   │
│    - START 이벤트 전송                                          │
└────────────────────────────┬────────────────────────────────────┘
                             │
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│ 3. Main Agent 실행 (agent.astream())                            │
│                                                                 │
│    Step 1: analyze_intent 호출                                  │
│    → "의도: comparison, 복잡도: 3"                              │
│    → SSE: INTENT_ANALYSIS 이벤트                                │
│                                                                 │
│    Step 2: search_glossary 호출 ⭐ 중요!                        │
│    → "대구" 검색 → city='Daegu' 매핑 발견                       │
│    → "제품카테고리" 검색 → products.category 관련 정보 발견     │
│    → domain_context 생성 (한국어→영어 매핑 포함)                │
│    → SSE: THINKING 이벤트                                       │
│                                                                 │
│    Step 3: write_todos 호출                                     │
│    → 계획: ["도메인 검색", "SQL 실행", "시각화"]                 │
│    → SSE: PLAN_CREATED 이벤트                                   │
│    → __interrupt__ (계획 승인 대기)                             │
│    → SSE: WAITING_APPROVAL (type=plan) 이벤트                   │
└────────────────────────────┬────────────────────────────────────┘
                             │
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│ 4. 사용자 승인                                                  │
│    Frontend에서 "승인" 클릭 → POST /api/deep/chat/approve       │
└────────────────────────────┬────────────────────────────────────┘
                             │
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│ 5. Main Agent 재개 (agent.astream() 계속)                       │
│                                                                 │
│    Step 4: task("sql-expert") 호출                              │
│    → SSE: SUBAGENT_START 이벤트                                 │
│    → SSE: TODO_UPDATE (status=in_progress) 이벤트               │
│                                                                 │
│    ┌─────────────────────────────────────────────────────────┐  │
│    │ SQL Expert SubAgent                                     │  │
│    │                                                         │  │
│    │ sql_query(                                              │  │
│    │   question="대구지역 제품카테고리별 구매비중",           │  │
│    │   domain_context="... city='Daegu' ..."  ⭐             │  │
│    │ )                                                       │  │
│    │                                                         │  │
│    │ 내부 처리:                                              │  │
│    │ 1. _search_schema() - 관련 테이블 검색                  │  │
│    │ 2. _generate_sql() - SQL 생성 (LLM 호출)                │  │
│    │    → domain_context의 매핑 정보 사용                    │  │
│    │    → WHERE city = 'Daegu' (한국어 아님!)                │  │
│    │ 3. _execute_sql() - SQL 실행                            │  │
│    │ 4. _evaluate_result() - 결과 평가                       │  │
│    │                                                         │  │
│    │ 결과: { sql, data, columns, row_count, ... }            │  │
│    └─────────────────────────────────────────────────────────┘  │
│                                                                 │
│    → SSE: SQL_RESULT 이벤트                                     │
│    → SSE: INTERMEDIATE_RESULT 이벤트                            │
│    → SSE: TODO_UPDATE (status=completed) 이벤트                 │
│    → SSE: SUBAGENT_COMPLETE 이벤트                              │
│                                                                 │
│    Step 5: task("viz-expert") 호출                              │
│    → SSE: SUBAGENT_START 이벤트                                 │
│                                                                 │
│    ┌─────────────────────────────────────────────────────────┐  │
│    │ Viz Expert SubAgent                                     │  │
│    │                                                         │  │
│    │ visualize(                                              │  │
│    │   user_query="대구지역 제품카테고리별 구매비중",         │  │
│    │   data=[...SQL 결과...],                                │  │
│    │   columns=[...]                                         │  │
│    │ )                                                       │  │
│    │                                                         │  │
│    │ 결과: { chart_type, chart_config, chart_title, ... }    │  │
│    └─────────────────────────────────────────────────────────┘  │
│                                                                 │
│    → SSE: VIZ_RESULT 이벤트                                     │
│    → SSE: SUBAGENT_COMPLETE 이벤트                              │
└────────────────────────────┬────────────────────────────────────┘
                             │
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│ 6. 완료                                                         │
│                                                                 │
│    SSEAdapter.get_complete_event() 호출                         │
│    → SSE: COMPLETE 이벤트                                       │
│       {                                                         │
│         sql_results: [...],                                     │
│         viz_results: [...],                                     │
│         sql_result: {...},  // 호환성                           │
│         viz_result: {...},  // 호환성                           │
│         todos: [...],                                           │
│         execution_log: [...]                                    │
│       }                                                         │
└────────────────────────────┬────────────────────────────────────┘
                             │
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│ 7. Frontend 처리 (deepChat.ts)                                  │
│                                                                 │
│    handleComplete(event, assistantMessage)                      │
│    → assistantMessage.result = sqlResult                        │
│    → assistantMessage.visualization = vizResult                 │
│    → messages.value.push(assistantMessage)                      │
│                                                                 │
│    DeepChatView.vue 렌더링                                      │
│    → ResultViewer 컴포넌트로 결과 + 차트 표시                   │
└─────────────────────────────────────────────────────────────────┘
```

## 4. 핵심 컴포넌트 상세

### 4.1 SSEAdapter (sse_adapter.py)

**역할**: deepagents의 내부 이벤트를 Frontend가 이해할 수 있는 SSE 이벤트로 변환

**주요 상태**:
```python
self.todos: List[Dict]          # 작업 계획
self.sql_result: Dict           # 마지막 SQL 결과
self.viz_result: Dict           # 마지막 시각화 결과
self.sql_results: List[Dict]    # 모든 SQL 결과 (V5)
self.viz_results: List[Dict]    # 모든 시각화 결과 (V5)
self.is_interrupted: bool       # 인터럽트 상태
```

**이벤트 매핑**:
| deepagents 이벤트 | SSE 이벤트 |
|------------------|-----------|
| write_todos 호출 | PLAN_CREATED |
| __interrupt__ (write_todos) | WAITING_APPROVAL (type=plan) |
| task() 호출 | SUBAGENT_START |
| sql_query 결과 | SQL_RESULT |
| visualize 결과 | VIZ_RESULT |
| 스트림 종료 | COMPLETE |

### 4.2 Main Agent 도구

| 도구 | 파일 | 역할 |
|-----|------|------|
| analyze_intent | tools.py | 질문 의도 분석, 복잡도 평가 |
| search_glossary | search_glossary.py | 도메인 용어 검색, 한국어→영어 매핑 |
| ask_user | tools.py | 사용자에게 명확화 질문 (HITL) |
| evaluate_result | tools.py | 결과 품질 평가 |
| write_todos | deepagents 내장 | 작업 계획 수립 |
| task() | deepagents 내장 | SubAgent 위임 |

### 4.3 SubAgents

| SubAgent | 도구 | 역할 |
|----------|-----|------|
| sql-expert | sql_query | SQL 생성 및 실행 |
| viz-expert | visualize | 차트 설정 생성 |
| python-analyst | python_analysis | Python 분석 (상관관계, 예측 등) |

## 5. 한국어→영어 매핑 흐름

```
사용자 질문: "대구 고객들의 카테고리별 구매비중"
                    │
                    ▼
┌─────────────────────────────────────────────────────────────────┐
│ search_glossary("대구 고객들의 카테고리별 구매비중")            │
│                                                                 │
│ 1. search_column_codes_by_display_name("대구")                  │
│    → column_value_codes 테이블에서 검색                         │
│    → display_name='대구' → code_value='Daegu' 발견              │
│    → related_tables에 'customers' 추가                          │
│                                                                 │
│ 2. get_column_codes_for_tables(['customers', ...])              │
│    → customers.city의 모든 매핑 가져옴                          │
│                                                                 │
│ 3. domain_context 생성:                                         │
│    """                                                          │
│    ## 컬럼 값 코드 (한국어 ↔ 영어 매핑)                         │
│    **중요**: SQL WHERE 조건에서 반드시 code_value(영문)를 사용!  │
│                                                                 │
│    ### customers.city                                           │
│    - 'Seoul' = 서울                                             │
│    - 'Busan' = 부산                                             │
│    - 'Daegu' = 대구  ⭐                                         │
│    ...                                                          │
│    """                                                          │
└────────────────────────────┬────────────────────────────────────┘
                             │
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│ sql-expert 호출 시 domain_context 전달                          │
│                                                                 │
│ sql_query(                                                      │
│   question="대구 고객들의 카테고리별 구매비중",                  │
│   domain_context="... 'Daegu' = 대구 ..."                       │
│ )                                                               │
└────────────────────────────┬────────────────────────────────────┘
                             │
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│ SQL 생성 (sql_expert_v2.py의 _generate_sql)                     │
│                                                                 │
│ 프롬프트에 domain_context 포함:                                 │
│ """                                                             │
│ ⚠️ **중요: 한국어 → 영어 매핑**                                 │
│ 위 "컬럼 값 코드" 섹션에 한국어-영어 매핑이 있으면              │
│ **반드시** 영어 값을 사용하세요!                                │
│ - "대구" → WHERE city = 'Daegu'                                 │
│ ...                                                             │
│ """                                                             │
│                                                                 │
│ LLM이 생성한 SQL:                                               │
│ SELECT category, COUNT(*) as count                              │
│ FROM orders o                                                   │
│ JOIN customers c ON o.customer_id = c.id                        │
│ WHERE c.city = 'Daegu'  ← 영어 값 사용!                         │
│ GROUP BY category                                               │
└─────────────────────────────────────────────────────────────────┘
```

## 6. 버그 분석: 이전 차트가 다시 표시되는 문제

### 6.1 문제 상황

```
1. 질문: "대구지역 제품카테고리별 구매비중을 보여줘"
   → 결과: 데이터 + 파이 차트 (정상)

2. 질문: "고객 정보에는 어떤 속성들이 있어?"
   → 결과: 스키마 정보 표시 (정상)
   → 문제: 이전 질문의 차트가 다시 표시됨! ❌
          차트 제목: "대구지역의 제품 카테고리별 구매비중" (이전 제목)
```

### 6.2 원인 분석

**Main Agent 시스템 프롬프트의 규칙**:
```
4. SQL 결과가 있으면 **시각화 필수** (viz-expert 호출)
```

**문제 흐름**:
```
"고객 정보에는 어떤 속성들이 있어?"
        │
        ▼
Main Agent: "스키마 정보를 조회해야겠다"
        │
        ▼
task("sql-expert") 호출
→ 스키마 조회 SQL 실행
→ 결과: information_schema 데이터
        │
        ▼
Main Agent: "SQL 결과가 있으니 시각화 필수!" (규칙 4)
        │
        ▼
task("viz-expert") 호출  ← 문제 발생!
→ user_query: "고객 정보에는 어떤 속성들이 있어?"
→ 하지만 viz-expert가 이전 컨텍스트를 참조하거나
   부적절한 차트를 생성
```

### 6.3 근본 원인

1. **규칙이 너무 절대적임**: "SQL 결과가 있으면 시각화 필수"
   - 스키마/메타데이터 조회에는 시각화가 불필요
   - 단순 목록 조회에도 차트가 불필요할 수 있음

2. **viz-expert의 판단 부족**: 시각화가 적합하지 않은 경우를 판단하지 못함

3. **컨텍스트 오염 가능성**: 대화 히스토리에서 이전 질문의 차트 설정이 영향을 줄 수 있음

### 6.4 해결 방안 ✅ (적용 완료)

#### 방안 1: 시스템 프롬프트 수정 ✅ 적용됨

```python
# agent_factory.py의 MAIN_AGENT_SYSTEM_PROMPT - 수정 완료

## 핵심 규칙

6. **시각화 판단 기준** (viz-expert 호출 여부):
   - ✅ 시각화 필요: 집계 데이터, 비교 분석, 추이, 분포, 차트 요청
   - ❌ 시각화 불필요: 스키마/메타데이터 조회, 테이블 구조 질문, 단순 목록, 단일 값
   - 예: "고객 정보에 어떤 컬럼이 있어?" → 시각화 불필요, 텍스트 응답만
   - 예: "월별 매출 추이" → 시각화 필요
```

#### 방안 1-2: analyze_intent 도구 확장 ✅ 적용됨

```python
# tools.py - analyze_intent에 requires_visualization 필드 추가

분석 결과:
- intent_type: "schema_inquiry" 추가 (스키마/메타데이터 질문)
- requires_visualization: true | false (시각화 필요 여부)

## 시각화 필요 여부 (requires_visualization)
- requires_visualization=true:
  - 집계 데이터 (GROUP BY 결과)
  - 비교 분석 (지역별, 카테고리별)
  - 추이/트렌드 (월별, 연도별 변화)

- requires_visualization=false:
  - 스키마/메타데이터 질문 ("어떤 컬럼이 있어?", "테이블 구조")
  - 단일 값 조회 ("총 매출액은?")
  - 단순 목록 조회 ("고객 목록 보여줘")
```

#### 방안 2: viz-expert에 판단 로직 추가

```python
# viz_expert_v2.py

def _should_visualize(data: List[Dict], columns: List[str], user_query: str) -> bool:
    """데이터가 차트로 시각화하기 적합한지 판단"""

    # 1. 데이터 부족
    if len(data) < 2:
        return False  # 1행 이하는 테이블로

    # 2. 스키마/메타데이터 조회 감지
    schema_keywords = ['컬럼', '속성', '스키마', 'column', 'schema', '구조', '필드']
    if any(kw in user_query.lower() for kw in schema_keywords):
        return False

    # 3. 숫자 컬럼 없음
    numeric_cols = [c for c in columns if _is_numeric_column(c, data)]
    if len(numeric_cols) == 0:
        return False

    return True
```

#### 방안 3: Frontend에서 빈 시각화 필터링

```typescript
// deepChat.ts의 handleComplete

if (vizResult && vizResult.chart_type && vizResult.chart_type !== 'none') {
  // 실제 차트 데이터가 있는지 확인
  if (assistantMessage.result?.data?.length >= 2) {
    assistantMessage.visualization = { ... }
  }
}
```

## 7. 데이터 테이블

### 7.1 column_value_codes (한국어→영어 매핑)

```sql
CREATE TABLE column_value_codes (
    id UUID PRIMARY KEY,
    target_id UUID,           -- 타겟 DB (NULL이면 전역)
    table_name VARCHAR(100),  -- 테이블명
    column_name VARCHAR(100), -- 컬럼명
    code_value VARCHAR(100),  -- DB에 저장된 값 (영어)
    display_name VARCHAR(200),-- 표시 이름 (한국어)
    description TEXT,         -- 설명
    sort_order INTEGER,       -- 정렬 순서
    is_active BOOLEAN
);

-- 예시 데이터
INSERT INTO column_value_codes VALUES
    ('customers', 'city', 'Seoul', '서울', '서울특별시'),
    ('customers', 'city', 'Daegu', '대구', '대구광역시'),
    ('products', 'category', 'Electronics', '전자제품', '전자기기'),
    ('orders', 'status', 'delivered', '배송완료', '배송 완료됨');
```

### 7.2 domain_glossary (도메인 용어집)

```sql
CREATE TABLE domain_glossary (
    id UUID PRIMARY KEY,
    target_id UUID,
    term VARCHAR(100),        -- 용어
    full_name VARCHAR(255),   -- 전체 이름
    definition TEXT,          -- 정의
    category VARCHAR(50),     -- 분류 (metric, concept 등)
    formula TEXT,             -- 수식
    keywords JSONB,           -- 검색 키워드
    related_tables JSONB,     -- 관련 테이블
    is_active BOOLEAN
);

-- 예시 데이터
INSERT INTO domain_glossary VALUES
    ('매출', 'Revenue/Sales', '상품 판매로 발생한 총 수익',
     'metric', NULL, '["매출액", "판매액", "revenue"]', '["orders"]');
```

## 8. 결론

### 핵심 포인트

1. **search_glossary는 필수**: 모든 SQL 생성 전에 호출하여 한국어→영어 매핑 획득
2. **domain_context 전달 필수**: sql-expert 호출 시 반드시 전달
3. **시각화 판단 필요**: 모든 SQL 결과에 차트가 필요한 것은 아님

### 즉시 수정 필요 사항

1. **시스템 프롬프트**: "시각화 필수" 규칙을 조건부로 변경
2. **viz-expert**: 시각화 적합성 판단 로직 추가
