<script setup lang="ts">
import { ref, onMounted, computed, watch } from 'vue'
import { useTargetsStore } from '@/stores/targets'

const targetsStore = useTargetsStore()

interface ColumnValueCode {
  id: string
  target_id: string | null
  table_name: string
  column_name: string
  code_value: string
  display_name: string | null
  description: string | null
  sort_order: number
  is_active: boolean
  created_at: string | null
  updated_at: string | null
}

interface DistinctColumn {
  table_name: string
  column_name: string
}

interface AutoExtractSuggestion {
  code_value: string
  display_name: string | null
  description: string | null
  sample_count: number
  sort_order: number
}

const codes = ref<ColumnValueCode[]>([])
const distinctColumns = ref<DistinctColumn[]>([])
const loading = ref(true)
const error = ref<string | null>(null)
const tableFilter = ref('')
const columnFilter = ref('')
const showModal = ref(false)
const isEditing = ref(false)
const editingCode = ref<ColumnValueCode | null>(null)
const showBulkModal = ref(false)
const showAutoExtractModal = ref(false)
const autoExtractLoading = ref(false)
const autoExtractSuggestions = ref<AutoExtractSuggestion[]>([])

const autoExtractFormData = ref({
  table_name: '',
  column_name: '',
})

const formData = ref({
  table_name: '',
  column_name: '',
  code_value: '',
  display_name: '',
  description: '',
  sort_order: 0,
})

const bulkFormData = ref({
  table_name: '',
  column_name: '',
  codesText: '',
})

const filteredCodes = computed(() => {
  let result = codes.value
  if (tableFilter.value) {
    result = result.filter(c => c.table_name === tableFilter.value)
  }
  if (columnFilter.value) {
    result = result.filter(c => c.column_name === columnFilter.value)
  }
  return result
})

const groupedCodes = computed(() => {
  const groups: Record<string, Record<string, ColumnValueCode[]>> = {}
  for (const code of filteredCodes.value) {
    if (!groups[code.table_name]) {
      groups[code.table_name] = {}
    }
    if (!groups[code.table_name][code.column_name]) {
      groups[code.table_name][code.column_name] = []
    }
    groups[code.table_name][code.column_name].push(code)
  }
  return groups
})

const uniqueTables = computed(() => {
  return [...new Set(codes.value.map(c => c.table_name))].sort()
})

const uniqueColumns = computed(() => {
  let result = codes.value
  if (tableFilter.value) {
    result = result.filter(c => c.table_name === tableFilter.value)
  }
  return [...new Set(result.map(c => c.column_name))].sort()
})

const fetchCodes = async () => {
  loading.value = true
  error.value = null
  try {
    const params = new URLSearchParams()
    const targetId = targetsStore.getCurrentTargetId()
    if (targetId) {
      params.append('target_id', targetId)
    }
    const response = await fetch(`/api/domain-knowledge/column-codes?${params}`)
    if (!response.ok) throw new Error('Failed to fetch column codes')
    const data = await response.json()
    codes.value = data.items

    // Fetch distinct columns
    const distinctResponse = await fetch(`/api/domain-knowledge/column-codes/distinct-columns?${params}`)
    if (distinctResponse.ok) {
      distinctColumns.value = await distinctResponse.json()
    }
  } catch (err) {
    console.error('Failed to fetch column codes:', err)
    error.value = err instanceof Error ? err.message : 'Failed to load column codes'
  } finally {
    loading.value = false
  }
}

watch(() => targetsStore.currentTarget, fetchCodes)

const openCreateModal = () => {
  isEditing.value = false
  editingCode.value = null
  formData.value = {
    table_name: tableFilter.value || '',
    column_name: columnFilter.value || '',
    code_value: '',
    display_name: '',
    description: '',
    sort_order: 0,
  }
  showModal.value = true
}

const openEditModal = (code: ColumnValueCode) => {
  isEditing.value = true
  editingCode.value = code
  formData.value = {
    table_name: code.table_name,
    column_name: code.column_name,
    code_value: code.code_value,
    display_name: code.display_name || '',
    description: code.description || '',
    sort_order: code.sort_order,
  }
  showModal.value = true
}

const closeModal = () => {
  showModal.value = false
  editingCode.value = null
}

const saveCode = async () => {
  try {
    const targetId = targetsStore.getCurrentTargetId()
    const payload = {
      table_name: formData.value.table_name,
      column_name: formData.value.column_name,
      code_value: formData.value.code_value,
      display_name: formData.value.display_name || null,
      description: formData.value.description || null,
      sort_order: formData.value.sort_order,
    }

    let url = `/api/domain-knowledge/column-codes`
    let method = 'POST'

    if (isEditing.value && editingCode.value) {
      url = `/api/domain-knowledge/column-codes/${editingCode.value.id}`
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
      throw new Error(err.detail || 'Failed to save code')
    }

    closeModal()
    await fetchCodes()
  } catch (err) {
    console.error('Failed to save code:', err)
    alert(err instanceof Error ? err.message : 'Failed to save code')
  }
}

const deleteCode = async (code: ColumnValueCode) => {
  if (!confirm(`Delete code "${code.code_value}"?`)) return

  try {
    const response = await fetch(`/api/domain-knowledge/column-codes/${code.id}`, {
      method: 'DELETE',
    })

    if (!response.ok) throw new Error('Failed to delete code')
    await fetchCodes()
  } catch (err) {
    console.error('Failed to delete code:', err)
    alert('Failed to delete code')
  }
}

const openBulkModal = () => {
  bulkFormData.value = {
    table_name: tableFilter.value || '',
    column_name: columnFilter.value || '',
    codesText: '',
  }
  showBulkModal.value = true
}

const closeBulkModal = () => {
  showBulkModal.value = false
}

const saveBulkCodes = async () => {
  try {
    const targetId = targetsStore.getCurrentTargetId()
    const lines = bulkFormData.value.codesText.split('\n').filter(l => l.trim())
    const parsedCodes = lines.map((line, idx) => {
      const parts = line.split('|').map(p => p.trim())
      return {
        code_value: parts[0] || '',
        display_name: parts[1] || null,
        description: parts[2] || null,
        sort_order: idx,
      }
    }).filter(c => c.code_value)

    if (parsedCodes.length === 0) {
      alert('No valid codes found')
      return
    }

    const payload = {
      table_name: bulkFormData.value.table_name,
      column_name: bulkFormData.value.column_name,
      codes: parsedCodes,
    }

    let url = `/api/domain-knowledge/column-codes/bulk`
    url += targetId ? `?target_id=${targetId}` : ''

    const response = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })

    if (!response.ok) {
      const err = await response.json()
      throw new Error(err.detail || 'Failed to create codes')
    }

    closeBulkModal()
    await fetchCodes()
  } catch (err) {
    console.error('Failed to create codes:', err)
    alert(err instanceof Error ? err.message : 'Failed to create codes')
  }
}

onMounted(fetchCodes)

// Auto-extract functions
const openAutoExtractModal = () => {
  autoExtractFormData.value = {
    table_name: tableFilter.value || '',
    column_name: '',
  }
  autoExtractSuggestions.value = []
  showAutoExtractModal.value = true
}

const closeAutoExtractModal = () => {
  showAutoExtractModal.value = false
  autoExtractSuggestions.value = []
}

const fetchAutoExtractSuggestions = async () => {
  const targetId = targetsStore.getCurrentTargetId()
  if (!targetId) {
    alert('Please select a target database first')
    return
  }

  if (!autoExtractFormData.value.table_name || !autoExtractFormData.value.column_name) {
    alert('Please enter table and column name')
    return
  }

  autoExtractLoading.value = true
  try {
    const params = new URLSearchParams({
      target_id: targetId,
    })

    const url = `/api/domain-knowledge/column-codes/auto-extract/${autoExtractFormData.value.table_name}/${autoExtractFormData.value.column_name}?${params}`
    const response = await fetch(url)

    if (!response.ok) {
      const err = await response.json()
      throw new Error(err.detail || 'Failed to extract codes')
    }

    const data = await response.json()
    autoExtractSuggestions.value = data.suggestions
  } catch (err) {
    console.error('Failed to auto-extract codes:', err)
    alert(err instanceof Error ? err.message : 'Failed to auto-extract codes')
  } finally {
    autoExtractLoading.value = false
  }
}

const saveAutoExtractedCodes = async () => {
  if (autoExtractSuggestions.value.length === 0) {
    alert('No codes to save')
    return
  }

  try {
    const targetId = targetsStore.getCurrentTargetId()

    // Convert suggestions to bulk format
    const codesToSave = autoExtractSuggestions.value.map((s, idx) => ({
      code_value: s.code_value,
      display_name: s.display_name,
      description: s.description,
      sort_order: idx,
    }))

    const payload = {
      table_name: autoExtractFormData.value.table_name,
      column_name: autoExtractFormData.value.column_name,
      codes: codesToSave,
    }

    let url = `/api/domain-knowledge/column-codes/bulk`
    url += targetId ? `?target_id=${targetId}` : ''

    const response = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })

    if (!response.ok) {
      const err = await response.json()
      throw new Error(err.detail || 'Failed to save codes')
    }

    closeAutoExtractModal()
    await fetchCodes()
  } catch (err) {
    console.error('Failed to save auto-extracted codes:', err)
    alert(err instanceof Error ? err.message : 'Failed to save codes')
  }
}

const updateSuggestionDisplayName = (index: number, value: string) => {
  autoExtractSuggestions.value[index].display_name = value || null
}

const updateSuggestionDescription = (index: number, value: string) => {
  autoExtractSuggestions.value[index].description = value || null
}

const removeSuggestion = (index: number) => {
  autoExtractSuggestions.value.splice(index, 1)
}
</script>

<template>
  <div class="column-codes-view">
    <div class="flex justify-between items-center mb-6">
      <h1 class="text-2xl font-bold text-gray-900">Column Value Codes</h1>
      <div class="flex items-center gap-2">
        <button
          @click="openAutoExtractModal"
          class="px-3 py-2 text-sm bg-purple-100 text-purple-700 rounded-lg hover:bg-purple-200 transition-colors"
          title="Auto-extract distinct values from database"
        >
          Auto Extract
        </button>
        <button
          @click="fetchCodes"
          class="px-4 py-2 text-sm bg-gray-100 text-gray-700 rounded-lg hover:bg-gray-200 transition-colors"
        >
          Refresh
        </button>
        <button
          @click="openBulkModal"
          class="px-4 py-2 text-sm bg-green-600 text-white rounded-lg hover:bg-green-700 transition-colors"
        >
          + Bulk Add
        </button>
        <button
          @click="openCreateModal"
          class="px-4 py-2 text-sm bg-primary-600 text-white rounded-lg hover:bg-primary-700 transition-colors"
        >
          + Add Code
        </button>
      </div>
    </div>

    <!-- Filters -->
    <div class="flex items-center gap-4 mb-4">
      <select
        v-model="tableFilter"
        class="px-3 py-2 border border-gray-300 rounded-lg text-sm"
      >
        <option value="">All Tables</option>
        <option v-for="table in uniqueTables" :key="table" :value="table">
          {{ table }}
        </option>
      </select>
      <select
        v-model="columnFilter"
        class="px-3 py-2 border border-gray-300 rounded-lg text-sm"
      >
        <option value="">All Columns</option>
        <option v-for="col in uniqueColumns" :key="col" :value="col">
          {{ col }}
        </option>
      </select>
    </div>

    <!-- Loading State -->
    <div v-if="loading" class="text-center py-12">
      <div class="animate-spin h-8 w-8 border-4 border-primary-500 border-t-transparent rounded-full mx-auto"></div>
      <p class="mt-4 text-gray-500">Loading column codes...</p>
    </div>

    <!-- Error State -->
    <div v-else-if="error" class="bg-red-50 text-red-600 p-4 rounded-lg">
      {{ error }}
    </div>

    <!-- Empty State -->
    <div v-else-if="codes.length === 0" class="text-center py-12 text-gray-500">
      <div class="text-4xl mb-4">📋</div>
      <p>No column codes defined yet. Add your first code!</p>
    </div>

    <!-- Grouped Codes List -->
    <div v-else class="space-y-6">
      <div
        v-for="(columns, tableName) in groupedCodes"
        :key="tableName"
        class="bg-white rounded-lg shadow border border-gray-100"
      >
        <div class="bg-gray-50 px-4 py-2 border-b border-gray-100 rounded-t-lg">
          <h2 class="text-lg font-semibold text-gray-800">{{ tableName }}</h2>
        </div>

        <div class="p-4 space-y-4">
          <div
            v-for="(codeList, columnName) in columns"
            :key="columnName"
            class="border-l-4 border-primary-400 pl-4"
          >
            <h3 class="text-md font-medium text-gray-700 mb-2">{{ columnName }}</h3>
            <div class="overflow-x-auto">
              <table class="min-w-full text-sm">
                <thead class="bg-gray-50">
                  <tr>
                    <th class="px-3 py-2 text-left text-xs font-medium text-gray-500 uppercase">Code</th>
                    <th class="px-3 py-2 text-left text-xs font-medium text-gray-500 uppercase">Display Name</th>
                    <th class="px-3 py-2 text-left text-xs font-medium text-gray-500 uppercase">Description</th>
                    <th class="px-3 py-2 text-left text-xs font-medium text-gray-500 uppercase">Actions</th>
                  </tr>
                </thead>
                <tbody class="divide-y divide-gray-100">
                  <tr v-for="code in codeList" :key="code.id" class="hover:bg-gray-50">
                    <td class="px-3 py-2 font-mono font-semibold text-primary-700">{{ code.code_value }}</td>
                    <td class="px-3 py-2">{{ code.display_name || '-' }}</td>
                    <td class="px-3 py-2 text-gray-600">{{ code.description || '-' }}</td>
                    <td class="px-3 py-2">
                      <button
                        @click="openEditModal(code)"
                        class="text-primary-600 hover:text-primary-700 mr-2"
                      >
                        Edit
                      </button>
                      <button
                        @click="deleteCode(code)"
                        class="text-red-600 hover:text-red-700"
                      >
                        Delete
                      </button>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- Single Code Modal -->
    <div
      v-if="showModal"
      class="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50"
      @click.self="closeModal"
    >
      <div class="bg-white rounded-lg shadow-xl p-6 w-full max-w-md">
        <h2 class="text-xl font-bold mb-4">
          {{ isEditing ? 'Edit Code' : 'Add New Code' }}
        </h2>

        <div class="space-y-4">
          <div>
            <label class="block text-sm font-medium text-gray-700 mb-1">Table Name *</label>
            <input
              v-model="formData.table_name"
              type="text"
              :disabled="isEditing"
              class="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm disabled:bg-gray-100"
              placeholder="e.g., rpt_psi"
            />
          </div>

          <div>
            <label class="block text-sm font-medium text-gray-700 mb-1">Column Name *</label>
            <input
              v-model="formData.column_name"
              type="text"
              :disabled="isEditing"
              class="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm disabled:bg-gray-100"
              placeholder="e.g., qty_category_id"
            />
          </div>

          <div>
            <label class="block text-sm font-medium text-gray-700 mb-1">Code Value *</label>
            <input
              v-model="formData.code_value"
              type="text"
              :disabled="isEditing"
              class="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm font-mono disabled:bg-gray-100"
              placeholder="e.g., P"
            />
          </div>

          <div>
            <label class="block text-sm font-medium text-gray-700 mb-1">Display Name</label>
            <input
              v-model="formData.display_name"
              type="text"
              class="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm"
              placeholder="e.g., Production"
            />
          </div>

          <div>
            <label class="block text-sm font-medium text-gray-700 mb-1">Description</label>
            <textarea
              v-model="formData.description"
              class="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm"
              rows="2"
              placeholder="Describe what this code means..."
            ></textarea>
          </div>

          <div>
            <label class="block text-sm font-medium text-gray-700 mb-1">Sort Order</label>
            <input
              v-model.number="formData.sort_order"
              type="number"
              class="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm"
            />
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
            @click="saveCode"
            class="px-4 py-2 text-sm bg-primary-600 text-white rounded-lg hover:bg-primary-700"
          >
            {{ isEditing ? 'Save Changes' : 'Create' }}
          </button>
        </div>
      </div>
    </div>

    <!-- Bulk Add Modal -->
    <div
      v-if="showBulkModal"
      class="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50"
      @click.self="closeBulkModal"
    >
      <div class="bg-white rounded-lg shadow-xl p-6 w-full max-w-lg">
        <h2 class="text-xl font-bold mb-4">Bulk Add Codes</h2>

        <div class="space-y-4">
          <div>
            <label class="block text-sm font-medium text-gray-700 mb-1">Table Name *</label>
            <input
              v-model="bulkFormData.table_name"
              type="text"
              class="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm"
              placeholder="e.g., rpt_psi"
            />
          </div>

          <div>
            <label class="block text-sm font-medium text-gray-700 mb-1">Column Name *</label>
            <input
              v-model="bulkFormData.column_name"
              type="text"
              class="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm"
              placeholder="e.g., qty_category_id"
            />
          </div>

          <div>
            <label class="block text-sm font-medium text-gray-700 mb-1">
              Codes (one per line, format: code|display_name|description)
            </label>
            <textarea
              v-model="bulkFormData.codesText"
              class="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm font-mono"
              rows="8"
              placeholder="P|Production|Amount produced
S|Sales|Amount sold
I|Inventory|Ending inventory"
            ></textarea>
          </div>
        </div>

        <div class="flex justify-end gap-3 mt-6">
          <button
            @click="closeBulkModal"
            class="px-4 py-2 text-sm text-gray-600 hover:text-gray-800"
          >
            Cancel
          </button>
          <button
            @click="saveBulkCodes"
            class="px-4 py-2 text-sm bg-green-600 text-white rounded-lg hover:bg-green-700"
          >
            Create All
          </button>
        </div>
      </div>
    </div>

    <!-- Auto Extract Modal -->
    <div
      v-if="showAutoExtractModal"
      class="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50"
      @click.self="closeAutoExtractModal"
    >
      <div class="bg-white rounded-lg shadow-xl p-6 w-full max-w-2xl max-h-[90vh] overflow-y-auto">
        <h2 class="text-xl font-bold mb-4">Auto Extract Column Codes</h2>
        <p class="text-sm text-gray-600 mb-4">
          Analyze a column in the target database to extract distinct values as potential codes.
        </p>

        <div class="space-y-4">
          <div class="grid grid-cols-2 gap-4">
            <div>
              <label class="block text-sm font-medium text-gray-700 mb-1">Table Name *</label>
              <input
                v-model="autoExtractFormData.table_name"
                type="text"
                class="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm"
                placeholder="e.g., rpt_psi"
              />
            </div>
            <div>
              <label class="block text-sm font-medium text-gray-700 mb-1">Column Name *</label>
              <input
                v-model="autoExtractFormData.column_name"
                type="text"
                class="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm"
                placeholder="e.g., qty_category_id"
              />
            </div>
          </div>

          <button
            @click="fetchAutoExtractSuggestions"
            :disabled="autoExtractLoading"
            class="px-4 py-2 text-sm bg-purple-600 text-white rounded-lg hover:bg-purple-700 disabled:opacity-50"
          >
            {{ autoExtractLoading ? 'Extracting...' : 'Extract Values' }}
          </button>

          <!-- Suggestions Table -->
          <div v-if="autoExtractSuggestions.length > 0" class="mt-4">
            <h3 class="text-md font-semibold mb-2">
              Found {{ autoExtractSuggestions.length }} distinct values
            </h3>
            <p class="text-xs text-gray-500 mb-2">
              Edit display names and descriptions, then save. Remove unwanted values.
            </p>
            <div class="overflow-x-auto border rounded-lg">
              <table class="min-w-full text-sm">
                <thead class="bg-gray-50">
                  <tr>
                    <th class="px-3 py-2 text-left text-xs font-medium text-gray-500 uppercase">Code</th>
                    <th class="px-3 py-2 text-left text-xs font-medium text-gray-500 uppercase">Count</th>
                    <th class="px-3 py-2 text-left text-xs font-medium text-gray-500 uppercase">Display Name</th>
                    <th class="px-3 py-2 text-left text-xs font-medium text-gray-500 uppercase">Description</th>
                    <th class="px-3 py-2 text-left text-xs font-medium text-gray-500 uppercase">Remove</th>
                  </tr>
                </thead>
                <tbody class="divide-y divide-gray-100">
                  <tr v-for="(suggestion, index) in autoExtractSuggestions" :key="index" class="hover:bg-gray-50">
                    <td class="px-3 py-2 font-mono font-semibold text-primary-700">{{ suggestion.code_value }}</td>
                    <td class="px-3 py-2 text-gray-500">{{ suggestion.sample_count }}</td>
                    <td class="px-3 py-2">
                      <input
                        :value="suggestion.display_name || ''"
                        @input="updateSuggestionDisplayName(index, ($event.target as HTMLInputElement).value)"
                        type="text"
                        class="w-full px-2 py-1 border border-gray-200 rounded text-sm"
                        placeholder="Display name"
                      />
                    </td>
                    <td class="px-3 py-2">
                      <input
                        :value="suggestion.description || ''"
                        @input="updateSuggestionDescription(index, ($event.target as HTMLInputElement).value)"
                        type="text"
                        class="w-full px-2 py-1 border border-gray-200 rounded text-sm"
                        placeholder="Description"
                      />
                    </td>
                    <td class="px-3 py-2">
                      <button
                        @click="removeSuggestion(index)"
                        class="text-red-600 hover:text-red-700"
                      >
                        Remove
                      </button>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>

        <div class="flex justify-end gap-3 mt-6">
          <button
            @click="closeAutoExtractModal"
            class="px-4 py-2 text-sm text-gray-600 hover:text-gray-800"
          >
            Cancel
          </button>
          <button
            v-if="autoExtractSuggestions.length > 0"
            @click="saveAutoExtractedCodes"
            class="px-4 py-2 text-sm bg-primary-600 text-white rounded-lg hover:bg-primary-700"
          >
            Save All Codes
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.column-codes-view {
  animation: fadeIn 0.3s ease-in-out;
}

@keyframes fadeIn {
  from { opacity: 0; }
  to { opacity: 1; }
}
</style>
