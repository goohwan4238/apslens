# Tier 1 개선 작업 PRD (Product Requirements Document)

**문서 버전**: 1.0
**작성일**: 2026-01-19
**대상 릴리스**: v2.0
**우선순위**: P0 (긴급)

---

## 목차

1. [개요](#1-개요)
2. [배경 및 목적](#2-배경-및-목적)
3. [현재 상태 분석](#3-현재-상태-분석)
4. [개선 과제](#4-개선-과제)
5. [작업 계획](#5-작업-계획)
6. [성공 기준](#6-성공-기준)
7. [리스크 및 완화 방안](#7-리스크-및-완화-방안)

---

## 1. 개요

### 1.1 목적

APSLens 코드베이스의 **기술 부채 해소** 및 **프로덕션 준비도 향상**을 위한 4가지 핵심 개선 작업을 정의합니다.

### 1.2 범위

| 과제 | 설명 | 예상 공수 |
|------|------|----------|
| **T1-1** | Unit 테스트 추가 | 3-4일 |
| **T1-2** | nodes.py 분해 (3,182줄 → 8개 모듈) | 2-3일 |
| **T1-3** | TODO 항목 완료 (5개) | 1-2일 |
| **T1-4** | 불필요한 v1 Agent 정리 | 1일 |
| **총계** | | **7-10일** |

### 1.3 이해관계자

- **개발팀**: 코드 유지보수성 향상
- **QA팀**: 테스트 자동화로 품질 보장
- **운영팀**: 프로덕션 안정성 향상
- **신규 개발자**: 온보딩 시간 단축

---

## 2. 배경 및 목적

### 2.1 현재 문제점

#### 문제 1: 테스트 부재 (0% 커버리지)
- **영향**: 리팩토링 시 회귀 버그 위험 높음
- **비즈니스 리스크**: 프로덕션 장애 시 고객 신뢰 하락

#### 문제 2: 거대한 단일 파일 (nodes.py 3,182줄)
- **영향**: 코드 이해도 저하, 병렬 작업 불가
- **유지보수 비용**: 버그 수정 시간 2배 이상 소요

#### 문제 3: 미완성 기능 (TODO 5개)
- **영향**: 불완전한 기능으로 인한 사용자 경험 저하
- **예시**: ReAct Agent 실행 시간 측정 불가

#### 문제 4: 중복 코드 (Agent v1/v2/v3)
- **영향**: 혼란스러운 코드베이스, 선택 기준 불명확
- **유지보수 비용**: 버그 수정 시 여러 버전 확인 필요

### 2.2 개선 후 기대 효과

| 지표 | 현재 | 목표 | 개선율 |
|------|------|------|--------|
| **테스트 커버리지** | 0% | 60%+ | +60% |
| **nodes.py 파일 크기** | 3,182줄 | <400줄/파일 | -88% |
| **TODO 개수** | 5개 | 0개 | -100% |
| **Agent 버전 수** | 4개 | 2개 | -50% |
| **신규 개발자 온보딩** | 3주 | 1주 | -67% |

---

## 3. 현재 상태 분석

### 3.1 테스트 현황

```bash
$ find backend -name "*test*.py" | wc -l
0
```

- ❌ **Unit Test**: 0개
- ❌ **Integration Test**: 0개
- ❌ **E2E Test**: 0개
- ❌ **CI/CD 파이프라인**: 미구성

### 3.2 nodes.py 구조

```
backend/app/agents/nodes.py (3,182줄)
├── 헬퍼 함수 (100줄)
│   ├── safe_print()
│   ├── compute_query_similarity()
│   └── ...
├── 8개 노드 함수 (2,800줄)
│   ├── query_rewrite_node() (~300줄)
│   ├── glossary_pre_search_node() (~250줄)
│   ├── schema_search_node() (~400줄)
│   ├── query_generate_node() (~500줄)
│   ├── query_execute_node() (~350줄)
│   ├── result_evaluate_node() (~300줄)
│   ├── visualize_node() (~400줄)
│   └── response_generate_node() (~300줄)
└── 유틸리티 함수 (282줄)
```

### 3.3 TODO 항목 상세

| 위치 | TODO 내용 | 우선순위 | 난이도 |
|------|-----------|----------|--------|
| `api/chat.py:318` | ReAct Agent 타이밍 추가 | P0 | Low |
| `api/chat.py:320` | 피드백 서비스 통합 | P1 | Medium |
| `api/chat.py:379` | 채팅 히스토리 검색 구현 | P1 | Medium |
| `api/targets.py:154` | 스키마 동기화 로직 | P0 | High |
| `agents/deep/factory.py:265` | 미들웨어 도구 노드 추가 | P2 | Medium |

### 3.4 Agent 버전 현황

| 파일 | 크기 | 사용처 | 상태 |
|------|------|--------|------|
| `agent.py` (v1) | 18KB | `/api/deep-chat` (legacy) | ⚠️ 제거 검토 |
| `agent_v2.py` | 17KB | 미사용 | ❌ 제거 예정 |
| `agent_v3.py` | 33KB | `/api/deep-chat-v4` (active) | ✅ 유지 |
| `graph.py` (ReAct) | 37KB | `/api/chat` | ✅ 유지 |

**SubAgents:**
| 파일 | 상태 | 조치 |
|------|------|------|
| `sql_expert.py` | v1 (legacy) | ❌ 제거 |
| `sql_expert_v2.py` | 활성 사용 | ✅ 유지 |
| `viz_expert.py` | v1 (legacy) | ❌ 제거 |
| `viz_expert_v2.py` | 활성 사용 | ✅ 유지 |

---

## 4. 개선 과제

### 4.1 [T1-1] Unit 테스트 추가

#### 4.1.1 목표
- **주요 비즈니스 로직 60% 이상 커버리지 달성**
- CI/CD 파이프라인에 자동 테스트 통합

#### 4.1.2 테스트 대상 우선순위

**P0 (핵심 비즈니스 로직):**
```
tests/unit/agents/nodes/
├── test_query_generate.py      # SQL 생성 로직 (가장 중요)
├── test_query_execute.py       # SQL 실행 및 보안 검증
└── test_schema_search.py       # 벡터 검색 정확도

tests/unit/services/
├── test_vector_store.py        # ChromaDB 통합
├── test_database.py            # 쿼리 실행 및 안전성
└── test_domain_knowledge.py   # 용어집 검색
```

**P1 (중요 로직):**
```
tests/unit/agents/nodes/
├── test_visualize.py           # 차트 타입 결정 로직
├── test_result_evaluate.py    # 결과 품질 평가
└── test_response_generate.py  # 자연어 응답 생성

tests/unit/agents/deep/
└── test_agent_v3.py            # Deep Agent V3 흐름
```

**P2 (기타):**
```
tests/integration/
├── test_chat_api.py            # E2E 채팅 흐름
└── test_schema_sync.py         # 스키마 동기화

tests/unit/api/
└── test_feedback.py            # 피드백 수집
```

#### 4.1.3 기술 사양

```python
# pytest.ini
[pytest]
testpaths = tests
python_files = test_*.py
python_classes = Test*
python_functions = test_*
addopts =
    --verbose
    --cov=app
    --cov-report=html
    --cov-report=term-missing
    --cov-fail-under=60

# conftest.py (fixtures)
@pytest.fixture
def mock_openai_client():
    """OpenAI API 호출을 Mock"""
    with patch('langchain_openai.ChatOpenAI') as mock:
        mock.return_value.invoke.return_value = AIMessage(
            content="SELECT * FROM users"
        )
        yield mock

@pytest.fixture
async def mock_vector_store():
    """ChromaDB를 메모리 DB로 Mock"""
    # ...

@pytest.fixture
async def test_db():
    """테스트용 PostgreSQL 연결"""
    # Docker Compose로 test DB 실행
```

#### 4.1.4 예시: query_generate_node 테스트

```python
# tests/unit/agents/nodes/test_query_generate.py

import pytest
from app.agents.nodes.query_generate import query_generate_node
from app.agents.state import AgentState

class TestQueryGenerateNode:
    """SQL 생성 노드 테스트"""

    @pytest.mark.asyncio
    async def test_simple_select_query(self, mock_openai_client):
        """단순 SELECT 쿼리 생성 테스트"""
        # Given
        state = {
            "rewritten_query": "사용자 수를 알려줘",
            "schema_context": "CREATE TABLE users (id INT, name TEXT)",
            "target_id": 1,
        }

        # When
        result = await query_generate_node(state)

        # Then
        assert "generated_query" in result
        assert "SELECT" in result["generated_query"].upper()
        assert "users" in result["generated_query"]

    @pytest.mark.asyncio
    async def test_reject_dml_query(self, mock_openai_client):
        """DML 쿼리 거부 테스트"""
        # Given: LLM이 DELETE 쿼리를 생성하도록 Mock
        mock_openai_client.return_value.invoke.return_value = AIMessage(
            content="DELETE FROM users WHERE id = 1"
        )
        state = {"rewritten_query": "사용자 삭제해줘"}

        # When
        result = await query_generate_node(state)

        # Then
        assert result["status"] == ExecutionStatus.ERROR
        assert "DML" in result["error_message"]

    @pytest.mark.asyncio
    async def test_glossary_term_expansion(self):
        """용어집 용어 확장 테스트"""
        # Given: 도메인 용어 사용
        state = {
            "rewritten_query": "MAU를 알려줘",
            "glossary_results": [
                {"term": "MAU", "definition": "Monthly Active Users"}
            ],
        }

        # When
        result = await query_generate_node(state)

        # Then
        assert "monthly" in result["generated_query"].lower()
```

#### 4.1.5 Mock 전략

| 외부 의존성 | Mock 방법 | 이유 |
|------------|-----------|------|
| **OpenAI API** | `unittest.mock.patch` | API 비용 절감, 속도 향상 |
| **ChromaDB** | In-memory DB | 격리된 테스트 환경 |
| **PostgreSQL** | Docker testcontainer | 실제 DB 동작 검증 |
| **Redis** (향후) | fakeredis | 메모리 기반 Mock |

---

### 4.2 [T1-2] nodes.py 분해

#### 4.2.1 목표
- **3,182줄 파일을 8개 모듈로 분해**
- 각 모듈 400줄 이하 유지
- 순환 의존성 제거

#### 4.2.2 새로운 디렉토리 구조

```
backend/app/agents/nodes/
├── __init__.py                # 모든 노드 re-export
├── base.py                    # 공통 헬퍼 함수 (150줄)
│   ├── safe_print()
│   ├── compute_query_similarity()
│   └── format_error_message()
│
├── query_rewrite.py           # 질문 재구성 노드 (~350줄)
│   └── query_rewrite_node()
│
├── glossary_pre_search.py     # 용어집 사전 검색 (~300줄)
│   └── glossary_pre_search_node()
│
├── schema_search.py           # 스키마 벡터 검색 (~450줄)
│   └── schema_search_node()
│
├── query_generate.py          # SQL 생성 (~550줄)
│   └── query_generate_node()
│
├── query_execute.py           # SQL 실행 (~400줄)
│   └── query_execute_node()
│
├── result_evaluate.py         # 결과 평가 (~350줄)
│   └── result_evaluate_node()
│
├── visualize.py               # 시각화 설정 (~450줄)
│   └── visualize_node()
│
├── response_generate.py       # 응답 생성 (~350줄)
│   └── response_generate_node()
│
└── error_handler.py           # 에러 처리 (~200줄)
    └── error_handler_node()
```

#### 4.2.3 마이그레이션 전략

**Step 1: 기존 파일 백업**
```bash
cp backend/app/agents/nodes.py backend/app/agents/nodes_legacy.py
```

**Step 2: 디렉토리 생성 및 base.py 추출**
```bash
mkdir -p backend/app/agents/nodes
# 공통 헬퍼 함수를 base.py로 이동
```

**Step 3: 노드별 순차 분리 (테스트 작성 병행)**
```python
# 1. query_rewrite.py 생성
# 2. test_query_rewrite.py 작성
# 3. 기존 nodes.py에서 해당 부분 제거
# 4. import 경로 업데이트
# 5. 테스트 통과 확인
# 6-8. 나머지 노드 반복
```

**Step 4: graph.py import 경로 업데이트**
```python
# Before
from app.agents.nodes import (
    schema_search_node,
    query_generate_node,
    # ...
)

# After
from app.agents.nodes import (
    schema_search_node,  # 자동으로 nodes/__init__.py에서 re-export
    query_generate_node,
    # ...
)
```

**Step 5: 기존 파일 제거**
```bash
# 모든 테스트 통과 확인 후
rm backend/app/agents/nodes_legacy.py
```

#### 4.2.4 순환 의존성 해결

**현재 의존성:**
```
nodes.py → services/vector_store.py → agents/state.py
         ↘ services/database.py
         ↘ services/domain_knowledge.py
```

**개선 후:**
```
nodes/base.py           # 공통 유틸만
nodes/query_generate.py → services/prompt_service.py
                       → services/domain_knowledge.py
                       → agents/state.py (타입만)
```

---

### 4.3 [T1-3] TODO 항목 완료

#### 4.3.1 TODO #1: ReAct Agent 타이밍 추가
**위치**: `backend/app/api/chat.py:318`

**현재 코드:**
```python
execution_time_ms=0,  # TODO: Add timing to ReAct agent
```

**개선안:**
```python
# chat.py
import time

@router.post("/chat")
async def chat_endpoint(...):
    start_time = time.time()

    # ... 기존 로직 ...

    execution_time_ms = int((time.time() - start_time) * 1000)

    await feedback_service.save_query_history(
        session_id=session_id,
        execution_time_ms=execution_time_ms,  # ✅ 실제 시간 전달
        # ...
    )
```

**테스트:**
```python
def test_execution_time_recorded():
    response = client.post("/api/chat", json={"message": "test"})
    history = get_query_history(response.json()["session_id"])
    assert history["execution_time_ms"] > 0
```

---

#### 4.3.2 TODO #2: 피드백 서비스 통합
**위치**: `backend/app/api/chat.py:320`

**현재 코드:**
```python
query_history_id=None,  # TODO: Integrate with feedback service
```

**개선안:**
```python
@router.post("/chat")
async def chat_endpoint(...):
    # 쿼리 히스토리 저장
    query_history = await feedback_service.save_query_history(
        session_id=session_id,
        user_query=message,
        generated_query=final_state.get("generated_query"),
        # ...
    )

    return {
        "response": response,
        "query_history_id": query_history.id,  # ✅ ID 반환
        # ...
    }
```

**프론트엔드 연동:**
```typescript
// ChatView.vue
const submitFeedback = async (rating: number) => {
  await api.submitFeedback({
    query_history_id: lastResponse.query_history_id,  // ✅ 사용
    rating,
  });
};
```

---

#### 4.3.3 TODO #3: 채팅 히스토리 검색
**위치**: `backend/app/api/chat.py:379`

**현재 코드:**
```python
@router.get("/chat/history/{session_id}")
async def get_chat_history(session_id: str):
    # TODO: Implement chat history retrieval
    return {"messages": []}
```

**개선안:**
```python
from app.services.conversation import ConversationService

@router.get("/chat/history/{session_id}")
async def get_chat_history(
    session_id: str,
    limit: int = 50,
    offset: int = 0,
):
    """세션의 대화 기록을 조회합니다."""
    conversation_service = ConversationService()

    messages = await conversation_service.get_conversation_history(
        session_id=session_id,
        limit=limit,
        offset=offset,
    )

    return {
        "session_id": session_id,
        "messages": [
            {
                "role": msg.role,
                "content": msg.content,
                "timestamp": msg.timestamp.isoformat(),
            }
            for msg in messages
        ],
        "total": len(messages),
    }
```

**DB 쿼리:**
```python
# services/conversation.py
async def get_conversation_history(
    self,
    session_id: str,
    limit: int = 50,
    offset: int = 0,
) -> List[ConversationMessage]:
    """대화 기록 조회 (페이징 지원)"""
    query = """
        SELECT role, content, timestamp
        FROM conversation_messages
        WHERE session_id = $1
        ORDER BY timestamp DESC
        LIMIT $2 OFFSET $3
    """
    # ... 실행 로직
```

---

#### 4.3.4 TODO #4: 스키마 동기화 로직
**위치**: `backend/app/api/targets.py:154`

**현재 코드:**
```python
@router.post("/{target_id}/sync-schema")
async def sync_target_schema(target_id: int):
    # TODO: Implement schema sync logic
    raise HTTPException(status_code=501, detail="Not implemented")
```

**개선안:**
```python
from app.services.schema_sync import SchemaSyncService

@router.post("/{target_id}/sync-schema")
async def sync_target_schema(
    target_id: int,
    force: bool = False,  # 강제 동기화 옵션
):
    """
    대상 데이터베이스의 스키마를 동기화합니다.

    Args:
        target_id: 대상 DB ID
        force: True면 기존 스키마 삭제 후 재동기화

    Returns:
        동기화 결과 (추가/수정/삭제된 테이블 수)
    """
    try:
        sync_service = SchemaSyncService()

        # 1. 대상 DB에서 스키마 추출
        extracted_schema = await sync_service.extract_schema(target_id)

        # 2. 벡터 DB에 저장 (임베딩 생성)
        vector_result = await sync_service.sync_to_vector_store(
            target_id=target_id,
            schema=extracted_schema,
            force=force,
        )

        # 3. 메타데이터 DB에 저장
        metadata_result = await sync_service.sync_to_metadata_db(
            target_id=target_id,
            schema=extracted_schema,
        )

        return {
            "status": "success",
            "target_id": target_id,
            "statistics": {
                "tables_added": vector_result.added,
                "tables_updated": vector_result.updated,
                "tables_deleted": vector_result.deleted if force else 0,
                "total_tables": len(extracted_schema),
            },
            "sync_duration_ms": int(vector_result.duration * 1000),
        }

    except Exception as e:
        logger.error(f"Schema sync failed for target {target_id}: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Schema sync failed: {str(e)}"
        )
```

**백그라운드 작업 지원 (선택):**
```python
from fastapi import BackgroundTasks

@router.post("/{target_id}/sync-schema")
async def sync_target_schema(
    target_id: int,
    background_tasks: BackgroundTasks,
    force: bool = False,
):
    """비동기 스키마 동기화 (대용량 DB 대응)"""

    # 즉시 작업 ID 반환
    task_id = str(uuid.uuid4())

    # 백그라운드에서 실행
    background_tasks.add_task(
        run_schema_sync,
        task_id=task_id,
        target_id=target_id,
        force=force,
    )

    return {
        "task_id": task_id,
        "status": "processing",
        "message": "Schema sync started in background",
    }
```

---

#### 4.3.5 TODO #5: 미들웨어 도구 노드 추가
**위치**: `backend/app/agents/deep/factory.py:265`

**현재 코드:**
```python
# TODO: Middleware 도구 노드 추가 (Phase 3, 5)
```

**분석:**
- Phase 3, 5는 향후 개발 단계
- 현재 Phase 2 완료 상태
- **결정**: 이 TODO는 Tier 2로 이동 (긴급하지 않음)

**조치:**
```python
# factory.py - 주석 업데이트
# FUTURE: Middleware 도구 노드 추가 예정 (Phase 3, 5)
# - SQL Safety Middleware
# - Human-in-the-loop Middleware
# - Filesystem Access Middleware
```

---

### 4.4 [T1-4] 불필요한 v1 Agent 정리

#### 4.4.1 제거 대상

| 파일 | 이유 | 조치 |
|------|------|------|
| `deep/agent.py` | v3로 대체됨 | 아카이브 후 삭제 |
| `deep/agent_v2.py` | 미사용 | 아카이브 후 삭제 |
| `subagents/sql_expert.py` | v2로 대체됨 | 삭제 |
| `subagents/viz_expert.py` | v2로 대체됨 | 삭제 |

#### 4.4.2 유지 대상

| 파일 | 이유 |
|------|------|
| `deep/agent_v3.py` | 프로덕션 사용 중 |
| `subagents/sql_expert_v2.py` | agent_v3에서 사용 |
| `subagents/viz_expert_v2.py` | agent_v3에서 사용 |
| `agents/graph.py` (ReAct) | /api/chat에서 사용 |

#### 4.4.3 마이그레이션 가이드

**Step 1: 사용 여부 확인**
```bash
# v1 Agent 참조 검색
grep -r "from app.agents.deep.agent import" backend/
grep -r "DeepAgent" backend/ --include="*.py"

# 예상 결과: deep_chat.py (legacy API)만 사용
```

**Step 2: API 엔드포인트 확인**
```python
# backend/app/api/deep_chat.py (legacy)
from app.agents.deep.agent import DeepAgent  # ❌ v1 사용

# backend/app/api/deep_chat_v4.py (active)
from app.agents.deep.agent_v3 import DeepAgentV3  # ✅ v3 사용
```

**Step 3: Legacy API 마이그레이션**

**Option A: Legacy API 제거 (권장)**
```python
# app/main.py
# app.include_router(deep_chat.router)  # ❌ 주석 처리
app.include_router(deep_chat_v4.router)   # ✅ v4만 유지
```

**Option B: Legacy API를 v3로 마이그레이션**
```python
# backend/app/api/deep_chat.py
from app.agents.deep.agent_v3 import DeepAgentV3

@router.post("/deep-chat")
async def deep_chat_endpoint(...):
    agent = DeepAgentV3(...)  # v1 → v3로 변경
    # ...
```

**Step 4: 아카이브 생성**
```bash
# 아카이브 디렉토리 생성
mkdir -p backend/app/agents/deep/archive

# v1/v2 이동
mv backend/app/agents/deep/agent.py backend/app/agents/deep/archive/
mv backend/app/agents/deep/agent_v2.py backend/app/agents/deep/archive/

# 아카이브 README 작성
cat > backend/app/agents/deep/archive/README.md <<EOF
# Archive

이 디렉토리는 레거시 Agent 버전을 보관합니다.

## 파일 목록
- agent.py (v1): 초기 Deep Agent 구현 (2024-Q4)
- agent_v2.py: Todo 기반 Agent (사용되지 않음)

## 삭제 예정일
2026-02-28 (1개월 후)

## 복원 방법
\`\`\`bash
git checkout <commit-hash> -- backend/app/agents/deep/agent.py
\`\`\`
EOF
```

**Step 5: SubAgent v1 제거**
```bash
# 사용 여부 확인
grep -r "sql_expert.py" backend/ --exclude-dir=archive
grep -r "viz_expert.py" backend/ --exclude-dir=archive

# 사용 안 하면 즉시 삭제
rm backend/app/agents/deep/subagents/sql_expert.py
rm backend/app/agents/deep/subagents/viz_expert.py
```

**Step 6: Import 경로 정리**
```python
# factory.py, agent_v3.py 등에서
# Before
from app.agents.deep.subagents.sql_expert_v2 import SQLExpertV2
from app.agents.deep.subagents.viz_expert_v2 import VizExpertV2

# After (v2를 기본으로)
from app.agents.deep.subagents.sql_expert import SQLExpert  # v2 rename
from app.agents.deep.subagents.viz_expert import VizExpert  # v2 rename
```

**Step 7: 파일명 정리**
```bash
# v2 접미사 제거 (이제 유일한 버전이므로)
mv subagents/sql_expert_v2.py subagents/sql_expert.py
mv subagents/viz_expert_v2.py subagents/viz_expert.py

# 클래스명도 변경
# SQLExpertV2 → SQLExpert
# VizExpertV2 → VizExpert
```

#### 4.4.4 문서 업데이트

```markdown
# docs/ARCHITECTURE.md 수정

## Agent 아키텍처

### 1. ReAct Agent (기본)
- 파일: `app/agents/graph.py`
- 용도: 단순한 질문 응답
- API: `/api/chat`

### 2. Deep Agent V3 (고급)
- 파일: `app/agents/deep/agent_v3.py`
- 용도: 복잡한 다단계 분석
- API: `/api/deep-chat-v4`
- SubAgents:
  - `SQLExpert`: SQL 생성 전문가
  - `VizExpert`: 시각화 전문가

### 레거시 버전 (제거됨)
- ~~Deep Agent V1~~ (제거: 2026-01-20)
- ~~Deep Agent V2~~ (제거: 2026-01-20)
```

---

## 5. 작업 계획

### 5.1 전체 타임라인

```mermaid
gantt
    title Tier 1 개선 작업 일정
    dateFormat YYYY-MM-DD
    section T1-1 테스트
    테스트 인프라 구축       :t1, 2026-01-20, 1d
    P0 노드 테스트 작성      :t2, after t1, 2d
    P1 서비스 테스트 작성    :t3, after t2, 1d
    section T1-2 nodes.py 분해
    base.py 추출            :t4, 2026-01-20, 1d
    노드별 분리 (1-4)       :t5, after t4, 1d
    노드별 분리 (5-8)       :t6, after t5, 1d
    section T1-3 TODO 완료
    TODO #1,#2 완료         :t7, 2026-01-23, 1d
    TODO #3,#4 완료         :t8, after t7, 1d
    section T1-4 Agent 정리
    사용처 분석             :t9, 2026-01-25, 0.5d
    v1/v2 아카이브          :t10, after t9, 0.5d
```

**총 기간**: 2026-01-20 ~ 2026-01-26 (7일)

### 5.2 Day-by-Day 작업 계획

#### Day 1 (2026-01-20 월요일)
- [ ] **오전**: [T1-1] 테스트 인프라 구축
  - pytest, pytest-cov, pytest-asyncio 설치
  - `conftest.py` 작성 (fixtures)
  - `pytest.ini` 설정
  - CI/CD 파이프라인 설정 (.github/workflows/test.yml)

- [ ] **오후**: [T1-2] base.py 추출
  - `backend/app/agents/nodes/` 디렉토리 생성
  - `base.py`에 공통 헬퍼 함수 이동
  - `__init__.py` 작성

**Deliverable**: 테스트 실행 가능한 환경 + base.py 분리 완료

---

#### Day 2 (2026-01-21 화요일)
- [ ] **오전**: [T1-1] query_generate_node 테스트 (P0)
  - `test_query_generate.py` 작성 (10+ test cases)
  - OpenAI Mock 구현
  - DML 차단 테스트

- [ ] **오후**: [T1-2] query_generate.py 분리
  - 노드 함수 이동
  - import 경로 업데이트
  - 테스트 통과 확인

**Deliverable**: query_generate 모듈 분리 + 테스트 완료

---

#### Day 3 (2026-01-22 수요일)
- [ ] **오전**: [T1-1] query_execute_node 테스트 (P0)
  - `test_query_execute.py` 작성
  - SQL Injection 방어 테스트
  - 타임아웃 테스트

- [ ] **오후**: [T1-2] 노드 분리 (schema_search, query_execute)
  - 2개 노드 모듈화
  - 테스트 작성 및 통과

**Deliverable**: 3개 노드 분리 완료 (query_generate, schema_search, query_execute)

---

#### Day 4 (2026-01-23 목요일)
- [ ] **오전**: [T1-2] 나머지 노드 분리 (visualize, response_generate 등)
  - 5개 노드 모듈화
  - import 경로 정리

- [ ] **오후**: [T1-3] TODO #1, #2 완료
  - ReAct Agent 타이밍 추가
  - 피드백 서비스 통합
  - 테스트 작성

**Deliverable**: nodes.py 완전 분해 + TODO 2개 완료

---

#### Day 5 (2026-01-24 금요일)
- [ ] **오전**: [T1-3] TODO #3, #4 완료
  - 채팅 히스토리 검색 API 구현
  - 스키마 동기화 로직 구현
  - 테스트 작성

- [ ] **오후**: [T1-1] 통합 테스트 작성
  - E2E 채팅 흐름 테스트
  - 커버리지 60% 달성 확인

**Deliverable**: 모든 TODO 완료 + 통합 테스트

---

#### Day 6 (2026-01-25 토요일)
- [ ] **오전**: [T1-4] Agent v1/v2 사용처 분석
  - grep으로 전체 검색
  - 의존성 그래프 작성
  - 마이그레이션 계획 수립

- [ ] **오후**: [T1-4] v1/v2 아카이브
  - archive/ 디렉토리 생성
  - agent.py, agent_v2.py 이동
  - SubAgent v1 삭제

**Deliverable**: 레거시 Agent 정리 완료

---

#### Day 7 (2026-01-26 일요일) - 버퍼 & 문서화
- [ ] **오전**: 전체 테스트 실행 및 버그 수정
  - 모든 테스트 통과 확인
  - 커버리지 리포트 생성
  - 문서 업데이트

- [ ] **오후**: 코드 리뷰 준비
  - PR 작성
  - CHANGELOG.md 업데이트
  - 마이그레이션 가이드 작성

**Deliverable**: 프로덕션 배포 준비 완료

---

### 5.3 세부 작업 체크리스트

#### [T1-1] Unit 테스트 추가

**Phase 1: 인프라 구축 (4시간)**
- [ ] `pytest`, `pytest-cov`, `pytest-asyncio` 설치
- [ ] `backend/tests/` 디렉토리 구조 생성
- [ ] `conftest.py` 작성 (기본 fixtures)
- [ ] `pytest.ini` 설정
- [ ] `.github/workflows/test.yml` 작성 (CI)
- [ ] Docker Compose에 test DB 추가

**Phase 2: P0 테스트 작성 (12시간)**
- [ ] `test_query_generate.py` (3시간)
  - [ ] 단순 SELECT 쿼리 생성
  - [ ] DML 쿼리 거부
  - [ ] 용어집 용어 확장
  - [ ] JOIN 쿼리 생성
  - [ ] WHERE 조건 생성

- [ ] `test_query_execute.py` (3시간)
  - [ ] 정상 쿼리 실행
  - [ ] SQL Injection 방어
  - [ ] 타임아웃 처리
  - [ ] 결과 행 수 제한
  - [ ] 에러 처리

- [ ] `test_schema_search.py` (2시간)
  - [ ] 벡터 유사도 검색
  - [ ] Top-K 결과 반환
  - [ ] 빈 결과 처리

- [ ] `test_vector_store.py` (2시간)
  - [ ] 스키마 임베딩 생성
  - [ ] ChromaDB 저장/조회
  - [ ] 캐시 동작

- [ ] `test_database.py` (2시간)
  - [ ] 연결 풀 관리
  - [ ] 쿼리 실행
  - [ ] 트랜잭션 처리

**Phase 3: P1 테스트 작성 (8시간)**
- [ ] `test_visualize.py`
- [ ] `test_result_evaluate.py`
- [ ] `test_response_generate.py`
- [ ] `test_domain_knowledge.py`

**Phase 4: 통합 테스트 (4시간)**
- [ ] `test_chat_api.py` (E2E)
- [ ] `test_deep_chat_api.py` (E2E)

**Total**: 28시간 (3.5일)

---

#### [T1-2] nodes.py 분해

**Phase 1: 준비 (2시간)**
- [ ] `backend/app/agents/nodes/` 디렉토리 생성
- [ ] `nodes.py` → `nodes_legacy.py` 백업
- [ ] 의존성 분석 (import graph)

**Phase 2: base.py 추출 (4시간)**
- [ ] 공통 헬퍼 함수 식별
- [ ] `base.py` 생성 및 이동
- [ ] 테스트 작성 (`test_base.py`)
- [ ] 기존 nodes.py에서 제거

**Phase 3: 노드별 분리 (16시간 = 8노드 × 2시간)**
각 노드마다:
- [ ] 새 파일 생성 (`query_generate.py`)
- [ ] 노드 함수 이동
- [ ] import 경로 수정
- [ ] 테스트 작성 (있다면 재사용)
- [ ] 기존 nodes.py에서 제거
- [ ] `__init__.py`에 re-export 추가

노드 순서:
1. [ ] `query_rewrite.py`
2. [ ] `glossary_pre_search.py`
3. [ ] `schema_search.py`
4. [ ] `query_generate.py`
5. [ ] `query_execute.py`
6. [ ] `result_evaluate.py`
7. [ ] `visualize.py`
8. [ ] `response_generate.py`

**Phase 4: 정리 (2시간)**
- [ ] `graph.py` import 경로 업데이트
- [ ] 모든 API 엔드포인트 테스트
- [ ] `nodes_legacy.py` 삭제
- [ ] 문서 업데이트

**Total**: 24시간 (3일)

---

#### [T1-3] TODO 항목 완료

**TODO #1: ReAct Agent 타이밍 (2시간)**
- [ ] `chat.py`에 타이밍 코드 추가
- [ ] `time.time()` 사용
- [ ] 테스트 작성
- [ ] E2E 테스트로 검증

**TODO #2: 피드백 서비스 통합 (3시간)**
- [ ] `save_query_history()` 반환값 수정
- [ ] `query_history_id` 응답에 포함
- [ ] 프론트엔드 연동 확인
- [ ] 테스트 작성

**TODO #3: 채팅 히스토리 검색 (4시간)**
- [ ] `ConversationService.get_conversation_history()` 구현
- [ ] 페이징 지원 (limit, offset)
- [ ] API 엔드포인트 구현
- [ ] 테스트 작성

**TODO #4: 스키마 동기화 로직 (6시간)**
- [ ] `SchemaSyncService.extract_schema()` 구현
- [ ] `sync_to_vector_store()` 구현
- [ ] `sync_to_metadata_db()` 구현
- [ ] 백그라운드 작업 지원 (optional)
- [ ] 에러 처리
- [ ] 테스트 작성

**TODO #5: 미들웨어 주석 업데이트 (0.5시간)**
- [ ] `factory.py` 주석 수정
- [ ] Phase 3, 5 계획 문서화

**Total**: 15.5시간 (2일)

---

#### [T1-4] Agent 정리

**Phase 1: 사용처 분석 (2시간)**
- [ ] `grep -r "DeepAgent"` 실행
- [ ] `grep -r "agent.py"` 실행
- [ ] 의존성 그래프 작성
- [ ] 마이그레이션 계획 수립

**Phase 2: Legacy API 마이그레이션 (2시간)**
- [ ] `deep_chat.py` 확인
- [ ] v1 → v3로 변경 또는 API 제거
- [ ] 테스트로 검증

**Phase 3: 아카이브 (1시간)**
- [ ] `archive/` 디렉토리 생성
- [ ] `agent.py`, `agent_v2.py` 이동
- [ ] `archive/README.md` 작성

**Phase 4: SubAgent 정리 (2시간)**
- [ ] `sql_expert.py` (v1) 삭제
- [ ] `viz_expert.py` (v1) 삭제
- [ ] `sql_expert_v2.py` → `sql_expert.py` rename
- [ ] `viz_expert_v2.py` → `viz_expert.py` rename
- [ ] 클래스명 변경 (V2 접미사 제거)
- [ ] import 경로 업데이트

**Phase 5: 문서 업데이트 (1시간)**
- [ ] `ARCHITECTURE.md` 업데이트
- [ ] `README.md` 업데이트
- [ ] 마이그레이션 가이드 작성

**Total**: 8시간 (1일)

---

### 5.4 리소스 배분

| 작업 | 담당자 | 예상 공수 | 우선순위 |
|------|--------|----------|----------|
| **T1-1: 테스트** | Backend Dev 1 | 3.5일 | P0 |
| **T1-2: nodes.py 분해** | Backend Dev 2 | 3일 | P0 |
| **T1-3: TODO 완료** | Backend Dev 1 & 2 | 2일 | P1 |
| **T1-4: Agent 정리** | Backend Dev 2 | 1일 | P1 |
| **코드 리뷰** | Tech Lead | 0.5일 | P0 |
| **문서화** | Tech Writer | 0.5일 | P2 |

**병렬 작업 가능:**
- T1-1과 T1-2는 동시 진행 가능 (다른 개발자)
- T1-3은 T1-2 완료 후 시작
- T1-4는 독립적으로 진행 가능

---

## 6. 성공 기준

### 6.1 정량적 지표

| 지표 | 현재 | 목표 | 측정 방법 |
|------|------|------|----------|
| **테스트 커버리지** | 0% | 60%+ | `pytest --cov=app` |
| **nodes.py 파일 크기** | 3,182줄 | <400줄/파일 | `wc -l` |
| **TODO 개수** | 5개 | 0개 | `grep -r "TODO:"` |
| **Agent 파일 수** | 4개 | 2개 | `ls agents/*.py` |
| **테스트 파일 수** | 0개 | 15+ | `find tests/ -name "test_*.py"` |
| **CI/CD 파이프라인** | 없음 | 자동 테스트 실행 | GitHub Actions |
| **평균 파일 크기** | 800줄 | <500줄 | `find backend -name "*.py" -exec wc -l {} +` |

### 6.2 정성적 목표

**코드 품질:**
- [ ] 모든 테스트 통과 (0 failures)
- [ ] Ruff 린팅 오류 0개
- [ ] Mypy 타입 체크 오류 0개
- [ ] 순환 의존성 0개

**문서화:**
- [ ] 모든 새 함수에 docstring 포함
- [ ] README.md 업데이트 (테스트 실행 방법)
- [ ] ARCHITECTURE.md 업데이트 (새 구조 반영)
- [ ] CHANGELOG.md 작성

**프로덕션 준비:**
- [ ] 로컬에서 전체 테스트 통과
- [ ] CI에서 자동 테스트 통과
- [ ] 성능 저하 없음 (응답 시간 ±5% 이내)
- [ ] 기존 API 호환성 유지 (breaking change 없음)

### 6.3 검증 절차

**Step 1: 자동화된 검증**
```bash
# 1. 테스트 실행
pytest --cov=app --cov-report=html --cov-fail-under=60

# 2. 린팅
ruff check backend/

# 3. 타입 체크
mypy backend/

# 4. 순환 의존성 체크 (optional)
pydeps backend/app/agents --max-bacon=2
```

**Step 2: 수동 검증**
- [ ] 로컬에서 서버 실행 (`uvicorn app.main:app`)
- [ ] Swagger UI 접속 (`http://localhost:8000/docs`)
- [ ] 주요 API 엔드포인트 호출 테스트
  - [ ] `/api/chat` (ReAct Agent)
  - [ ] `/api/deep-chat-v4` (Deep Agent V3)
  - [ ] `/api/schema/sync` (스키마 동기화)
- [ ] 프론트엔드 연동 테스트

**Step 3: 성능 검증**
```bash
# 응답 시간 측정 (개선 전후 비교)
ab -n 100 -c 10 http://localhost:8000/api/health

# 평균 응답 시간이 ±5% 이내여야 함
```

**Step 4: 코드 리뷰**
- [ ] Tech Lead가 모든 PR 리뷰
- [ ] 2명 이상 승인 (Approve)
- [ ] 리뷰 코멘트 모두 해결

---

## 7. 리스크 및 완화 방안

### 7.1 기술적 리스크

#### 리스크 #1: 테스트 작성 중 OpenAI API 비용 발생
**확률**: 높음 | **영향**: 중간

**완화 방안:**
- Mock 사용으로 실제 API 호출 최소화
- 환경 변수로 Mock/Real 전환 가능하도록 구현
- CI/CD에서는 항상 Mock 사용

```python
# conftest.py
@pytest.fixture
def openai_client(monkeypatch):
    if os.getenv("TEST_USE_REAL_API") == "true":
        return ChatOpenAI(...)  # 실제 API
    else:
        return MockChatOpenAI()  # Mock
```

---

#### 리스크 #2: nodes.py 분해 시 순환 의존성 발생
**확률**: 중간 | **영향**: 높음

**완화 방안:**
- 의존성 그래프 사전 분석 (`pydeps`)
- Protocol/Abstract Base Class 사용
- 공통 로직을 `base.py`로 격리

```python
# 순환 의존성 방지 패턴
from typing import Protocol

class VectorStoreProtocol(Protocol):
    async def search(self, query: str) -> list: ...

# nodes/schema_search.py
async def schema_search_node(
    state: dict,
    vector_store: VectorStoreProtocol,  # 구체 클래스 대신 Protocol
):
    ...
```

---

#### 리스크 #3: 기존 기능 회귀 (Breaking Changes)
**확률**: 중간 | **영향**: 높음

**완화 방안:**
- 리팩토링 전 E2E 테스트 작성
- Feature Flag로 점진적 롤아웃
- Rollback 계획 수립

```python
# Feature Flag 예시
from app.config import get_settings

if get_settings().use_modular_nodes:
    from app.agents.nodes import query_generate_node
else:
    from app.agents.nodes_legacy import query_generate_node
```

---

#### 리스크 #4: Agent v1 제거 시 숨은 의존성 발견
**확률**: 낮음 | **영향**: 중간

**완화 방안:**
- 전체 코드베이스 grep 검색
- 아카이브 디렉토리에 1개월 보관
- Git 히스토리로 언제든 복원 가능

```bash
# 전체 검색
grep -r "from app.agents.deep.agent import" backend/
grep -r "DeepAgent[^V]" backend/  # DeepAgentV2, V3 제외

# 아카이브 복원 명령
git checkout HEAD~1 -- backend/app/agents/deep/agent.py
```

---

### 7.2 일정 리스크

#### 리스크 #5: 예상보다 시간 초과
**확률**: 중간 | **영향**: 중간

**완화 방안:**
- Day 7을 버퍼로 활용
- 우선순위 조정 (T1-4는 Tier 2로 이동 가능)
- 일일 스탠드업으로 진행 상황 체크

**우선순위 조정 계획:**
- P0: T1-1 (테스트), T1-2 (nodes.py 분해)
- P1: T1-3 (TODO 완료)
- P2: T1-4 (Agent 정리) ← 시간 부족 시 연기 가능

---

#### 리스크 #6: 병렬 작업 시 충돌
**확률**: 낮음 | **영향**: 낮음

**완화 방안:**
- Git 브랜치 전략 수립
  - `feature/t1-1-testing`
  - `feature/t1-2-refactor-nodes`
  - `feature/t1-3-todo`
  - `feature/t1-4-cleanup`
- 일일 merge로 충돌 최소화
- PR 단위를 작게 유지 (1일 1 PR)

---

### 7.3 품질 리스크

#### 리스크 #7: 테스트 커버리지 60% 미달
**확률**: 낮음 | **영향**: 중간

**완화 방안:**
- 핵심 비즈니스 로직 우선 커버
- `pytest-cov`로 자동 측정
- CI에서 커버리지 60% 미만 시 빌드 실패

```yaml
# .github/workflows/test.yml
- name: Run tests with coverage
  run: |
    pytest --cov=app --cov-fail-under=60
```

---

#### 리스크 #8: Mock이 실제 동작과 불일치
**확률**: 중간 | **영향**: 중간

**완화 방안:**
- Contract Testing 도입
- 주요 시나리오는 실제 API로도 테스트 (별도 스크립트)
- 스테이징 환경에서 E2E 테스트 실행

---

## 8. 부록

### 8.1 관련 문서

- [PRD.md](./PRD.md) - 전체 프로젝트 요구사항
- [DEEP_AGENT_IMPLEMENTATION_SPEC.md](./DEEP_AGENT_IMPLEMENTATION_SPEC.md) - Deep Agent 스펙
- [DATABASE_SCHEMA.md](./DATABASE_SCHEMA.md) - DB 스키마
- [TEXT_TO_SQL_GUIDE.md](./TEXT_TO_SQL_GUIDE.md) - SQL 생성 가이드

### 8.2 참고 자료

**Testing:**
- [pytest 공식 문서](https://docs.pytest.org/)
- [pytest-asyncio](https://github.com/pytest-dev/pytest-asyncio)
- [Python Testing Best Practices](https://docs.python-guide.org/writing/tests/)

**Refactoring:**
- [Refactoring Guru](https://refactoring.guru/refactoring)
- [Martin Fowler - Refactoring](https://martinfowler.com/books/refactoring.html)

**CI/CD:**
- [GitHub Actions for Python](https://docs.github.com/en/actions/automating-builds-and-tests/building-and-testing-python)

### 8.3 용어 정의

| 용어 | 정의 |
|------|------|
| **Unit Test** | 단일 함수/클래스를 격리하여 테스트 |
| **Integration Test** | 여러 컴포넌트 간 통합 동작 테스트 |
| **E2E Test** | 전체 사용자 시나리오 테스트 |
| **Mock** | 외부 의존성을 가짜 객체로 대체 |
| **Fixture** | 테스트 전에 실행되는 설정 코드 |
| **Coverage** | 테스트가 실행한 코드 비율 (%) |
| **Circular Dependency** | 순환 의존성 (A → B → A) |
| **Refactoring** | 동작은 유지하며 코드 구조 개선 |

---

## 변경 이력

| 버전 | 날짜 | 변경 내용 | 작성자 |
|------|------|----------|--------|
| 1.0 | 2026-01-19 | 초안 작성 | Claude |

---

## 승인

| 역할 | 이름 | 서명 | 날짜 |
|------|------|------|------|
| Tech Lead | | | |
| Backend Lead | | | |
| QA Lead | | | |
| Product Manager | | | |

---

**문서 끝**
