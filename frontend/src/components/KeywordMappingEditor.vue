<script setup lang="ts">
import { ref, watch, computed } from 'vue'
import { useKeywordMappingsStore, type KeywordMapping } from '@/stores/keywordMappings'

const props = defineProps<{
  mapping: KeywordMapping
}>()

const emit = defineEmits<{
  updated: []
  delete: [keyword: string]
}>()

const store = useKeywordMappingsStore()

// Local editing state
const editedSynonyms = ref('')
const editedMappedTables = ref('')
const editedPriority = ref(10)
const editedDescription = ref('')
const changeReason = ref('')

// Test search
const testQuery = ref('')

// Track if there are unsaved changes
const hasChanges = computed(() => {
  const currentSynonyms = editedSynonyms.value.split(',').map(s => s.trim()).filter(s => s).join(',')
  const originalSynonyms = props.mapping.synonyms.join(',')
  const currentTables = editedMappedTables.value.split(',').map(s => s.trim()).filter(s => s).join(',')
  const originalTables = props.mapping.mapped_tables.join(',')

  return (
    currentSynonyms !== originalSynonyms ||
    currentTables !== originalTables ||
    editedPriority.value !== props.mapping.priority ||
    editedDescription.value !== (props.mapping.description || '')
  )
})

// Reset local state when mapping changes
watch(
  () => props.mapping,
  (newMapping) => {
    editedSynonyms.value = newMapping.synonyms.join(', ')
    editedMappedTables.value = newMapping.mapped_tables.join(', ')
    editedPriority.value = newMapping.priority
    editedDescription.value = newMapping.description || ''
    changeReason.value = ''
    store.clearSearchResults()
  },
  { immediate: true }
)

const handleSave = async () => {
  try {
    await store.updateMapping(props.mapping.canonical_keyword, {
      synonyms: editedSynonyms.value.split(',').map(s => s.trim()).filter(s => s),
      mapped_tables: editedMappedTables.value.split(',').map(s => s.trim()).filter(s => s),
      priority: editedPriority.value,
      description: editedDescription.value || undefined,
      change_reason: changeReason.value || undefined,
    })
    changeReason.value = ''
    emit('updated')
  } catch (err) {
    // Error is handled by store
  }
}

const handleReset = () => {
  editedSynonyms.value = props.mapping.synonyms.join(', ')
  editedMappedTables.value = props.mapping.mapped_tables.join(', ')
  editedPriority.value = props.mapping.priority
  editedDescription.value = props.mapping.description || ''
  changeReason.value = ''
}

const handleTestSearch = async () => {
  if (!testQuery.value.trim()) return
  await store.hybridSearch(testQuery.value)
}

const handleDelete = () => {
  emit('delete', props.mapping.canonical_keyword)
}
</script>

<template>
  <div class="max-w-4xl">
    <!-- Header -->
    <div class="flex items-center justify-between mb-6">
      <div>
        <h1 class="text-2xl font-bold text-gray-900">{{ mapping.canonical_keyword }}</h1>
        <p class="text-sm text-gray-500 mt-1">
          Priority: {{ mapping.priority }}
          <span class="mx-2">|</span>
          Version {{ mapping.current_version }}
          <span class="mx-2">|</span>
          {{ mapping.mapped_tables.length }} table(s)
        </p>
      </div>
      <div class="flex gap-2">
        <button
          @click="handleDelete"
          class="px-4 py-2 text-red-600 hover:text-red-800 border border-red-300 rounded-lg hover:bg-red-50"
        >
          Delete
        </button>
        <button
          v-if="hasChanges"
          @click="handleReset"
          class="px-4 py-2 text-gray-600 hover:text-gray-800 border border-gray-300 rounded-lg hover:bg-gray-50"
        >
          Reset
        </button>
        <button
          @click="handleSave"
          :disabled="store.isSaving || !hasChanges"
          :class="[
            'px-4 py-2 rounded-lg font-medium transition-colors',
            hasChanges
              ? 'bg-primary-600 text-white hover:bg-primary-700'
              : 'bg-gray-100 text-gray-400 cursor-not-allowed'
          ]"
        >
          <span v-if="store.isSaving" class="animate-spin mr-2">...</span>
          Save Changes
        </button>
      </div>
    </div>

    <!-- Error Alert -->
    <div v-if="store.error" class="mb-4 p-4 bg-red-50 border border-red-200 rounded-lg text-red-700">
      <button @click="store.clearError" class="float-right text-red-500 hover:text-red-700">x</button>
      {{ store.error }}
    </div>

    <!-- Description -->
    <div class="mb-6">
      <label class="block text-sm font-medium text-gray-700 mb-2">Description</label>
      <input
        v-model="editedDescription"
        type="text"
        placeholder="Brief description of this keyword mapping..."
        class="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
      />
    </div>

    <!-- Synonyms -->
    <div class="mb-6">
      <label class="block text-sm font-medium text-gray-700 mb-2">
        Synonyms
        <span class="text-gray-400 font-normal ml-2">(comma-separated)</span>
      </label>
      <textarea
        v-model="editedSynonyms"
        rows="3"
        placeholder="e.g., 작업시수, 공수, 투입시간, man-hour"
        class="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500 resize-y"
      ></textarea>
      <p class="text-xs text-gray-500 mt-1">
        When users search for these synonyms, the system will match this keyword mapping
      </p>
    </div>

    <!-- Mapped Tables -->
    <div class="mb-6">
      <label class="block text-sm font-medium text-gray-700 mb-2">
        Mapped Tables
        <span class="text-gray-400 font-normal ml-2">(comma-separated)</span>
      </label>
      <textarea
        v-model="editedMappedTables"
        rows="3"
        placeholder="e.g., project_resources, work_entries, time_tracking"
        class="w-full px-4 py-3 font-mono text-sm border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500 resize-y"
      ></textarea>
      <p class="text-xs text-gray-500 mt-1">
        These tables will be prioritized when this keyword is detected in the search query
      </p>
    </div>

    <!-- Priority -->
    <div class="mb-6">
      <label class="block text-sm font-medium text-gray-700 mb-2">
        Priority: {{ editedPriority }}
      </label>
      <input
        v-model.number="editedPriority"
        type="range"
        min="1"
        max="100"
        step="1"
        class="w-full h-2 bg-gray-200 rounded-lg appearance-none cursor-pointer"
      />
      <div class="flex justify-between text-xs text-gray-500 mt-1">
        <span>1 (Low)</span>
        <span>50 (Medium)</span>
        <span>100 (High)</span>
      </div>
    </div>

    <!-- Change Reason -->
    <div v-if="hasChanges" class="mb-6">
      <label class="block text-sm font-medium text-gray-700 mb-2">Change Reason (Optional)</label>
      <input
        v-model="changeReason"
        type="text"
        placeholder="Describe why you're making this change..."
        class="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
      />
    </div>

    <!-- Test Search -->
    <div class="border-t pt-6">
      <h3 class="font-medium text-gray-900 mb-4">Test Hybrid Search</h3>
      <div class="flex gap-2 mb-4">
        <input
          v-model="testQuery"
          type="text"
          placeholder="Enter a test query (e.g., 프로젝트 투입공수)"
          class="flex-1 px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
          @keyup.enter="handleTestSearch"
        />
        <button
          @click="handleTestSearch"
          :disabled="store.isSearching || !testQuery.trim()"
          class="px-4 py-2 bg-green-600 text-white rounded-lg hover:bg-green-700 disabled:opacity-50"
        >
          <span v-if="store.isSearching">Searching...</span>
          <span v-else>Test</span>
        </button>
      </div>

      <!-- Search Results -->
      <div v-if="store.searchResults.length > 0" class="bg-gray-50 rounded-lg p-4">
        <h4 class="text-sm font-medium text-gray-700 mb-3">Search Results</h4>
        <div class="space-y-2">
          <div
            v-for="(result, index) in store.searchResults"
            :key="result.table_name"
            class="flex items-center justify-between bg-white p-3 rounded border"
          >
            <div>
              <span class="font-mono text-sm font-medium">{{ result.table_name }}</span>
              <div class="text-xs text-gray-500 mt-1">
                <span v-if="result.matched_keywords.length > 0" class="text-green-600">
                  Keywords: {{ result.matched_keywords.join(', ') }}
                </span>
                <span v-else class="text-gray-400">No keyword match</span>
              </div>
            </div>
            <div class="text-right text-xs">
              <div class="font-medium">{{ (result.combined_score * 100).toFixed(1) }}%</div>
              <div class="text-gray-500">
                K: {{ (result.keyword_score * 100).toFixed(0) }}% |
                V: {{ (result.vector_score * 100).toFixed(0) }}%
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
