<script setup lang="ts">
import { ref, onMounted, watch } from 'vue'
import { useKeywordMappingsStore } from '@/stores/keywordMappings'
import { useTargetsStore } from '@/stores/targets'
import KeywordMappingEditor from '@/components/KeywordMappingEditor.vue'
import KeywordMappingHistory from '@/components/KeywordMappingHistory.vue'

const store = useKeywordMappingsStore()
const targetsStore = useTargetsStore()
const selectedKeyword = ref<string | null>(null)
const activeTab = ref<'editor' | 'history' | 'test'>('editor')
const showCreateModal = ref(false)

// Create form
const newMapping = ref({
  canonical_keyword: '',
  synonyms: '',
  mapped_tables: '',
  priority: 10,
  description: '',
})

onMounted(async () => {
  await store.fetchMappings()
})

// Watch for target changes and reload data
watch(() => targetsStore.currentTarget, async () => {
  selectedKeyword.value = null
  await store.fetchMappings()
})

const selectMapping = async (keyword: string) => {
  selectedKeyword.value = keyword
  await store.fetchMapping(keyword)
  activeTab.value = 'editor'
}

const handleMappingUpdated = async () => {
  if (selectedKeyword.value) {
    await store.fetchHistory(selectedKeyword.value)
  }
}

const handleCreateMapping = async () => {
  try {
    await store.createMapping({
      canonical_keyword: newMapping.value.canonical_keyword.trim(),
      synonyms: newMapping.value.synonyms.split(',').map(s => s.trim()).filter(s => s),
      mapped_tables: newMapping.value.mapped_tables.split(',').map(s => s.trim()).filter(s => s),
      priority: newMapping.value.priority,
      description: newMapping.value.description || undefined,
    })
    showCreateModal.value = false
    resetNewMapping()
  } catch (err) {
    // Error is handled by store
  }
}

const resetNewMapping = () => {
  newMapping.value = {
    canonical_keyword: '',
    synonyms: '',
    mapped_tables: '',
    priority: 10,
    description: '',
  }
}

const handleDelete = async (keyword: string) => {
  if (confirm(`Are you sure you want to delete "${keyword}"?`)) {
    await store.deleteMapping(keyword)
    if (selectedKeyword.value === keyword) {
      selectedKeyword.value = null
    }
  }
}
</script>

<template>
  <div class="flex h-full">
    <!-- Sidebar: Mapping List -->
    <div class="w-80 bg-white border-r border-gray-200 flex flex-col">
      <div class="p-4 border-b border-gray-200">
        <div class="flex items-center justify-between">
          <div>
            <h2 class="text-lg font-semibold text-gray-900">Keyword Mappings</h2>
            <p class="text-sm text-gray-500 mt-1">Manage search keywords</p>
          </div>
          <button
            @click="showCreateModal = true"
            class="p-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700"
            title="Add new mapping"
          >
            <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 4v16m8-8H4" />
            </svg>
          </button>
        </div>
      </div>

      <div v-if="store.isLoading && store.mappings.length === 0" class="flex-1 flex items-center justify-center">
        <div class="animate-spin h-6 w-6 border-2 border-primary-500 border-t-transparent rounded-full"></div>
      </div>

      <div v-else-if="store.mappings.length === 0" class="flex-1 flex items-center justify-center text-gray-500">
        <div class="text-center p-4">
          <p class="mb-2">No keyword mappings yet</p>
          <button
            @click="showCreateModal = true"
            class="text-primary-600 hover:text-primary-700 font-medium"
          >
            Create your first mapping
          </button>
        </div>
      </div>

      <div v-else class="flex-1 overflow-y-auto">
        <div
          v-for="mapping in store.sortedMappings"
          :key="mapping.canonical_keyword"
          @click="selectMapping(mapping.canonical_keyword)"
          :class="[
            'px-4 py-3 border-b border-gray-100 hover:bg-gray-50 transition-colors cursor-pointer',
            selectedKeyword === mapping.canonical_keyword ? 'bg-primary-50 border-l-4 border-l-primary-500' : ''
          ]"
        >
          <div class="flex items-center justify-between">
            <div class="font-medium text-gray-900">{{ mapping.canonical_keyword }}</div>
            <span class="text-xs bg-gray-100 px-2 py-0.5 rounded">P{{ mapping.priority }}</span>
          </div>
          <div class="text-sm text-gray-500 mt-1">
            <span v-if="mapping.synonyms.length > 0">
              {{ mapping.synonyms.slice(0, 2).join(', ') }}
              <span v-if="mapping.synonyms.length > 2">+{{ mapping.synonyms.length - 2 }}</span>
            </span>
            <span v-else class="italic">No synonyms</span>
          </div>
          <div class="text-xs text-gray-400 mt-1">
            {{ mapping.mapped_tables.length }} table(s) | v{{ mapping.current_version }}
          </div>
        </div>
      </div>
    </div>

    <!-- Main Content -->
    <div class="flex-1 flex flex-col bg-gray-50">
      <div v-if="!selectedKeyword" class="flex-1 flex items-center justify-center text-gray-500">
        <div class="text-center">
          <div class="text-5xl mb-4">🔍</div>
          <p>Select a keyword mapping to view and edit</p>
        </div>
      </div>

      <template v-else>
        <!-- Tabs -->
        <div class="bg-white border-b border-gray-200 px-6">
          <nav class="flex gap-6">
            <button
              @click="activeTab = 'editor'"
              :class="[
                'py-4 px-1 border-b-2 font-medium text-sm transition-colors',
                activeTab === 'editor'
                  ? 'border-primary-500 text-primary-600'
                  : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300'
              ]"
            >
              Editor
            </button>
            <button
              @click="activeTab = 'history'; store.fetchHistory(selectedKeyword!)"
              :class="[
                'py-4 px-1 border-b-2 font-medium text-sm transition-colors',
                activeTab === 'history'
                  ? 'border-primary-500 text-primary-600'
                  : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300'
              ]"
            >
              History
            </button>
          </nav>
        </div>

        <!-- Tab Content -->
        <div class="flex-1 overflow-y-auto p-6">
          <KeywordMappingEditor
            v-if="activeTab === 'editor' && store.currentMapping"
            :mapping="store.currentMapping"
            @updated="handleMappingUpdated"
            @delete="handleDelete"
          />
          <KeywordMappingHistory
            v-if="activeTab === 'history' && selectedKeyword"
            :canonical-keyword="selectedKeyword"
            :history="store.currentHistory"
            @rollback="handleMappingUpdated"
          />
        </div>
      </template>
    </div>

    <!-- Create Modal -->
    <div
      v-if="showCreateModal"
      class="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50"
      @click.self="showCreateModal = false"
    >
      <div class="bg-white rounded-lg shadow-xl w-full max-w-lg mx-4">
        <div class="px-6 py-4 border-b border-gray-200">
          <h3 class="text-lg font-semibold text-gray-900">Create Keyword Mapping</h3>
        </div>

        <div class="p-6 space-y-4">
          <div>
            <label class="block text-sm font-medium text-gray-700 mb-1">Canonical Keyword *</label>
            <input
              v-model="newMapping.canonical_keyword"
              type="text"
              placeholder="e.g., 투입공수"
              class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
            />
          </div>

          <div>
            <label class="block text-sm font-medium text-gray-700 mb-1">Synonyms (comma-separated)</label>
            <input
              v-model="newMapping.synonyms"
              type="text"
              placeholder="e.g., 작업시수, 공수, 투입시간"
              class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
            />
          </div>

          <div>
            <label class="block text-sm font-medium text-gray-700 mb-1">Mapped Tables * (comma-separated)</label>
            <input
              v-model="newMapping.mapped_tables"
              type="text"
              placeholder="e.g., project_resources, work_entries"
              class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
            />
          </div>

          <div>
            <label class="block text-sm font-medium text-gray-700 mb-1">Priority (1-100)</label>
            <input
              v-model.number="newMapping.priority"
              type="number"
              min="1"
              max="100"
              class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
            />
          </div>

          <div>
            <label class="block text-sm font-medium text-gray-700 mb-1">Description</label>
            <input
              v-model="newMapping.description"
              type="text"
              placeholder="Brief description..."
              class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
            />
          </div>
        </div>

        <div v-if="store.error" class="px-6 py-2 bg-red-50 text-red-600 text-sm">
          {{ store.error }}
        </div>

        <div class="px-6 py-4 border-t border-gray-200 flex justify-end gap-3">
          <button
            @click="showCreateModal = false; resetNewMapping()"
            class="px-4 py-2 text-gray-600 hover:text-gray-800 border border-gray-300 rounded-lg hover:bg-gray-50"
          >
            Cancel
          </button>
          <button
            @click="handleCreateMapping"
            :disabled="store.isSaving || !newMapping.canonical_keyword || !newMapping.mapped_tables"
            class="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 disabled:cursor-not-allowed"
          >
            <span v-if="store.isSaving">Creating...</span>
            <span v-else>Create</span>
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
