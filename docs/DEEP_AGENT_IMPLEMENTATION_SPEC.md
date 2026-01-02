# Deep Agent 구현 스펙

## 개요

기존 ReAct Agent를 LangChain Deep Agents로 전환하여 다음 기능 추가:
- 계획 수립 후 사용자 승인
- 다단계 분석 (복잡한 쿼리 분해)
- 서브에이전트를 통한 전문화

---

## 1. 요구사항

### 1.1 기능 요구사항

| ID | 요구사항 | 우선순위 |
|----|----------|----------|
| FR-01 | 모든 요청에 대해 계획을 먼저 수립하고 표시 | High |
| FR-02 | 사용자가 "실행" 버튼 클릭 시 계획 실행 | High |
| FR-03 | SQL 쿼리 실행 전 사용자 승인 요청 | High |
| FR-04 | 복잡한 분석을 여러 단계로 분해 | Medium |
| FR-05 | 각 단계 실행 진행 상황 실시간 표시 | Medium |
| FR-06 | 기존 ReAct 모드와 토글로 선택 가능 | Low |

### 1.2 비기능 요구사항

| ID | 요구사항 | 기준 |
|----|----------|------|
| NFR-01 | Python 버전 | 3.11+ |
| NFR-02 | 응답 시간 | 계획 생성 < 5초 |
| NFR-03 | 스트리밍 지연 | < 100ms |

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
[UI: 계획 표시 + 승인 버튼]
    ↓ (사용자 승인)
search_glossary (메인 에이전트)
    ↓
task("sql-expert") → sql_query
    ↓
[UI: SQL 승인 요청] ← interrupt_on
    ↓ (사용자 승인)
task("viz-expert") → visualize
    ↓
Final Result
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
│    │     ├── PlanApproval (계획 승인)                         │
│    │     └── ToolApproval (도구 실행 승인)                    │
│    └── DeepAgentProgress.vue (NEW)                           │
│          └── 단계별 진행 상황 표시                            │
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
│    └── Subagent: viz-expert                                  │
│          └── Tools: visualize                                │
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
└── deep/                     # NEW: Deep Agent
    ├── __init__.py
    ├── agent.py              # DeepSQLAgent 정의
    └── config.py             # 설정 (interrupt_on 등)
```

#### 3.1.2 `backend/app/agents/deep/__init__.py`

```python
from .agent import create_sql_deep_agent

__all__ = ["create_sql_deep_agent"]
```

#### 3.1.3 `backend/app/agents/deep/agent.py`

```python
"""Deep Agent for SQL Analysis.

Deep Agents: https://docs.langchain.com/oss/python/deepagents/overview
"""

import logging
from typing import Optional, List, Dict, Any

from deepagents import create_deep_agent
from langchain.chat_models import init_chat_model

from app.config import get_settings
from app.agents.react.tools import SearchGlossaryTool, SQLQueryTool, VisualizeTool

logger = logging.getLogger(__name__)


# 서브에이전트 정의
SQL_EXPERT_SUBAGENT = {
    "name": "sql-expert",
    "description": "SQL 쿼리 생성 및 실행 전문가. 도메인 컨텍스트를 기반으로 정확한 SQL을 생성합니다.",
    "system_prompt": """당신은 SQL 쿼리 전문가입니다.

## 역할
- 도메인 컨텍스트를 분석하여 정확한 SQL 쿼리 생성
- 테이블 관계 및 컬럼 의미 파악
- 효율적인 쿼리 작성

## 규칙
- 항상 쿼리 실행 전 로직을 설명하세요
- 집계, 필터링, 정렬 조건을 명확히 하세요
- 한국어로 설명하세요""",
}

VIZ_EXPERT_SUBAGENT = {
    "name": "viz-expert",
    "description": "데이터 시각화 전문가. 데이터 특성에 맞는 차트를 생성합니다.",
    "system_prompt": """당신은 데이터 시각화 전문가입니다.

## 역할
- 데이터 특성 분석 (시계열, 범주형, 수치형)
- 적합한 차트 타입 선택
- 시각화 설정 최적화

## 차트 선택 기준
- 시계열 데이터 → Line, Area
- 범주 비교 → Bar, Horizontal Bar
- 부분-전체 관계 → Pie, Donut
- 분포 분석 → Histogram, Box Plot""",
}


# 메인 에이전트 시스템 프롬프트
MAIN_AGENT_PROMPT = """당신은 SQL 분석 에이전트입니다.

## 작업 흐름 (반드시 순서대로)
1. **계획 수립**: write_todos로 분석 계획을 작성합니다
2. **용어 검색**: search_glossary로 도메인 용어를 검색합니다
3. **SQL 생성**: sql-expert 서브에이전트를 호출합니다
4. **시각화**: viz-expert 서브에이전트를 호출합니다
5. **결과 정리**: 분석 결과를 요약합니다

## 계획 수립 예시
복잡한 질문 "RTF 90% 이하인 Demand 찾아서 Short 원인 분석"의 경우:
- [ ] RTF, Short 용어 검색
- [ ] RTF 90% 미만 Demand 조회
- [ ] 해당 Demand의 Short 사유 조회
- [ ] Short 사유별 분포 시각화

## 규칙
- 항상 계획을 먼저 수립하세요 (write_todos)
- 각 단계 완료 후 계획을 업데이트하세요 (체크 표시)
- 한국어로 응답하세요
- 이모지는 사용하지 마세요
- 사용자에게 친절하게 설명하세요"""


# Interrupt 설정 (사용자 승인이 필요한 도구)
INTERRUPT_CONFIG = {
    "sql_query": {
        "allowed_decisions": ["approve", "edit", "reject"],
        "message": "SQL 쿼리를 실행하시겠습니까?",
    },
}


def create_sql_deep_agent(
    session_id: str,
    target_id: Optional[str] = None,
    model: str = "gpt-4o",
    require_approval: bool = True,
):
    """Create Deep Agent for SQL Analysis.

    Args:
        session_id: Session identifier
        target_id: Target database identifier
        model: LLM model name (e.g., "gpt-4o", "gpt-4o-mini")
        require_approval: Whether to require user approval for SQL execution

    Returns:
        Compiled LangGraph agent
    """
    settings = get_settings()

    # 기존 도구 인스턴스 생성
    glossary_tool = SearchGlossaryTool(target_id).as_langchain_tool()
    sql_tool = SQLQueryTool(target_id).as_langchain_tool()
    viz_tool = VisualizeTool().as_langchain_tool()

    # 서브에이전트에 도구 할당
    sql_expert = {**SQL_EXPERT_SUBAGENT, "tools": [sql_tool]}
    viz_expert = {**VIZ_EXPERT_SUBAGENT, "tools": [viz_tool]}

    # Deep Agent 생성
    agent = create_deep_agent(
        model=init_chat_model(f"openai:{model}", api_key=settings.openai_api_key),
        system_prompt=MAIN_AGENT_PROMPT,
        tools=[glossary_tool],  # 메인 에이전트 도구
        subagents=[sql_expert, viz_expert],  # 서브에이전트
        interrupt_on=INTERRUPT_CONFIG if require_approval else {},
    )

    return agent
```

#### 3.1.4 `backend/app/agents/deep/config.py`

```python
"""Deep Agent configuration."""

from typing import Dict, Any

# 모델별 설정
MODEL_CONFIGS: Dict[str, Dict[str, Any]] = {
    "gpt-4o": {
        "temperature": 0,
        "max_tokens": 4096,
    },
    "gpt-4o-mini": {
        "temperature": 0,
        "max_tokens": 2048,
    },
}

# 기본 설정
DEFAULT_MODEL = "gpt-4o"
DEFAULT_REQUIRE_APPROVAL = True
```

---

### 3.2 Backend: API 수정

#### 3.2.1 `backend/app/api/chat.py` 수정사항

**추가할 import:**
```python
from app.agents.deep import create_sql_deep_agent
from langgraph.types import Command
```

**ChatRequest 모델 수정:**
```python
class ChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = None
    stream: bool = True
    model: Optional[str] = None
    target_id: Optional[str] = None
    use_react: bool = False
    use_deep_agent: bool = True  # NEW: Deep Agent 사용 여부 (기본값: True)
```

**새 엔드포인트 추가:**
```python
@router.post("/chat/approve")
async def approve_chat(
    session_id: str,
    decision: str,  # "approve", "edit", "reject"
    edited_content: Optional[str] = None,  # decision이 "edit"일 때 수정된 내용
):
    """Resume interrupted Deep Agent with user decision.

    Args:
        session_id: Session ID of the interrupted agent
        decision: User's decision (approve/edit/reject)
        edited_content: Modified content if decision is "edit"
    """
    config = {"configurable": {"thread_id": session_id}}

    # TODO: session_id로 에이전트 인스턴스 조회 (캐싱 필요)
    agent = create_sql_deep_agent(session_id=session_id)

    # 결정 데이터 구성
    resume_data = {"decision": decision}
    if decision == "edit" and edited_content:
        resume_data["edited_content"] = edited_content

    async def stream_generator():
        try:
            async for event in agent.astream(
                Command(resume=resume_data),
                config,
                stream_mode="updates"
            ):
                # SSE 이벤트 변환
                yield format_sse_event(event)
        except Exception as e:
            logger.error(f"Error resuming agent: {e}")
            yield f"data: {json.dumps({'type': 'error', 'error': str(e)})}\n\n"

    return StreamingResponse(
        stream_generator(),
        media_type="text/event-stream"
    )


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

    # 일반 이벤트
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
```

**기존 chat 엔드포인트 수정:**
```python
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


async def handle_deep_agent_chat(request: ChatRequest, session_id: str):
    """Handle chat with Deep Agent."""
    config = {"configurable": {"thread_id": session_id}}

    agent = create_sql_deep_agent(
        session_id=session_id,
        target_id=request.target_id,
        model=request.model or "gpt-4o",
        require_approval=True,
    )

    async def stream_generator():
        try:
            async for event in agent.astream(
                {"messages": [{"role": "user", "content": request.message}]},
                config,
                stream_mode="updates"
            ):
                yield format_sse_event(event)
        except Exception as e:
            logger.error(f"Deep agent error: {e}", exc_info=True)
            yield f"data: {json.dumps({'type': 'error', 'error': str(e)})}\n\n"

    return StreamingResponse(
        stream_generator(),
        media_type="text/event-stream"
    )
```

---

### 3.3 Frontend: 상태 관리

#### 3.3.1 `frontend/src/stores/chat.ts` 수정사항

**추가할 인터페이스:**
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

// Deep Agent 설정
interface DeepAgentConfig {
  enabled: boolean
  requireApproval: boolean
}
```

**추가할 상태:**
```typescript
// Deep Agent 상태
const useDeepAgent = ref(true)  // Deep Agent 사용 여부
const currentApprovalRequest = ref<ApprovalRequest | null>(null)
const showApprovalDialog = ref(false)
const isAwaitingApproval = ref(false)
```

**sendMessage 함수 수정:**
```typescript
const sendMessage = async (content: string) => {
  // ... 기존 코드 ...

  // Deep Agent 사용 시
  if (useDeepAgent.value) {
    await sendWithDeepAgent(content)
    return
  }

  // 기존 ReAct/LangGraph 처리
  // ...
}

const sendWithDeepAgent = async (content: string) => {
  const response = await fetch('/api/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      message: content,
      session_id: sessionId.value,
      model: selectedModel.value,
      target_id: currentTargetId,
      use_deep_agent: true,
    })
  })

  await handleSSEStream(response)
}

const handleSSEStream = async (response: Response) => {
  const reader = response.body?.getReader()
  const decoder = new TextDecoder()

  while (reader) {
    const { done, value } = await reader.read()
    if (done) break

    const text = decoder.decode(value)
    const lines = text.split('\n')

    for (const line of lines) {
      if (!line.startsWith('data: ')) continue

      try {
        const data = JSON.parse(line.slice(6))
        handleDeepAgentEvent(data)
      } catch (e) {
        console.error('Failed to parse SSE event:', e)
      }
    }
  }
}

const handleDeepAgentEvent = (event: any) => {
  switch (event.type) {
    case 'approval_request':
      // 승인 요청 처리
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

    case 'step_update':
      // 진행 상황 업데이트
      // TODO: 진행 표시 UI 업데이트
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
      // 에러 처리
      console.error('Deep agent error:', event.error)
      isProcessing.value = false
      break
  }
}
```

**새 액션 추가:**
```typescript
const handleApprovalDecision = async (
  decision: 'approve' | 'edit' | 'reject',
  editedContent?: string
) => {
  showApprovalDialog.value = false
  isAwaitingApproval.value = false

  if (decision === 'reject') {
    // 거부 시 처리
    messages.value.push({
      type: 'assistant',
      content: '사용자가 작업을 취소했습니다.',
      timestamp: new Date(),
    })
    currentApprovalRequest.value = null
    return
  }

  // 승인 또는 수정 후 재개
  isProcessing.value = true

  const params = new URLSearchParams({
    session_id: sessionId.value!,
    decision,
  })
  if (editedContent) {
    params.append('edited_content', editedContent)
  }

  const response = await fetch(`/api/chat/approve?${params}`, {
    method: 'POST',
  })

  currentApprovalRequest.value = null
  await handleSSEStream(response)
}

// Deep Agent 토글
const setUseDeepAgent = (enabled: boolean) => {
  useDeepAgent.value = enabled
}
```

**export에 추가:**
```typescript
return {
  // ... 기존 exports ...
  useDeepAgent,
  currentApprovalRequest,
  showApprovalDialog,
  isAwaitingApproval,
  handleApprovalDecision,
  setUseDeepAgent,
}
```

---

### 3.4 Frontend: 승인 다이얼로그

#### 3.4.1 `frontend/src/components/ApprovalDialog.vue`

```vue
<script setup lang="ts">
import { computed, ref } from 'vue'

interface ApprovalRequest {
  tool: string
  message: string
  allowedDecisions: ('approve' | 'edit' | 'reject')[]
  details?: {
    sql?: string
    explanation?: string
  }
}

const props = defineProps<{
  request: ApprovalRequest
  show: boolean
}>()

const emit = defineEmits<{
  decide: [decision: 'approve' | 'edit' | 'reject', editedContent?: string]
  close: []
}>()

const isEditing = ref(false)
const editedSql = ref('')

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

const startEdit = () => {
  editedSql.value = props.request.details?.sql || ''
  isEditing.value = true
}

const cancelEdit = () => {
  isEditing.value = false
  editedSql.value = ''
}

const handleDecision = (decision: 'approve' | 'edit' | 'reject') => {
  if (decision === 'edit' && isEditing.value) {
    emit('decide', 'edit', editedSql.value)
  } else {
    emit('decide', decision)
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

          <!-- SQL 표시 -->
          <div v-if="request.details?.sql" class="sql-preview">
            <div class="preview-header">
              <span class="label">SQL 쿼리</span>
              <button
                v-if="canEdit && !isEditing"
                @click="startEdit"
                class="edit-btn"
              >
                수정
              </button>
            </div>

            <!-- 읽기 모드 -->
            <pre v-if="!isEditing" class="sql-code">{{ request.details.sql }}</pre>

            <!-- 편집 모드 -->
            <textarea
              v-else
              v-model="editedSql"
              class="sql-editor"
              rows="8"
            />

            <div v-if="isEditing" class="edit-actions">
              <button @click="cancelEdit" class="btn-cancel">취소</button>
            </div>
          </div>

          <!-- 설명 -->
          <p v-if="request.details?.explanation" class="explanation">
            {{ request.details.explanation }}
          </p>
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
.approval-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.5);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
}

.approval-dialog {
  background: white;
  border-radius: 12px;
  box-shadow: 0 20px 40px rgba(0, 0, 0, 0.2);
  width: 90%;
  max-width: 600px;
  max-height: 80vh;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

.dialog-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 16px 20px;
  border-bottom: 1px solid #e5e7eb;
}

.dialog-header h3 {
  margin: 0;
  font-size: 18px;
  font-weight: 600;
  color: #111827;
}

.close-btn {
  background: none;
  border: none;
  font-size: 24px;
  color: #6b7280;
  cursor: pointer;
  padding: 0;
  line-height: 1;
}

.close-btn:hover {
  color: #111827;
}

.dialog-content {
  padding: 20px;
  overflow-y: auto;
  flex: 1;
}

.message {
  margin: 0 0 16px;
  color: #374151;
  font-size: 15px;
}

.sql-preview {
  background: #f9fafb;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  overflow: hidden;
}

.preview-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 12px;
  background: #f3f4f6;
  border-bottom: 1px solid #e5e7eb;
}

.label {
  font-size: 12px;
  font-weight: 600;
  color: #6b7280;
  text-transform: uppercase;
}

.edit-btn {
  font-size: 12px;
  color: #3b82f6;
  background: none;
  border: none;
  cursor: pointer;
  padding: 4px 8px;
  border-radius: 4px;
}

.edit-btn:hover {
  background: #eff6ff;
}

.sql-code {
  margin: 0;
  padding: 12px;
  font-family: ui-monospace, monospace;
  font-size: 13px;
  line-height: 1.5;
  color: #1f2937;
  overflow-x: auto;
  white-space: pre-wrap;
  word-break: break-all;
}

.sql-editor {
  width: 100%;
  padding: 12px;
  font-family: ui-monospace, monospace;
  font-size: 13px;
  line-height: 1.5;
  border: none;
  resize: vertical;
  outline: none;
}

.edit-actions {
  padding: 8px 12px;
  border-top: 1px solid #e5e7eb;
  text-align: right;
}

.btn-cancel {
  font-size: 13px;
  color: #6b7280;
  background: none;
  border: none;
  cursor: pointer;
  padding: 4px 8px;
}

.explanation {
  margin: 16px 0 0;
  color: #6b7280;
  font-size: 14px;
}

.dialog-actions {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  padding: 16px 20px;
  border-top: 1px solid #e5e7eb;
  background: #f9fafb;
}

.btn {
  padding: 10px 20px;
  font-size: 14px;
  font-weight: 500;
  border-radius: 8px;
  border: none;
  cursor: pointer;
  transition: all 0.15s;
}

.btn-reject {
  background: #fee2e2;
  color: #dc2626;
}

.btn-reject:hover {
  background: #fecaca;
}

.btn-edit {
  background: #fef3c7;
  color: #d97706;
}

.btn-edit:hover {
  background: #fde68a;
}

.btn-approve {
  background: #3b82f6;
  color: white;
}

.btn-approve:hover {
  background: #2563eb;
}
</style>
```

---

### 3.5 Frontend: ChatView 수정

#### 3.5.1 `frontend/src/views/ChatView.vue` 수정사항

**import 추가:**
```typescript
import ApprovalDialog from '@/components/ApprovalDialog.vue'
```

**template에 추가:**
```vue
<!-- Deep Agent 승인 다이얼로그 -->
<ApprovalDialog
  v-if="chatStore.showApprovalDialog && chatStore.currentApprovalRequest"
  :request="chatStore.currentApprovalRequest"
  :show="chatStore.showApprovalDialog"
  @decide="chatStore.handleApprovalDecision"
  @close="chatStore.showApprovalDialog = false"
/>
```

**Input Area에 Deep Agent 토글 추가:**
```vue
<!-- Deep Agent Toggle (ReAct 토글 옆에 추가) -->
<label
  class="flex items-center gap-2 cursor-pointer"
  :class="{ 'opacity-50 cursor-not-allowed': isProcessing }"
>
  <span class="text-xs text-gray-500">Deep</span>
  <div class="relative">
    <input
      type="checkbox"
      :checked="chatStore.useDeepAgent"
      @change="chatStore.setUseDeepAgent(($event.target as HTMLInputElement).checked)"
      :disabled="isProcessing"
      class="sr-only peer"
    />
    <div class="w-9 h-5 bg-gray-200 peer-focus:outline-none peer-focus:ring-2 peer-focus:ring-blue-300 rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-gray-300 after:border after:rounded-full after:h-4 after:w-4 after:transition-all peer-checked:bg-blue-600"></div>
  </div>
</label>
```

---

## 4. SSE 이벤트 스키마

### 4.1 이벤트 타입

| 타입 | 설명 | 페이로드 |
|------|------|----------|
| `approval_request` | 사용자 승인 요청 | tool, message, allowed_decisions, details |
| `step_update` | 단계 진행 상황 | step_number, status, description |
| `todo_update` | 계획 업데이트 | todos (배열) |
| `subagent_start` | 서브에이전트 시작 | agent_name, task |
| `subagent_complete` | 서브에이전트 완료 | agent_name, result |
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

// 단계 업데이트
{
  "type": "step_update",
  "step_number": 2,
  "status": "executing",
  "description": "RTF 90% 미만 Demand 조회 중..."
}

// 완료
{
  "type": "complete",
  "content": "분석이 완료되었습니다. RTF 90% 미만인 Demand 15건 중 Short 사유는...",
  "result": {
    "sql": "...",
    "data": [...],
    "row_count": 15
  },
  "visualization": {
    "type": "bar",
    "config": {...}
  }
}
```

---

## 5. 테스트 계획

### 5.1 단위 테스트

| 테스트 | 대상 | 검증 항목 |
|--------|------|----------|
| Deep Agent 생성 | `create_sql_deep_agent()` | 에이전트 인스턴스 생성, 도구 연결 |
| Interrupt 설정 | `interrupt_on` 파라미터 | SQL 실행 시 중단 발생 |
| 서브에이전트 호출 | `task()` 도구 | sql-expert, viz-expert 호출 |

### 5.2 통합 테스트

| 테스트 | 시나리오 | 예상 결과 |
|--------|----------|----------|
| 기본 흐름 | "RTF를 보여줘" | 계획 → 승인 → SQL → 차트 |
| 복잡 분석 | "RTF 90% 이하 원인 분석" | 다단계 계획 → 순차 실행 |
| 승인 거부 | SQL 실행 거부 | 작업 취소, 메시지 표시 |
| SQL 수정 | SQL 수정 후 실행 | 수정된 SQL로 실행 |

### 5.3 E2E 테스트

| 테스트 | 절차 | 검증 |
|--------|------|------|
| 전체 워크플로우 | 1. 질문 입력 → 2. 계획 확인 → 3. SQL 승인 → 4. 결과 확인 | UI 정상 동작 |
| 토글 전환 | Deep Agent ↔ ReAct 전환 | 각 모드 정상 동작 |

---

## 6. 마이그레이션 가이드

### 6.1 기존 ReAct Agent와의 공존

1. `use_deep_agent` 파라미터로 모드 선택
2. UI에서 토글로 전환 가능
3. 기존 ReAct 코드 유지 (삭제하지 않음)

### 6.2 점진적 전환

| 단계 | 작업 | 기간 |
|------|------|------|
| 1단계 | Deep Agent 구현, 토글 추가 | 1주 |
| 2단계 | 테스트 및 안정화 | 1주 |
| 3단계 | Deep Agent 기본값 전환 | - |
| 4단계 | ReAct 코드 제거 (선택) | - |

---

## 7. 참고 자료

- [Deep Agents 공식 문서](https://docs.langchain.com/oss/python/deepagents/overview)
- [Deep Agents GitHub](https://github.com/langchain-ai/deepagents)
- [LangGraph Human-in-the-Loop](https://langchain-ai.github.io/langgraph/how-tos/human_in_the_loop/wait-user-input/)
- [DataCamp Tutorial](https://www.datacamp.com/tutorial/deep-agents)
