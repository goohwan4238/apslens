<script setup lang="ts">
import { computed, ref, onMounted, watch, nextTick } from 'vue'
import Prism from 'prismjs'
import 'prismjs/components/prism-sql'
import 'prismjs/themes/prism-tomorrow.css'
import FeedbackPanel from './FeedbackPanel.vue'
import StepLogs from './StepLogs.vue'
import { useTargetsStore } from '@/stores/targets'

interface QueryResult {
  data: Record<string, unknown>[]
  columns: { name: string; type: string }[]
  row_count: number
  execution_time_ms: number
}

const props = defineProps<{
  type: 'user' | 'assistant'
  content: string
  sql?: string
  queryHistoryId?: string | null
  executionLogId?: string | null
  timestamp: Date
}>()

const formattedTime = computed(() => {
  return props.timestamp.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
})

const isUser = computed(() => props.type === 'user')

const copied = ref(false)
const running = ref(false)
const runResult = ref<QueryResult | null>(null)
const runError = ref<string | null>(null)
const showResult = ref(true)

const copySQL = async () => {
  if (props.sql) {
    await navigator.clipboard.writeText(props.sql)
    copied.value = true
    setTimeout(() => {
      copied.value = false
    }, 2000)
  }
}

const runSQL = async () => {
  if (!props.sql) return

  running.value = true
  runError.value = null
  runResult.value = null

  try {
    // Get current target ID from store
    const targetsStore = useTargetsStore()
    const targetId = targetsStore.currentTarget?.id

    const response = await fetch('/api/query/execute', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        sql: props.sql,
        target_id: targetId
      })
    })

    if (!response.ok) {
      const error = await response.json()
      throw new Error(error.detail || 'Query execution failed')
    }

    runResult.value = await response.json()
    showResult.value = true
  } catch (err) {
    runError.value = err instanceof Error ? err.message : 'Unknown error'
  } finally {
    running.value = false
  }
}

const toggleResult = () => {
  showResult.value = !showResult.value
}

const formatValue = (value: unknown): string => {
  if (value === null) return 'NULL'
  if (value === undefined) return ''
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

// SQL syntax highlighting
const sqlCodeRef = ref<HTMLElement | null>(null)

const highlightSQL = () => {
  nextTick(() => {
    if (sqlCodeRef.value) {
      Prism.highlightElement(sqlCodeRef.value)
    }
  })
}

// 이모지 제거
const removeEmoji = (text: string): string => {
  return text.replace(/[\u{1F300}-\u{1F9FF}]|[\u{2600}-\u{26FF}]|[\u{2700}-\u{27BF}]|[\u{1F600}-\u{1F64F}]|[\u{1F680}-\u{1F6FF}]|[\u{1F1E0}-\u{1F1FF}]|[\u{1F900}-\u{1F9FF}]|[\u{1FA00}-\u{1FA6F}]|[\u{1FA70}-\u{1FAFF}]|[\u{231A}-\u{231B}]|[\u{23E9}-\u{23F3}]|[\u{23F8}-\u{23FA}]|[\u{25AA}-\u{25AB}]|[\u{25B6}]|[\u{25C0}]|[\u{25FB}-\u{25FE}]|[\u{2614}-\u{2615}]|[\u{2648}-\u{2653}]|[\u{267F}]|[\u{2693}]|[\u{26A1}]|[\u{26AA}-\u{26AB}]|[\u{26BD}-\u{26BE}]|[\u{26C4}-\u{26C5}]|[\u{26CE}]|[\u{26D4}]|[\u{26EA}]|[\u{26F2}-\u{26F3}]|[\u{26F5}]|[\u{26FA}]|[\u{26FD}]|[\u{2702}]|[\u{2705}]|[\u{2708}-\u{270D}]|[\u{270F}]|[\u{2712}]|[\u{2714}]|[\u{2716}]|[\u{271D}]|[\u{2721}]|[\u{2728}]|[\u{2733}-\u{2734}]|[\u{2744}]|[\u{2747}]|[\u{274C}]|[\u{274E}]|[\u{2753}-\u{2755}]|[\u{2757}]|[\u{2763}-\u{2764}]|[\u{2795}-\u{2797}]|[\u{27A1}]|[\u{27B0}]|[\u{27BF}]|[\u{2934}-\u{2935}]|[\u{2B05}-\u{2B07}]|[\u{2B1B}-\u{2B1C}]|[\u{2B50}]|[\u{2B55}]|[\u{3030}]|[\u{303D}]|[\u{3297}]|[\u{3299}]|📋|📊|🔍|💡|🤔|🎯|⚡|🤖|👤/gu, '').trim()
}

// Markdown 파싱 (assistant 메시지용)
const parseMarkdown = (text: string): string => {
  if (!text) return ''

  // 이모지 제거 후 처리
  let cleaned = removeEmoji(text)

  return cleaned
    // 코드 블록 (```lang ... ```) - 먼저 처리
    .replace(/```(\w+)?\n([\s\S]*?)```/g, '<pre class="code-block"><code>$2</code></pre>')
    // **bold** -> <strong>bold</strong>
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    // *italic* -> <em>italic</em>
    .replace(/(?<!\*)\*([^*]+)\*(?!\*)/g, '<em>$1</em>')
    // `code` -> <code>code</code>
    .replace(/`([^`]+)`/g, '<code class="inline-code">$1</code>')
    // 줄바꿈 유지 (코드블록 외부만)
    .replace(/\n/g, '<br>')
}

// 마크다운 파싱된 콘텐츠
const parsedContent = computed(() => {
  if (isUser.value) {
    return props.content
  }
  return parseMarkdown(props.content)
})

onMounted(() => {
  if (props.sql) {
    highlightSQL()
  }
})

watch(() => props.sql, () => {
  if (props.sql) {
    highlightSQL()
  }
})
</script>

<template>
  <div :class="['chat-message', type]">
    <div class="flex items-start gap-3">
      <!-- Avatar -->
      <div
        :class="[
          'w-8 h-8 rounded-full flex items-center justify-center text-white text-sm',
          isUser ? 'bg-primary-600' : 'bg-gray-600'
        ]"
      >
        {{ isUser ? '👤' : '🤖' }}
      </div>

      <!-- Content -->
      <div class="flex-1 min-w-0">
        <div class="flex items-center gap-2 mb-1">
          <span class="font-medium text-sm">
            {{ isUser ? 'You' : 'MOZART Lens' }}
          </span>
          <span class="text-xs text-gray-400">{{ formattedTime }}</span>
        </div>

        <div
          v-if="isUser"
          class="text-gray-700 whitespace-pre-wrap"
        >{{ content }}</div>
        <div
          v-else
          class="text-gray-700 message-content"
          v-html="parsedContent"
        ></div>

        <!-- SQL Block for assistant messages -->
        <div v-if="sql && !isUser" class="mt-3">
          <div class="flex items-center justify-between mb-1">
            <span class="text-xs text-gray-500 uppercase font-medium">Generated SQL</span>
            <div class="flex items-center gap-2">
              <button
                @click="copySQL"
                class="text-xs text-primary-600 hover:text-primary-700 px-2 py-1 rounded hover:bg-primary-50 transition-colors"
              >
                {{ copied ? '✅ Copied!' : '📋 Copy' }}
              </button>
              <button
                @click="runSQL"
                :disabled="running"
                class="text-xs text-green-600 hover:text-green-700 px-2 py-1 rounded hover:bg-green-50 transition-colors disabled:opacity-50 disabled:cursor-not-allowed flex items-center gap-1"
              >
                <span v-if="running" class="animate-spin">⏳</span>
                <span v-else>▶️</span>
                {{ running ? 'Running...' : 'Run' }}
              </button>
            </div>
          </div>
          <pre class="sql-code"><code ref="sqlCodeRef" class="language-sql">{{ sql }}</code></pre>

          <!-- Query Result -->
          <div v-if="runResult || runError" class="mt-3">
            <!-- Result Header -->
            <div
              @click="toggleResult"
              class="flex items-center justify-between px-3 py-2 bg-gray-100 rounded-t-lg cursor-pointer hover:bg-gray-200 transition-colors"
            >
              <div class="flex items-center gap-2">
                <span class="text-xs font-medium text-gray-600">
                  {{ runError ? '❌ Error' : '📊 Query Result' }}
                </span>
                <span v-if="runResult" class="text-xs text-gray-500">
                  ({{ runResult.row_count }} rows, {{ runResult.execution_time_ms }}ms)
                </span>
              </div>
              <span class="text-gray-400 text-xs">
                {{ showResult ? '▼' : '▶' }}
              </span>
            </div>

            <!-- Error Display -->
            <div
              v-if="runError && showResult"
              class="p-3 bg-red-50 border border-red-200 rounded-b-lg text-red-700 text-sm"
            >
              {{ runError }}
            </div>

            <!-- Result Table -->
            <div
              v-if="runResult && showResult"
              class="border border-gray-200 rounded-b-lg overflow-hidden"
            >
              <div class="overflow-x-auto max-h-80">
                <table class="w-full text-sm">
                  <thead class="bg-gray-50 sticky top-0">
                    <tr>
                      <th
                        v-for="col in runResult.columns"
                        :key="col.name"
                        class="px-3 py-2 text-left text-xs font-medium text-gray-600 uppercase tracking-wider border-b"
                      >
                        {{ col.name }}
                      </th>
                    </tr>
                  </thead>
                  <tbody class="bg-white divide-y divide-gray-100">
                    <tr
                      v-for="(row, idx) in runResult.data"
                      :key="idx"
                      class="hover:bg-gray-50"
                    >
                      <td
                        v-for="col in runResult.columns"
                        :key="col.name"
                        class="px-3 py-2 text-gray-700 whitespace-nowrap"
                      >
                        <span :class="{ 'text-gray-400 italic': row[col.name] === null }">
                          {{ formatValue(row[col.name]) }}
                        </span>
                      </td>
                    </tr>
                    <tr v-if="runResult.data.length === 0">
                      <td
                        :colspan="runResult.columns.length"
                        class="px-3 py-4 text-center text-gray-500"
                      >
                        No results returned
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
              <div v-if="runResult.row_count > runResult.data.length" class="px-3 py-2 bg-gray-50 text-xs text-gray-500 border-t">
                Showing {{ runResult.data.length }} of {{ runResult.row_count }} rows
              </div>
            </div>
          </div>

          <!-- Feedback Panel -->
          <FeedbackPanel
            v-if="queryHistoryId"
            :query-history-id="queryHistoryId"
            :current-sql="sql"
          />

          <!-- Step Logs -->
          <StepLogs
            v-if="executionLogId"
            :execution-log-id="executionLogId"
          />
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
/* 메시지 컨텐츠 마크다운 스타일 */
.message-content {
  line-height: 1.6;
}

.message-content :deep(strong) {
  font-weight: 600;
  color: #1f2937;
}

.message-content :deep(em) {
  font-style: italic;
}

.message-content :deep(.inline-code) {
  background: #f3f4f6;
  color: #374151;
  padding: 2px 6px;
  border-radius: 4px;
  font-size: 0.875em;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
}

.message-content :deep(.code-block) {
  background: #1f2937;
  color: #e5e7eb;
  padding: 12px 16px;
  border-radius: 6px;
  overflow-x: auto;
  margin: 8px 0;
  font-size: 0.875em;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
}

.message-content :deep(.code-block code) {
  background: none;
  padding: 0;
  color: inherit;
}

.message-content :deep(br) {
  display: block;
  content: "";
  margin-top: 0.25em;
}

/* SQL 코드 블록 스타일 */
.sql-code {
  background: #2d3748;
  border-radius: 6px;
  padding: 12px 16px;
  overflow-x: auto;
  margin: 0;
}

.sql-code code {
  font-size: 13px;
  line-height: 1.5;
}
</style>
