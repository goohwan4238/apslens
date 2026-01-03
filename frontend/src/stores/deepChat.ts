/**
 * Deep Chat Store for Deep Agent V4
 *
 * LangChain Deep Agents Harness 기반 Deep Agent V4를 위한 전용 상태 관리.
 *
 * Features:
 * - 계획 생성 및 승인 (FR-02)
 * - Todo 리스트 추적
 * - SQL 승인 (interrupt_on)
 * - SubAgent 진행 상태
 * - SSE 스트리밍 이벤트 처리
 */

import { defineStore } from 'pinia'
import { ref, computed, nextTick } from 'vue'
import { useTargetsStore } from './targets'

// =============================================================================
// Types
// =============================================================================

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

interface TodoItem {
  id: string
  description: string
  status: 'pending' | 'in_progress' | 'completed' | 'failed'
  created_at?: string
  completed_at?: string
  metadata?: Record<string, unknown>
  elapsed_seconds?: number      // 개별 작업 소요 시간
  total_elapsed_seconds?: number // 전체 경과 시간
}

interface ExecutionLogEntry {
  timestamp: number
  source: string
  message: string
  details?: Record<string, unknown>
}

interface DeepChatMessage {
  type: 'user' | 'assistant'
  content: string
  sql?: string
  result?: QueryResult
  visualization?: Visualization
  todos?: TodoItem[]
  executionLog?: ExecutionLogEntry[]
  totalElapsedSeconds?: number
  timestamp: Date
}

interface StepProgress {
  node: string
  status: 'pending' | 'running' | 'completed' | 'failed'
  message?: string
}

interface SubAgentProgress {
  name: string
  tool: string
  status: 'pending' | 'running' | 'completed' | 'failed'
}

// 계획 승인 요청
interface PlanApprovalRequest {
  type: 'plan'
  todos: TodoItem[]
  currentPlan: string
  threadId: string
}

// SQL 승인 요청
interface SQLApprovalRequest {
  type: 'sql'
  tool: string
  message: string
  allowedDecisions: string[]
  details: {
    question: string
    domain_context?: string
  }
  sql?: string  // 생성된 SQL
  previewResult?: {
    row_count: number
    columns: string[]
    success: boolean
  }
  currentTodo?: TodoItem
  threadId: string
}

type ApprovalRequest = PlanApprovalRequest | SQLApprovalRequest

interface ModelOption {
  id: string
  name: string
  description: string
}

// =============================================================================
// Constants
// =============================================================================

export const AVAILABLE_MODELS: ModelOption[] = [
  { id: 'gpt-4o-mini', name: 'GPT-4o Mini', description: 'Fast & Cost-effective' },
  { id: 'gpt-4o', name: 'GPT-4o', description: 'Balanced Performance' },
  { id: 'o1-mini', name: 'o1-mini', description: 'Advanced Reasoning' },
]

// =============================================================================
// Store
// =============================================================================

export const useDeepChatStore = defineStore('deepChat', () => {
  // Messages
  const messages = ref<DeepChatMessage[]>([])

  // Session
  const threadId = ref<string>(crypto.randomUUID())
  const selectedModel = ref<string>('gpt-4o')

  // Processing state
  const isProcessing = ref(false)
  const currentPhase = ref<'idle' | 'planning' | 'waiting_plan' | 'executing' | 'waiting_sql' | 'synthesizing'>('idle')

  // Progress tracking
  const stepProgress = ref<StepProgress[]>([])
  const subAgentProgress = ref<SubAgentProgress[]>([])

  // Todo list
  const todos = ref<TodoItem[]>([])
  const currentPlan = ref<string>('')
  const executionLog = ref<ExecutionLogEntry[]>([])
  const totalElapsedSeconds = ref<number>(0)

  // Approval state
  const approvalRequest = ref<ApprovalRequest | null>(null)
  const isWaitingForApproval = ref(false)
  const pendingAssistantMessage = ref<DeepChatMessage | null>(null)

  // Settings
  const requirePlanApproval = ref(false)
  const requireSQLApproval = ref(false)

  // Computed
  const todoProgress = computed(() => {
    const total = todos.value.length
    const completed = todos.value.filter(t => t.status === 'completed').length
    const inProgress = todos.value.filter(t => t.status === 'in_progress').length
    return {
      total,
      completed,
      inProgress,
      pending: total - completed - inProgress,
      percent: total > 0 ? Math.round((completed / total) * 100) : 0,
    }
  })

  // =============================================================================
  // Actions
  // =============================================================================

  const sendMessage = async (content: string) => {
    // Add user message
    messages.value.push({
      type: 'user',
      content,
      timestamp: new Date(),
    })

    isProcessing.value = true
    currentPhase.value = 'planning'
    stepProgress.value = []
    subAgentProgress.value = []
    todos.value = []
    currentPlan.value = ''

    // Vue가 즉시 재렌더링하도록 트리거 (progress 창 표시)
    await nextTick()

    let assistantMessage: DeepChatMessage = {
      type: 'assistant',
      content: '',
      timestamp: new Date(),
    }

    const controller = new AbortController()
    const timeoutId = setTimeout(() => controller.abort(), 180000) // 3 minute timeout

    try {
      const targetsStore = useTargetsStore()
      const currentTargetId = targetsStore.getCurrentTargetId()

      const response = await fetch('/api/deep/v4/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          message: content,
          session_id: threadId.value,
          target_id: currentTargetId,
          model: selectedModel.value,
          require_plan_approval: requirePlanApproval.value,
          require_sql_approval: requireSQLApproval.value,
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
            buffer = lines.pop() || ''

            for (const line of lines) {
              if (line.startsWith('data: ')) {
                try {
                  const jsonStr = line.slice(6).trim()
                  if (!jsonStr) continue

                  const event = JSON.parse(jsonStr)
                  handleSSEEvent(event, assistantMessage)

                  // 각 이벤트 후 Vue가 재렌더링하도록 대기 (실시간 UI 업데이트)
                  await nextTick()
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

      // 승인 대기 중이면 메시지 완료하지 않음
      if (isWaitingForApproval.value) {
        return
      }

      // Finalize message
      finalizeAssistantMessage(assistantMessage)

    } catch (error) {
      console.error('Deep chat error:', error)
      handleError(error, assistantMessage)
    } finally {
      clearTimeout(timeoutId)

      if (!isWaitingForApproval.value) {
        isProcessing.value = false
        currentPhase.value = 'idle'
      }
    }
  }

  const handleSSEEvent = (event: Record<string, unknown>, assistantMessage: DeepChatMessage) => {
    const eventType = event.type as string

    switch (eventType) {
      case 'start':
        threadId.value = (event.thread_id as string) || threadId.value
        break

      case 'step_update':
        updateStepProgress(event)
        break

      case 'plan_created':
        handlePlanCreated(event)
        break

      case 'waiting_approval':
        handleWaitingApproval(event, assistantMessage)
        break

      case 'todo_update':
        handleTodoUpdate(event)
        break

      case 'subagent_start':
        handleSubAgentStart(event)
        break

      case 'subagent_complete':
        handleSubAgentComplete(event)
        break

      case 'approval_request':
        handleApprovalRequest(event, assistantMessage)
        break

      case 'complete':
        handleComplete(event, assistantMessage)
        break

      case 'token':
        // LLM 스트리밍 응답 토큰 처리
        handleToken(event, assistantMessage)
        break

      case 'error':
        assistantMessage.content = `Error: ${event.error || 'Unknown error'}`
        break
    }
  }

  const handleToken = (event: Record<string, unknown>, assistantMessage: DeepChatMessage) => {
    const content = event.content as string
    if (content) {
      // 기존 content에 토큰 추가
      assistantMessage.content = (assistantMessage.content || '') + content
    }
  }

  const updateStepProgress = (event: Record<string, unknown>) => {
    const node = event.node as string
    const status = event.status as 'pending' | 'running' | 'completed' | 'failed'
    const message = event.message as string | undefined

    const existingIndex = stepProgress.value.findIndex(s => s.node === node)
    if (existingIndex >= 0) {
      stepProgress.value[existingIndex] = { node, status, message }
    } else {
      stepProgress.value.push({ node, status, message })
    }

    // Update phase
    if (node === 'plan') {
      currentPhase.value = status === 'completed' ? 'waiting_plan' : 'planning'
    } else if (node === 'execute') {
      currentPhase.value = 'executing'
    } else if (node === 'synthesize') {
      currentPhase.value = 'synthesizing'
    }
  }

  const handlePlanCreated = (event: Record<string, unknown>) => {
    const eventTodos = event.todos as Array<Record<string, unknown>>
    todos.value = eventTodos.map(t => ({
      id: t.id as string,
      description: t.description as string,
      status: (t.status as 'pending' | 'in_progress' | 'completed' | 'failed') || 'pending',
      created_at: t.created_at as string | undefined,
      completed_at: t.completed_at as string | undefined,
      metadata: t.metadata as Record<string, unknown> | undefined,
    }))
    currentPlan.value = event.current_plan as string || ''
  }

  const handleWaitingApproval = (event: Record<string, unknown>, assistantMessage: DeepChatMessage) => {
    const approvalType = event.approval_type as string

    if (approvalType === 'plan' && requirePlanApproval.value) {
      const resolvedThreadId = event.thread_id as string || threadId.value
      console.log('[DeepChat] Plan approval - event.thread_id:', event.thread_id, 'resolved:', resolvedThreadId)
      approvalRequest.value = {
        type: 'plan',
        todos: [...todos.value],
        currentPlan: currentPlan.value,
        threadId: resolvedThreadId,
      }
      isWaitingForApproval.value = true
      isProcessing.value = false  // 승인 대기 시 버튼 활성화
      pendingAssistantMessage.value = assistantMessage
      currentPhase.value = 'waiting_plan'
    } else if (approvalType === 'sql') {
      isProcessing.value = false  // SQL 승인 대기 시에도 버튼 활성화
      currentPhase.value = 'waiting_sql'
    }
  }

  const handleTodoUpdate = (event: Record<string, unknown>) => {
    const todoId = event.todo_id as string
    const status = event.status as 'pending' | 'in_progress' | 'completed' | 'failed'
    const message = event.message as string | undefined
    const elapsedSeconds = event.elapsed_seconds as number | undefined
    const totalElapsedSeconds = event.total_elapsed_seconds as number | undefined

    const todoIndex = todos.value.findIndex(t => t.id === todoId)
    if (todoIndex >= 0) {
      // Vue 반응성을 위해 배열 요소를 새 객체로 교체
      const updatedTodos = [...todos.value]
      updatedTodos[todoIndex] = {
        ...updatedTodos[todoIndex],
        status,
        elapsed_seconds: elapsedSeconds,
        total_elapsed_seconds: totalElapsedSeconds,
      }
      if (message) {
        updatedTodos[todoIndex].metadata = {
          ...updatedTodos[todoIndex].metadata,
          lastMessage: message,
        }
      }
      // 배열 전체를 새로 할당하여 반응성 트리거
      todos.value = updatedTodos
    }
  }

  const handleSubAgentStart = (event: Record<string, unknown>) => {
    const name = event.subagent as string
    const tool = event.tool as string

    subAgentProgress.value.push({
      name,
      tool,
      status: 'running',
    })
  }

  const handleSubAgentComplete = (event: Record<string, unknown>) => {
    const name = event.subagent as string

    const index = subAgentProgress.value.findIndex(s => s.name === name && s.status === 'running')
    if (index >= 0) {
      subAgentProgress.value[index].status = 'completed'
    }
  }

  const handleApprovalRequest = (event: Record<string, unknown>, assistantMessage: DeepChatMessage) => {
    const previewResult = event.preview_result as { row_count: number; columns: string[]; success: boolean } | undefined
    approvalRequest.value = {
      type: 'sql',
      tool: event.tool as string,
      message: event.message as string,
      allowedDecisions: event.allowed_decisions as string[] || ['approve', 'reject'],
      details: event.details as { question: string; domain_context?: string },
      sql: event.sql as string | undefined,  // 생성된 SQL
      previewResult: previewResult,  // 실행 결과 미리보기
      currentTodo: event.current_todo as TodoItem | undefined,
      threadId: event.thread_id as string || threadId.value,
    }
    isWaitingForApproval.value = true
    isProcessing.value = false  // SQL 승인 대기 시 버튼 활성화
    pendingAssistantMessage.value = assistantMessage
    currentPhase.value = 'waiting_sql'
  }

  const handleComplete = (event: Record<string, unknown>, assistantMessage: DeepChatMessage) => {
    // V4 format: sql_result, viz_result
    const sqlResult = event.sql_result as Record<string, unknown> | undefined
    const vizResult = event.viz_result as Record<string, unknown> | undefined

    // Update todos from complete event if provided (with final status)
    const eventTodos = event.todos as Array<Record<string, unknown>> | undefined
    if (eventTodos && eventTodos.length > 0) {
      todos.value = eventTodos.map(t => ({
        id: t.id as string,
        description: t.description as string,
        status: (t.status as 'pending' | 'in_progress' | 'completed' | 'failed') || 'pending',
        elapsed_seconds: t.elapsed_seconds as number | undefined,
        total_elapsed_seconds: t.total_elapsed_seconds as number | undefined,
        metadata: t.metadata as Record<string, unknown> | undefined,
      }))
    }

    // Update execution log and total elapsed time
    const eventLog = event.execution_log as Array<Record<string, unknown>> | undefined
    if (eventLog) {
      executionLog.value = eventLog.map(entry => ({
        timestamp: entry.timestamp as number,
        source: entry.source as string,
        message: entry.message as string,
        details: entry.details as Record<string, unknown> | undefined,
      }))
    }

    const eventTotalElapsed = event.total_elapsed_seconds as number | undefined
    if (eventTotalElapsed !== undefined) {
      totalElapsedSeconds.value = eventTotalElapsed
    }

    // Extract SQL and response from sql_result
    if (sqlResult) {
      assistantMessage.sql = sqlResult.sql as string | undefined
      assistantMessage.result = {
        data: (sqlResult.data as Record<string, unknown>[]) || [],
        columns: ((sqlResult.columns as Array<string | { name: string; type: string }>) || []).map(col =>
          typeof col === 'string' ? { name: col, type: 'unknown' } : col
        ),
        row_count: (sqlResult.row_count as number) || 0,
        execution_time_ms: (sqlResult.execution_time_ms as number) || 0,
      }

      // TOKEN으로 수집된 LLM 응답이 없으면 기본 메시지 사용
      if (!assistantMessage.content) {
        const rowCount = sqlResult.row_count as number || 0
        const score = sqlResult.llm_score as number | undefined
        assistantMessage.content = `쿼리가 성공적으로 실행되었습니다. ${rowCount}개의 결과가 반환되었습니다.`
        if (score !== undefined) {
          assistantMessage.content += ` (평가 점수: ${(score * 100).toFixed(0)}%)`
        }
      }
    } else {
      // Fallback to legacy format - TOKEN으로 수집된 content 우선 사용
      if (!assistantMessage.content) {
        assistantMessage.content = event.response as string || 'Query completed.'
      }
      assistantMessage.sql = event.sql as string | undefined

      const result = event.result as Record<string, unknown> | undefined
      if (result) {
        assistantMessage.result = {
          data: (result.data as Record<string, unknown>[]) || [],
          columns: ((result.columns as Array<string | { name: string; type: string }>) || []).map(col =>
            typeof col === 'string' ? { name: col, type: 'unknown' } : col
          ),
          row_count: (result.row_count as number) || 0,
          execution_time_ms: (result.execution_time_ms as number) || 0,
        }
      }
    }

    // V4 visualization format
    if (vizResult && vizResult.chart_type) {
      assistantMessage.visualization = {
        type: vizResult.chart_type as string,
        config: vizResult.chart_config as Record<string, unknown> || {},
      }
    } else {
      // Fallback to legacy format
      const visualization = event.visualization as Record<string, unknown> | undefined
      if (visualization && visualization.chart_type) {
        assistantMessage.visualization = {
          type: visualization.chart_type as string,
          config: visualization.chart_config as Record<string, unknown> || {},
        }
      }
    }

    // Save todos and execution log to message
    assistantMessage.todos = [...todos.value]
    assistantMessage.executionLog = [...executionLog.value]
    assistantMessage.totalElapsedSeconds = totalElapsedSeconds.value
    currentPhase.value = 'idle'
  }

  const finalizeAssistantMessage = (assistantMessage: DeepChatMessage) => {
    if (!assistantMessage.content) {
      assistantMessage.content = assistantMessage.sql
        ? 'Query executed successfully.'
        : 'No response received.'
    }

    assistantMessage.todos = [...todos.value]
    messages.value.push(assistantMessage)
  }

  const handleError = (error: unknown, assistantMessage: DeepChatMessage) => {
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

  // =============================================================================
  // Approval Actions
  // =============================================================================

  const approvePlan = async () => {
    if (!approvalRequest.value || approvalRequest.value.type !== 'plan') return

    await processApproval('approve')
  }

  const editPlan = async (feedback: string) => {
    if (!approvalRequest.value || approvalRequest.value.type !== 'plan') return

    await processApproval('edit', undefined, feedback)
  }

  const rejectPlan = async () => {
    if (!approvalRequest.value || approvalRequest.value.type !== 'plan') return

    await processApproval('reject')
  }

  const approveSQL = async () => {
    if (!approvalRequest.value || approvalRequest.value.type !== 'sql') return

    await processApproval('approve')
  }

  const editSQL = async (editedSql: string) => {
    if (!approvalRequest.value || approvalRequest.value.type !== 'sql') return

    await processApproval('edit', editedSql)
  }

  const rejectSQL = async (feedback: string = '') => {
    if (!approvalRequest.value || approvalRequest.value.type !== 'sql') return

    await processApproval('reject', undefined, feedback)
  }

  const processApproval = async (
    decision: 'approve' | 'edit' | 'reject',
    editedSql?: string,
    feedback?: string
  ) => {
    if (!approvalRequest.value || isProcessing.value) return

    isProcessing.value = true

    const approvalType = approvalRequest.value.type
    const currentThreadId = approvalRequest.value.threadId
    const endpoint = approvalType === 'plan'
      ? '/api/deep/v4/chat/approve-plan'
      : '/api/deep/v4/chat/approve-sql'

    // 승인 처리 시작 시 대기 상태 초기화 (중요!)
    isWaitingForApproval.value = false
    approvalRequest.value = null

    // Vue가 상태 변경을 반영하도록 즉시 재렌더링 트리거
    await nextTick()

    try {
      const body: Record<string, unknown> = {
        thread_id: currentThreadId,
        decision,
      }

      if (approvalType === 'plan') {
        body.feedback = feedback
      } else {
        body.edited_sql = editedSql
        body.feedback = feedback
      }

      const response = await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      })

      if (!response.ok) {
        throw new Error(`Approval failed: ${response.status}`)
      }

      // Handle SSE stream
      const reader = response.body?.getReader()
      const decoder = new TextDecoder()
      let buffer = ''
      let assistantMessage = pendingAssistantMessage.value || {
        type: 'assistant' as const,
        content: '',
        timestamp: new Date(),
      }

      currentPhase.value = 'executing'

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

                  const event = JSON.parse(jsonStr)
                  handleSSEEvent(event, assistantMessage)

                  // 각 이벤트 후 Vue가 재렌더링하도록 대기 (실시간 UI 업데이트)
                  await nextTick()

                  // Check for new approval request (handleSSEEvent may set a new approvalRequest)
                  const currentApproval = approvalRequest.value as ApprovalRequest | null
                  if (isWaitingForApproval.value && currentApproval?.type === 'sql') {
                    pendingAssistantMessage.value = assistantMessage
                    return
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

      // Finalize
      finalizeAssistantMessage(assistantMessage)

    } catch (error) {
      console.error('Approval error:', error)
      messages.value.push({
        type: 'assistant',
        content: `Error: ${error instanceof Error ? error.message : 'Unknown error'}`,
        timestamp: new Date(),
      })
    } finally {
      // 새 승인 요청이 없으면 상태 정리
      if (!isWaitingForApproval.value) {
        pendingAssistantMessage.value = null
      }
      isProcessing.value = false
      if (!isWaitingForApproval.value) {
        currentPhase.value = 'idle'
      }
    }
  }

  const cancelApproval = () => {
    resetApprovalState()
  }

  const resetApprovalState = () => {
    approvalRequest.value = null
    isWaitingForApproval.value = false
    pendingAssistantMessage.value = null
  }

  // =============================================================================
  // Other Actions
  // =============================================================================

  const clearMessages = () => {
    messages.value = []
    threadId.value = crypto.randomUUID()
    todos.value = []
    currentPlan.value = ''
    executionLog.value = []
    totalElapsedSeconds.value = 0
    stepProgress.value = []
    subAgentProgress.value = []
    resetApprovalState()
    currentPhase.value = 'idle'
  }

  const setModel = (modelId: string) => {
    selectedModel.value = modelId
  }

  const setRequirePlanApproval = (enabled: boolean) => {
    requirePlanApproval.value = enabled
  }

  const setRequireSQLApproval = (enabled: boolean) => {
    requireSQLApproval.value = enabled
  }

  // =============================================================================
  // Return
  // =============================================================================

  return {
    // State
    messages,
    threadId,
    selectedModel,
    isProcessing,
    currentPhase,
    stepProgress,
    subAgentProgress,
    todos,
    currentPlan,
    executionLog,
    totalElapsedSeconds,
    approvalRequest,
    isWaitingForApproval,
    requirePlanApproval,
    requireSQLApproval,

    // Computed
    todoProgress,

    // Actions
    sendMessage,
    clearMessages,
    setModel,
    setRequirePlanApproval,
    setRequireSQLApproval,

    // Plan Approval
    approvePlan,
    editPlan,
    rejectPlan,

    // SQL Approval
    approveSQL,
    editSQL,
    rejectSQL,

    // Cancel
    cancelApproval,
  }
})
