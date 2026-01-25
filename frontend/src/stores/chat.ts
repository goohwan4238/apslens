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
  progressLog?: ProgressStep[]
  todos?: TodoItem[]
  llmScore?: number | null
  timestamp: Date
}

interface ProgressStep {
  node: string
  status: 'pending' | 'running' | 'completed' | 'failed'
  message?: string
}

interface TodoItem {
  id: string
  task: string
  status: string
  result?: string
}

interface ModelOption {
  id: string
  name: string
  description: string
}

// V4 승인 요청
interface ApprovalRequest {
  type: 'waiting_approval' | 'approval_request'
  approvalType: 'plan' | 'sql'
  message?: string
  todos?: TodoItem[]
  sql?: string
  explanation?: string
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
]

export const useChatStore = defineStore('chat', () => {
  const messages = ref<ChatMessage[]>([])
  const currentProgress = ref<ProgressStep[]>([])
  const currentTodos = ref<TodoItem[]>([])
  const isProcessing = ref(false)
  const sessionId = ref<string>(crypto.randomUUID())
  const selectedModel = ref<string>('gpt-4o')

  // V4 승인 상태
  const approvalRequest = ref<ApprovalRequest | null>(null)
  const isWaitingForApproval = ref(false)
  const pendingAssistantMessage = ref<ChatMessage | null>(null)

  // Intent Stack state
  const intentStack = ref<IntentStack | null>(null)
  const intentStackSummary = ref<string>('')
  const intentStackCount = ref<number>(0)
  const isLoadingIntentStack = ref(false)

  // Conversation state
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
    currentProgress.value = []
    currentTodos.value = []

    let assistantMessage: ChatMessage = {
      type: 'assistant',
      content: '',
      timestamp: new Date(),
    }

    const controller = new AbortController()
    const timeoutId = setTimeout(() => controller.abort(), 120000)

    try {
      const targetsStore = useTargetsStore()
      const currentTargetId = targetsStore.getCurrentTargetId()

      // V4 uses /api/chat directly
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
          require_plan_approval: true,
          require_sql_approval: true,
        }),
        signal: controller.signal,
      })

      if (!response.ok) {
        throw new Error(`Server error: ${response.status}`)
      }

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
            buffer = lines.pop() || ''

            for (const line of lines) {
              // Handle SSE format (event: type\ndata: json)
              if (line.startsWith('data: ')) {
                try {
                  const jsonStr = line.slice(6).trim()
                  if (!jsonStr) continue

                  const data = JSON.parse(jsonStr)
                  handleSSEEvent(data, assistantMessage)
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

      // If waiting for approval, don't finalize message
      if (isWaitingForApproval.value) {
        return
      }

      finalizeMessage(assistantMessage)

    } catch (error) {
      console.error('Chat error:', error)
      handleError(error, assistantMessage)
    } finally {
      clearTimeout(timeoutId)
      isProcessing.value = false

      if (!isWaitingForApproval.value) {
        currentProgress.value = []
        fetchIntentStack()
      }
    }
  }

  const handleSSEEvent = (data: Record<string, unknown>, assistantMessage: ChatMessage) => {
    const eventType = data.type as string

    switch (eventType) {
      case 'start':
        // Agent started
        break

      case 'step_update':
        handleStepUpdate(data)
        break

      case 'plan_created':
        handlePlanCreated(data)
        break

      case 'waiting_approval':
        handleWaitingApproval(data, assistantMessage)
        break

      case 'approval_request':
        handleApprovalRequest(data, assistantMessage)
        break

      case 'todo_update':
        handleTodoUpdate(data)
        break

      case 'subagent_start':
        handleSubagentStart(data)
        break

      case 'subagent_complete':
        handleSubagentComplete(data)
        break

      case 'sql_result':
        handleSqlResult(data, assistantMessage)
        break

      case 'viz_result':
        handleVizResult(data, assistantMessage)
        break

      case 'complete':
        handleComplete(data, assistantMessage)
        break

      case 'error':
        assistantMessage.content = `Error: ${data.error || 'Unknown error'}`
        break

      default:
        console.log('Unknown SSE event type:', eventType, data)
    }
  }

  const handleStepUpdate = (data: Record<string, unknown>) => {
    const node = data.node as string
    const status = data.status as ProgressStep['status']
    const message = data.message as string | undefined

    const stepIndex = currentProgress.value.findIndex(s => s.node === node)
    if (stepIndex >= 0) {
      currentProgress.value[stepIndex] = { node, status, message }
    } else {
      currentProgress.value.push({ node, status, message })
    }
  }

  const handlePlanCreated = (data: Record<string, unknown>) => {
    const todos = data.todos as TodoItem[] | undefined
    if (todos) {
      currentTodos.value = todos
    }
  }

  const handleWaitingApproval = (data: Record<string, unknown>, assistantMessage: ChatMessage) => {
    const approvalType = data.type === 'waiting_approval'
      ? (data.data as Record<string, unknown>)?.type as 'plan' | 'sql' || 'plan'
      : 'plan'

    approvalRequest.value = {
      type: 'waiting_approval',
      approvalType,
      todos: (data.todos || currentTodos.value) as TodoItem[],
      thread_id: sessionId.value,
    }
    isWaitingForApproval.value = true
    pendingAssistantMessage.value = assistantMessage
  }

  const handleApprovalRequest = (data: Record<string, unknown>, assistantMessage: ChatMessage) => {
    const sql = (data.sql || (data.args as Record<string, unknown>)?.sql) as string | undefined

    approvalRequest.value = {
      type: 'approval_request',
      approvalType: 'sql',
      sql,
      explanation: data.explanation as string | undefined,
      thread_id: sessionId.value,
    }
    isWaitingForApproval.value = true
    pendingAssistantMessage.value = assistantMessage

    if (sql) {
      assistantMessage.sql = sql
    }
  }

  const handleTodoUpdate = (data: Record<string, unknown>) => {
    const todoId = data.todo_id as string
    const status = data.status as string
    const result = data.result as string | undefined

    const todoIndex = currentTodos.value.findIndex(t => t.id === todoId)
    if (todoIndex >= 0) {
      currentTodos.value[todoIndex] = {
        ...currentTodos.value[todoIndex],
        status,
        result,
      }
    }
  }

  const handleSubagentStart = (data: Record<string, unknown>) => {
    const subagent = data.subagent as string || data.name as string
    currentProgress.value.push({
      node: subagent,
      status: 'running',
      message: data.message as string | undefined,
    })
  }

  const handleSubagentComplete = (data: Record<string, unknown>) => {
    const subagent = data.subagent as string || data.name as string
    const stepIndex = currentProgress.value.findIndex(s => s.node === subagent)
    if (stepIndex >= 0) {
      currentProgress.value[stepIndex].status = 'completed'
    }
  }

  const handleSqlResult = (data: Record<string, unknown>, assistantMessage: ChatMessage) => {
    assistantMessage.sql = data.sql as string | undefined
    if (data.data && data.columns) {
      assistantMessage.result = {
        data: data.data as Record<string, unknown>[],
        columns: (data.columns as Array<string | { name: string; type: string }>).map(col =>
          typeof col === 'string' ? { name: col, type: 'unknown' } : col
        ),
        row_count: (data.row_count as number) || (data.data as unknown[])?.length || 0,
        execution_time_ms: (data.execution_time_ms as number) || 0,
      }
    }
  }

  const handleVizResult = (data: Record<string, unknown>, assistantMessage: ChatMessage) => {
    if (data.chart_type) {
      assistantMessage.visualization = {
        type: data.chart_type as string,
        config: (data.chart_config || data.config || {}) as Record<string, unknown>,
      }
    }
  }

  const handleComplete = (data: Record<string, unknown>, assistantMessage: ChatMessage) => {
    // Extract nested data if present
    const completeData = (data.data || data) as Record<string, unknown>

    assistantMessage.content = (completeData.response || completeData.output || 'Query completed.') as string

    // SQL result
    const sqlResult = completeData.sql_result as Record<string, unknown> | undefined
    if (sqlResult) {
      assistantMessage.sql = sqlResult.sql as string | undefined
      if (sqlResult.data && sqlResult.columns) {
        assistantMessage.result = {
          data: sqlResult.data as Record<string, unknown>[],
          columns: (sqlResult.columns as Array<string | { name: string; type: string }>).map(col =>
            typeof col === 'string' ? { name: col, type: 'unknown' } : col
          ),
          row_count: (sqlResult.row_count as number) || 0,
          execution_time_ms: (sqlResult.execution_time_ms as number) || 0,
        }
      }
    }

    // Visualization result
    const vizResult = completeData.viz_result as Record<string, unknown> | undefined
    if (vizResult && vizResult.chart_type) {
      assistantMessage.visualization = {
        type: vizResult.chart_type as string,
        config: (vizResult.chart_config || vizResult.config || {}) as Record<string, unknown>,
      }
    }

    // Todos
    const todos = completeData.todos as TodoItem[] | undefined
    if (todos) {
      assistantMessage.todos = todos
    }

    // LLM Score
    const llmScore = completeData.llm_score as number | undefined
    if (llmScore !== undefined) {
      assistantMessage.llmScore = llmScore
    }
  }

  const finalizeMessage = (assistantMessage: ChatMessage) => {
    if (!assistantMessage.content) {
      assistantMessage.content = assistantMessage.sql
        ? 'Query executed successfully.'
        : 'No response received.'
    }

    if (currentProgress.value.length > 0) {
      assistantMessage.progressLog = [...currentProgress.value]
    }

    if (currentTodos.value.length > 0) {
      assistantMessage.todos = [...currentTodos.value]
    }

    messages.value.push(assistantMessage)
  }

  const handleError = (error: unknown, assistantMessage: ChatMessage) => {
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
  }

  const clearMessages = () => {
    messages.value = []
    sessionId.value = crypto.randomUUID()
    intentStack.value = null
    intentStackSummary.value = ''
    intentStackCount.value = 0
    conversationState.value = null
    querySimilarity.value = 1.0
    currentTodos.value = []
  }

  const setModel = (modelId: string) => {
    selectedModel.value = modelId
  }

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
        conversationState.value = data.conversation_state
        querySimilarity.value = data.query_similarity ?? 1.0
      }
    } catch (error) {
      console.error('Failed to fetch intent stack:', error)
    } finally {
      isLoadingIntentStack.value = false
    }
  }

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

  // V4 승인 처리
  const approveExecution = async () => {
    if (!approvalRequest.value) return
    await processApproval('approve')
  }

  const editAndApprove = async (editedSql: string) => {
    if (!approvalRequest.value) return
    await processApproval('edit', editedSql)
  }

  const rejectExecution = async (feedback: string = '') => {
    if (!approvalRequest.value) return
    await processApproval('reject', undefined, feedback)
  }

  const processApproval = async (
    decision: 'approve' | 'edit' | 'reject',
    editedSql?: string,
    feedback?: string
  ) => {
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
                  handleSSEEvent(data, assistantMessage)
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

      finalizeMessage(assistantMessage)

    } catch (error) {
      console.error('Approval error:', error)
      messages.value.push({
        type: 'assistant',
        content: `Error: ${error instanceof Error ? error.message : 'Unknown error'}`,
        timestamp: new Date(),
      })
    } finally {
      approvalRequest.value = null
      isWaitingForApproval.value = false
      pendingAssistantMessage.value = null
      isProcessing.value = false
      currentProgress.value = []
      currentTodos.value = []
      fetchIntentStack()
    }
  }

  const cancelApproval = () => {
    approvalRequest.value = null
    isWaitingForApproval.value = false
    pendingAssistantMessage.value = null
    isProcessing.value = false
  }

  return {
    messages,
    currentProgress,
    currentTodos,
    isProcessing,
    sessionId,
    selectedModel,
    // V4 승인 상태
    approvalRequest,
    isWaitingForApproval,
    // Intent Stack
    intentStack,
    intentStackSummary,
    intentStackCount,
    isLoadingIntentStack,
    // Conversation state
    conversationState,
    querySimilarity,
    // Actions
    sendMessage,
    clearMessages,
    setModel,
    // V4 승인 액션
    approveExecution,
    editAndApprove,
    rejectExecution,
    cancelApproval,
    // Intent Stack
    fetchIntentStack,
    resetIntentStack,
  }
})
