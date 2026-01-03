<script setup lang="ts">
import { ref, watch, nextTick, onMounted, computed } from 'vue'
import ChatInput from '@/components/ChatInput.vue'
import ChatMessage from '@/components/ChatMessage.vue'
import ProgressIndicator from '@/components/ProgressIndicator.vue'
import ReActProgressIndicator from '@/components/ReActProgressIndicator.vue'
import ResultViewer from '@/components/ResultViewer.vue'
import ApprovalDialog from '@/components/ApprovalDialog.vue'
import type { ApprovalRequestData } from '@/components/ApprovalDialog.vue'
import { useChatStore, AVAILABLE_MODELS } from '@/stores/chat'

const chatStore = useChatStore()
const showModelDropdown = ref(false)
const isProcessing = ref(false)
const messagesContainer = ref<HTMLElement | null>(null)

// Phase 2: 상태별 색상 클래스
const stateColorClass = computed(() => {
  const color = chatStore.conversationState?.color || 'gray'
  const colorMap: Record<string, string> = {
    gray: 'bg-gray-100 text-gray-600 border-gray-300',
    blue: 'bg-blue-100 text-blue-700 border-blue-300',
    green: 'bg-green-100 text-green-700 border-green-300',
    purple: 'bg-purple-100 text-purple-700 border-purple-300',
    indigo: 'bg-indigo-100 text-indigo-700 border-indigo-300',
  }
  return colorMap[color] || colorMap.gray
})

// 스크롤을 맨 아래로 이동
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

// 메시지가 추가되면 스크롤
watch(
  () => chatStore.messages.length,
  () => {
    scrollToBottom()
  }
)

// 진행 상태가 변경되면 스크롤
watch(
  () => chatStore.currentProgress,
  () => {
    if (chatStore.isProcessing) {
      scrollToBottom()
    }
  },
  { deep: true }
)

// ReAct 스텝이 추가되면 스크롤
watch(
  () => chatStore.reactSteps.length,
  () => {
    if (chatStore.isProcessing && chatStore.useReactAgent) {
      scrollToBottom()
    }
  }
)

// 처리 시작/종료 시 스크롤
watch(
  () => chatStore.isProcessing,
  (processing) => {
    if (processing) {
      scrollToBottom()
    }
  }
)

const handleSendMessage = async (message: string) => {
  isProcessing.value = true
  scrollToBottom() // 질문 전송 직후 스크롤
  await chatStore.sendMessage(message)
  isProcessing.value = false
  scrollToBottom() // 결과 표시 후 스크롤
}

const handleResetIntentStack = async () => {
  const success = await chatStore.resetIntentStack()
  if (success) {
    // Optional: Show a brief notification or toast
    console.log('Intent Stack reset successfully')
  }
}

// Deep Agent 승인 다이얼로그 핸들러
const handleApprove = async () => {
  await chatStore.approveExecution()
}

const handleEdit = async (editedSql: string) => {
  await chatStore.editAndApprove(editedSql)
}

const handleReject = async (feedback: string) => {
  await chatStore.rejectExecution(feedback)
}

const handleDialogClose = () => {
  chatStore.cancelApproval()
}

// 초기 로드 시 스크롤
onMounted(() => {
  if (chatStore.messages.length > 0) {
    scrollToBottom(false)
  }
})
</script>

<template>
  <div class="flex flex-col h-[calc(100vh-8rem)]">
    <!-- Messages Area -->
    <div
      ref="messagesContainer"
      class="flex-1 overflow-y-auto space-y-4 pb-4 scroll-smooth"
    >
      <div v-if="chatStore.messages.length === 0" class="text-center text-gray-500 mt-20">
        <div class="text-4xl mb-4">💬</div>
        <h2 class="text-xl font-medium mb-2">데이터에 대해 질문해보세요</h2>
        <p class="text-sm text-gray-400">
          예: "총 주문액 기준 상위 10명의 고객을 보여줘"
        </p>
      </div>

      <template v-for="(message, index) in chatStore.messages" :key="index">
        <ChatMessage
          :type="message.type"
          :content="message.content"
          :sql="message.sql"
          :query-history-id="message.queryHistoryId"
          :execution-log-id="message.executionLogId"
          :timestamp="message.timestamp"
        />

        <!-- ReAct 로그 (완료된 메시지용 - 접힌 상태) -->
        <ReActProgressIndicator
          v-if="message.type === 'assistant' && message.reactLog?.length"
          :steps="message.reactLog"
          :isComplete="true"
          :collapsible="true"
          :defaultExpanded="false"
          class="ml-4 mb-2"
        />

        <!-- Deep Agent 진행 로그 (완료된 메시지용 - 접힌 상태) -->
        <ProgressIndicator
          v-if="message.type === 'assistant' && message.progressLog?.length"
          :steps="message.progressLog"
          :collapsible="true"
          :defaultExpanded="false"
          class="ml-4 mb-2"
        />

        <!-- Show result viewer for assistant messages with data -->
        <ResultViewer
          v-if="message.type === 'assistant' && message.result"
          :result="message.result"
          :visualization="message.visualization"
          class="ml-4"
        />
      </template>

      <!-- Processing Indicator -->
      <div v-if="isProcessing || chatStore.isWaitingForApproval" class="scroll-target">
        <!-- ReAct 모드: 진행 중인 로그 (펼침 상태) -->
        <ReActProgressIndicator
          v-if="chatStore.useReactAgent"
          :steps="chatStore.reactSteps"
          :isComplete="!isProcessing"
          :isLoading="isProcessing && chatStore.reactSteps.length === 0"
          :collapsible="false"
        />
        <!-- Deep Agent / LangGraph 모드: 진행 표시 -->
        <ProgressIndicator
          v-else-if="chatStore.currentProgress.length > 0"
          :steps="chatStore.currentProgress"
        />
      </div>
    </div>

    <!-- Input Area -->
    <div class="border-t border-gray-200 pt-4 bg-white -mx-4 px-4 sm:-mx-6 sm:px-6 lg:-mx-8 lg:px-8">
      <!-- Intent Stack Display + Model Selector -->
      <div class="flex items-center justify-between mb-3">
        <!-- Intent Stack Status (Left) -->
        <div class="flex items-center gap-2">
          <!-- Phase 2: 대화 상태 뱃지 (항상 표시) -->
          <div
            class="px-2.5 py-1 text-xs font-medium rounded-full border"
            :class="stateColorClass"
          >
            {{ chatStore.conversationState?.label || '새 대화' }}
          </div>

          <template v-if="chatStore.intentStackCount > 0">
            <div class="flex items-center gap-1.5 px-2.5 py-1 bg-blue-50 text-blue-700 rounded-lg text-sm">
              <span class="font-medium">맥락:</span>
              <span class="text-blue-600">{{ chatStore.intentStackCount }}개 의도</span>
            </div>

            <!-- Phase 2: 유사도 표시 (낮을 때만) -->
            <div
              v-if="chatStore.querySimilarity < 0.7"
              class="px-2 py-0.5 text-xs rounded bg-amber-50 text-amber-700"
              :title="`이전 질문과의 유사도: ${(chatStore.querySimilarity * 100).toFixed(0)}%`"
            >
              유사도 {{ (chatStore.querySimilarity * 100).toFixed(0) }}%
            </div>

            <button
              @click="handleResetIntentStack"
              :disabled="isProcessing || chatStore.isLoadingIntentStack"
              class="flex items-center gap-1 px-2 py-1 text-xs text-gray-500 hover:text-red-600 hover:bg-red-50 rounded transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
              title="대화 맥락 초기화"
            >
              <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
              </svg>
              <span>초기화</span>
            </button>
          </template>
        </div>

        <!-- Agent Mode Toggles + Model Selector (Right) -->
        <div class="flex items-center gap-3">
          <!-- Deep Agent Mode Toggle -->
          <label
            class="flex items-center gap-2 cursor-pointer"
            :class="{ 'opacity-50 cursor-not-allowed': isProcessing }"
            title="Human-in-the-Loop: SQL 실행 전 승인 요청"
          >
            <span class="text-xs text-gray-500">Deep</span>
            <div class="relative">
              <input
                type="checkbox"
                :checked="chatStore.useDeepAgent"
                @change="chatStore.setUseDeep(($event.target as HTMLInputElement).checked)"
                :disabled="isProcessing"
                class="sr-only peer"
              />
              <div class="w-9 h-5 bg-gray-200 peer-focus:outline-none peer-focus:ring-2 peer-focus:ring-indigo-300 rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-gray-300 after:border after:rounded-full after:h-4 after:w-4 after:transition-all peer-checked:bg-indigo-600"></div>
            </div>
          </label>

          <!-- ReAct Mode Toggle -->
          <label
            class="flex items-center gap-2 cursor-pointer"
            :class="{ 'opacity-50 cursor-not-allowed': isProcessing || chatStore.useDeepAgent }"
            title="ReAct Agent: 단계별 추론 과정 표시"
          >
            <span class="text-xs text-gray-500">ReAct</span>
            <div class="relative">
              <input
                type="checkbox"
                :checked="chatStore.useReactAgent && !chatStore.useDeepAgent"
                @change="chatStore.setUseReact(($event.target as HTMLInputElement).checked)"
                :disabled="isProcessing || chatStore.useDeepAgent"
                class="sr-only peer"
              />
              <div class="w-9 h-5 bg-gray-200 peer-focus:outline-none peer-focus:ring-2 peer-focus:ring-primary-300 rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-gray-300 after:border after:rounded-full after:h-4 after:w-4 after:transition-all peer-checked:bg-primary-600"></div>
            </div>
          </label>

          <!-- Model Selector -->
          <div class="relative">
            <button
              @click="showModelDropdown = !showModelDropdown"
              :disabled="isProcessing"
              class="flex items-center gap-2 px-3 py-1.5 text-sm text-gray-600 bg-gray-100 hover:bg-gray-200 rounded-lg transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
            >
              <span class="text-xs text-gray-400">Model:</span>
              <span class="font-medium">{{ AVAILABLE_MODELS.find(m => m.id === chatStore.selectedModel)?.name }}</span>
              <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 9l-7 7-7-7" />
              </svg>
            </button>

          <!-- Dropdown Menu -->
          <div
            v-if="showModelDropdown"
            class="absolute right-0 bottom-full mb-1 w-56 bg-white rounded-lg shadow-lg border border-gray-200 py-1 z-10"
          >
            <button
              v-for="model in AVAILABLE_MODELS"
              :key="model.id"
              @click="chatStore.setModel(model.id); showModelDropdown = false"
              class="w-full px-4 py-2 text-left hover:bg-gray-50 flex items-center justify-between"
              :class="{ 'bg-primary-50': chatStore.selectedModel === model.id }"
            >
              <div>
                <div class="font-medium text-gray-900">{{ model.name }}</div>
                <div class="text-xs text-gray-500">{{ model.description }}</div>
              </div>
              <svg
                v-if="chatStore.selectedModel === model.id"
                class="w-5 h-5 text-primary-600"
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

      <ChatInput
        @send="handleSendMessage"
        :disabled="isProcessing || chatStore.isWaitingForApproval"
      />
    </div>

    <!-- Deep Agent 승인 다이얼로그 -->
    <ApprovalDialog
      :show="chatStore.isWaitingForApproval"
      :request="chatStore.approvalRequest as ApprovalRequestData"
      :processing="chatStore.isProcessing"
      @approve="handleApprove"
      @edit="handleEdit"
      @reject="handleReject"
      @close="handleDialogClose"
    />
  </div>
</template>

<style scoped>
/* ChatView styles */
.scroll-smooth {
  scroll-behavior: smooth;
}

.scroll-target {
  scroll-margin-bottom: 20px;
}
</style>
