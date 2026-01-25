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

// V5: 상세 디버그 로그 타입 (핵심 이벤트만)
interface DebugLogEntry {
  id: number
  type: 'tool_call' | 'tool_result' | 'intent_analysis' | 'evaluation' | 'subagent_start' | 'subagent_complete' | 'todo_update' | 'plan_created' | 'agent_thinking' | 'agent_state'
  elapsed: number
  timestamp: Date
  data: Record<string, unknown>
}

// 중간 결과 (실행 중 표시용)
interface IntermediateResult {
  id: string
  type: 'sql' | 'analysis' | 'info' | 'python'
  title: string
  content: string
  data?: QueryResult
  visualization?: Visualization
  pythonResult?: PythonResultItem  // Python 분석 결과
  timestamp: Date
}

// 복수 SQL 결과 아이템
interface SQLResultItem {
  sql: string
  result: QueryResult
  visualization?: Visualization
  stepContext: string
  stepIndex: number
}

// Python 분석 결과 아이템
interface PythonResultItem {
  analysisType: string
  question: string
  code: string
  output: Record<string, unknown>
  interpretation: string
  success: boolean
  stepContext: string
  stepIndex: number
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
  intermediateResults?: IntermediateResult[]  // 중간 결과들
  sqlResults?: SQLResultItem[]  // 복수 SQL 결과
  pythonResults?: PythonResultItem[]  // Python 분석 결과
  debugLogs?: DebugLogEntry[]  // V5: 상세 디버그 로그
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

  // V5: 상세 디버그 로그
  const debugLogs = ref<DebugLogEntry[]>([])
  let debugLogId = 0

  // V5: 중간 결과 (실행 중 표시용)
  const intermediateResults = ref<IntermediateResult[]>([])
  let intermediateResultId = 0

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
    executionLog.value = []
    totalElapsedSeconds.value = 0
    debugLogs.value = []
    debugLogId = 0
    intermediateResults.value = []
    intermediateResultId = 0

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
        // "결과 종합 중" 같은 agent thinking 상태를 디버그 로그에 추가
        handleStepUpdateLog(event)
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

      // V5: 중간 결과 이벤트
      case 'intermediate_result':
        handleIntermediateResult(event, assistantMessage)
        break

      // V5: SQL 결과 이벤트 (중간 결과로 표시)
      case 'sql_result':
        handleSQLResult(event, assistantMessage)
        break

      // V5: 시각화 결과 이벤트
      case 'viz_result':
        handleVizResult(event, assistantMessage)
        break

      // V5: Python 분석 결과 이벤트
      case 'python_result':
        handlePythonResult(event, assistantMessage)
        break

      // V5: 상세 디버그 로그 이벤트 (핵심 이벤트만)
      case 'tool_call':
      case 'tool_result':
      case 'intent_analysis':
      case 'evaluation':
      case 'subagent_start':
      case 'subagent_complete':
      case 'todo_update':
      case 'plan_created':
      case 'agent_state':  // Main Agent 상태 변화 (thinking time 표시)
        handleDebugLog(eventType, event)
        break

      // 불필요한 로그는 무시 (debug_log, llm_thinking)
    }
  }

  // V5: 중간 결과 핸들러
  const handleIntermediateResult = (event: Record<string, unknown>, assistantMessage: DeepChatMessage) => {
    const result: IntermediateResult = {
      id: `ir-${++intermediateResultId}`,
      type: (event.result_type as 'sql' | 'analysis' | 'info') || 'info',
      title: (event.title as string) || '중간 결과',
      content: (event.content as string) || '',
      timestamp: new Date(),
    }

    // 데이터가 있으면 추가
    const data = event.data as Record<string, unknown> | undefined
    if (data) {
      result.data = {
        data: (data.data as Record<string, unknown>[]) || [],
        columns: ((data.columns as Array<string | { name: string; type: string }>) || []).map(col =>
          typeof col === 'string' ? { name: col, type: 'unknown' } : col
        ),
        row_count: (data.row_count as number) || 0,
        execution_time_ms: (data.execution_time_ms as number) || 0,
      }
    }

    // 시각화가 있으면 추가
    const viz = event.visualization as Record<string, unknown> | undefined
    if (viz && viz.chart_type) {
      result.visualization = {
        type: viz.chart_type as string,
        config: viz.chart_config as Record<string, unknown> || {},
      }
    }

    intermediateResults.value.push(result)

    // 메시지에도 저장
    if (!assistantMessage.intermediateResults) {
      assistantMessage.intermediateResults = []
    }
    assistantMessage.intermediateResults.push(result)

    console.log('[DeepChat] Intermediate result:', result.title)
  }

  // V5: SQL 결과 핸들러 (실시간 업데이트)
  const handleSQLResult = (event: Record<string, unknown>, assistantMessage: DeepChatMessage) => {
    const sqlResult = event as Record<string, unknown>

    // SQL과 결과를 메시지에 저장
    assistantMessage.sql = sqlResult.sql as string | undefined
    assistantMessage.result = {
      data: (sqlResult.data as Record<string, unknown>[]) || [],
      columns: ((sqlResult.columns as Array<string | { name: string; type: string }>) || []).map(col =>
        typeof col === 'string' ? { name: col, type: 'unknown' } : col
      ),
      row_count: (sqlResult.row_count as number) || 0,
      execution_time_ms: (sqlResult.execution_time_ms as number) || 0,
    }

    console.log(`[DeepChat] SQL result received: ${assistantMessage.result.row_count} rows`)
  }

  // V5: 시각화 결과 핸들러
  const handleVizResult = (event: Record<string, unknown>, assistantMessage: DeepChatMessage) => {
    const vizResult = event as Record<string, unknown>

    if (vizResult.chart_type) {
      assistantMessage.visualization = {
        type: vizResult.chart_type as string,
        config: vizResult.chart_config as Record<string, unknown> || {},
      }
      console.log(`[DeepChat] Viz result received: ${vizResult.chart_type}`)
    }
  }

  // 도구 표시 이름 반환
  const getToolDisplayName = (toolName: string, event: Record<string, unknown>): string => {
    const toolDisplayNames: Record<string, string> = {
      'search_glossary': '도메인 검색',
      'analyze_intent': '의도 분석',
      'evaluate_result': '결과 평가',
      'ask_user': '사용자 질문',
      'write_todos': '계획 수립',
      'sql_query': 'SQL 실행',
      'visualize': '시각화',
      'python_analysis': 'Python 분석',
    }

    if (toolName === 'task') {
      const args = event.args as Record<string, unknown> | undefined
      const subagentType = args?.subagent_type as string | undefined
      const subagentNames: Record<string, string> = {
        'sql-expert': 'SQL Expert',
        'viz-expert': 'Visualization Expert',
        'python-analyst': 'Python Analyst',
      }
      return `SubAgent 호출:${subagentNames[subagentType || ''] || subagentType || 'unknown'}`
    }

    return toolDisplayNames[toolName] || toolName
  }

  // step_update를 디버그 로그에 추가 (agent thinking 상태)
  const handleStepUpdateLog = (event: Record<string, unknown>) => {
    const node = event.node as string
    const status = event.status as string
    const message = event.message as string | undefined
    const elapsed = totalElapsedSeconds.value || 0

    // 주요 상태 변화만 로깅
    const importantNodes = ['synthesize', 'execute', 'plan', 'analyze']
    if (!importantNodes.includes(node)) return

    // "결과 종합 중", "실행 중" 같은 running 상태를 로깅
    if (status === 'running' && message) {
      const entry: DebugLogEntry = {
        id: ++debugLogId,
        type: 'agent_thinking',
        elapsed,
        timestamp: new Date(),
        data: { node, status, message },
      }
      debugLogs.value.push(entry)
      console.log(`[${elapsed.toFixed(1)}s] 🤔 ${message}`)
    }
  }

  // V5: Python 분석 결과 핸들러
  const handlePythonResult = (event: Record<string, unknown>, assistantMessage: DeepChatMessage) => {
    const pythonResult = event as Record<string, unknown>

    const resultItem: PythonResultItem = {
      analysisType: (pythonResult.analysis_type as string) || 'unknown',
      question: (pythonResult.question as string) || '',
      code: (pythonResult.code as string) || '',
      output: (pythonResult.output as Record<string, unknown>) || {},
      interpretation: (pythonResult.interpretation as string) || '',
      success: (pythonResult.success as boolean) || false,
      stepContext: (pythonResult.step_context as string) || 'Python 분석',
      stepIndex: (pythonResult.step_index as number) ?? 0,
    }

    // pythonResults 배열 초기화 및 추가
    if (!assistantMessage.pythonResults) {
      assistantMessage.pythonResults = []
    }
    assistantMessage.pythonResults.push(resultItem)

    console.log(`[DeepChat] Python result received: ${resultItem.analysisType}, success=${resultItem.success}`)
  }

  // V5: 디버그 로그 핸들러 (핵심 이벤트만 저장)
  const handleDebugLog = (eventType: string, event: Record<string, unknown>) => {
    // 도구 호출 로깅 - 모든 도구를 UI에 표시
    if (eventType === 'tool_call') {
      const toolName = event.tool as string
      // 모든 도구를 UI에 표시 (search_glossary 포함)
      const displayName = getToolDisplayName(toolName, event)
      console.log(`[${event.elapsed}s] 🔧 ${displayName}`)
    }

    if (eventType === 'tool_result') {
      const toolName = event.tool as string
      console.log(`[${event.elapsed}s] ✅ ${toolName} - ${event.summary}`)
    }

    const entry: DebugLogEntry = {
      id: ++debugLogId,
      type: eventType as DebugLogEntry['type'],
      elapsed: (event.elapsed as number) || 0,
      timestamp: new Date(),
      data: event,
    }
    debugLogs.value.push(entry)

    // 콘솔에도 출력 (개발자 도구에서 확인 가능)
    const logStyles = {
      tool_call: 'color: blue; font-weight: bold',
      tool_result: 'color: green',
      intent_analysis: 'color: teal; font-weight: bold',
      evaluation: 'color: brown',
      subagent_start: 'color: purple; font-weight: bold',
      subagent_complete: 'color: green; font-weight: bold',
      todo_update: 'color: orange',
      plan_created: 'color: indigo; font-weight: bold',
      agent_state: 'color: cyan; font-weight: bold',
      agent_thinking: 'color: cyan',
    }

    const style = logStyles[eventType as keyof typeof logStyles] || 'color: black'

    if (eventType === 'agent_state') {
      const node = event.node as string
      const state = event.state as string
      const message = event.message as string
      // model 노드 처리 시 Main Agent 생각 시간 표시
      if (node === 'model' && state === 'processing') {
        console.log(`%c[${event.elapsed}s] 🧠 Main Agent 처리 중...`, 'color: cyan; font-weight: bold')
      }
    } else if (eventType === 'tool_call') {
      const toolName = event.tool as string
      const displayName = getToolDisplayName(toolName, event)
      if (toolName === 'task') {
        console.log(`%c[${event.elapsed}s] 🚀 ${displayName}`, style)
      } else {
        console.log(`%c[${event.elapsed}s] 🔧 ${displayName}`, style, event.args)
      }
    } else if (eventType === 'tool_result') {
      const toolName = event.tool as string
      const displayName = getToolDisplayName(toolName, event)
      console.log(`%c[${event.elapsed}s] ✅ ${displayName} 완료`, style)
    } else if (eventType === 'subagent_start') {
      console.log(`%c[${event.elapsed}s] 🚀 ${event.subagent} 시작`, style)
    } else if (eventType === 'subagent_complete') {
      console.log(`%c[${event.elapsed}s] ✅ ${event.subagent} 완료`, style)
    } else if (eventType === 'intent_analysis') {
      console.log(`%c[${event.elapsed}s] 🎯 의도분석: ${event.intent_type}, 복잡도: ${event.complexity}`, style)
    } else if (eventType === 'evaluation') {
      console.log(`%c[${event.elapsed}s] 📊 평가: 점수=${event.quality_score}, 완료=${event.is_complete}`, style)
    } else if (eventType === 'todo_update') {
      console.log(`%c[${event.elapsed}s] 📋 작업 상태: ${event.todo_id} → ${event.status}`, style)
    } else if (eventType === 'plan_created') {
      const todoCount = (event.todos as unknown[])?.length || 0
      console.log(`%c[${event.elapsed}s] 📝 계획 수립: ${todoCount}단계`, style)
    } else {
      console.log(`%c[${event.elapsed}s] ${eventType}:`, style, event)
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
    console.log('[DeepChat] handlePlanCreated - received todos:', eventTodos?.length || 0)
    console.log('[DeepChat] handlePlanCreated - raw event.todos:', JSON.stringify(eventTodos?.slice(0, 2)))

    if (eventTodos && eventTodos.length > 0) {
      todos.value = eventTodos.map(t => ({
        id: t.id as string,
        description: t.description as string,
        status: (t.status as 'pending' | 'in_progress' | 'completed' | 'failed') || 'pending',
        created_at: t.created_at as string | undefined,
        completed_at: t.completed_at as string | undefined,
        metadata: t.metadata as Record<string, unknown> | undefined,
      }))
      currentPlan.value = event.current_plan as string || ''
      console.log('[DeepChat] handlePlanCreated - todos.value set:', todos.value.length, 'items')
      console.log('[DeepChat] handlePlanCreated - todos details:', todos.value.map(t => ({ id: t.id, status: t.status })))
    } else {
      console.warn('[DeepChat] handlePlanCreated - NO TODOS in event!')
    }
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
    // V5 format: sql_results (복수), sql_result (단일 호환)
    const sqlResults = event.sql_results as Array<Record<string, unknown>> | undefined
    const vizResults = event.viz_results as Array<Record<string, unknown>> | undefined
    const pythonResults = event.python_results as Array<Record<string, unknown>> | undefined
    const sqlResult = event.sql_result as Record<string, unknown> | undefined
    const vizResult = event.viz_result as Record<string, unknown> | undefined
    const pythonResult = event.python_result as Record<string, unknown> | undefined

    // Update todos from complete event if provided (with final status)
    const eventTodos = event.todos as Array<Record<string, unknown>> | undefined
    console.log('[DeepChat] handleComplete - event.todos:', eventTodos?.length || 0)
    console.log('[DeepChat] handleComplete - current todos.value before update:', todos.value.length)

    if (eventTodos && eventTodos.length > 0) {
      todos.value = eventTodos.map(t => ({
        id: t.id as string,
        description: t.description as string,
        status: (t.status as 'pending' | 'in_progress' | 'completed' | 'failed') || 'pending',
        elapsed_seconds: t.elapsed_seconds as number | undefined,
        total_elapsed_seconds: t.total_elapsed_seconds as number | undefined,
        metadata: t.metadata as Record<string, unknown> | undefined,
      }))
      console.log('[DeepChat] handleComplete - todos.value updated from event:', todos.value.length)
    } else {
      console.log('[DeepChat] handleComplete - keeping existing todos.value:', todos.value.length)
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

    // V5: 복수 결과 처리 (sql_results 배열)
    if (sqlResults && sqlResults.length > 0) {
      console.log(`[DeepChat] Processing ${sqlResults.length} SQL results`)

      // sqlResults 배열을 SQLResultItem으로 변환
      assistantMessage.sqlResults = sqlResults.map((item, idx) => {
        const vizItem = vizResults?.[idx] as Record<string, unknown> | undefined

        return {
          sql: (item.sql as string) || '',
          result: {
            data: (item.data as Record<string, unknown>[]) || [],
            columns: ((item.columns as Array<string | { name: string; type: string }>) || []).map(col =>
              typeof col === 'string' ? { name: col, type: 'unknown' } : col
            ),
            row_count: (item.row_count as number) || 0,
            execution_time_ms: (item.execution_time_ms as number) || 0,
          },
          visualization: vizItem && vizItem.chart_type ? {
            type: vizItem.chart_type as string,
            config: vizItem.chart_config as Record<string, unknown> || {},
          } : undefined,
          stepContext: (item.step_context as string) || `Step ${idx + 1}`,
          stepIndex: (item.step_index as number) ?? idx,
        }
      })

      // 마지막 결과를 단일 결과로도 설정 (호환성)
      const lastResult = sqlResults[sqlResults.length - 1]
      const lastSqlData = (lastResult.data as Record<string, unknown>[]) || []
      if (lastResult.sql && lastSqlData.length > 0) {
        assistantMessage.sql = lastResult.sql as string
        assistantMessage.result = {
          data: lastSqlData,
          columns: ((lastResult.columns as Array<string | { name: string; type: string }>) || []).map(col =>
            typeof col === 'string' ? { name: col, type: 'unknown' } : col
          ),
          row_count: (lastResult.row_count as number) || 0,
          execution_time_ms: (lastResult.execution_time_ms as number) || 0,
        }
      }

      // 마지막 시각화 결과 설정
      if (vizResults && vizResults.length > 0) {
        const lastViz = vizResults[vizResults.length - 1]
        if (lastViz && lastViz.chart_type) {
          assistantMessage.visualization = {
            type: lastViz.chart_type as string,
            config: lastViz.chart_config as Record<string, unknown> || {},
          }
        }
      }

      // TOKEN으로 수집된 LLM 응답이 없으면 기본 메시지 사용
      if (!assistantMessage.content) {
        const totalRows = sqlResults.reduce((sum, r) => sum + ((r.row_count as number) || 0), 0)
        assistantMessage.content = `${sqlResults.length}개의 쿼리가 실행되었습니다. 총 ${totalRows}개의 결과가 반환되었습니다.`
      }
    }
    // 단일 결과 처리 (호환성)
    else if (sqlResult) {
      const sqlData = (sqlResult.data as Record<string, unknown>[]) || []
      const sqlQuery = sqlResult.sql as string | undefined

      // SQL이 있고 데이터가 있는 경우에만 설정
      if (sqlQuery && sqlData.length > 0) {
        assistantMessage.sql = sqlQuery
        assistantMessage.result = {
          data: sqlData,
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
      }
    }

    // Fallback: 결과가 없는 경우 Legacy format에서 확인
    if (!assistantMessage.sql && !assistantMessage.result && !assistantMessage.sqlResults) {
      const legacySql = event.sql as string | undefined
      const legacyResult = event.result as Record<string, unknown> | undefined

      if (legacySql && legacyResult) {
        const legacyData = (legacyResult.data as Record<string, unknown>[]) || []
        if (legacyData.length > 0) {
          assistantMessage.sql = legacySql
          assistantMessage.result = {
            data: legacyData,
            columns: ((legacyResult.columns as Array<string | { name: string; type: string }>) || []).map(col =>
              typeof col === 'string' ? { name: col, type: 'unknown' } : col
            ),
            row_count: (legacyResult.row_count as number) || 0,
            execution_time_ms: (legacyResult.execution_time_ms as number) || 0,
          }
        }
      }

      // content가 없으면 response 사용
      if (!assistantMessage.content) {
        assistantMessage.content = event.response as string || ''
      }
    }

    // V4 visualization format (단일 결과에 대한 호환성)
    if (!assistantMessage.visualization && vizResult && vizResult.chart_type) {
      assistantMessage.visualization = {
        type: vizResult.chart_type as string,
        config: vizResult.chart_config as Record<string, unknown> || {},
      }
    } else if (!assistantMessage.visualization) {
      // Fallback to legacy format
      const visualization = event.visualization as Record<string, unknown> | undefined
      if (visualization && visualization.chart_type) {
        assistantMessage.visualization = {
          type: visualization.chart_type as string,
          config: visualization.chart_config as Record<string, unknown> || {},
        }
      }
    }

    // V5: Python 분석 결과 처리 (python_results 배열)
    if (pythonResults && pythonResults.length > 0) {
      console.log(`[DeepChat] Processing ${pythonResults.length} Python results`)

      // 기존에 실시간으로 받은 결과가 없으면 complete 이벤트에서 설정
      if (!assistantMessage.pythonResults || assistantMessage.pythonResults.length === 0) {
        assistantMessage.pythonResults = pythonResults.map((item, idx) => ({
          analysisType: (item.analysis_type as string) || 'unknown',
          question: (item.question as string) || '',
          code: (item.code as string) || '',
          output: (item.output as Record<string, unknown>) || {},
          interpretation: (item.interpretation as string) || '',
          success: (item.success as boolean) || false,
          stepContext: (item.step_context as string) || `Python 분석 ${idx + 1}`,
          stepIndex: (item.step_index as number) ?? idx,
        }))
      }
    }
    // 단일 Python 결과 처리 (호환성)
    else if (pythonResult && !assistantMessage.pythonResults) {
      assistantMessage.pythonResults = [{
        analysisType: (pythonResult.analysis_type as string) || 'unknown',
        question: (pythonResult.question as string) || '',
        code: (pythonResult.code as string) || '',
        output: (pythonResult.output as Record<string, unknown>) || {},
        interpretation: (pythonResult.interpretation as string) || '',
        success: (pythonResult.success as boolean) || false,
        stepContext: (pythonResult.step_context as string) || 'Python 분석',
        stepIndex: 0,
      }]
    }

    // Save todos, execution log, and debug logs to message
    assistantMessage.todos = [...todos.value]
    assistantMessage.executionLog = [...executionLog.value]
    assistantMessage.totalElapsedSeconds = totalElapsedSeconds.value
    assistantMessage.debugLogs = [...debugLogs.value]  // V5: 상세 디버그 로그 저장

    console.log('[DeepChat] handleComplete - todos.value:', todos.value.length, 'items')
    console.log('[DeepChat] handleComplete - assistantMessage.todos:', assistantMessage.todos.length, 'items')
    console.log('[DeepChat] handleComplete - todos details:', assistantMessage.todos.map(t => ({ id: t.id, status: t.status })))

    currentPhase.value = 'idle'
  }

  const finalizeAssistantMessage = (assistantMessage: DeepChatMessage) => {
    if (!assistantMessage.content) {
      assistantMessage.content = assistantMessage.sql
        ? 'Query executed successfully.'
        : 'No response received.'
    }

    // todos를 메시지에 저장 (handleComplete에서 이미 설정되었으면 유지)
    // handleComplete에서 설정된 todos가 있으면 덮어쓰지 않음
    const existingTodos = assistantMessage.todos
    const storeTodos = todos.value

    console.log('[DeepChat] finalizeAssistantMessage - existingTodos:', existingTodos?.length || 0)
    console.log('[DeepChat] finalizeAssistantMessage - storeTodos:', storeTodos.length)

    // todos가 없거나 빈 배열이면 store에서 가져옴
    if (!existingTodos || existingTodos.length === 0) {
      assistantMessage.todos = [...storeTodos]
      console.log('[DeepChat] finalizeAssistantMessage - using storeTodos:', assistantMessage.todos.length)
    } else {
      console.log('[DeepChat] finalizeAssistantMessage - keeping existingTodos:', existingTodos.length)
    }

    console.log('[DeepChat] finalizeAssistantMessage - final todos:', assistantMessage.todos?.length || 0, 'items')
    if (assistantMessage.todos && assistantMessage.todos.length > 0) {
      console.log('[DeepChat] todos details:', assistantMessage.todos.map(t => ({ id: t.id, status: t.status })))
    }

    messages.value.push(assistantMessage)
    console.log('[DeepChat] message pushed, total messages:', messages.value.length)

    // 푸시 후 확인
    const lastMsg = messages.value[messages.value.length - 1]
    console.log('[DeepChat] lastMessage after push - todos:', lastMsg.todos?.length || 0)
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
    debugLogs.value = []  // V5: 디버그 로그 초기화
    debugLogId = 0
    intermediateResults.value = []  // V5: 중간 결과 초기화
    intermediateResultId = 0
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
    debugLogs,  // V5: 상세 디버그 로그
    intermediateResults,  // V5: 중간 결과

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
