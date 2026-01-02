<script setup lang="ts">
import { ref, onMounted, computed, watch } from 'vue'
import { useTargetsStore } from '@/stores/targets'

const targetsStore = useTargetsStore()

interface Statistics {
  total_queries: number
  success_count: number
  success_rate: number
  golden_count: number
  avg_llm_score: number
  avg_user_rating: number
  feedback_count: number
}

interface QueryHistoryItem {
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

interface GoldenExample {
  user_query: string
  generated_sql: string
  score: number
}

const stats = ref<Statistics | null>(null)
const history = ref<QueryHistoryItem[]>([])
const goldenExamples = ref<GoldenExample[]>([])
const isLoading = ref(true)
const error = ref<string | null>(null)
const activeTab = ref<'overview' | 'history' | 'golden'>('overview')
const goldenOnly = ref(false)

const fetchStatistics = async () => {
  try {
    // Note: target_id filter disabled to show all statistics including legacy data
    // TODO: Re-enable after migrating existing data with target_id
    const response = await fetch('/api/feedback/statistics')
    if (!response.ok) throw new Error('Failed to fetch statistics')
    stats.value = await response.json()
  } catch (err) {
    console.error('Failed to fetch statistics:', err)
  }
}

const fetchHistory = async () => {
  try {
    // Note: target_id filter disabled to show all history including legacy data
    // TODO: Re-enable after migrating existing data with target_id
    const params = new URLSearchParams({
      limit: '50',
      golden_only: goldenOnly.value.toString(),
    })
    const response = await fetch(`/api/feedback/history?${params}`)
    if (!response.ok) throw new Error('Failed to fetch history')
    const data = await response.json()
    history.value = data.history
  } catch (err) {
    console.error('Failed to fetch history:', err)
  }
}

const fetchGoldenExamples = async () => {
  try {
    // Note: target_id filter disabled to show all golden examples including legacy data
    // TODO: Re-enable after migrating existing data with target_id
    const params = new URLSearchParams({ limit: '20' })
    const response = await fetch(`/api/feedback/golden-examples?${params}`)
    if (!response.ok) throw new Error('Failed to fetch golden examples')
    goldenExamples.value = await response.json()
  } catch (err) {
    console.error('Failed to fetch golden examples:', err)
  }
}

const toggleGolden = async (queryId: string, isGolden: boolean) => {
  try {
    const response = await fetch(`/api/feedback/mark-golden/${queryId}?is_golden=${!isGolden}`, {
      method: 'POST',
    })
    if (!response.ok) throw new Error('Failed to update golden status')
    await fetchHistory()
    await fetchStatistics()
    await fetchGoldenExamples()
  } catch (err) {
    console.error('Failed to toggle golden:', err)
  }
}

const formatDate = (dateStr: string) => {
  return new Date(dateStr).toLocaleString()
}

const formatScore = (score: number) => {
  return (score * 100).toFixed(0)
}

const getScoreColor = (score: number) => {
  if (score >= 0.8) return 'text-green-600 bg-green-100'
  if (score >= 0.6) return 'text-yellow-600 bg-yellow-100'
  return 'text-red-600 bg-red-100'
}

const loadData = async () => {
  isLoading.value = true
  error.value = null
  try {
    await Promise.all([
      fetchStatistics(),
      fetchHistory(),
      fetchGoldenExamples(),
    ])
  } catch (err) {
    error.value = err instanceof Error ? err.message : 'Failed to load data'
  } finally {
    isLoading.value = false
  }
}

onMounted(loadData)

// Watch for target changes and reload data
watch(() => targetsStore.currentTarget, loadData)
</script>

<template>
  <div class="dashboard-view">
    <div class="flex justify-between items-center mb-6">
      <h1 class="text-2xl font-bold text-gray-900">Evaluation Dashboard</h1>
      <button
        @click="loadData"
        class="px-4 py-2 text-sm bg-primary-600 text-white rounded-lg hover:bg-primary-700 transition-colors"
      >
        🔄 Refresh
      </button>
    </div>

    <!-- Loading State -->
    <div v-if="isLoading" class="flex items-center justify-center h-64">
      <div class="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-600"></div>
    </div>

    <!-- Error State -->
    <div v-else-if="error" class="bg-red-50 text-red-600 p-4 rounded-lg">
      {{ error }}
    </div>

    <!-- Content -->
    <div v-else>
      <!-- Tab Navigation -->
      <div class="flex gap-2 mb-6 border-b border-gray-200">
        <button
          @click="activeTab = 'overview'"
          :class="[
            'px-4 py-2 -mb-px font-medium text-sm transition-colors',
            activeTab === 'overview'
              ? 'border-b-2 border-primary-600 text-primary-600'
              : 'text-gray-500 hover:text-gray-700'
          ]"
        >
          📊 Overview
        </button>
        <button
          @click="activeTab = 'history'"
          :class="[
            'px-4 py-2 -mb-px font-medium text-sm transition-colors',
            activeTab === 'history'
              ? 'border-b-2 border-primary-600 text-primary-600'
              : 'text-gray-500 hover:text-gray-700'
          ]"
        >
          📋 Query History
        </button>
        <button
          @click="activeTab = 'golden'"
          :class="[
            'px-4 py-2 -mb-px font-medium text-sm transition-colors',
            activeTab === 'golden'
              ? 'border-b-2 border-primary-600 text-primary-600'
              : 'text-gray-500 hover:text-gray-700'
          ]"
        >
          ⭐ Golden Examples
        </button>
      </div>

      <!-- Overview Tab -->
      <div v-if="activeTab === 'overview'" class="space-y-6">
        <!-- Stats Cards -->
        <div class="grid grid-cols-2 md:grid-cols-4 gap-4">
          <div class="bg-white p-4 rounded-lg border border-gray-200 shadow-sm">
            <div class="text-sm text-gray-500">Total Queries</div>
            <div class="text-2xl font-bold text-gray-900">{{ stats?.total_queries || 0 }}</div>
          </div>
          <div class="bg-white p-4 rounded-lg border border-gray-200 shadow-sm">
            <div class="text-sm text-gray-500">Success Rate</div>
            <div class="text-2xl font-bold text-green-600">{{ (stats?.success_rate || 0).toFixed(1) }}%</div>
          </div>
          <div class="bg-white p-4 rounded-lg border border-gray-200 shadow-sm">
            <div class="text-sm text-gray-500">Golden Examples</div>
            <div class="text-2xl font-bold text-yellow-600">{{ stats?.golden_count || 0 }}</div>
          </div>
          <div class="bg-white p-4 rounded-lg border border-gray-200 shadow-sm">
            <div class="text-sm text-gray-500">Total Feedback</div>
            <div class="text-2xl font-bold text-blue-600">{{ stats?.feedback_count || 0 }}</div>
          </div>
        </div>

        <!-- Score Cards -->
        <div class="grid grid-cols-2 gap-4">
          <div class="bg-white p-6 rounded-lg border border-gray-200 shadow-sm">
            <div class="flex items-center justify-between mb-2">
              <span class="text-sm text-gray-500">Average LLM Score</span>
              <span :class="['text-xs px-2 py-1 rounded', getScoreColor(stats?.avg_llm_score || 0)]">
                {{ formatScore(stats?.avg_llm_score || 0) }}%
              </span>
            </div>
            <div class="w-full bg-gray-200 rounded-full h-2">
              <div
                class="bg-primary-600 h-2 rounded-full transition-all"
                :style="{ width: `${(stats?.avg_llm_score || 0) * 100}%` }"
              ></div>
            </div>
          </div>
          <div class="bg-white p-6 rounded-lg border border-gray-200 shadow-sm">
            <div class="flex items-center justify-between mb-2">
              <span class="text-sm text-gray-500">Average User Rating</span>
              <span class="text-sm font-medium">
                {{ stats?.avg_user_rating ? stats.avg_user_rating.toFixed(1) : 'N/A' }} / 5
              </span>
            </div>
            <div class="flex items-center gap-1">
              <span
                v-for="star in 5"
                :key="star"
                class="text-lg"
                :class="star <= (stats?.avg_user_rating || 0) ? 'text-yellow-400' : 'text-gray-300'"
              >
                ★
              </span>
            </div>
          </div>
        </div>

        <!-- Quick Summary -->
        <div class="bg-white p-6 rounded-lg border border-gray-200 shadow-sm">
          <h3 class="font-medium text-gray-900 mb-4">Summary</h3>
          <div class="text-sm text-gray-600 space-y-2">
            <p v-if="stats?.total_queries === 0">
              No queries have been executed yet. Start asking questions to see statistics here.
            </p>
            <template v-else>
              <p>
                📊 <strong>{{ stats?.total_queries }}</strong> queries executed with a
                <strong>{{ (stats?.success_rate || 0).toFixed(1) }}%</strong> success rate.
              </p>
              <p>
                ⭐ <strong>{{ stats?.golden_count }}</strong> high-quality examples marked as golden for few-shot learning.
              </p>
              <p v-if="stats?.feedback_count">
                👍 <strong>{{ stats?.feedback_count }}</strong> user feedback entries collected.
              </p>
            </template>
          </div>
        </div>
      </div>

      <!-- History Tab -->
      <div v-else-if="activeTab === 'history'" class="space-y-4">
        <!-- Filter -->
        <div class="flex items-center gap-4">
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

        <!-- History Table -->
        <div class="bg-white rounded-lg border border-gray-200 shadow-sm overflow-hidden">
          <div class="overflow-x-auto">
            <table class="w-full text-sm">
              <thead class="bg-gray-50">
                <tr>
                  <th class="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Query</th>
                  <th class="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Status</th>
                  <th class="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Score</th>
                  <th class="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Rating</th>
                  <th class="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Golden</th>
                  <th class="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Time</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-gray-100">
                <tr v-for="item in history" :key="item.id" class="hover:bg-gray-50">
                  <td class="px-4 py-3">
                    <div class="max-w-md truncate text-gray-900" :title="item.user_query">
                      {{ item.user_query }}
                    </div>
                    <div class="text-xs text-gray-500 truncate max-w-md" :title="item.generated_sql">
                      {{ item.generated_sql }}
                    </div>
                  </td>
                  <td class="px-4 py-3">
                    <span
                      :class="[
                        'inline-flex items-center px-2 py-1 rounded-full text-xs font-medium',
                        item.execution_success
                          ? 'bg-green-100 text-green-700'
                          : 'bg-red-100 text-red-700'
                      ]"
                    >
                      {{ item.execution_success ? '✅ Success' : '❌ Failed' }}
                    </span>
                  </td>
                  <td class="px-4 py-3">
                    <span :class="['text-xs px-2 py-1 rounded', getScoreColor(item.llm_score)]">
                      {{ formatScore(item.llm_score) }}%
                    </span>
                  </td>
                  <td class="px-4 py-3">
                    <div v-if="item.user_rating" class="flex items-center gap-0.5">
                      <span
                        v-for="star in 5"
                        :key="star"
                        class="text-sm"
                        :class="star <= item.user_rating ? 'text-yellow-400' : 'text-gray-300'"
                      >
                        ★
                      </span>
                    </div>
                    <span v-else class="text-gray-400 text-xs">-</span>
                  </td>
                  <td class="px-4 py-3">
                    <button
                      @click="toggleGolden(item.id, item.is_golden)"
                      :class="[
                        'text-xl transition-all duration-200 hover:scale-110',
                        item.is_golden
                          ? 'text-yellow-400 drop-shadow-[0_0_4px_rgba(250,204,21,0.5)]'
                          : 'text-gray-300 hover:text-yellow-300 opacity-40 hover:opacity-100'
                      ]"
                      :title="item.is_golden ? 'Remove from golden examples' : 'Mark as golden example'"
                    >
                      {{ item.is_golden ? '★' : '☆' }}
                    </button>
                  </td>
                  <td class="px-4 py-3 text-gray-500 text-xs whitespace-nowrap">
                    {{ formatDate(item.created_at) }}
                  </td>
                </tr>
                <tr v-if="history.length === 0">
                  <td colspan="6" class="px-4 py-8 text-center text-gray-500">
                    No query history found.
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <!-- Golden Examples Tab -->
      <div v-else-if="activeTab === 'golden'" class="space-y-4">
        <p class="text-sm text-gray-600">
          Golden examples are high-quality query-SQL pairs used to improve future query generation through few-shot learning.
        </p>

        <div v-if="goldenExamples.length === 0" class="bg-gray-50 rounded-lg p-8 text-center">
          <div class="text-4xl mb-4">⭐</div>
          <p class="text-gray-600">No golden examples yet.</p>
          <p class="text-sm text-gray-500 mt-2">
            Mark high-quality queries as golden in the History tab.
          </p>
        </div>

        <div v-else class="space-y-4">
          <div
            v-for="(example, idx) in goldenExamples"
            :key="idx"
            class="bg-white rounded-lg border border-gray-200 shadow-sm p-4"
          >
            <div class="flex items-start justify-between mb-2">
              <div class="font-medium text-gray-900">{{ example.user_query }}</div>
              <span :class="['text-xs px-2 py-1 rounded ml-4', getScoreColor(example.score)]">
                {{ formatScore(example.score) }}%
              </span>
            </div>
            <pre class="bg-gray-50 p-3 rounded text-sm overflow-x-auto text-gray-700">{{ example.generated_sql }}</pre>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.dashboard-view {
  animation: fadeIn 0.3s ease-in-out;
}

@keyframes fadeIn {
  from { opacity: 0; }
  to { opacity: 1; }
}
</style>
