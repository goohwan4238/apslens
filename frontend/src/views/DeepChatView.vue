<script setup lang="ts">
/**
 * DeepChatView - Deep Agent V3 전용 채팅 뷰
 *
 * SubAgent 기반 Deep Agent V3를 위한 전용 UI.
 * 계획 승인 → 실행 → 결과 3단계 플로우.
 */

import { ref, watch, nextTick, onMounted, computed } from 'vue'
import ChatInput from '@/components/ChatInput.vue'
import ChatMessage from '@/components/ChatMessage.vue'
import ResultViewer from '@/components/ResultViewer.vue'
import DeepAgentProgress from '@/components/deep/DeepAgentProgress.vue'
import PlanApprovalPanel from '@/components/deep/PlanApprovalPanel.vue'
import SQLApprovalDialog from '@/components/deep/SQLApprovalDialog.vue'
import { useDeepChatStore, AVAILABLE_MODELS } from '@/stores/deepChat'

const deepChatStore = useDeepChatStore()
const showModelDropdown = ref(false)
const messagesContainer = ref<HTMLElement | null>(null)

// Phase indicator
const phaseLabels: Record<string, { label: string; color: string }> = {
  idle: { label: 'Ready', color: 'gray' },
  planning: { label: 'Planning', color: 'blue' },
  waiting_plan: { label: 'Awaiting Approval', color: 'amber' },
  executing: { label: 'Executing', color: 'indigo' },
  waiting_sql: { label: 'SQL Approval', color: 'amber' },
  synthesizing: { label: 'Synthesizing', color: 'purple' },
}

const currentPhaseInfo = computed(() => phaseLabels[deepChatStore.currentPhase] || phaseLabels.idle)

// Scroll to bottom
const scrollToBottom = (smooth = true) => {
  nextTick(() => {
    if (messagesContainer.value) {
      messagesContainer.value.scrollTo({
        top: messagesContainer.value.scrollHeight,
        behavior: smooth ? 'smooth' : 'auto'
      })
    }
  })
}

// Watchers
watch(() => deepChatStore.messages.length, () => scrollToBottom())
watch(() => deepChatStore.todos.length, () => scrollToBottom())
watch(() => deepChatStore.currentPhase, () => scrollToBottom())
// Todo 상태 변경 시에도 스크롤 (실시간 진행 상황 보기)
watch(
  () => deepChatStore.todos.map(t => t.status).join(','),
  () => {
    if (deepChatStore.isProcessing) {
      scrollToBottom()
    }
  }
)

// Handlers
const handleSendMessage = async (message: string) => {
  scrollToBottom()
  await deepChatStore.sendMessage(message)
  scrollToBottom()
}

// Plan approval handlers
const handleApprovePlan = async () => {
  await deepChatStore.approvePlan()
}

const handleEditPlan = async (feedback: string) => {
  await deepChatStore.editPlan(feedback)
}

const handleRejectPlan = async () => {
  await deepChatStore.rejectPlan()
}

// SQL approval handlers
const handleApproveSQL = async () => {
  await deepChatStore.approveSQL()
}

const handleEditSQL = async (editedSql: string) => {
  await deepChatStore.editSQL(editedSql)
}

const handleRejectSQL = async (feedback: string) => {
  await deepChatStore.rejectSQL(feedback)
}

const handleCloseDialog = () => {
  deepChatStore.cancelApproval()
}

// Is SQL approval mode
const isSQLApproval = computed(() =>
  deepChatStore.isWaitingForApproval && deepChatStore.approvalRequest?.type === 'sql'
)

// Is Plan approval mode
const isPlanApproval = computed(() =>
  deepChatStore.isWaitingForApproval && deepChatStore.approvalRequest?.type === 'plan'
)

// Progress 표시 여부 - 처리 중일 때 실시간 progress 표시
const shouldShowProgress = computed(() => {
  const isNotWaitingPlan = !isPlanApproval.value
  const isProcessing = deepChatStore.isProcessing
  const hasTodos = deepChatStore.todos.length > 0

  // 처리 중이고 todos가 있는 경우 실시간 progress 표시
  return isNotWaitingPlan && isProcessing && hasTodos
})

// 현재 progress가 완료 상태인지
const isProgressComplete = computed(() => {
  return !deepChatStore.isProcessing && deepChatStore.todos.length > 0
})

// 완료된 progress를 표시해야 하는지 - 처리 완료 후 메시지에 저장되기 전까지 표시
const shouldShowCompletedProgress = computed(() => {
  // 처리 중이면 표시 안함 (shouldShowProgress가 담당)
  if (deepChatStore.isProcessing) return false

  // todos가 없으면 표시 안함
  if (deepChatStore.todos.length === 0) return false

  // 마지막 메시지가 이미 이 todos를 가지고 있으면 표시 안함 (중복 방지)
  const messages = deepChatStore.messages
  if (messages.length > 0) {
    const lastMessage = messages[messages.length - 1]
    if (lastMessage.type === 'assistant' && lastMessage.todos && lastMessage.todos.length > 0) {
      // 이미 메시지에 저장되었으면 표시 안함
      return false
    }
  }

  // 처리 완료되고 todos가 있지만 아직 메시지에 저장 안됐으면 표시
  return true
})

// 현재 진행 중인 step 메시지
const currentStepMessage = computed(() => {
  // 1. SubAgent가 실행 중이면 우선 표시
  const runningSubAgent = deepChatStore.subAgentProgress.find(s => s.status === 'running')
  if (runningSubAgent) {
    const agentNames: Record<string, string> = {
      'sql-expert': 'SQL 쿼리 생성 및 실행',
      'viz-expert': '시각화 생성',
      'python-analyst': 'Python 분석 실행',
    }
    return agentNames[runningSubAgent.name] || `${runningSubAgent.name} 실행 중`
  }

  // 2. Step이 실행 중이면 표시
  const running = deepChatStore.stepProgress.find(s => s.status === 'running')
  if (running) {
    return running.message || `${running.node} 처리 중...`
  }

  // 3. Phase 기반 기본 메시지
  const phaseMessages: Record<string, string> = {
    planning: '질문 분석 및 계획 수립 중...',
    waiting_plan: '계획 승인 대기 중',
    executing: '작업 실행 중...',
    waiting_sql: 'SQL 승인 대기 중',
    synthesizing: '결과 종합 중...',
  }
  return phaseMessages[deepChatStore.currentPhase] || '처리 중...'
})

// 사용자 메시지 다음의 어시스턴트 메시지 찾기
const getNextAssistantMessage = (userMessageIndex: number) => {
  const messages = deepChatStore.messages
  // 다음 메시지가 assistant인지 확인
  if (userMessageIndex + 1 < messages.length) {
    const nextMessage = messages[userMessageIndex + 1]
    if (nextMessage.type === 'assistant') {
      console.log(`[DeepChatView] getNextAssistantMessage(${userMessageIndex}) - found assistant, todos:`, nextMessage.todos?.length || 0)
      return nextMessage
    }
  }
  console.log(`[DeepChatView] getNextAssistantMessage(${userMessageIndex}) - not found`)
  return null
}

// 메시지에 저장된 todos 확인 (디버깅용 computed)
const lastMessageTodos = computed(() => {
  const messages = deepChatStore.messages
  if (messages.length > 0) {
    const lastMsg = messages[messages.length - 1]
    if (lastMsg.type === 'assistant') {
      return lastMsg.todos?.length || 0
    }
  }
  return -1  // assistant 메시지가 아님
})

// 디버깅: 메시지와 todos 상태 모니터링
watch(
  () => deepChatStore.messages.length,
  (newLen) => {
    if (newLen > 0) {
      const lastMsg = deepChatStore.messages[newLen - 1]
      console.log('[DeepChatView] messages changed, count:', newLen)
      console.log('[DeepChatView] last message type:', lastMsg.type, 'todos:', lastMsg.todos?.length || 0)
    }
  }
)

// 디버깅: isProcessing 상태 모니터링
watch(
  () => deepChatStore.isProcessing,
  (isProcessing) => {
    console.log('[DeepChatView] isProcessing changed:', isProcessing)
    console.log('[DeepChatView] shouldShowProgress:', shouldShowProgress.value)
    console.log('[DeepChatView] shouldShowCompletedProgress:', shouldShowCompletedProgress.value)
    console.log('[DeepChatView] store todos.length:', deepChatStore.todos.length)
    console.log('[DeepChatView] lastMessageTodos:', lastMessageTodos.value)
  }
)

// 디버깅: messages 변경 시 todos 상태 확인
watch(
  () => deepChatStore.messages,
  (messages) => {
    if (messages.length > 0) {
      const lastMsg = messages[messages.length - 1]
      console.log('[DeepChatView] messages deep watch - last message:', {
        type: lastMsg.type,
        todosCount: lastMsg.todos?.length || 0,
        hasTodos: !!lastMsg.todos,
        todosDetails: lastMsg.todos?.slice(0, 2).map(t => ({ id: t.id, status: t.status }))
      })
    }
  },
  { deep: true }
)

// 로그 인자를 간결하게 포맷
const formatLogArgs = (args: unknown): string => {
  if (!args) return ''
  try {
    const str = typeof args === 'string' ? args : JSON.stringify(args)
    return str.length > 80 ? str.slice(0, 80) + '...' : str
  } catch {
    return String(args).slice(0, 80)
  }
}

// SubAgent 이름을 읽기 쉽게 포맷
const formatSubagentName = (name: string | undefined): string => {
  if (!name) return 'Unknown'
  const names: Record<string, string> = {
    'sql-expert': 'SQL Expert',
    'viz-expert': 'Visualization Expert',
    'python-analyst': 'Python Analyst',
  }
  return names[name] || name
}

onMounted(() => {
  if (deepChatStore.messages.length > 0) {
    scrollToBottom(false)
  }
})
</script>

<template>
  <div class="flex flex-col h-[calc(100vh-8rem)]">
    <!-- Header Bar -->
    <div class="flex items-center justify-between mb-4 pb-3 border-b border-gray-200">
      <div class="flex items-center gap-3">
        <div class="flex items-center justify-center w-10 h-10 bg-gradient-to-br from-indigo-500 to-purple-600 rounded-xl shadow-md">
          <svg class="w-6 h-6 text-white" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9.75 17L9 20l-1 1h8l-1-1-.75-3M3 13h18M5 17h14a2 2 0 002-2V5a2 2 0 00-2-2H5a2 2 0 00-2 2v10a2 2 0 002 2z" />
          </svg>
        </div>
        <div>
          <h1 class="text-lg font-bold text-gray-900">Deep Agent</h1>
          <p class="text-xs text-gray-500">SubAgent 기반 SQL 분석</p>
        </div>
      </div>

      <!-- Phase Indicator -->
      <div class="flex items-center gap-3">
        <div
          class="px-3 py-1.5 rounded-full text-xs font-medium flex items-center gap-2"
          :class="{
            'bg-gray-100 text-gray-600': currentPhaseInfo.color === 'gray',
            'bg-blue-100 text-blue-700': currentPhaseInfo.color === 'blue',
            'bg-amber-100 text-amber-700': currentPhaseInfo.color === 'amber',
            'bg-indigo-100 text-indigo-700': currentPhaseInfo.color === 'indigo',
            'bg-purple-100 text-purple-700': currentPhaseInfo.color === 'purple',
          }"
        >
          <span
            v-if="deepChatStore.isProcessing"
            class="w-2 h-2 rounded-full animate-pulse"
            :class="{
              'bg-gray-400': currentPhaseInfo.color === 'gray',
              'bg-blue-500': currentPhaseInfo.color === 'blue',
              'bg-amber-500': currentPhaseInfo.color === 'amber',
              'bg-indigo-500': currentPhaseInfo.color === 'indigo',
              'bg-purple-500': currentPhaseInfo.color === 'purple',
            }"
          ></span>
          {{ currentPhaseInfo.label }}
        </div>

        <!-- Model Selector -->
        <div class="relative">
          <button
            @click="showModelDropdown = !showModelDropdown"
            :disabled="deepChatStore.isProcessing"
            class="flex items-center gap-2 px-3 py-1.5 text-sm text-gray-600 bg-gray-100 hover:bg-gray-200 rounded-lg transition-colors disabled:opacity-50"
          >
            <span class="font-medium">{{ AVAILABLE_MODELS.find(m => m.id === deepChatStore.selectedModel)?.name }}</span>
            <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 9l-7 7-7-7" />
            </svg>
          </button>

          <div
            v-if="showModelDropdown"
            class="absolute right-0 top-full mt-1 w-48 bg-white rounded-lg shadow-lg border border-gray-200 py-1 z-10"
          >
            <button
              v-for="model in AVAILABLE_MODELS"
              :key="model.id"
              @click="deepChatStore.setModel(model.id); showModelDropdown = false"
              class="w-full px-4 py-2 text-left hover:bg-gray-50 flex items-center justify-between"
              :class="{ 'bg-indigo-50': deepChatStore.selectedModel === model.id }"
            >
              <div>
                <div class="font-medium text-gray-900 text-sm">{{ model.name }}</div>
                <div class="text-xs text-gray-500">{{ model.description }}</div>
              </div>
              <svg
                v-if="deepChatStore.selectedModel === model.id"
                class="w-4 h-4 text-indigo-600"
                fill="currentColor"
                viewBox="0 0 20 20"
              >
                <path fill-rule="evenodd" d="M16.707 5.293a1 1 0 010 1.414l-8 8a1 1 0 01-1.414 0l-4-4a1 1 0 011.414-1.414L8 12.586l7.293-7.293a1 1 0 011.414 0z" clip-rule="evenodd" />
              </svg>
            </button>
          </div>
        </div>
      </div>
    </div>

    <!-- Messages Area -->
    <div
      ref="messagesContainer"
      class="flex-1 overflow-y-auto space-y-4 pb-4 px-2 scroll-smooth"
    >
      <!-- Welcome State -->
      <div v-if="deepChatStore.messages.length === 0" class="text-center text-gray-500 mt-16">
        <div class="w-20 h-20 mx-auto mb-6 bg-gradient-to-br from-indigo-100 to-purple-100 rounded-2xl flex items-center justify-center">
          <svg class="w-10 h-10 text-indigo-500" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M8 9l3 3-3 3m5 0h3M5 20h14a2 2 0 002-2V6a2 2 0 00-2-2H5a2 2 0 00-2 2v12a2 2 0 002 2z" />
          </svg>
        </div>
        <h2 class="text-xl font-semibold text-gray-800 mb-2">Deep Agent에 오신 것을 환영합니다</h2>
        <p class="text-sm text-gray-500 mb-4">
          자연어로 데이터를 분석하고, 실행 전 계획을 검토할 수 있습니다.
        </p>
        <div class="flex flex-wrap justify-center gap-2 max-w-md mx-auto">
          <span class="px-3 py-1.5 bg-gray-100 text-gray-600 text-sm rounded-full">계획 승인</span>
          <span class="px-3 py-1.5 bg-gray-100 text-gray-600 text-sm rounded-full">SQL 검토</span>
          <span class="px-3 py-1.5 bg-gray-100 text-gray-600 text-sm rounded-full">단계별 실행</span>
        </div>
      </div>

      <!-- Messages - 새로운 레이아웃: 질문 → 실행계획 → 답변 -->
      <template v-for="(message, index) in deepChatStore.messages" :key="index">
        <!-- 사용자 메시지 -->
        <ChatMessage
          v-if="message.type === 'user'"
          :type="message.type"
          :content="message.content"
          :timestamp="message.timestamp"
        />

        <!-- 사용자 메시지 바로 아래: 실행계획 (완료된 메시지의 경우) -->
        <template v-if="message.type === 'user'">
          <!-- 다음 메시지가 assistant이고 todos가 있는 경우 실행계획 표시 -->
          <DeepAgentProgress
            v-if="getNextAssistantMessage(index)?.todos?.length"
            :todos="getNextAssistantMessage(index)!.todos!"
            :currentPlan="''"
            :progress="{
              total: getNextAssistantMessage(index)!.todos!.length,
              completed: getNextAssistantMessage(index)!.todos!.filter(t => t.status === 'completed').length,
              inProgress: getNextAssistantMessage(index)!.todos!.filter(t => t.status === 'in_progress').length,
              pending: getNextAssistantMessage(index)!.todos!.filter(t => t.status === 'pending').length,
              percent: getNextAssistantMessage(index)!.todos!.length > 0
                ? Math.round(getNextAssistantMessage(index)!.todos!.filter(t => t.status === 'completed').length / getNextAssistantMessage(index)!.todos!.length * 100)
                : 0,
            }"
            :collapsible="true"
            :defaultExpanded="false"
            :isComplete="true"
            class="w-full my-3"
          />
        </template>

        <!-- 어시스턴트 메시지 -->
        <ChatMessage
          v-if="message.type === 'assistant'"
          :type="message.type"
          :content="message.content"
          :sql="message.sql"
          :timestamp="message.timestamp"
          class="w-full"
        />

        <!-- 복수 결과 표시 (V5) -->
        <template v-if="message.type === 'assistant' && message.sqlResults && message.sqlResults.length > 0">
          <div
            v-for="(sqlResult, ridx) in message.sqlResults"
            :key="`sql-result-${index}-${ridx}`"
            class="w-full mb-4"
          >
            <!-- 단계 헤더 -->
            <div class="flex items-center gap-2 mb-2">
              <span class="px-2 py-0.5 bg-blue-100 text-blue-700 text-xs font-medium rounded">
                Step {{ ridx + 1 }}
              </span>
              <span class="text-sm font-medium text-gray-700">
                {{ sqlResult.stepContext }}
              </span>
            </div>

            <!-- SQL 쿼리 (접힌 상태) -->
            <details v-if="sqlResult.sql" class="mb-2 sql-details">
              <summary class="flex items-center gap-2 cursor-pointer py-1.5 px-2 bg-gray-50 hover:bg-gray-100 rounded transition-colors select-none text-xs text-gray-600">
                <svg class="w-3 h-3 transition-transform details-arrow" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 5l7 7-7 7" />
                </svg>
                SQL 쿼리
              </summary>
              <pre class="mt-1 p-2 bg-gray-800 text-gray-100 text-xs rounded overflow-x-auto"><code>{{ sqlResult.sql }}</code></pre>
            </details>

            <!-- 결과 표시 -->
            <ResultViewer
              v-if="sqlResult.result?.data?.length > 0"
              :result="sqlResult.result"
              :visualization="sqlResult.visualization"
              :showChartTab="sqlResult.visualization?.type !== 'table' && sqlResult.visualization?.type !== 'none'"
            />
          </div>
        </template>

        <!-- Python 분석 결과 표시 (V5) -->
        <template v-if="message.type === 'assistant' && message.pythonResults && message.pythonResults.length > 0">
          <div
            v-for="(pythonResult, pidx) in message.pythonResults"
            :key="`python-result-${index}-${pidx}`"
            class="w-full mb-4"
          >
            <!-- 단계 헤더 -->
            <div class="flex items-center gap-2 mb-2">
              <span class="px-2 py-0.5 bg-purple-100 text-purple-700 text-xs font-medium rounded flex items-center gap-1">
                <svg class="w-3 h-3" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2a2 2 0 002-2zm0 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0a2 2 0 002 2h2a2 2 0 002-2m0 0V5a2 2 0 012-2h2a2 2 0 012 2v14a2 2 0 01-2 2h-2a2 2 0 01-2-2z" />
                </svg>
                Python
              </span>
              <span class="text-sm font-medium text-gray-700">
                {{ pythonResult.stepContext }}
              </span>
              <span
                :class="pythonResult.success ? 'bg-green-100 text-green-700' : 'bg-red-100 text-red-700'"
                class="px-1.5 py-0.5 text-xs rounded"
              >
                {{ pythonResult.success ? '성공' : '실패' }}
              </span>
            </div>

            <!-- 분석 유형 -->
            <div class="mb-2 text-xs text-gray-500">
              분석 유형: <span class="font-medium text-gray-700">{{ pythonResult.analysisType }}</span>
            </div>

            <!-- Python 코드 (접힌 상태) -->
            <details v-if="pythonResult.code" class="mb-2 python-details">
              <summary class="flex items-center gap-2 cursor-pointer py-1.5 px-2 bg-purple-50 hover:bg-purple-100 rounded transition-colors select-none text-xs text-purple-600">
                <svg class="w-3 h-3 transition-transform details-arrow" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 5l7 7-7 7" />
                </svg>
                Python 코드
              </summary>
              <pre class="mt-1 p-2 bg-gray-900 text-green-400 text-xs rounded overflow-x-auto"><code>{{ pythonResult.code }}</code></pre>
            </details>

            <!-- 분석 결과 출력 -->
            <div v-if="pythonResult.output && Object.keys(pythonResult.output).length > 0" class="mb-3">
              <details class="python-details">
                <summary class="flex items-center gap-2 cursor-pointer py-1.5 px-2 bg-gray-50 hover:bg-gray-100 rounded transition-colors select-none text-xs text-gray-600">
                  <svg class="w-3 h-3 transition-transform details-arrow" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 5l7 7-7 7" />
                  </svg>
                  분석 출력
                </summary>
                <pre class="mt-1 p-2 bg-gray-800 text-gray-100 text-xs rounded overflow-x-auto"><code>{{ JSON.stringify(pythonResult.output, null, 2) }}</code></pre>
              </details>
            </div>

            <!-- 해석 (interpretation) -->
            <div v-if="pythonResult.interpretation" class="p-3 bg-purple-50 rounded-lg border border-purple-100">
              <div class="flex items-start gap-2">
                <svg class="w-4 h-4 text-purple-500 mt-0.5 flex-shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                </svg>
                <div class="text-sm text-gray-700 whitespace-pre-wrap">{{ pythonResult.interpretation }}</div>
              </div>
            </div>
          </div>
        </template>

        <!-- 단일 결과 표시 (호환성) -->
        <ResultViewer
          v-else-if="message.type === 'assistant' && message.result && message.result.data && message.result.data.length > 0"
          :result="message.result"
          :visualization="message.visualization"
          :key="`result-${index}`"
          class="w-full"
        />

        <!-- 상세 실행 로그 (V5) - 핵심 이벤트만 -->
        <details
          v-if="message.type === 'assistant' && message.debugLogs && message.debugLogs.length > 0"
          class="w-full mt-3 debug-details"
        >
          <summary class="flex items-center gap-2 cursor-pointer py-2 px-3 bg-gray-50 hover:bg-gray-100 rounded-lg transition-colors select-none text-sm text-gray-600">
            <svg class="w-4 h-4 transition-transform details-arrow" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 5l7 7-7 7" />
            </svg>
            <span class="font-medium">실행 로그 보기</span>
            <span class="text-xs text-gray-400">({{ message.debugLogs.length }}개 단계)</span>
          </summary>
          <div class="mt-2 max-h-96 overflow-y-auto rounded-lg border border-gray-200 bg-gray-900 text-xs font-mono">
            <div
              v-for="log in message.debugLogs"
              :key="log.id"
              class="px-3 py-1.5 border-b border-gray-800 last:border-b-0"
              :class="{
                'text-blue-400': log.type === 'tool_call',
                'text-green-400': log.type === 'tool_result' || log.type === 'subagent_complete',
                'text-purple-400': log.type === 'subagent_start',
                'text-teal-400': log.type === 'intent_analysis',
                'text-yellow-400': log.type === 'evaluation',
                'text-orange-400': log.type === 'todo_update',
                'text-indigo-400': log.type === 'plan_created',
                'text-cyan-400': log.type === 'agent_thinking' || log.type === 'agent_state',
              }"
            >
              <span class="text-gray-500">[{{ log.elapsed?.toFixed(1) || '0.0' }}s]</span>

              <!-- Plan Created -->
              <template v-if="log.type === 'plan_created'">
                <span class="ml-2">📝 계획 수립:</span>
                <span class="ml-1">{{ (log.data.todos as unknown[])?.length || 0 }}단계</span>
              </template>

              <!-- Intent Analysis -->
              <template v-else-if="log.type === 'intent_analysis'">
                <span class="ml-2">🎯 의도 분석:</span>
                <span class="ml-1">{{ log.data.intent_type }}, 복잡도 {{ log.data.complexity }}</span>
              </template>

              <!-- SubAgent Start -->
              <template v-else-if="log.type === 'subagent_start'">
                <span class="ml-2">🚀 시작:</span>
                <span class="ml-1 font-bold">{{ formatSubagentName(log.data.subagent as string) }}</span>
              </template>

              <!-- SubAgent Complete -->
              <template v-else-if="log.type === 'subagent_complete'">
                <span class="ml-2">✅ 완료:</span>
                <span class="ml-1">{{ formatSubagentName(log.data.subagent as string) }}</span>
              </template>

              <!-- Tool Call -->
              <template v-else-if="log.type === 'tool_call'">
                <template v-if="log.data.tool === 'task'">
                  <span class="ml-2">🔧 SubAgent 호출:</span>
                  <span class="ml-1 font-bold">{{ formatSubagentName((log.data.args as Record<string, unknown>)?.subagent_type as string) }}</span>
                </template>
                <template v-else-if="log.data.tool === 'write_todos'">
                  <span class="ml-2">📋 계획 작성 중...</span>
                </template>
                <template v-else-if="log.data.tool === 'analyze_intent'">
                  <span class="ml-2">🔍 의도 분석 중...</span>
                </template>
                <template v-else-if="log.data.tool === 'evaluate_result'">
                  <span class="ml-2">📊 결과 평가 중...</span>
                </template>
                <template v-else-if="log.data.tool === 'search_glossary'">
                  <span class="ml-2">🔍 도메인 검색</span>
                </template>
                <template v-else-if="log.data.tool === 'sql_query'">
                  <span class="ml-2">💾 SQL 실행</span>
                </template>
                <template v-else-if="log.data.tool === 'visualize'">
                  <span class="ml-2">📊 시각화 생성</span>
                </template>
                <template v-else-if="log.data.tool === 'python_analysis'">
                  <span class="ml-2">🐍 Python 분석</span>
                </template>
                <template v-else-if="log.data.tool === 'ask_user'">
                  <span class="ml-2">❓ 사용자 질문</span>
                </template>
                <template v-else>
                  <span class="ml-2">🔧 {{ log.data.tool }}</span>
                </template>
              </template>

              <!-- Agent Thinking (Main Agent 결정 시간) -->
              <template v-else-if="log.type === 'agent_thinking'">
                <span class="ml-2">🤔 {{ (log.data as Record<string, unknown>).message }}</span>
              </template>

              <!-- Agent State (Main Agent 상태 변화) -->
              <template v-else-if="log.type === 'agent_state'">
                <template v-if="(log.data as Record<string, unknown>).node === 'model'">
                  <span class="ml-2">🧠 Main Agent 처리 중...</span>
                </template>
                <template v-else-if="(log.data as Record<string, unknown>).node === 'tools'">
                  <span class="ml-2">⚙️ 도구 실행 중...</span>
                </template>
                <template v-else>
                  <span class="ml-2">⚙️ {{ (log.data as Record<string, unknown>).message }}</span>
                </template>
              </template>

              <!-- Tool Result -->
              <template v-else-if="log.type === 'tool_result'">
                <span class="ml-2">✅ {{ log.data.tool }}:</span>
                <span class="ml-1 text-gray-400">{{ log.data.summary }}</span>
              </template>

              <!-- Todo Update -->
              <template v-else-if="log.type === 'todo_update'">
                <span class="ml-2">📋 작업:</span>
                <span class="ml-1">{{ log.data.status === 'in_progress' ? '시작' : log.data.status === 'completed' ? '완료' : log.data.status }}</span>
                <span v-if="log.data.elapsed_seconds" class="ml-1 text-gray-500">({{ log.data.elapsed_seconds }}초)</span>
              </template>

              <!-- Evaluation -->
              <template v-else-if="log.type === 'evaluation'">
                <span class="ml-2">📊 평가:</span>
                <span class="ml-1">품질 {{ ((log.data.quality_score as number) * 100).toFixed(0) }}%</span>
                <span v-if="log.data.is_complete" class="ml-1 text-green-400">✓ 완료</span>
              </template>

              <!-- Default -->
              <template v-else>
                <span class="ml-2">{{ log.type }}:</span>
                <span class="ml-1">{{ formatLogArgs(log.data) }}</span>
              </template>
            </div>
          </div>
        </details>
      </template>

      <!-- 실시간 진행 상태 표시 (처리 중일 때 항상 표시) -->
      <div v-if="deepChatStore.isProcessing && !isPlanApproval" class="w-full my-3 scroll-target">
        <!-- 현재 작업 상태 표시 (항상) -->
        <div class="flex items-center gap-3 px-4 py-3 bg-gradient-to-r from-indigo-50 to-purple-50 rounded-lg border border-indigo-100">
          <!-- 스피너 -->
          <div class="flex-shrink-0">
            <svg class="w-5 h-5 text-indigo-600 animate-spin" fill="none" viewBox="0 0 24 24">
              <circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle>
              <path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z"></path>
            </svg>
          </div>
          <!-- 현재 작업 메시지 -->
          <span class="text-sm font-medium text-indigo-900">{{ currentStepMessage }}</span>
        </div>

        <!-- Todos 체크리스트 (있을 경우) -->
        <DeepAgentProgress
          v-if="deepChatStore.todos.length > 0"
          :todos="deepChatStore.todos"
          :currentPlan="deepChatStore.currentPlan"
          :progress="deepChatStore.todoProgress"
          :collapsible="true"
          :defaultExpanded="true"
          :isComplete="false"
          class="mt-2"
        />
      </div>

      <!-- Progress 표시: 완료 후 (메시지에 아직 저장되지 않은 경우) -->
      <template v-if="shouldShowCompletedProgress">
        <DeepAgentProgress
          :todos="deepChatStore.todos"
          :currentPlan="deepChatStore.currentPlan"
          :progress="deepChatStore.todoProgress"
          :collapsible="true"
          :defaultExpanded="false"
          :isComplete="true"
          class="w-full my-3 scroll-target"
        />
      </template>

      <!-- Plan Approval Panel -->
      <div v-if="isPlanApproval" class="max-w-2xl mx-auto scroll-target">
        <PlanApprovalPanel
          :todos="deepChatStore.todos"
          :currentPlan="deepChatStore.currentPlan"
          :processing="deepChatStore.isProcessing"
          @approve="handleApprovePlan"
          @edit="handleEditPlan"
          @reject="handleRejectPlan"
        />
      </div>
    </div>

    <!-- Input Area -->
    <div class="border-t border-gray-200 pt-4 bg-white -mx-4 px-4 sm:-mx-6 sm:px-6 lg:-mx-8 lg:px-8">
      <!-- Settings Row -->
      <div class="flex items-center justify-between mb-3">
        <div class="flex items-center gap-4">
          <!-- Plan Approval Toggle -->
          <label class="flex items-center gap-2 cursor-pointer">
            <span class="text-xs text-gray-500">계획 승인</span>
            <div class="relative">
              <input
                type="checkbox"
                :checked="deepChatStore.requirePlanApproval"
                @change="deepChatStore.setRequirePlanApproval(($event.target as HTMLInputElement).checked)"
                :disabled="deepChatStore.isProcessing"
                class="sr-only peer"
              />
              <div class="w-9 h-5 bg-gray-200 peer-focus:outline-none peer-focus:ring-2 peer-focus:ring-indigo-300 rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-gray-300 after:border after:rounded-full after:h-4 after:w-4 after:transition-all peer-checked:bg-indigo-600"></div>
            </div>
          </label>

          <!-- SQL Approval Toggle -->
          <label class="flex items-center gap-2 cursor-pointer">
            <span class="text-xs text-gray-500">SQL 승인</span>
            <div class="relative">
              <input
                type="checkbox"
                :checked="deepChatStore.requireSQLApproval"
                @change="deepChatStore.setRequireSQLApproval(($event.target as HTMLInputElement).checked)"
                :disabled="deepChatStore.isProcessing"
                class="sr-only peer"
              />
              <div class="w-9 h-5 bg-gray-200 peer-focus:outline-none peer-focus:ring-2 peer-focus:ring-blue-300 rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-gray-300 after:border after:rounded-full after:h-4 after:w-4 after:transition-all peer-checked:bg-blue-600"></div>
            </div>
          </label>
        </div>

        <!-- Clear Button -->
        <button
          @click="deepChatStore.clearMessages"
          :disabled="deepChatStore.isProcessing"
          class="flex items-center gap-1 px-3 py-1.5 text-xs text-gray-500 hover:text-red-600 hover:bg-red-50 rounded-lg transition-colors disabled:opacity-50"
        >
          <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" />
          </svg>
          새 대화
        </button>
      </div>

      <ChatInput
        @send="handleSendMessage"
        :disabled="deepChatStore.isProcessing || deepChatStore.isWaitingForApproval"
      />
    </div>

    <!-- SQL Approval Dialog -->
    <SQLApprovalDialog
      :show="isSQLApproval"
      :request="deepChatStore.approvalRequest as any"
      :sql="(deepChatStore.approvalRequest as any)?.sql"
      :processing="deepChatStore.isProcessing"
      @approve="handleApproveSQL"
      @edit="handleEditSQL"
      @reject="handleRejectSQL"
      @close="handleCloseDialog"
    />
  </div>
</template>

<style scoped>
.scroll-smooth {
  scroll-behavior: smooth;
}

.scroll-target {
  scroll-margin-bottom: 20px;
}

/* SQL/Python/Debug details 접힘 스타일 */
.sql-details summary,
.python-details summary,
.debug-details summary {
  list-style: none;
}

.sql-details summary::-webkit-details-marker,
.python-details summary::-webkit-details-marker,
.debug-details summary::-webkit-details-marker {
  display: none;
}

.sql-details[open] .details-arrow,
.python-details[open] .details-arrow,
.debug-details[open] .details-arrow {
  transform: rotate(90deg);
}
</style>
