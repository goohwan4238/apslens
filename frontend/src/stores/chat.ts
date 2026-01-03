import { defineStore } from 'pinia'
import { ref } from 'vue'
import { useTargetsStore } from './targets'

interface QueryResult {
  data: Record<string, unknown>[]
  columns: { name: string; type: string }[]
  row_count: number
  execution_time_ms: number
}

interface Visualization {
  type: string
  config: Record<string, unknown>
}

interface ChatMessage {
  type: 'user' | 'assistant'
  content: string
  sql?: string
  result?: QueryResult
  visualization?: Visualization
  queryHistoryId?: string | null
  executionLogId?: string | null
  reactLog?: ReActStep[]  // ReAct 모드 실행 로그
  progressLog?: ProgressStep[]  // Deep Agent 진행 로그
  timestamp: Date
}

interface ProgressStep {
  node: string
  status: 'pending' | 'running' | 'completed' | 'failed'
  message?: string
}

// ReAct 에이전트 진행 상태
interface ReActStep {
  step_number: number
  phase: 'planning' | 'thinking' | 'action' | 'observation' | 'complete' | 'unknown'
  thought?: string | null
  action?: string | null
  tool_name?: string | null
  observation?: string | null
  summary: string
}

interface ModelOption {
  id: string
  name: string
  description: string
}

// Deep Agent 승인 요청
interface ApprovalRequest {
  type: 'approval_request'
  tool: string
  message: string
  allowed_decisions: string[]
  details: {
    sql: string
    explanation?: string
  }
  thread_id: string
}

interface IntentItem {
  intent_type: string
  description: string
  parameters?: Record<string, unknown>
  confidence?: number
  turn_number?: number
}

interface IntentStack {
  intents: IntentItem[]
  base_query: string
  base_sql: string
  current_turn: number
}

// Phase 2: 대화 상태
interface ConversationState {
  current_state: string
  state_history: string[]
  turn_count: number
  label: string
  color: string
}

export const AVAILABLE_MODELS: ModelOption[] = [
  { id: 'gpt-4o-mini', name: 'GPT-4o Mini', description: 'Fast & Cost-effective' },
  { id: 'gpt-4o', name: 'GPT-4o', description: 'Balanced Performance' },
  { id: 'o1-mini', name: 'o1-mini', description: 'Advanced Reasoning' },
]

export const useChatStore = defineStore('chat', () => {
  const messages = ref<ChatMessage[]>([])
  const currentProgress = ref<ProgressStep[]>([])
  const reactSteps = ref<ReActStep[]>([])  // ReAct 에이전트 진행 상태
  const isProcessing = ref(false)
  const sessionId = ref<string>(crypto.randomUUID())
  const selectedModel = ref<string>('gpt-4o-mini')
  const useReactAgent = ref<boolean>(true)  // ReAct 에이전트 모드 (기본값: On)
  const useDeepAgent = ref<boolean>(false)  // Deep Agent 모드 (Human-in-the-Loop)

  // Deep Agent 승인 상태
  const approvalRequest = ref<ApprovalRequest | null>(null)
  const isWaitingForApproval = ref(false)
  const pendingAssistantMessage = ref<ChatMessage | null>(null)

  // Intent Stack state
  const intentStack = ref<IntentStack | null>(null)
  const intentStackSummary = ref<string>('')
  const intentStackCount = ref<number>(0)
  const isLoadingIntentStack = ref(false)

  // Phase 2: 대화 상태 및 유사도
  const conversationState = ref<ConversationState | null>(null)
  const querySimilarity = ref<number>(1.0)

  const sendMessage = async (content: string) => {
    // Add user message
    messages.value.push({
      type: 'user',
      content,
      timestamp: new Date(),
    })

    isProcessing.value = true

    // Initialize progress steps based on mode
    if (useReactAgent.value) {
      // ReAct 모드: 동적 스텝으로 진행
      reactSteps.value = []
      currentProgress.value = []
    } else if (useDeepAgent.value) {
      // Deep Agent 모드: 동적 스텝 (서버에서 step_update로 추가됨)
      reactSteps.value = []
      currentProgress.value = []
    } else {
      // LangGraph 모드: 고정 스텝
      reactSteps.value = []
      currentProgress.value = [
        { node: 'schema_search', status: 'pending' },
        { node: 'query_rewrite', status: 'pending' },
        { node: 'query_generate', status: 'pending' },
        { node: 'query_validate', status: 'pending' },
        { node: 'query_execute', status: 'pending' },
        { node: 'result_evaluate', status: 'pending' },
        { node: 'visualize', status: 'pending' },
        { node: 'response_generate', status: 'pending' },
      ]
    }

    let assistantMessage: ChatMessage = {
      type: 'assistant',
      content: '',
      timestamp: new Date(),
    }

    // Timeout controller
    const controller = new AbortController()
    const timeoutId = setTimeout(() => controller.abort(), 120000) // 2 minute timeout

    try {
      // Get current target from targets store
      const targetsStore = useTargetsStore()
      const currentTargetId = targetsStore.getCurrentTargetId()

      // Use streaming endpoint
      const response = await fetch('/api/chat', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          message: content,
          session_id: sessionId.value,
          stream: true,
          model: selectedModel.value,
          target_id: currentTargetId,
          use_react: useReactAgent.value && !useDeepAgent.value,
          use_deep: useDeepAgent.value,
        }),
        signal: controller.signal,
      })

      if (!response.ok) {
        throw new Error(`Server error: ${response.status}`)
      }

      // Handle SSE streaming
      const reader = response.body?.getReader()
      const decoder = new TextDecoder()
      let buffer = ''

      if (reader) {
        try {
          while (true) {
            const { done, value } = await reader.read()
            if (done) break

            buffer += decoder.decode(value, { stream: true })
            const lines = buffer.split('\n')

            // Keep the last incomplete line in the buffer
            buffer = lines.pop() || ''

            for (const line of lines) {
              if (line.startsWith('data: ')) {
                try {
                  const jsonStr = line.slice(6).trim()
                  if (!jsonStr) continue

                  const data = JSON.parse(jsonStr)

                  if (data.type === 'progress') {
                    // LangGraph 모드: Update progress
                    const stepIndex = currentProgress.value.findIndex(
                      s => s.node === data.node
                    )
                    if (stepIndex >= 0) {
                      currentProgress.value[stepIndex] = {
                        node: data.node,
                        status: data.status,
                        message: data.data?.message,
                      }
                    }

                    // Set next step as running
                    if (data.status === 'completed' && stepIndex < currentProgress.value.length - 1) {
                      currentProgress.value[stepIndex + 1].status = 'running'
                    }

                    // Capture data from specific nodes
                    if (data.node === 'query_generate' && data.data?.sql) {
                      assistantMessage.sql = data.data.sql
                    }
                  } else if (data.type === 'react_step' || data.type === 'step') {
                    // ReAct 모드: 새로운 스텝 추가 (react_step 또는 step 타입 모두 처리)
                    const reactStep: ReActStep = {
                      step_number: data.data?.step_number || reactSteps.value.length + 1,
                      phase: data.data?.phase || 'unknown',
                      thought: data.data?.thought,
                      action: data.data?.action,
                      tool_name: data.data?.tool_name,
                      observation: data.data?.observation,
                      summary: data.data?.summary || `Step ${data.data?.step_number}`,
                    }
                    reactSteps.value.push(reactStep)

                    // Capture SQL from sql_query tool results
                    if (data.data?.tool_name === 'sql_query' && data.data?.phase === 'observation') {
                      // SQL will be in the complete event
                    }
                  } else if (data.type === 'approval_request') {
                    // Deep Agent 모드: 승인 요청 처리
                    approvalRequest.value = {
                      type: 'approval_request',
                      tool: data.tool,
                      message: data.message,
                      allowed_decisions: data.allowed_decisions,
                      details: data.details,
                      thread_id: data.thread_id,
                    }
                    isWaitingForApproval.value = true
                    pendingAssistantMessage.value = assistantMessage

                    // SQL 캡처
                    if (data.details?.sql) {
                      assistantMessage.sql = data.details.sql
                    }

                    // 승인 대기 상태이므로 여기서 반환하지 않고 계속 진행
                    // 나머지 처리는 approve/reject 메서드에서 수행
                  } else if (data.type === 'step_update') {
                    // Deep Agent 모드: 노드 진행 상황 업데이트
                    const stepIndex = currentProgress.value.findIndex(
                      s => s.node === data.node
                    )
                    if (stepIndex >= 0) {
                      currentProgress.value[stepIndex] = {
                        node: data.node,
                        status: data.status,
                        message: data.message,
                      }
                    } else {
                      // Deep Agent: 새 스텝 동적 추가
                      currentProgress.value.push({
                        node: data.node,
                        status: data.status,
                        message: data.message,
                      })
                    }
                  } else if (data.type === 'complete') {
                    // ReAct 모드: output 필드, LangGraph 모드: response 필드
                    assistantMessage.content = data.data?.response || data.data?.output || data.response || 'Query completed.'

                    // ReAct 모드: 결과 데이터 처리
                    if (data.data?.data && data.data?.columns) {
                      assistantMessage.result = {
                        data: data.data.data,
                        columns: data.data.columns.map((col: string | { name: string; type: string }) =>
                          typeof col === 'string' ? { name: col, type: 'unknown' } : col
                        ),
                        row_count: data.data.row_count || data.data.data?.length || 0,
                        execution_time_ms: 0,
                      }
                    } else {
                      assistantMessage.result = data.data?.result
                    }

                    // ReAct 모드: 시각화 데이터 처리
                    if (data.data?.chart_type && data.data?.chart_config) {
                      assistantMessage.visualization = {
                        type: data.data.chart_type,
                        config: data.data.chart_config,
                      }
                    } else {
                      assistantMessage.visualization = data.data?.visualization
                    }

                    // SQL 캡처
                    if (data.data?.sql) {
                      assistantMessage.sql = data.data.sql
                    }

                    assistantMessage.queryHistoryId = data.data?.query_history_id || null
                    assistantMessage.executionLogId = data.data?.execution_log_id || null
                  }
                } catch (parseError) {
                  console.warn('SSE parse warning:', parseError, 'Line:', line)
                }
              }
            }
          }
        } finally {
          reader.releaseLock()
        }
      }

      // Deep Agent 승인 대기 중이면 메시지 완료하지 않음
      if (isWaitingForApproval.value) {
        // 승인/거부 처리는 approve/reject 메서드에서 수행
        return
      }

      // Ensure we have some content
      if (!assistantMessage.content) {
        assistantMessage.content = assistantMessage.sql
          ? 'Query executed successfully.'
          : 'No response received.'
      }

      // ReAct 모드: 로그를 메시지에 저장 (결과 후에도 확인 가능)
      if (useReactAgent.value && reactSteps.value.length > 0) {
        assistantMessage.reactLog = [...reactSteps.value]
      }

      // Deep Agent 모드: 진행 로그를 메시지에 저장
      if (useDeepAgent.value && currentProgress.value.length > 0) {
        assistantMessage.progressLog = [...currentProgress.value]
      }

      // Add assistant message
      messages.value.push(assistantMessage)
    } catch (error) {
      console.error('Chat error:', error)

      // If we have partial data, still show it
      if (assistantMessage.sql || assistantMessage.result) {
        assistantMessage.content = assistantMessage.content ||
          `Query completed with issues: ${error instanceof Error ? error.message : 'Unknown error'}`
        messages.value.push(assistantMessage)
      } else {
        messages.value.push({
          type: 'assistant',
          content: error instanceof Error && error.name === 'AbortError'
            ? 'Request timed out. Please try again.'
            : `Error: ${error instanceof Error ? error.message : 'Unknown error'}`,
          timestamp: new Date(),
        })
      }
    } finally {
      clearTimeout(timeoutId)

      // isProcessing은 항상 false로 (SSE 스트림 종료됨)
      isProcessing.value = false

      // Deep Agent 승인 대기가 아닌 경우에만 상태 정리
      if (!isWaitingForApproval.value) {
        currentProgress.value = []
        reactSteps.value = []

        // Fetch updated Intent Stack after message processing
        fetchIntentStack()
      }
      // 승인 대기 중이면 currentProgress는 유지 (진행 로그 표시용)
    }
  }

  const clearMessages = () => {
    messages.value = []
    sessionId.value = crypto.randomUUID()
    // Clear Intent Stack state when starting new session
    intentStack.value = null
    intentStackSummary.value = ''
    intentStackCount.value = 0
    // Phase 2: 대화 상태 초기화
    conversationState.value = null
    querySimilarity.value = 1.0
  }

  const setModel = (modelId: string) => {
    selectedModel.value = modelId
  }

  const setUseReact = (enabled: boolean) => {
    useReactAgent.value = enabled
  }

  // Fetch Intent Stack from server
  const fetchIntentStack = async () => {
    if (!sessionId.value) return

    isLoadingIntentStack.value = true
    try {
      const response = await fetch(`/api/chat/sessions/${sessionId.value}/intent-stack`)
      if (response.ok) {
        const data = await response.json()
        intentStack.value = data.intent_stack
        intentStackSummary.value = data.summary
        intentStackCount.value = data.intent_count
        // Phase 2: 대화 상태 및 유사도
        conversationState.value = data.conversation_state
        querySimilarity.value = data.query_similarity ?? 1.0
      }
    } catch (error) {
      console.error('Failed to fetch intent stack:', error)
    } finally {
      isLoadingIntentStack.value = false
    }
  }

  // Reset Intent Stack
  const resetIntentStack = async () => {
    if (!sessionId.value) return

    isLoadingIntentStack.value = true
    try {
      const response = await fetch(`/api/chat/sessions/${sessionId.value}/intent-stack`, {
        method: 'DELETE',
      })
      if (response.ok) {
        intentStack.value = null
        intentStackSummary.value = ''
        intentStackCount.value = 0
        return true
      }
      return false
    } catch (error) {
      console.error('Failed to reset intent stack:', error)
      return false
    } finally {
      isLoadingIntentStack.value = false
    }
  }

  // Deep Agent 모드 설정
  const setUseDeep = (enabled: boolean) => {
    useDeepAgent.value = enabled
    // Deep Agent와 ReAct는 상호 배타적
    if (enabled) {
      useReactAgent.value = false
    }
  }

  // Deep Agent 승인 처리
  const approveExecution = async () => {
    if (!approvalRequest.value) return

    await processApproval('approve')
  }

  // Deep Agent SQL 수정 후 승인
  const editAndApprove = async (editedSql: string) => {
    if (!approvalRequest.value) return

    await processApproval('edit', editedSql)
  }

  // Deep Agent 거부
  const rejectExecution = async (feedback: string = '') => {
    if (!approvalRequest.value) return

    await processApproval('reject', undefined, feedback)
  }

  // 승인/거부 처리 공통 함수
  const processApproval = async (
    decision: 'approve' | 'edit' | 'reject',
    editedSql?: string,
    feedback?: string
  ) => {
    // 이미 처리 중이거나 승인 요청이 없으면 무시 (중복 실행 방지)
    if (!approvalRequest.value || isProcessing.value) return

    isProcessing.value = true

    try {
      const response = await fetch('/api/chat/approve', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          thread_id: approvalRequest.value.thread_id,
          decision,
          edited_sql: editedSql,
          feedback,
        }),
      })

      if (!response.ok) {
        throw new Error(`Approval failed: ${response.status}`)
      }

      // SSE 스트림 처리
      const reader = response.body?.getReader()
      const decoder = new TextDecoder()
      let buffer = ''
      let assistantMessage = pendingAssistantMessage.value || {
        type: 'assistant' as const,
        content: '',
        timestamp: new Date(),
      }

      if (reader) {
        try {
          while (true) {
            const { done, value } = await reader.read()
            if (done) break

            buffer += decoder.decode(value, { stream: true })
            const lines = buffer.split('\n')
            buffer = lines.pop() || ''

            for (const line of lines) {
              if (line.startsWith('data: ')) {
                try {
                  const jsonStr = line.slice(6).trim()
                  if (!jsonStr) continue

                  const data = JSON.parse(jsonStr)

                  if (data.type === 'step_update') {
                    const stepIndex = currentProgress.value.findIndex(
                      s => s.node === data.node
                    )
                    if (stepIndex >= 0) {
                      currentProgress.value[stepIndex] = {
                        node: data.node,
                        status: data.status,
                        message: data.message,
                      }
                    } else {
                      // Deep Agent: 새 스텝 동적 추가
                      currentProgress.value.push({
                        node: data.node,
                        status: data.status,
                        message: data.message,
                      })
                    }
                  } else if (data.type === 'validation_error') {
                    // 수정된 SQL 검증 실패
                    assistantMessage.content = data.message
                  } else if (data.type === 'alternative_suggestion') {
                    // 거부 시 대안 제시
                    assistantMessage.content = `거부되었습니다. 대안:\n${data.suggestions.map((s: string) => `- ${s}`).join('\n')}`
                  } else if (data.type === 'complete') {
                    assistantMessage.content = data.response || 'Query completed.'
                    assistantMessage.sql = data.sql
                    assistantMessage.result = data.result
                    assistantMessage.visualization = data.visualization
                    assistantMessage.queryHistoryId = data.query_history_id || null
                    assistantMessage.executionLogId = data.execution_log_id || null
                  } else if (data.type === 'error') {
                    assistantMessage.content = `Error: ${data.error}`
                  }
                } catch (parseError) {
                  console.warn('SSE parse warning:', parseError, 'Line:', line)
                }
              }
            }
          }
        } finally {
          reader.releaseLock()
        }
      }

      // Deep Agent 진행 로그 저장
      if (currentProgress.value.length > 0) {
        assistantMessage.progressLog = [...currentProgress.value]
      }

      // 메시지 추가
      if (!assistantMessage.content) {
        assistantMessage.content = decision === 'reject'
          ? 'SQL 실행이 거부되었습니다.'
          : 'Query completed.'
      }
      messages.value.push(assistantMessage)

    } catch (error) {
      console.error('Approval error:', error)
      messages.value.push({
        type: 'assistant',
        content: `Error: ${error instanceof Error ? error.message : 'Unknown error'}`,
        timestamp: new Date(),
      })
    } finally {
      // 상태 초기화
      approvalRequest.value = null
      isWaitingForApproval.value = false
      pendingAssistantMessage.value = null
      isProcessing.value = false
      currentProgress.value = []

      // Intent Stack 갱신
      fetchIntentStack()
    }
  }

  // 승인 다이얼로그 닫기 (취소)
  const cancelApproval = () => {
    approvalRequest.value = null
    isWaitingForApproval.value = false
    pendingAssistantMessage.value = null
    isProcessing.value = false
  }

  return {
    messages,
    currentProgress,
    reactSteps,  // ReAct 에이전트 진행 상태
    isProcessing,
    sessionId,
    selectedModel,
    useReactAgent,  // ReAct 에이전트 모드
    useDeepAgent,   // Deep Agent 모드 (Human-in-the-Loop)
    // Deep Agent 승인 상태
    approvalRequest,
    isWaitingForApproval,
    // Intent Stack
    intentStack,
    intentStackSummary,
    intentStackCount,
    isLoadingIntentStack,
    // Phase 2: 대화 상태 및 유사도
    conversationState,
    querySimilarity,
    // Actions
    sendMessage,
    clearMessages,
    setModel,
    setUseReact,  // ReAct 모드 토글
    setUseDeep,   // Deep Agent 모드 토글
    // Deep Agent 승인 액션
    approveExecution,
    editAndApprove,
    rejectExecution,
    cancelApproval,
    // Intent Stack
    fetchIntentStack,
    resetIntentStack,
  }
})
