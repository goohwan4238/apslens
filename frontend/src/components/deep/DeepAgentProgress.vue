<script setup lang="ts">
/**
 * DeepAgentProgress - Todo 리스트 진행 상태 표시
 *
 * Deep Agent V3의 Todo 리스트를 체크리스트 형태로 표시.
 * - 실시간 진행 상태 업데이트
 * - 완료 시 자동 접힘
 */

import { ref, computed, watch } from 'vue'

interface TodoItem {
  id: string
  description: string
  status: 'pending' | 'in_progress' | 'completed' | 'failed'
  metadata?: Record<string, unknown>
  elapsed_seconds?: number
  total_elapsed_seconds?: number
}

interface Progress {
  total: number
  completed: number
  inProgress: number
  pending: number
  percent: number
}

const props = defineProps<{
  todos: TodoItem[]
  currentPlan: string
  progress: Progress
  collapsible?: boolean
  defaultExpanded?: boolean
  isComplete?: boolean  // 작업 완료 여부
}>()

const isExpanded = ref(props.defaultExpanded ?? true)

// 완료 상태 계산
const isAllComplete = computed(() => {
  if (props.isComplete !== undefined) return props.isComplete
  return props.progress.total > 0 && props.progress.completed === props.progress.total
})

// 현재 진행 중인 작업
const currentTask = computed(() => {
  return props.todos.find(t => t.status === 'in_progress')
})

// 표시할 항목 (모든 단계 표시)
const visibleTodos = computed(() => {
  return props.todos
})

// 상태 텍스트
const statusText = computed(() => {
  if (props.todos.length === 0) return '계획 수립 중...'
  if (isAllComplete.value) return '실행 완료'
  if (currentTask.value) return `실행 중: ${currentTask.value.description}`
  if (props.progress.inProgress > 0) return '작업 진행 중...'
  return props.currentPlan || '준비 중...'
})

// 진행 중인 항목이 있는지
const hasInProgress = computed(() => {
  return props.progress.inProgress > 0
})

// 완료 시 자동 접힘 (collapsible일 때만)
watch(isAllComplete, (complete) => {
  if (complete && props.collapsible) {
    // 약간의 딜레이 후 접기 (결과 확인 시간)
    setTimeout(() => {
      isExpanded.value = false
    }, 2000)  // 2초로 늘려서 결과 확인 시간 확보
  }
})

const toggleExpanded = () => {
  if (props.collapsible) {
    isExpanded.value = !isExpanded.value
  }
}

const getStatusIcon = (status: string) => {
  switch (status) {
    case 'completed':
      return { icon: 'check', color: 'text-green-600', bg: 'bg-transparent' }
    case 'in_progress':
      return { icon: 'loading', color: 'text-blue-600', bg: 'bg-transparent' }
    case 'failed':
      return { icon: 'x', color: 'text-red-600', bg: 'bg-transparent' }
    default:
      return { icon: 'circle', color: 'text-gray-400', bg: 'bg-transparent' }
  }
}

// 초를 읽기 쉬운 형식으로 변환
const formatTime = (seconds: number | undefined): string => {
  if (seconds === undefined || seconds === null) return ''
  if (seconds < 1) return '<1초'
  if (seconds < 60) return `${Math.round(seconds)}초`
  const minutes = Math.floor(seconds / 60)
  const secs = Math.round(seconds % 60)
  return secs > 0 ? `${minutes}분 ${secs}초` : `${minutes}분`
}

// 전체 경과 시간 (마지막으로 업데이트된 todo 기준)
const totalElapsedTime = computed(() => {
  const completedTodos = props.todos.filter(t => t.status === 'completed' || t.status === 'failed')
  if (completedTodos.length === 0) {
    const inProgressTodo = props.todos.find(t => t.status === 'in_progress')
    return inProgressTodo?.total_elapsed_seconds
  }
  // 가장 최근에 완료된 todo의 total_elapsed_seconds
  const lastCompleted = completedTodos[completedTodos.length - 1]
  return lastCompleted?.total_elapsed_seconds
})
</script>

<template>
  <div
    class="deep-progress rounded-lg shadow-sm transition-colors"
    :class="[
      isAllComplete ? 'bg-green-50 border border-green-200' : 'bg-white border border-gray-200'
    ]"
  >
    <!-- Header -->
    <div
      class="flex items-center justify-between px-4 py-3 transition-colors"
      :class="[
        collapsible ? 'cursor-pointer' : '',
        isAllComplete ? 'hover:bg-green-100' : 'hover:bg-gray-50',
        isExpanded ? 'rounded-t-lg' : 'rounded-lg'
      ]"
      @click="toggleExpanded"
    >
      <div class="flex items-center gap-3">
        <!-- 상태 아이콘 -->
        <div
          class="flex items-center justify-center w-8 h-8 rounded-lg transition-colors"
          :class="[
            isAllComplete ? 'bg-green-100' : 'bg-gray-100',
            hasInProgress && !isAllComplete ? 'animate-pulse' : ''
          ]"
        >
          <!-- 완료 아이콘 -->
          <svg v-if="isAllComplete" class="w-5 h-5 text-green-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7" />
          </svg>
          <!-- 진행 중/대기 아이콘 (정적 클립보드) -->
          <svg v-else class="w-5 h-5 text-gray-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2m-6 9l2 2 4-4" />
          </svg>
        </div>
        <div>
          <h3 class="text-sm font-semibold" :class="[isAllComplete ? 'text-green-800' : 'text-gray-900']">
            {{ isAllComplete ? '실행 완료' : (hasInProgress || progress.completed > 0 ? '실행 중' : '실행 계획') }}
          </h3>
          <p v-if="isAllComplete && totalElapsedTime !== undefined" class="text-xs text-green-600">
            총 소요 시간: {{ formatTime(totalElapsedTime) }}
          </p>
          <p v-else-if="!isAllComplete && progress.total > 0" class="text-xs text-gray-500">
            {{ progress.completed }}/{{ progress.total }} 완료
          </p>
        </div>
      </div>

      <!-- Collapse Toggle -->
      <span
        v-if="collapsible"
        class="text-gray-400 transition-transform duration-200"
        :class="{ 'rotate-180': isExpanded }"
      >
        <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 9l-7 7-7-7" />
        </svg>
      </span>
    </div>

    <!-- Todo List (진행 중/완료된 항목만 표시) -->
    <div v-show="isExpanded" class="px-4 pb-3 pt-1 space-y-0.5">
      <div
        v-for="todo in visibleTodos"
        :key="todo.id"
        class="flex items-center gap-2 py-1"
      >
        <!-- Status Icon (완료 상태면 모두 완료 아이콘으로 표시) -->
        <div class="flex-shrink-0 w-5 h-5 flex items-center justify-center">
          <!-- Completed 또는 전체 완료 시 -->
          <svg
            v-if="todo.status === 'completed' || isAllComplete"
            class="w-4 h-4 text-green-600"
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
          >
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7" />
          </svg>

          <!-- In Progress (전체 완료가 아닐 때만 스피너) -->
          <svg
            v-else-if="todo.status === 'in_progress'"
            class="w-4 h-4 text-blue-600 animate-spin"
            fill="none"
            viewBox="0 0 24 24"
          >
            <circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle>
            <path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>
          </svg>

          <!-- Failed -->
          <svg
            v-else-if="todo.status === 'failed'"
            class="w-4 h-4 text-red-600"
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
          >
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12" />
          </svg>

          <!-- Pending (Circle) -->
          <svg
            v-else
            class="w-4 h-4 text-gray-400"
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
          >
            <circle cx="12" cy="12" r="10" stroke="currentColor" stroke-width="2" />
          </svg>
        </div>

        <!-- Todo Description with inline elapsed time -->
        <span
          class="text-sm"
          :class="{
            'text-gray-900': todo.status === 'in_progress' && !isAllComplete,
            'text-gray-700': todo.status === 'completed' || isAllComplete,
            'text-gray-400': todo.status === 'pending' && !isAllComplete,
            'text-red-700': todo.status === 'failed',
          }"
        >
          {{ todo.description }}
          <span
            v-if="(todo.status === 'completed' || todo.status === 'failed' || isAllComplete) && todo.elapsed_seconds !== undefined"
            class="text-gray-400 ml-1"
          >
            ({{ formatTime(todo.elapsed_seconds) }})
          </span>
        </span>
      </div>

      <!-- Empty State -->
      <div
        v-if="visibleTodos.length === 0"
        class="text-center py-3 text-gray-400 text-sm"
      >
        계획 수립 중...
      </div>
    </div>
  </div>
</template>

<style scoped>
.deep-progress {
  animation: fadeIn 0.3s ease-out;
}

@keyframes fadeIn {
  from {
    opacity: 0;
    transform: translateY(-10px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}
</style>
