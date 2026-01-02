<script setup lang="ts">
import { ref, onMounted, watch } from 'vue'
import { useTargetsStore } from '@/stores/targets'

const targetsStore = useTargetsStore()

interface QueryHistory {
  id: string
  session_id: string | null
  user_query: string
  generated_sql: string
  execution_success: boolean
  result_count: number
  execution_time_ms: number
  llm_score: number
  user_rating: number | null
  is_golden: boolean
  error_message: string | null
  created_at: string
}

const history = ref<QueryHistory[]>([])
const loading = ref(true)
const error = ref<string | null>(null)
const goldenOnly = ref(false)

const fetchHistory = async () => {
  loading.value = true
  error.value = null
  try {
    const params = new URLSearchParams({
      limit: '100',
      golden_only: goldenOnly.value.toString(),
    })
    // target_id 필터 추가
    const targetId = targetsStore.getCurrentTargetId()
    if (targetId) {
      params.append('target_id', targetId)
    }
    const response = await fetch(`/api/feedback/history?${params}`)
    if (!response.ok) throw new Error('Failed to fetch history')
    const data = await response.json()
    history.value = data.history
  } catch (err) {
    console.error('Failed to fetch history:', err)
    error.value = err instanceof Error ? err.message : 'Failed to load history'
  } finally {
    loading.value = false
  }
}

// Watch for target changes and reload data
watch(() => targetsStore.currentTarget, fetchHistory)

const toggleGolden = async (queryId: string, isGolden: boolean) => {
  try {
    const response = await fetch(`/api/feedback/mark-golden/${queryId}?is_golden=${!isGolden}`, {
      method: 'POST',
    })
    if (!response.ok) throw new Error('Failed to update golden status')
    await fetchHistory()
  } catch (err) {
    console.error('Failed to toggle golden:', err)
  }
}

onMounted(fetchHistory)

const formatDate = (dateStr: string) => {
  return new Date(dateStr).toLocaleString('ko-KR')
}

const getRatingStars = (rating: number | null) => {
  if (rating === null) return '- - - - -'
  return '★'.repeat(rating) + '☆'.repeat(5 - rating)
}

const formatScore = (score: number) => {
  return (score * 100).toFixed(0)
}

const getScoreColor = (score: number) => {
  if (score >= 0.8) return 'text-green-600 bg-green-100'
  if (score >= 0.6) return 'text-yellow-600 bg-yellow-100'
  return 'text-red-600 bg-red-100'
}
</script>

<template>
  <div class="history-view">
    <div class="flex justify-between items-center mb-6">
      <h1 class="text-2xl font-bold text-gray-900">Query History</h1>
      <button
        @click="fetchHistory"
        class="px-4 py-2 text-sm bg-primary-600 text-white rounded-lg hover:bg-primary-700 transition-colors"
      >
        🔄 Refresh
      </button>
    </div>

    <!-- Filter -->
    <div class="flex items-center gap-4 mb-4">
      <label class="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          v-model="goldenOnly"
          @change="fetchHistory"
          class="rounded border-gray-300 text-primary-600 focus:ring-primary-500"
        />
        Show only golden examples
      </label>
    </div>

    <!-- Loading State -->
    <div v-if="loading" class="text-center py-12">
      <div class="animate-spin h-8 w-8 border-4 border-primary-500 border-t-transparent rounded-full mx-auto"></div>
      <p class="mt-4 text-gray-500">Loading history...</p>
    </div>

    <!-- Error State -->
    <div v-else-if="error" class="bg-red-50 text-red-600 p-4 rounded-lg">
      {{ error }}
    </div>

    <!-- Empty State -->
    <div v-else-if="history.length === 0" class="text-center py-12 text-gray-500">
      <div class="text-4xl mb-4">📋</div>
      <p>No query history yet. Start by asking a question!</p>
    </div>

    <!-- History List -->
    <div v-else class="space-y-4">
      <div
        v-for="item in history"
        :key="item.id"
        class="bg-white rounded-lg shadow p-4 hover:shadow-md transition-shadow border border-gray-100"
      >
        <div class="flex justify-between items-start mb-3">
          <div class="flex items-center gap-2">
            <span
              :class="[
                'w-2.5 h-2.5 rounded-full',
                item.execution_success ? 'bg-green-500' : 'bg-red-500'
              ]"
            ></span>
            <span class="text-sm text-gray-500">{{ formatDate(item.created_at) }}</span>
            <button
              @click="toggleGolden(item.id, item.is_golden)"
              :class="[
                'text-xl transition-all duration-200 ml-2 hover:scale-110',
                item.is_golden
                  ? 'text-yellow-400 drop-shadow-[0_0_4px_rgba(250,204,21,0.5)]'
                  : 'text-gray-300 hover:text-yellow-300 opacity-40 hover:opacity-100'
              ]"
              :title="item.is_golden ? 'Remove from golden examples' : 'Mark as golden example'"
            >
              {{ item.is_golden ? '★' : '☆' }}
            </button>
          </div>
          <span :class="['text-xs px-2 py-1 rounded font-medium', getScoreColor(item.llm_score)]">
            Score: {{ formatScore(item.llm_score) }}%
          </span>
        </div>

        <p class="font-medium text-gray-900 mb-2">{{ item.user_query }}</p>

        <pre class="sql-code text-sm mb-3 bg-gray-50 p-3 rounded overflow-x-auto">{{ item.generated_sql }}</pre>

        <div class="flex justify-between items-center text-sm text-gray-500">
          <div class="flex items-center gap-4">
            <span>{{ item.result_count }} rows</span>
            <span>{{ item.execution_time_ms }}ms</span>
            <span v-if="item.error_message" class="text-red-500 truncate max-w-xs" :title="item.error_message">
              ❌ {{ item.error_message }}
            </span>
          </div>
          <span class="text-yellow-500">{{ getRatingStars(item.user_rating) }}</span>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.history-view {
  animation: fadeIn 0.3s ease-in-out;
}

@keyframes fadeIn {
  from { opacity: 0; }
  to { opacity: 1; }
}

.sql-code {
  font-family: 'JetBrains Mono', 'Fira Code', monospace;
  white-space: pre-wrap;
  word-break: break-word;
}
</style>
