<script setup lang="ts">
import { ref } from 'vue'
import { useKeywordMappingsStore, type KeywordMappingHistory } from '@/stores/keywordMappings'

const props = defineProps<{
  canonicalKeyword: string
  history: KeywordMappingHistory[]
}>()

const emit = defineEmits<{
  rollback: []
}>()

const store = useKeywordMappingsStore()
const expandedVersion = ref<number | null>(null)
const rollbackReason = ref('')
const showRollbackModal = ref(false)
const selectedVersion = ref<number | null>(null)

const toggleExpand = (version: number) => {
  expandedVersion.value = expandedVersion.value === version ? null : version
}

const openRollbackModal = (version: number) => {
  selectedVersion.value = version
  rollbackReason.value = ''
  showRollbackModal.value = true
}

const confirmRollback = async () => {
  if (selectedVersion.value === null) return

  try {
    await store.rollback(props.canonicalKeyword, selectedVersion.value, rollbackReason.value)
    showRollbackModal.value = false
    emit('rollback')
  } catch (err) {
    // Error handled by store
  }
}

const formatDate = (dateString?: string) => {
  if (!dateString) return '-'
  const date = new Date(dateString)
  return new Intl.DateTimeFormat('ko-KR', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  }).format(date)
}

const getRelativeTime = (dateString?: string) => {
  if (!dateString) return ''
  const date = new Date(dateString)
  const now = new Date()
  const diffMs = now.getTime() - date.getTime()
  const diffMins = Math.floor(diffMs / 60000)
  const diffHours = Math.floor(diffMs / 3600000)
  const diffDays = Math.floor(diffMs / 86400000)

  if (diffMins < 1) return 'just now'
  if (diffMins < 60) return `${diffMins}m ago`
  if (diffHours < 24) return `${diffHours}h ago`
  if (diffDays < 7) return `${diffDays}d ago`
  return formatDate(dateString)
}
</script>

<template>
  <div class="max-w-4xl">
    <div class="flex items-center justify-between mb-6">
      <h2 class="text-xl font-bold text-gray-900">Version History</h2>
      <span class="text-sm text-gray-500">{{ history.length }} versions</span>
    </div>

    <div v-if="store.isLoading && history.length === 0" class="text-center py-12">
      <div class="animate-spin h-8 w-8 border-4 border-primary-500 border-t-transparent rounded-full mx-auto"></div>
      <p class="mt-4 text-gray-500">Loading history...</p>
    </div>

    <div v-else-if="history.length === 0" class="text-center py-12 text-gray-500">
      <div class="text-4xl mb-4">📜</div>
      <p>No version history available yet.</p>
    </div>

    <div v-else class="space-y-3">
      <div
        v-for="entry in history"
        :key="entry.id"
        class="bg-white rounded-lg shadow-sm border border-gray-200 overflow-hidden"
      >
        <!-- Version Header -->
        <div class="flex items-center justify-between px-4 py-3">
          <button
            @click="toggleExpand(entry.version)"
            class="flex items-center gap-3 hover:text-primary-600"
          >
            <span
              :class="[
                'transform transition-transform',
                expandedVersion === entry.version ? 'rotate-90' : ''
              ]"
            >
              ▶
            </span>
            <span class="font-medium">Version {{ entry.version }}</span>
            <span class="text-sm text-gray-500">{{ getRelativeTime(entry.created_at) }}</span>
          </button>

          <div class="flex items-center gap-4">
            <span class="text-sm text-gray-500">priority: {{ entry.priority }}</span>
            <button
              v-if="entry.version !== history[0]?.version"
              @click="openRollbackModal(entry.version)"
              class="px-3 py-1 text-sm text-orange-600 hover:text-orange-700 hover:bg-orange-50 rounded transition-colors"
            >
              Rollback
            </button>
          </div>
        </div>

        <!-- Change Reason -->
        <div v-if="entry.change_reason" class="px-4 pb-2 -mt-1">
          <span class="text-sm text-gray-600">
            <span class="font-medium">Reason:</span> {{ entry.change_reason }}
          </span>
          <span v-if="entry.changed_by" class="text-sm text-gray-400 ml-2">
            by {{ entry.changed_by }}
          </span>
        </div>

        <!-- Expanded Content -->
        <div v-if="expandedVersion === entry.version" class="border-t border-gray-100 p-4 bg-gray-50">
          <div class="mb-2 text-sm text-gray-500">
            Created: {{ formatDate(entry.created_at) }}
          </div>

          <div class="grid grid-cols-2 gap-4 mb-4">
            <div>
              <h4 class="text-sm font-medium text-gray-700 mb-2">Synonyms</h4>
              <div class="bg-white p-3 rounded-lg border border-gray-200">
                <div v-if="entry.synonyms.length > 0" class="flex flex-wrap gap-1">
                  <span
                    v-for="synonym in entry.synonyms"
                    :key="synonym"
                    class="px-2 py-0.5 bg-blue-50 text-blue-700 rounded text-sm"
                  >
                    {{ synonym }}
                  </span>
                </div>
                <span v-else class="text-gray-400 text-sm italic">No synonyms</span>
              </div>
            </div>

            <div>
              <h4 class="text-sm font-medium text-gray-700 mb-2">Mapped Tables</h4>
              <div class="bg-white p-3 rounded-lg border border-gray-200">
                <div v-if="entry.mapped_tables.length > 0" class="flex flex-wrap gap-1">
                  <span
                    v-for="table in entry.mapped_tables"
                    :key="table"
                    class="px-2 py-0.5 bg-green-50 text-green-700 rounded font-mono text-sm"
                  >
                    {{ table }}
                  </span>
                </div>
                <span v-else class="text-gray-400 text-sm italic">No tables</span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- Rollback Modal -->
    <div
      v-if="showRollbackModal"
      class="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50"
      @click.self="showRollbackModal = false"
    >
      <div class="bg-white rounded-lg shadow-xl p-6 w-full max-w-md">
        <h3 class="text-lg font-bold mb-4">Rollback to Version {{ selectedVersion }}</h3>
        <p class="text-gray-600 mb-4">
          This will create a new version with the configuration from version {{ selectedVersion }}.
          The current version will be preserved in history.
        </p>

        <div class="mb-4">
          <label class="block text-sm font-medium text-gray-700 mb-2">Rollback Reason</label>
          <input
            v-model="rollbackReason"
            type="text"
            placeholder="Why are you rolling back? (optional)"
            class="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
          />
        </div>

        <div class="flex justify-end gap-3">
          <button
            @click="showRollbackModal = false"
            class="px-4 py-2 text-gray-600 hover:text-gray-800 border border-gray-300 rounded-lg hover:bg-gray-50"
          >
            Cancel
          </button>
          <button
            @click="confirmRollback"
            :disabled="store.isSaving"
            class="px-4 py-2 bg-orange-600 text-white rounded-lg hover:bg-orange-700 disabled:opacity-50"
          >
            <span v-if="store.isSaving" class="animate-spin mr-2">...</span>
            Confirm Rollback
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
