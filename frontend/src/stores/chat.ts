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
          use_react: useReactAgent.value,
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
                  } else if (data.type === 'complete') {
                    // ReAct 모드: output 필드, LangGraph 모드: response 필드
                    assistantMessage.content = data.data?.response || data.data?.output || 'Query completed.'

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
      isProcessing.value = false
      currentProgress.value = []
      reactSteps.value = []

      // Fetch updated Intent Stack after message processing
      fetchIntentStack()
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

  return {
    messages,
    currentProgress,
    reactSteps,  // ReAct 에이전트 진행 상태
    isProcessing,
    sessionId,
    selectedModel,
    useReactAgent,  // ReAct 에이전트 모드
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
    fetchIntentStack,
    resetIntentStack,
  }
})
