<script setup lang="ts">
import { ref, computed, watch, onMounted } from 'vue'
import { useSchemaDescriptionsStore, type SchemaDescription } from '@/stores/schemaDescriptions'

interface FKRelationship {
  id?: string
  source_table: string
  source_column: string
  target_table: string
  target_column: string
  display_column: string | null
  inference_method?: string
  confidence?: number
  is_verified?: boolean
  is_active?: boolean
  is_codes_reference?: boolean
}

const props = defineProps<{
  tableName: string
  columnName?: string | null
  existingDescription?: SchemaDescription | null
}>()

const emit = defineEmits<{
  close: []
  saved: [response: { success: boolean; vectorUpdated: boolean }]
}>()

const store = useSchemaDescriptionsStore()

// Description state
const description = ref('')
const keywords = ref<string[]>([])
const newKeyword = ref('')

// FK relationship state
const fkRelationship = ref<FKRelationship | null>(null)
const fkEnabled = ref(false)
const fkTargetTable = ref('')
const fkTargetColumn = ref('id')
const fkDisplayColumn = ref('')
const fkIsVerified = ref(false)
const fkLoading = ref(false)
const fkError = ref<string | null>(null)

// Available tables for autocomplete
const availableTables = ref<string[]>([])
const availableColumns = ref<string[]>([])
const showTableSuggestions = ref(false)
const showDisplayColumnSuggestions = ref(false)

const isTableLevel = computed(() => !props.columnName)
const targetLabel = computed(() => {
  if (isTableLevel.value) {
    return `Table: ${props.tableName}`
  }
  return `Column: ${props.tableName}.${props.columnName}`
})

// Check if this column could be a FK (ends with _id)
const isFKCandidate = computed(() => {
  if (isTableLevel.value || !props.columnName) return false
  return props.columnName.endsWith('_id') && props.columnName !== 'id'
})

// Infer target table from column name
const inferTargetTable = (columnName: string): string => {
  const baseName = columnName.replace(/_id$/, '')

  // Common patterns
  const mappings: Record<string, string> = {
    'customer': 'customers',
    'user': 'users',
    'project': 'projects',
    'resource': 'resources',
    'organization': 'organizations',
    'category': 'categories',
    'code': 'codes',
    'parent_org': 'organizations',
    'parent_project': 'projects',
    'parent_category': 'categories',
    'parent_code': 'codes',
    'sales_resource': 'resources',
    'sales_resource2': 'resources',
    'manager_resource': 'resources',
    'approver': 'resources',
    'requester': 'resources',
    'processor': 'resources',
    'winning_rate': 'codes',
    'revenue_type': 'codes',
    'revenue_dept': 'organizations',
    'position': 'codes',
    'role': 'codes',
    'grade': 'codes',
    'industry': 'codes',
    'leave_type': 'codes',
    'type': 'codes',
    'status': 'codes',
  }

  if (mappings[baseName]) {
    return mappings[baseName]
  }

  // Try pluralization
  if (baseName.endsWith('y')) {
    return baseName.slice(0, -1) + 'ies'
  }
  return baseName + 's'
}

// Infer display column from target table
const inferDisplayColumn = (targetTable: string): string => {
  const patterns: Record<string, string> = {
    'users': 'name',
    'resources': 'name',
    'organizations': 'org_name',
    'customers': 'customer_name',
    'projects': 'project_name',
    'codes': 'code_name',
    'categories': 'category_name',
    'estimates': 'estimate_number',
    'support_request_types': 'type_name',
    'approval_templates': 'name',
  }
  return patterns[targetTable] || 'name'
}

// Fetch available tables
const fetchTables = async () => {
  try {
    const response = await fetch('/api/schema/tables')
    if (response.ok) {
      const data = await response.json()
      availableTables.value = data.map((t: any) => t.name)
    }
  } catch (err) {
    console.error('Failed to fetch tables:', err)
  }
}

// Fetch columns for selected target table
const fetchTargetColumns = async (tableName: string) => {
  if (!tableName) {
    availableColumns.value = []
    return
  }
  try {
    const response = await fetch('/api/schema/tables')
    if (response.ok) {
      const data = await response.json()
      const table = data.find((t: any) => t.name === tableName)
      if (table) {
        availableColumns.value = table.columns.map((c: any) => c.name)
      }
    }
  } catch (err) {
    console.error('Failed to fetch columns:', err)
  }
}

// Fetch existing FK relationship
const fetchFKRelationship = async () => {
  if (!props.columnName || !isFKCandidate.value) return

  fkLoading.value = true
  fkError.value = null

  try {
    const response = await fetch(
      `/api/schema/fk-relationship/${encodeURIComponent(props.tableName)}/${encodeURIComponent(props.columnName)}`
    )

    if (response.ok) {
      const data = await response.json()
      if (data && !Array.isArray(data)) {
        // Single FK found
        fkRelationship.value = data
        fkEnabled.value = true
        fkTargetTable.value = data.target_table
        fkTargetColumn.value = data.target_column
        fkDisplayColumn.value = data.display_column || ''
        fkIsVerified.value = data.is_verified || false
        await fetchTargetColumns(data.target_table)
      } else {
        // No FK found, suggest defaults
        fkRelationship.value = null
        fkEnabled.value = false
        if (props.columnName) {
          fkTargetTable.value = inferTargetTable(props.columnName)
          fkDisplayColumn.value = inferDisplayColumn(fkTargetTable.value)
          await fetchTargetColumns(fkTargetTable.value)
        }
      }
    } else if (response.status === 404) {
      // No FK found
      fkRelationship.value = null
      fkEnabled.value = false
      if (props.columnName) {
        fkTargetTable.value = inferTargetTable(props.columnName)
        fkDisplayColumn.value = inferDisplayColumn(fkTargetTable.value)
        await fetchTargetColumns(fkTargetTable.value)
      }
    }
  } catch (err) {
    console.error('Failed to fetch FK relationship:', err)
    fkError.value = 'Failed to load FK relationship'
  } finally {
    fkLoading.value = false
  }
}

// Initialize from existing description
onMounted(async () => {
  if (props.existingDescription) {
    description.value = props.existingDescription.description
    keywords.value = [...(props.existingDescription.keywords || [])]
  }

  await fetchTables()

  if (isFKCandidate.value) {
    await fetchFKRelationship()
  }
})

watch(() => props.existingDescription, (newVal) => {
  if (newVal) {
    description.value = newVal.description
    keywords.value = [...(newVal.keywords || [])]
  } else {
    description.value = ''
    keywords.value = []
  }
})

watch(fkTargetTable, async (newVal) => {
  if (newVal) {
    await fetchTargetColumns(newVal)
    // Auto-infer display column when target table changes
    if (!fkDisplayColumn.value || fkDisplayColumn.value === inferDisplayColumn(fkTargetTable.value)) {
      fkDisplayColumn.value = inferDisplayColumn(newVal)
    }
  }
})

const addKeyword = () => {
  const kw = newKeyword.value.trim()
  if (kw && !keywords.value.includes(kw)) {
    keywords.value.push(kw)
    newKeyword.value = ''
  }
}

const removeKeyword = (index: number) => {
  keywords.value.splice(index, 1)
}

const handleKeydown = (event: KeyboardEvent) => {
  if (event.key === 'Enter') {
    event.preventDefault()
    addKeyword()
  }
}

const selectTable = (tableName: string) => {
  fkTargetTable.value = tableName
  showTableSuggestions.value = false
}

const selectDisplayColumn = (columnName: string) => {
  fkDisplayColumn.value = columnName
  showDisplayColumnSuggestions.value = false
}

const filteredTables = computed(() => {
  if (!fkTargetTable.value) return availableTables.value.slice(0, 10)
  const query = fkTargetTable.value.toLowerCase()
  return availableTables.value
    .filter(t => t.toLowerCase().includes(query))
    .slice(0, 10)
})

const filteredColumns = computed(() => {
  if (!fkDisplayColumn.value) return availableColumns.value.slice(0, 10)
  const query = fkDisplayColumn.value.toLowerCase()
  return availableColumns.value
    .filter(c => c.toLowerCase().includes(query))
    .slice(0, 10)
})

// Save FK relationship
const saveFKRelationship = async (): Promise<boolean> => {
  if (!fkEnabled.value || !props.columnName) return true

  if (!fkTargetTable.value.trim()) {
    fkError.value = 'Target table is required'
    return false
  }

  try {
    if (fkRelationship.value?.id) {
      // Update existing
      const response = await fetch(
        `/api/schema/fk-relationships/${encodeURIComponent(props.tableName)}/${encodeURIComponent(props.columnName)}`,
        {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            target_table: fkTargetTable.value,
            target_column: fkTargetColumn.value || 'id',
            display_column: fkDisplayColumn.value || null,
          }),
        }
      )
      if (!response.ok) {
        const err = await response.json()
        throw new Error(err.detail || 'Failed to update FK relationship')
      }

      // If verification changed, call verify endpoint
      if (fkIsVerified.value && !fkRelationship.value.is_verified) {
        await fetch(
          `/api/schema/fk-relationships/${encodeURIComponent(props.tableName)}/${encodeURIComponent(props.columnName)}/verify`,
          { method: 'POST' }
        )
      }
    } else {
      // Create new
      const response = await fetch('/api/schema/fk-relationships', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          source_table: props.tableName,
          source_column: props.columnName,
          target_table: fkTargetTable.value,
          target_column: fkTargetColumn.value || 'id',
          display_column: fkDisplayColumn.value || null,
        }),
      })
      if (!response.ok) {
        const err = await response.json()
        throw new Error(err.detail || 'Failed to create FK relationship')
      }
    }
    return true
  } catch (err) {
    fkError.value = err instanceof Error ? err.message : 'Failed to save FK relationship'
    return false
  }
}

// Delete FK relationship
const deleteFKRelationship = async () => {
  if (!fkRelationship.value?.id || !props.columnName) return

  if (!confirm('Delete this FK relationship?')) return

  try {
    const response = await fetch(
      `/api/schema/fk-relationships/${encodeURIComponent(props.tableName)}/${encodeURIComponent(props.columnName)}`,
      { method: 'DELETE' }
    )
    if (response.ok) {
      fkRelationship.value = null
      fkEnabled.value = false
      fkTargetTable.value = inferTargetTable(props.columnName)
      fkDisplayColumn.value = inferDisplayColumn(fkTargetTable.value)
    }
  } catch (err) {
    fkError.value = 'Failed to delete FK relationship'
  }
}

const handleSave = async () => {
  fkError.value = null

  // Save FK first if enabled
  if (isFKCandidate.value && fkEnabled.value) {
    const fkSaved = await saveFKRelationship()
    if (!fkSaved) return
  }

  // Then save description if provided
  if (description.value.trim()) {
    try {
      let result
      if (isTableLevel.value) {
        result = await store.saveTableDescription(
          props.tableName,
          description.value.trim(),
          keywords.value
        )
      } else {
        result = await store.saveColumnDescription(
          props.tableName,
          props.columnName!,
          description.value.trim(),
          keywords.value
        )
      }

      if (result) {
        emit('saved', {
          success: result.success,
          vectorUpdated: result.vector_updated,
        })
      }
    } catch (err) {
      console.error('Failed to save description:', err)
    }
  } else if (isFKCandidate.value && fkEnabled.value) {
    // Only FK was saved
    emit('saved', { success: true, vectorUpdated: false })
  }
}

const handleClose = () => {
  emit('close')
}
</script>

<template>
  <div class="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50">
    <div class="bg-white rounded-lg shadow-xl max-w-lg w-full mx-4 max-h-[90vh] overflow-y-auto">
      <!-- Header -->
      <div class="flex justify-between items-center px-6 py-4 border-b sticky top-0 bg-white z-10">
        <h2 class="text-lg font-semibold">Edit Column</h2>
        <button
          @click="handleClose"
          class="text-gray-400 hover:text-gray-600 text-xl"
        >
          &times;
        </button>
      </div>

      <!-- Content -->
      <div class="px-6 py-4 space-y-6">
        <!-- Target Info -->
        <div class="text-sm text-gray-600">
          <span class="font-medium">{{ targetLabel }}</span>
        </div>

        <!-- Description Section -->
        <div class="space-y-4">
          <h3 class="text-sm font-semibold text-gray-800 flex items-center gap-2">
            <span>&#128196;</span> Description
          </h3>

          <!-- Description -->
          <div>
            <label class="block text-sm font-medium text-gray-700 mb-1">
              Description
            </label>
            <textarea
              v-model="description"
              rows="3"
              class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-transparent resize-none"
              placeholder="Enter description for this schema element..."
            ></textarea>
          </div>

          <!-- Keywords -->
          <div>
            <label class="block text-sm font-medium text-gray-700 mb-1">
              Keywords (for search)
            </label>

            <!-- Keyword chips -->
            <div v-if="keywords.length" class="flex flex-wrap gap-2 mb-2">
              <span
                v-for="(keyword, index) in keywords"
                :key="index"
                class="inline-flex items-center px-3 py-1 bg-primary-100 text-primary-800 rounded-full text-sm"
              >
                {{ keyword }}
                <button
                  @click="removeKeyword(index)"
                  class="ml-2 text-primary-600 hover:text-primary-900"
                >
                  &times;
                </button>
              </span>
            </div>

            <!-- Add keyword input -->
            <div class="flex gap-2">
              <input
                v-model="newKeyword"
                type="text"
                @keydown="handleKeydown"
                class="flex-1 px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-transparent"
                placeholder="Add keyword and press Enter..."
              />
              <button
                @click="addKeyword"
                :disabled="!newKeyword.trim()"
                class="px-4 py-2 bg-gray-100 text-gray-700 rounded-lg hover:bg-gray-200 disabled:opacity-50"
              >
                Add
              </button>
            </div>
          </div>
        </div>

        <!-- FK Relationship Section (only for _id columns) -->
        <div v-if="isFKCandidate" class="space-y-4 border-t pt-4">
          <div class="flex items-center justify-between">
            <h3 class="text-sm font-semibold text-gray-800 flex items-center gap-2">
              <span>&#128279;</span> FK Relationship
            </h3>
            <label class="flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                v-model="fkEnabled"
                class="w-4 h-4 text-primary-600 rounded focus:ring-primary-500"
              />
              <span class="text-sm text-gray-600">Enable FK</span>
            </label>
          </div>

          <div v-if="fkLoading" class="text-center py-4 text-gray-500">
            <span class="animate-spin inline-block">&#8635;</span> Loading...
          </div>

          <div v-else-if="fkEnabled" class="space-y-3">
            <!-- Existing FK Info -->
            <div
              v-if="fkRelationship?.id"
              class="flex items-center gap-2 text-xs"
            >
              <span
                :class="[
                  'px-2 py-0.5 rounded-full',
                  fkRelationship.inference_method === 'manual' ? 'bg-purple-100 text-purple-700' :
                  fkRelationship.inference_method === 'ddl' ? 'bg-green-100 text-green-700' :
                  'bg-blue-100 text-blue-700'
                ]"
              >
                {{ fkRelationship.inference_method }}
              </span>
              <span v-if="fkRelationship.is_verified" class="text-green-600">&#10004; Verified</span>
              <button
                @click="deleteFKRelationship"
                class="ml-auto text-red-500 hover:text-red-700 text-xs"
              >
                Delete FK
              </button>
            </div>

            <!-- Target Table -->
            <div class="relative">
              <label class="block text-sm font-medium text-gray-700 mb-1">
                Target Table
              </label>
              <input
                v-model="fkTargetTable"
                type="text"
                @focus="showTableSuggestions = true"
                @blur="setTimeout(() => showTableSuggestions = false, 200)"
                class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-transparent"
                placeholder="e.g., customers"
              />
              <!-- Suggestions dropdown -->
              <div
                v-if="showTableSuggestions && filteredTables.length"
                class="absolute z-20 w-full mt-1 bg-white border border-gray-200 rounded-lg shadow-lg max-h-40 overflow-y-auto"
              >
                <button
                  v-for="table in filteredTables"
                  :key="table"
                  @mousedown="selectTable(table)"
                  class="w-full px-3 py-2 text-left text-sm hover:bg-gray-100"
                >
                  {{ table }}
                </button>
              </div>
            </div>

            <!-- Target Column -->
            <div>
              <label class="block text-sm font-medium text-gray-700 mb-1">
                Target Column
              </label>
              <input
                v-model="fkTargetColumn"
                type="text"
                class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-transparent"
                placeholder="e.g., id"
              />
            </div>

            <!-- Display Column -->
            <div class="relative">
              <label class="block text-sm font-medium text-gray-700 mb-1">
                Display Column (for JOIN)
              </label>
              <input
                v-model="fkDisplayColumn"
                type="text"
                @focus="showDisplayColumnSuggestions = true"
                @blur="setTimeout(() => showDisplayColumnSuggestions = false, 200)"
                class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-transparent"
                placeholder="e.g., name, customer_name"
              />
              <!-- Suggestions dropdown -->
              <div
                v-if="showDisplayColumnSuggestions && filteredColumns.length"
                class="absolute z-20 w-full mt-1 bg-white border border-gray-200 rounded-lg shadow-lg max-h-40 overflow-y-auto"
              >
                <button
                  v-for="col in filteredColumns"
                  :key="col"
                  @mousedown="selectDisplayColumn(col)"
                  class="w-full px-3 py-2 text-left text-sm hover:bg-gray-100"
                >
                  {{ col }}
                </button>
              </div>
              <p class="text-xs text-gray-500 mt-1">
                Column to show when JOINing this FK (e.g., name instead of id)
              </p>
            </div>

            <!-- Verified checkbox -->
            <label class="flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                v-model="fkIsVerified"
                class="w-4 h-4 text-green-600 rounded focus:ring-green-500"
              />
              <span class="text-sm text-gray-600">Mark as verified</span>
            </label>

            <!-- FK Error -->
            <div v-if="fkError" class="text-sm text-red-600 bg-red-50 px-3 py-2 rounded">
              {{ fkError }}
            </div>
          </div>

          <div v-else class="text-sm text-gray-500 italic">
            Enable FK to configure foreign key relationship for this column.
          </div>
        </div>
      </div>

      <!-- Footer -->
      <div class="flex justify-end gap-3 px-6 py-4 border-t bg-gray-50 rounded-b-lg sticky bottom-0">
        <button
          @click="handleClose"
          class="px-4 py-2 text-gray-700 bg-white border border-gray-300 rounded-lg hover:bg-gray-50"
        >
          Cancel
        </button>
        <button
          @click="handleSave"
          :disabled="(!description.trim() && !(isFKCandidate && fkEnabled)) || store.isSaving"
          class="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 flex items-center gap-2"
        >
          <span v-if="store.isSaving" class="animate-spin">&#8635;</span>
          <span>Save All</span>
        </button>
      </div>

      <!-- Error Message -->
      <div
        v-if="store.error"
        class="px-6 py-3 bg-red-50 border-t border-red-100 text-red-600 text-sm rounded-b-lg"
      >
        {{ store.error }}
      </div>
    </div>
  </div>
</template>
