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

// Progress 표시 여부 (처리 중이거나 todos가 있고 마지막 메시지가 user인 경우)
const shouldShowProgress = computed(() => {
  const isNotWaitingPlan = !isPlanApproval.value
  const isProcessing = deepChatStore.isProcessing
  const hasTodos = deepChatStore.todos.length > 0

  // 마지막 메시지가 user인지 확인 (assistant 응답이 아직 없는 경우)
  const lastMessage = deepChatStore.messages[deepChatStore.messages.length - 1]
  const lastIsUser = lastMessage?.type === 'user'

  // 처리 중이거나, todos가 있고 마지막 메시지가 user인 경우 표시
  return isNotWaitingPlan && (isProcessing || (hasTodos && lastIsUser))
})

// 현재 progress가 완료 상태인지
const isProgressComplete = computed(() => {
  return !deepChatStore.isProcessing && deepChatStore.todos.length > 0
})

// 현재 진행 중인 step 메시지
const currentStepMessage = computed(() => {
  const running = deepChatStore.stepProgress.find(s => s.status === 'running')
  if (running) return running.message || `${running.node} 처리 중...`

  const runningSubAgent = deepChatStore.subAgentProgress.find(s => s.status === 'running')
  if (runningSubAgent) return `${runningSubAgent.name} 실행 중...`

  return '처리 중...'
})

// 사용자 메시지 다음의 어시스턴트 메시지 찾기
const getNextAssistantMessage = (userMessageIndex: number) => {
  const messages = deepChatStore.messages
  // 다음 메시지가 assistant인지 확인
  if (userMessageIndex + 1 < messages.length) {
    const nextMessage = messages[userMessageIndex + 1]
    if (nextMessage.type === 'assistant') {
      return nextMessage
    }
  }
  return null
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

        <!-- Result Viewer (어시스턴트 메시지 아래) -->
        <ResultViewer
          v-if="message.type === 'assistant' && message.result"
          :result="message.result"
          :visualization="message.visualization"
          class="w-full"
        />
      </template>

      <!-- Progress 표시 (처리 중 및 완료 후) -->
      <template v-if="shouldShowProgress">
        <!-- todos가 있으면 DeepAgentProgress 표시 -->
        <DeepAgentProgress
          v-if="deepChatStore.todos.length > 0"
          :todos="deepChatStore.todos"
          :currentPlan="deepChatStore.currentPlan"
          :progress="deepChatStore.todoProgress"
          :collapsible="true"
          :defaultExpanded="!isProgressComplete"
          :isComplete="isProgressComplete"
          class="w-full my-3 scroll-target"
        />

        <!-- todos가 없으면 StepProgress 직접 표시 (처리 중일 때만) -->
        <div v-else-if="deepChatStore.isProcessing" class="w-full bg-white rounded-lg border border-gray-200 shadow-sm p-4 my-3 scroll-target">
          <div class="flex items-center gap-3">
            <!-- 진행 중 아이콘: 배경만 펄스 -->
            <div class="flex items-center justify-center w-8 h-8 bg-indigo-100 rounded-lg animate-pulse">
              <svg class="w-5 h-5 text-indigo-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2" />
              </svg>
            </div>
            <div class="flex-1">
              <h3 class="text-sm font-semibold text-gray-900">실행 중</h3>
              <p class="text-xs text-gray-500">{{ currentStepMessage }}</p>
            </div>
          </div>

          <!-- Step Progress 리스트 -->
          <div v-if="deepChatStore.stepProgress.length > 0" class="mt-3 space-y-2">
            <div
              v-for="step in deepChatStore.stepProgress"
              :key="step.node"
              class="flex items-center gap-2 text-sm"
            >
              <!-- 완료 -->
              <svg v-if="step.status === 'completed'" class="w-4 h-4 text-green-500" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7" />
              </svg>
              <!-- 진행 중 -->
              <svg v-else-if="step.status === 'running'" class="w-4 h-4 text-blue-500 animate-spin" fill="none" viewBox="0 0 24 24">
                <circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle>
                <path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z"></path>
              </svg>
              <!-- 대기 중 -->
              <svg v-else class="w-4 h-4 text-gray-300" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <circle cx="12" cy="12" r="10" stroke="currentColor" stroke-width="2" />
              </svg>
              <span :class="{
                'text-gray-900': step.status === 'running',
                'text-gray-600': step.status === 'completed',
                'text-gray-400': step.status === 'pending'
              }">
                {{ step.message || step.node }}
              </span>
            </div>
          </div>
        </div>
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
</style>
