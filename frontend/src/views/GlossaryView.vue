<script setup lang="ts">
import { ref, onMounted, computed, watch } from 'vue'
import { useTargetsStore } from '@/stores/targets'

const targetsStore = useTargetsStore()

interface GlossaryEntry {
  id: string
  target_id: string | null
  term: string
  full_name: string | null
  definition: string
  category: string | null
  formula: string | null
  related_tables: string[]
  related_columns: string[]
  examples: string[]
  keywords: string[]
  is_active: boolean
  created_at: string | null
  updated_at: string | null
}

const entries = ref<GlossaryEntry[]>([])
const loading = ref(true)
const error = ref<string | null>(null)
const searchTerm = ref('')
const categoryFilter = ref('')
const showModal = ref(false)
const isEditing = ref(false)
const editingEntry = ref<GlossaryEntry | null>(null)
const rebuildingEmbeddings = ref(false)

const categories = ['metric', 'concept', 'abbreviation', 'rule', 'formula']

const formData = ref({
  term: '',
  full_name: '',
  definition: '',
  category: '',
  formula: '',
  related_tables: '',
  related_columns: '',
  examples: '',
  keywords: '',
})

const filteredEntries = computed(() => {
  let result = entries.value
  if (searchTerm.value) {
    const search = searchTerm.value.toLowerCase()
    result = result.filter(e =>
      e.term.toLowerCase().includes(search) ||
      (e.full_name?.toLowerCase() || '').includes(search) ||
      e.definition.toLowerCase().includes(search)
    )
  }
  if (categoryFilter.value) {
    result = result.filter(e => e.category === categoryFilter.value)
  }
  return result
})

const fetchEntries = async () => {
  loading.value = true
  error.value = null
  try {
    const params = new URLSearchParams()
    const targetId = targetsStore.getCurrentTargetId()
    if (targetId) {
      params.append('target_id', targetId)
    }
    const response = await fetch(`/api/domain-knowledge/glossary?${params}`)
    if (!response.ok) throw new Error('Failed to fetch glossary')
    const data = await response.json()
    entries.value = data.items
  } catch (err) {
    console.error('Failed to fetch glossary:', err)
    error.value = err instanceof Error ? err.message : 'Failed to load glossary'
  } finally {
    loading.value = false
  }
}

watch(() => targetsStore.currentTarget, fetchEntries)

const openCreateModal = () => {
  isEditing.value = false
  editingEntry.value = null
  formData.value = {
    term: '',
    full_name: '',
    definition: '',
    category: '',
    formula: '',
    related_tables: '',
    related_columns: '',
    examples: '',
    keywords: '',
  }
  showModal.value = true
}

const openEditModal = (entry: GlossaryEntry) => {
  isEditing.value = true
  editingEntry.value = entry
  formData.value = {
    term: entry.term,
    full_name: entry.full_name || '',
    definition: entry.definition,
    category: entry.category || '',
    formula: entry.formula || '',
    related_tables: entry.related_tables.join(', '),
    related_columns: entry.related_columns.join(', '),
    examples: entry.examples.join('\n'),
    keywords: entry.keywords.join(', '),
  }
  showModal.value = true
}

const closeModal = () => {
  showModal.value = false
  editingEntry.value = null
}

const saveEntry = async () => {
  try {
    const targetId = targetsStore.getCurrentTargetId()
    const payload = {
      term: formData.value.term,
      full_name: formData.value.full_name || null,
      definition: formData.value.definition,
      category: formData.value.category || null,
      formula: formData.value.formula || null,
      related_tables: formData.value.related_tables ? formData.value.related_tables.split(',').map(s => s.trim()).filter(Boolean) : [],
      related_columns: formData.value.related_columns ? formData.value.related_columns.split(',').map(s => s.trim()).filter(Boolean) : [],
      examples: formData.value.examples ? formData.value.examples.split('\n').map(s => s.trim()).filter(Boolean) : [],
      keywords: formData.value.keywords ? formData.value.keywords.split(',').map(s => s.trim()).filter(Boolean) : [],
    }

    let url = `/api/domain-knowledge/glossary`
    let method = 'POST'

    if (isEditing.value && editingEntry.value) {
      url = `/api/domain-knowledge/glossary/${editingEntry.value.id}`
      method = 'PUT'
    } else {
      url += targetId ? `?target_id=${targetId}` : ''
    }

    const response = await fetch(url, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })

    if (!response.ok) {
      const err = await response.json()
      throw new Error(err.detail || 'Failed to save entry')
    }

    closeModal()
    await fetchEntries()
  } catch (err) {
    console.error('Failed to save entry:', err)
    alert(err instanceof Error ? err.message : 'Failed to save entry')
  }
}

const deleteEntry = async (entry: GlossaryEntry) => {
  if (!confirm(`Delete term "${entry.term}"?`)) return

  try {
    const response = await fetch(`/api/domain-knowledge/glossary/${entry.id}`, {
      method: 'DELETE',
    })

    if (!response.ok) throw new Error('Failed to delete entry')
    await fetchEntries()
  } catch (err) {
    console.error('Failed to delete entry:', err)
    alert('Failed to delete entry')
  }
}

onMounted(fetchEntries)

const rebuildEmbeddings = async () => {
  if (!confirm('Rebuild all glossary embeddings? This may take a while.')) return

  rebuildingEmbeddings.value = true
  try {
    const params = new URLSearchParams()
    const targetId = targetsStore.getCurrentTargetId()
    if (targetId) {
      params.append('target_id', targetId)
    }

    const response = await fetch(`/api/domain-knowledge/glossary/embeddings/rebuild?${params}`, {
      method: 'POST',
    })

    if (!response.ok) throw new Error('Failed to rebuild embeddings')
    const data = await response.json()
    alert(`Successfully rebuilt ${data.count} embeddings`)
  } catch (err) {
    console.error('Failed to rebuild embeddings:', err)
    alert(err instanceof Error ? err.message : 'Failed to rebuild embeddings')
  } finally {
    rebuildingEmbeddings.value = false
  }
}

const getCategoryColor = (category: string | null) => {
  switch (category) {
    case 'metric': return 'bg-blue-100 text-blue-800'
    case 'concept': return 'bg-green-100 text-green-800'
    case 'abbreviation': return 'bg-purple-100 text-purple-800'
    case 'rule': return 'bg-yellow-100 text-yellow-800'
    case 'formula': return 'bg-orange-100 text-orange-800'
    default: return 'bg-gray-100 text-gray-800'
  }
}
</script>

<template>
  <div class="glossary-view">
    <div class="flex justify-between items-center mb-6">
      <h1 class="text-2xl font-bold text-gray-900">Domain Glossary</h1>
      <div class="flex items-center gap-2">
        <button
          @click="rebuildEmbeddings"
          :disabled="rebuildingEmbeddings"
          class="px-3 py-2 text-sm bg-purple-100 text-purple-700 rounded-lg hover:bg-purple-200 transition-colors disabled:opacity-50"
          title="Rebuild vector embeddings for semantic search"
        >
          {{ rebuildingEmbeddings ? 'Rebuilding...' : 'Rebuild Embeddings' }}
        </button>
        <button
          @click="fetchEntries"
          class="px-4 py-2 text-sm bg-gray-100 text-gray-700 rounded-lg hover:bg-gray-200 transition-colors"
        >
          Refresh
        </button>
        <button
          @click="openCreateModal"
          class="px-4 py-2 text-sm bg-primary-600 text-white rounded-lg hover:bg-primary-700 transition-colors"
        >
          + Add Term
        </button>
      </div>
    </div>

    <!-- Filters -->
    <div class="flex items-center gap-4 mb-4">
      <input
        v-model="searchTerm"
        type="text"
        placeholder="Search terms..."
        class="px-3 py-2 border border-gray-300 rounded-lg text-sm flex-1 max-w-xs"
      />
      <select
        v-model="categoryFilter"
        class="px-3 py-2 border border-gray-300 rounded-lg text-sm"
      >
        <option value="">All Categories</option>
        <option v-for="cat in categories" :key="cat" :value="cat">
          {{ cat }}
        </option>
      </select>
    </div>

    <!-- Loading State -->
    <div v-if="loading" class="text-center py-12">
      <div class="animate-spin h-8 w-8 border-4 border-primary-500 border-t-transparent rounded-full mx-auto"></div>
      <p class="mt-4 text-gray-500">Loading glossary...</p>
    </div>

    <!-- Error State -->
    <div v-else-if="error" class="bg-red-50 text-red-600 p-4 rounded-lg">
      {{ error }}
    </div>

    <!-- Empty State -->
    <div v-else-if="entries.length === 0" class="text-center py-12 text-gray-500">
      <div class="text-4xl mb-4">📚</div>
      <p>No glossary entries yet. Add your first term!</p>
    </div>

    <!-- Entries List -->
    <div v-else class="space-y-4">
      <div
        v-for="entry in filteredEntries"
        :key="entry.id"
        class="bg-white rounded-lg shadow p-4 hover:shadow-md transition-shadow border border-gray-100"
      >
        <div class="flex justify-between items-start mb-2">
          <div class="flex items-center gap-2">
            <h3 class="text-lg font-semibold text-gray-900">{{ entry.term }}</h3>
            <span
              v-if="entry.category"
              :class="['text-xs px-2 py-0.5 rounded', getCategoryColor(entry.category)]"
            >
              {{ entry.category }}
            </span>
          </div>
          <div class="flex items-center gap-2">
            <button
              @click="openEditModal(entry)"
              class="text-sm text-primary-600 hover:text-primary-700"
            >
              Edit
            </button>
            <button
              @click="deleteEntry(entry)"
              class="text-sm text-red-600 hover:text-red-700"
            >
              Delete
            </button>
          </div>
        </div>

        <p v-if="entry.full_name" class="text-sm text-gray-500 mb-2">
          {{ entry.full_name }}
        </p>

        <p class="text-gray-700 mb-3">{{ entry.definition }}</p>

        <div v-if="entry.formula" class="bg-gray-50 p-2 rounded text-sm font-mono mb-3">
          {{ entry.formula }}
        </div>

        <div class="flex flex-wrap gap-2 text-xs">
          <span
            v-for="kw in entry.keywords"
            :key="kw"
            class="bg-gray-100 text-gray-600 px-2 py-0.5 rounded"
          >
            {{ kw }}
          </span>
        </div>

        <div v-if="entry.related_tables.length > 0" class="mt-2 text-xs text-gray-500">
          Related tables: {{ entry.related_tables.join(', ') }}
        </div>
      </div>
    </div>

    <!-- Modal -->
    <div
      v-if="showModal"
      class="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50"
      @click.self="closeModal"
    >
      <div class="bg-white rounded-lg shadow-xl p-6 w-full max-w-2xl max-h-[90vh] overflow-y-auto">
        <h2 class="text-xl font-bold mb-4">
          {{ isEditing ? 'Edit Term' : 'Add New Term' }}
        </h2>

        <div class="space-y-4">
          <div class="grid grid-cols-2 gap-4">
            <div>
              <label class="block text-sm font-medium text-gray-700 mb-1">Term *</label>
              <input
                v-model="formData.term"
                type="text"
                class="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm"
                placeholder="e.g., RTF"
              />
            </div>
            <div>
              <label class="block text-sm font-medium text-gray-700 mb-1">Full Name</label>
              <input
                v-model="formData.full_name"
                type="text"
                class="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm"
                placeholder="e.g., Return To Forecast"
              />
            </div>
          </div>

          <div>
            <label class="block text-sm font-medium text-gray-700 mb-1">Definition *</label>
            <textarea
              v-model="formData.definition"
              class="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm"
              rows="3"
              placeholder="Describe what this term means..."
            ></textarea>
          </div>

          <div class="grid grid-cols-2 gap-4">
            <div>
              <label class="block text-sm font-medium text-gray-700 mb-1">Category</label>
              <select
                v-model="formData.category"
                class="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm"
              >
                <option value="">Select category</option>
                <option v-for="cat in categories" :key="cat" :value="cat">
                  {{ cat }}
                </option>
              </select>
            </div>
            <div>
              <label class="block text-sm font-medium text-gray-700 mb-1">Formula</label>
              <input
                v-model="formData.formula"
                type="text"
                class="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm font-mono"
                placeholder="e.g., SUM(qty) / COUNT(*) * 100"
              />
            </div>
          </div>

          <div class="grid grid-cols-2 gap-4">
            <div>
              <label class="block text-sm font-medium text-gray-700 mb-1">Related Tables</label>
              <input
                v-model="formData.related_tables"
                type="text"
                class="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm"
                placeholder="Comma-separated: rpt_psi, rpt_demand"
              />
            </div>
            <div>
              <label class="block text-sm font-medium text-gray-700 mb-1">Related Columns</label>
              <input
                v-model="formData.related_columns"
                type="text"
                class="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm"
                placeholder="Comma-separated: qty, amount"
              />
            </div>
          </div>

          <div>
            <label class="block text-sm font-medium text-gray-700 mb-1">Keywords</label>
            <input
              v-model="formData.keywords"
              type="text"
              class="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm"
              placeholder="Comma-separated search keywords"
            />
          </div>

          <div>
            <label class="block text-sm font-medium text-gray-700 mb-1">Examples</label>
            <textarea
              v-model="formData.examples"
              class="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm"
              rows="2"
              placeholder="One example per line"
            ></textarea>
          </div>
        </div>

        <div class="flex justify-end gap-3 mt-6">
          <button
            @click="closeModal"
            class="px-4 py-2 text-sm text-gray-600 hover:text-gray-800"
          >
            Cancel
          </button>
          <button
            @click="saveEntry"
            class="px-4 py-2 text-sm bg-primary-600 text-white rounded-lg hover:bg-primary-700"
          >
            {{ isEditing ? 'Save Changes' : 'Create' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.glossary-view {
  animation: fadeIn 0.3s ease-in-out;
}

@keyframes fadeIn {
  from { opacity: 0; }
  to { opacity: 1; }
}
</style>
