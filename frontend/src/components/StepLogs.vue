<script setup lang="ts">
import { ref, onMounted, watch, computed } from 'vue'

interface StepLog {
  step_type: string
  status: string
  label: string
  started_at: string
  ended_at: string | null
  duration_ms: number | null
  input_data: Record<string, any> | null
  output_data: Record<string, any> | null
  error: string | null
  details: Record<string, any>
}

interface ExecutionLog {
  execution_id: string
  session_id: string
  user_query: string
  started_at: string
  ended_at: string | null
  total_duration_ms: number | null
  status: string
  steps: StepLog[]
}

const props = defineProps<{
  executionLogId: string | null
}>()

const log = ref<ExecutionLog | null>(null)
const loading = ref(false)
const error = ref<string | null>(null)
const expandedSteps = ref<Set<string>>(new Set())
const isExpanded = ref(false)

// Modal state for viewing large data
const modalOpen = ref(false)
const modalTitle = ref('')
const modalContent = ref('')
const modalType = ref<'text' | 'json'>('text')
const copyButtonText = ref('📋 복사')

const openModal = (title: string, content: any, type: 'text' | 'json' = 'text') => {
  modalTitle.value = title
  modalType.value = type
  copyButtonText.value = '📋 복사'  // 버튼 텍스트 초기화
  if (type === 'json') {
    modalContent.value = typeof content === 'string' ? content : JSON.stringify(content, null, 2)
  } else {
    modalContent.value = String(content)
  }
  modalOpen.value = true
}

const closeModal = () => {
  modalOpen.value = false
}

const copyToClipboard = async () => {
  try {
    await navigator.clipboard.writeText(modalContent.value)
    // 복사 성공 피드백
    copyButtonText.value = '✅ 복사됨!'
    setTimeout(() => {
      copyButtonText.value = '📋 복사'
    }, 2000)
  } catch (err) {
    // Fallback for older browsers
    const textArea = document.createElement('textarea')
    textArea.value = modalContent.value
    textArea.style.position = 'fixed'
    textArea.style.left = '-999999px'
    document.body.appendChild(textArea)
    textArea.select()
    try {
      document.execCommand('copy')
      copyButtonText.value = '✅ 복사됨!'
      setTimeout(() => {
        copyButtonText.value = '📋 복사'
      }, 2000)
    } catch (e) {
      copyButtonText.value = '❌ 실패'
      setTimeout(() => {
        copyButtonText.value = '📋 복사'
      }, 2000)
    }
    document.body.removeChild(textArea)
  }
}

// Check if input_data has viewable debug fields
const hasDebugData = (inputData: Record<string, any> | null) => {
  if (!inputData) return false
  return 'full_schema_context' in inputData || 'full_similar_queries' in inputData
}

// Get display data (without full_* fields for compact view)
const getCompactInputData = (inputData: Record<string, any> | null) => {
  if (!inputData) return null
  const compact: Record<string, any> = {}
  for (const [key, value] of Object.entries(inputData)) {
    if (!key.startsWith('full_')) {
      compact[key] = value
    }
  }
  return Object.keys(compact).length > 0 ? compact : null
}

const statusIcon = (status: string) => {
  switch (status) {
    case 'success':
      return '✅'
    case 'error':
      return '❌'
    case 'running':
      return '🔄'
    case 'pending':
      return '⏳'
    case 'skipped':
      return '⏭️'
    default:
      return '❓'
  }
}

const statusColor = (status: string) => {
  switch (status) {
    case 'success':
      return 'text-green-600'
    case 'error':
      return 'text-red-600'
    case 'running':
      return 'text-blue-600'
    case 'pending':
      return 'text-gray-400'
    case 'skipped':
      return 'text-yellow-600'
    default:
      return 'text-gray-500'
  }
}

const stepIcon = (stepType: string) => {
  switch (stepType) {
    case 'search_schema':
      return '🔍'
    case 'generate_sql':
      return '✍️'
    case 'validate_query':
      return '✔️'
    case 'execute_query':
      return '▶️'
    case 'evaluate_results':
      return '📊'
    case 'create_visualization':
      return '📈'
    case 'generate_response':
      return '💬'
    default:
      return '📋'
  }
}

const toggleStep = (stepType: string) => {
  if (expandedSteps.value.has(stepType)) {
    expandedSteps.value.delete(stepType)
  } else {
    expandedSteps.value.add(stepType)
  }
  expandedSteps.value = new Set(expandedSteps.value)
}

const formatDuration = (ms: number | null) => {
  if (ms === null) return '-'
  if (ms < 1000) return `${ms}ms`
  return `${(ms / 1000).toFixed(2)}s`
}

const formatData = (data: any) => {
  if (!data) return null
  try {
    return JSON.stringify(data, null, 2)
  } catch {
    return String(data)
  }
}

const fetchLog = async () => {
  if (!props.executionLogId) return

  loading.value = true
  error.value = null

  try {
    const response = await fetch(`/api/logs/${props.executionLogId}`)
    if (!response.ok) {
      throw new Error('Failed to fetch execution log')
    }
    log.value = await response.json()
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Failed to load logs'
  } finally {
    loading.value = false
  }
}

const totalDuration = computed(() => {
  if (!log.value?.total_duration_ms) return null
  return formatDuration(log.value.total_duration_ms)
})

watch(() => props.executionLogId, fetchLog)

onMounted(() => {
  if (props.executionLogId) {
    fetchLog()
  }
})
</script>

<template>
  <div v-if="executionLogId" class="step-logs mt-2">
    <!-- Toggle Button -->
    <button
      @click="isExpanded = !isExpanded"
      class="flex items-center gap-2 text-xs text-gray-500 hover:text-gray-700 transition-colors"
    >
      <span class="transform transition-transform" :class="{ 'rotate-90': isExpanded }">▶</span>
      <span>Step Logs</span>
      <span v-if="totalDuration" class="text-gray-400">({{ totalDuration }})</span>
    </button>

    <!-- Expanded Content -->
    <div v-if="isExpanded" class="mt-2 border border-gray-200 rounded-lg overflow-hidden">
      <!-- Loading -->
      <div v-if="loading" class="p-4 text-center text-gray-500">
        <span class="animate-pulse">Loading logs...</span>
      </div>

      <!-- Error -->
      <div v-else-if="error" class="p-4 text-center text-red-500 text-sm">
        {{ error }}
      </div>

      <!-- Logs Content -->
      <div v-else-if="log" class="divide-y divide-gray-100">
        <!-- Header -->
        <div class="px-3 py-2 bg-gray-50 text-xs text-gray-600 flex justify-between items-center">
          <span>{{ log.steps.length }} steps</span>
          <span :class="statusColor(log.status)">
            {{ statusIcon(log.status) }} {{ log.status }}
          </span>
        </div>

        <!-- Steps List -->
        <div
          v-for="step in log.steps"
          :key="step.step_type"
          class="text-sm"
        >
          <!-- Step Header -->
          <button
            @click="toggleStep(step.step_type)"
            class="w-full px-3 py-2 flex items-center justify-between hover:bg-gray-50 transition-colors"
          >
            <div class="flex items-center gap-2">
              <span>{{ stepIcon(step.step_type) }}</span>
              <span class="font-medium">{{ step.label }}</span>
            </div>
            <div class="flex items-center gap-3 text-xs">
              <span class="text-gray-400">{{ formatDuration(step.duration_ms) }}</span>
              <span :class="statusColor(step.status)">{{ statusIcon(step.status) }}</span>
              <span class="transform transition-transform" :class="{ 'rotate-90': expandedSteps.has(step.step_type) }">▶</span>
            </div>
          </button>

          <!-- Step Details (Expanded) -->
          <div
            v-if="expandedSteps.has(step.step_type)"
            class="px-4 py-3 bg-gray-50 border-t border-gray-100 space-y-3"
          >
            <!-- Error -->
            <div v-if="step.error" class="text-red-600 text-xs bg-red-50 p-2 rounded">
              <strong>Error:</strong> {{ step.error }}
            </div>

            <!-- Debug Data Buttons (for generate_sql step) -->
            <div v-if="hasDebugData(step.input_data)" class="flex flex-wrap gap-2">
              <button
                v-if="step.input_data?.full_schema_context"
                @click="openModal('Schema Context', step.input_data.full_schema_context, 'text')"
                class="px-3 py-1.5 text-xs bg-blue-100 text-blue-700 rounded hover:bg-blue-200 transition-colors flex items-center gap-1"
              >
                📋 Schema Context 보기
              </button>
              <button
                v-if="step.input_data?.full_similar_queries?.length"
                @click="openModal('Similar Queries (Few-shot)', step.input_data.full_similar_queries, 'json')"
                class="px-3 py-1.5 text-xs bg-purple-100 text-purple-700 rounded hover:bg-purple-200 transition-colors flex items-center gap-1"
              >
                🔍 Similar Queries 보기 ({{ step.input_data.full_similar_queries.length }}개)
              </button>
            </div>

            <!-- Input Data (compact, without full_* fields) -->
            <div v-if="getCompactInputData(step.input_data)">
              <div class="text-xs font-medium text-gray-500 mb-1">Input</div>
              <pre class="text-xs bg-white p-2 rounded border border-gray-200 overflow-x-auto max-h-40">{{ formatData(getCompactInputData(step.input_data)) }}</pre>
            </div>

            <!-- Output Data -->
            <div v-if="step.output_data && Object.keys(step.output_data).length > 0">
              <div class="text-xs font-medium text-gray-500 mb-1">Output</div>
              <pre class="text-xs bg-white p-2 rounded border border-gray-200 overflow-x-auto max-h-40">{{ formatData(step.output_data) }}</pre>
            </div>

            <!-- Details -->
            <div v-if="step.details && Object.keys(step.details).length > 0">
              <div class="text-xs font-medium text-gray-500 mb-1">Details</div>
              <pre class="text-xs bg-white p-2 rounded border border-gray-200 overflow-x-auto max-h-40">{{ formatData(step.details) }}</pre>
            </div>

            <!-- Timing -->
            <div class="text-xs text-gray-400">
              Started: {{ new Date(step.started_at).toLocaleTimeString() }}
              <span v-if="step.ended_at"> | Ended: {{ new Date(step.ended_at).toLocaleTimeString() }}</span>
            </div>
          </div>
        </div>
      </div>

      <!-- No Data -->
      <div v-else class="p-4 text-center text-gray-400 text-sm">
        No logs available
      </div>
    </div>

    <!-- Modal for viewing large data -->
    <Teleport to="body">
      <div
        v-if="modalOpen"
        class="fixed inset-0 z-50 flex items-center justify-center p-4"
        @click.self="closeModal"
      >
        <!-- Backdrop -->
        <div class="absolute inset-0 bg-black/50" @click="closeModal"></div>

        <!-- Modal Content -->
        <div class="relative bg-white rounded-lg shadow-xl w-full max-w-4xl max-h-[80vh] flex flex-col">
          <!-- Header -->
          <div class="flex items-center justify-between px-4 py-3 border-b border-gray-200">
            <h3 class="text-lg font-semibold text-gray-800">{{ modalTitle }}</h3>
            <button
              @click="closeModal"
              class="p-1 rounded hover:bg-gray-100 transition-colors"
            >
              <svg class="w-5 h-5 text-gray-500" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12" />
              </svg>
            </button>
          </div>

          <!-- Body -->
          <div class="flex-1 overflow-auto p-4">
            <pre
              class="text-sm bg-gray-50 p-4 rounded border border-gray-200 whitespace-pre-wrap break-words"
              :class="{ 'font-mono': modalType === 'json' }"
            >{{ modalContent }}</pre>
          </div>

          <!-- Footer -->
          <div class="flex justify-end gap-2 px-4 py-3 border-t border-gray-200">
            <button
              @click="copyToClipboard"
              class="px-4 py-2 text-sm bg-gray-100 text-gray-700 rounded hover:bg-gray-200 transition-colors min-w-[100px]"
            >
              {{ copyButtonText }}
            </button>
            <button
              @click="closeModal"
              class="px-4 py-2 text-sm bg-blue-600 text-white rounded hover:bg-blue-700 transition-colors"
            >
              닫기
            </button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.step-logs {
  font-size: 0.875rem;
}

pre {
  white-space: pre-wrap;
  word-break: break-all;
}
</style>
