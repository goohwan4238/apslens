<script setup lang="ts">
/**
 * PlanApprovalPanel - 계획 승인 패널
 *
 * Deep Agent V3의 계획 승인/수정/거부 UI.
 */

import { ref } from 'vue'

interface TodoItem {
  id: string
  description: string
  status: 'pending' | 'in_progress' | 'completed' | 'failed'
  metadata?: Record<string, unknown>
}

defineProps<{
  todos: TodoItem[]
  currentPlan: string
  processing?: boolean
}>()

const emit = defineEmits<{
  approve: []
  edit: [feedback: string]
  reject: []
}>()

const showFeedback = ref(false)
const feedback = ref('')

const handleApprove = () => {
  emit('approve')
}

const handleEdit = () => {
  if (!showFeedback.value) {
    showFeedback.value = true
    return
  }
  if (feedback.value.trim()) {
    emit('edit', feedback.value)
  }
}

const handleReject = () => {
  emit('reject')
}

const cancelFeedback = () => {
  showFeedback.value = false
  feedback.value = ''
}
</script>

<template>
  <div class="plan-approval bg-white rounded-xl border border-indigo-200 shadow-lg overflow-hidden">
    <!-- Header -->
    <div class="bg-gradient-to-r from-indigo-500 to-purple-500 px-6 py-4">
      <div class="flex items-center gap-3">
        <div class="w-10 h-10 bg-white/20 rounded-lg flex items-center justify-center">
          <svg class="w-6 h-6 text-white" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
          </svg>
        </div>
        <div>
          <h2 class="text-lg font-bold text-white">실행 계획 승인</h2>
          <p class="text-sm text-indigo-100">아래 계획을 검토하고 승인해주세요</p>
        </div>
      </div>
    </div>

    <!-- Plan Summary -->
    <div class="px-6 py-4 bg-indigo-50 border-b border-indigo-100">
      <p class="text-sm text-indigo-700">
        {{ currentPlan || '계획 요약 없음' }}
      </p>
    </div>

    <!-- Todo List -->
    <div class="px-6 py-4 space-y-3">
      <h3 class="text-sm font-semibold text-gray-600 uppercase tracking-wide">
        실행 단계 ({{ todos.length }}개)
      </h3>

      <div class="space-y-2">
        <div
          v-for="(todo, index) in todos"
          :key="todo.id"
          class="flex items-center gap-3 p-3 bg-gray-50 rounded-lg hover:bg-gray-100 transition-colors"
        >
          <!-- Step Number -->
          <div class="flex-shrink-0 w-6 h-6 bg-indigo-500 text-white rounded-full flex items-center justify-center text-xs font-bold">
            {{ index + 1 }}
          </div>

          <!-- Description -->
          <div class="flex-1">
            <p class="text-sm text-gray-900">{{ todo.description }}</p>
          </div>

          <!-- Tool Badge -->
          <span
            v-if="todo.metadata?.tool"
            class="px-2.5 py-1 text-xs font-medium rounded-full"
            :class="{
              'bg-emerald-100 text-emerald-700': todo.metadata?.tool === 'search_glossary',
              'bg-blue-100 text-blue-700': todo.metadata?.tool === 'sql_query',
              'bg-violet-100 text-violet-700': todo.metadata?.tool === 'visualize',
            }"
          >
            {{ todo.metadata?.tool }}
          </span>
        </div>
      </div>
    </div>

    <!-- Feedback Section -->
    <div v-if="showFeedback" class="px-6 py-4 bg-amber-50 border-t border-amber-100">
      <label class="block text-sm font-medium text-amber-800 mb-2">
        계획 수정 요청
      </label>
      <textarea
        v-model="feedback"
        class="w-full px-3 py-2 text-sm border border-amber-200 rounded-lg focus:ring-2 focus:ring-amber-300 focus:border-amber-300"
        rows="3"
        placeholder="수정이 필요한 부분을 설명해주세요..."
      ></textarea>
      <div class="mt-2 flex justify-end gap-2">
        <button
          @click="cancelFeedback"
          class="px-3 py-1.5 text-sm text-gray-600 hover:text-gray-800"
        >
          취소
        </button>
        <button
          @click="handleEdit"
          :disabled="!feedback.trim() || processing"
          class="px-4 py-1.5 text-sm bg-amber-500 text-white rounded-lg hover:bg-amber-600 disabled:opacity-50 disabled:cursor-not-allowed"
        >
          {{ processing ? '처리 중...' : '수정 요청' }}
        </button>
      </div>
    </div>

    <!-- Actions -->
    <div class="px-6 py-4 bg-gray-50 border-t border-gray-100 flex justify-end gap-3">
      <button
        @click="handleReject"
        :disabled="processing"
        class="px-4 py-2 text-sm font-medium text-red-600 bg-red-50 hover:bg-red-100 rounded-lg transition-colors disabled:opacity-50"
      >
        거부
      </button>
      <button
        v-if="!showFeedback"
        @click="handleEdit"
        :disabled="processing"
        class="px-4 py-2 text-sm font-medium text-amber-700 bg-amber-100 hover:bg-amber-200 rounded-lg transition-colors disabled:opacity-50"
      >
        수정 요청
      </button>
      <button
        @click="handleApprove"
        :disabled="processing"
        class="px-6 py-2 text-sm font-medium text-white bg-indigo-600 hover:bg-indigo-700 rounded-lg transition-colors shadow-sm disabled:opacity-50"
      >
        {{ processing ? '처리 중...' : '승인하고 실행' }}
      </button>
    </div>
  </div>
</template>

<style scoped>
.plan-approval {
  animation: slideUp 0.3s ease-out;
}

@keyframes slideUp {
  from {
    opacity: 0;
    transform: translateY(20px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}
</style>
