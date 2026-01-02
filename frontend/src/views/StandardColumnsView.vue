<script setup lang="ts">
import { ref, onMounted, watch } from 'vue'
import { useStandardColumnsStore } from '@/stores/standardColumns'
import { useTargetsStore } from '@/stores/targets'
import StandardColumnEditor from '@/components/StandardColumnEditor.vue'

const store = useStandardColumnsStore()
const targetsStore = useTargetsStore()
const selectedColumnId = ref<string | null>(null)
const showCreateModal = ref(false)
const showApplyModal = ref(false)

// Create form
const newColumn = ref({
  base_column: '',
  synonyms: '',
  description: '',
  keywords: '',
  fk_target_table: '',
  fk_target_column: '',
  display_column: '',
})

onMounted(async () => {
  await store.fetchColumns()
})

// Watch for target changes
watch(() => targetsStore.currentTarget, async () => {
  selectedColumnId.value = null
  await store.fetchColumns()
})

const selectColumn = async (id: string) => {
  selectedColumnId.value = id
  await store.fetchColumn(id)
}

const handleColumnUpdated = async () => {
  // Refresh the column data
  if (selectedColumnId.value) {
    await store.fetchColumn(selectedColumnId.value)
  }
}

const handleCreateColumn = async () => {
  const targetId = targetsStore.getCurrentTargetId()
  if (!targetId) return

  try {
    await store.createColumn({
      target_id: targetId,
      base_column: newColumn.value.base_column.trim(),
      synonyms: newColumn.value.synonyms.split(',').map(s => s.trim()).filter(s => s),
      description: newColumn.value.description || undefined,
      keywords: newColumn.value.keywords.split(',').map(s => s.trim()).filter(s => s),
      fk_target_table: newColumn.value.fk_target_table || undefined,
      fk_target_column: newColumn.value.fk_target_column || undefined,
      display_column: newColumn.value.display_column || undefined,
    })
    showCreateModal.value = false
    resetNewColumn()
  } catch (err) {
    // Error handled by store
  }
}

const resetNewColumn = () => {
  newColumn.value = {
    base_column: '',
    synonyms: '',
    description: '',
    keywords: '',
    fk_target_table: '',
    fk_target_column: '',
    display_column: '',
  }
}

const handleDelete = async (id: string) => {
  if (confirm('Are you sure you want to delete this standard column?')) {
    await store.deleteColumn(id)
    if (selectedColumnId.value === id) {
      selectedColumnId.value = null
    }
  }
}

const handleApplyPreview = async () => {
  showApplyModal.value = true
  await store.applyColumns(true) // dry-run
}

const handleApplyExecute = async () => {
  await store.applyColumns(false) // actual apply
}

const closeApplyModal = () => {
  showApplyModal.value = false
  store.clearApplyResult()
}
</script>

<template>
  <div class="flex h-full">
    <!-- Sidebar: Column List -->
    <div class="w-80 bg-white border-r border-gray-200 flex flex-col">
      <div class="p-4 border-b border-gray-200">
        <div class="flex items-center justify-between">
          <div>
            <h2 class="text-lg font-semibold text-gray-900">Standard Columns</h2>
            <p class="text-sm text-gray-500 mt-1">
              {{ store.activeColumns.length }} definitions
            </p>
          </div>
          <div class="flex gap-2">
            <button
              @click="handleApplyPreview"
              class="p-2 text-gray-600 hover:text-primary-600 hover:bg-gray-100 rounded-lg"
              title="Apply to out/rpt tables"
            >
              <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-8l-4-4m0 0L8 8m4-4v12" />
              </svg>
            </button>
            <button
              @click="showCreateModal = true"
              class="p-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700"
              title="Add new column"
            >
              <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 4v16m8-8H4" />
              </svg>
            </button>
          </div>
        </div>
      </div>

      <div v-if="store.isLoading && store.columns.length === 0" class="flex-1 flex items-center justify-center">
        <div class="animate-spin h-6 w-6 border-2 border-primary-500 border-t-transparent rounded-full"></div>
      </div>

      <div v-else-if="store.columns.length === 0" class="flex-1 flex items-center justify-center text-gray-500">
        <div class="text-center p-4">
          <p class="mb-2">No standard columns defined</p>
          <button
            @click="showCreateModal = true"
            class="text-primary-600 hover:text-primary-700 font-medium"
          >
            Create your first definition
          </button>
        </div>
      </div>

      <div v-else class="flex-1 overflow-y-auto">
        <div
          v-for="col in store.sortedColumns"
          :key="col.id"
          @click="selectColumn(col.id)"
          :class="[
            'px-4 py-3 border-b border-gray-100 hover:bg-gray-50 transition-colors cursor-pointer',
            selectedColumnId === col.id ? 'bg-primary-50 border-l-4 border-l-primary-500' : '',
            !col.is_active ? 'opacity-50' : ''
          ]"
        >
          <div class="flex items-center justify-between">
            <div class="font-medium text-gray-900">{{ col.base_column }}</div>
            <span v-if="col.fk_target_table" class="text-xs bg-blue-100 text-blue-700 px-2 py-0.5 rounded">
              FK
            </span>
          </div>
          <div class="text-sm text-gray-500 mt-1 truncate">
            {{ col.description || 'No description' }}
          </div>
          <div v-if="col.synonyms.length > 0" class="text-xs text-gray-400 mt-1">
            {{ col.synonyms.slice(0, 3).join(', ') }}
            <span v-if="col.synonyms.length > 3">+{{ col.synonyms.length - 3 }}</span>
          </div>
        </div>
      </div>
    </div>

    <!-- Main Content -->
    <div class="flex-1 flex flex-col bg-gray-50 overflow-y-auto">
      <div v-if="!selectedColumnId" class="flex-1 flex items-center justify-center text-gray-500">
        <div class="text-center">
          <div class="text-5xl mb-4">📋</div>
          <p>Select a standard column to view and edit</p>
        </div>
      </div>

      <div v-else class="p-6">
        <StandardColumnEditor
          v-if="store.currentColumn"
          :column="store.currentColumn"
          @updated="handleColumnUpdated"
          @delete="handleDelete"
        />
      </div>
    </div>

    <!-- Create Modal -->
    <div
      v-if="showCreateModal"
      class="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50"
      @click.self="showCreateModal = false"
    >
      <div class="bg-white rounded-lg shadow-xl w-full max-w-lg mx-4">
        <div class="px-6 py-4 border-b border-gray-200">
          <h3 class="text-lg font-semibold text-gray-900">Create Standard Column</h3>
        </div>

        <div class="p-6 space-y-4">
          <div>
            <label class="block text-sm font-medium text-gray-700 mb-1">Base Column Name *</label>
            <input
              v-model="newColumn.base_column"
              type="text"
              placeholder="e.g., item_id"
              class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
            />
          </div>

          <div>
            <label class="block text-sm font-medium text-gray-700 mb-1">Synonyms (comma-separated)</label>
            <input
              v-model="newColumn.synonyms"
              type="text"
              placeholder="e.g., from_item_id, to_item_id"
              class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
            />
          </div>

          <div>
            <label class="block text-sm font-medium text-gray-700 mb-1">Description</label>
            <input
              v-model="newColumn.description"
              type="text"
              placeholder="e.g., 제품코드"
              class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
            />
          </div>

          <div class="grid grid-cols-3 gap-3">
            <div>
              <label class="block text-sm font-medium text-gray-700 mb-1">FK Table</label>
              <input
                v-model="newColumn.fk_target_table"
                type="text"
                placeholder="odv_item_master"
                class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500 text-sm"
              />
            </div>
            <div>
              <label class="block text-sm font-medium text-gray-700 mb-1">FK Column</label>
              <input
                v-model="newColumn.fk_target_column"
                type="text"
                placeholder="item_id"
                class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500 text-sm"
              />
            </div>
            <div>
              <label class="block text-sm font-medium text-gray-700 mb-1">Display Col</label>
              <input
                v-model="newColumn.display_column"
                type="text"
                placeholder="item_name"
                class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500 text-sm"
              />
            </div>
          </div>
        </div>

        <div v-if="store.error" class="px-6 py-2 bg-red-50 text-red-600 text-sm">
          {{ store.error }}
        </div>

        <div class="px-6 py-4 border-t border-gray-200 flex justify-end gap-3">
          <button
            @click="showCreateModal = false; resetNewColumn()"
            class="px-4 py-2 text-gray-600 hover:text-gray-800 border border-gray-300 rounded-lg hover:bg-gray-50"
          >
            Cancel
          </button>
          <button
            @click="handleCreateColumn"
            :disabled="store.isSaving || !newColumn.base_column"
            class="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 disabled:cursor-not-allowed"
          >
            <span v-if="store.isSaving">Creating...</span>
            <span v-else>Create</span>
          </button>
        </div>
      </div>
    </div>

    <!-- Apply Modal -->
    <div
      v-if="showApplyModal"
      class="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50"
      @click.self="closeApplyModal"
    >
      <div class="bg-white rounded-lg shadow-xl w-full max-w-2xl mx-4 max-h-[80vh] flex flex-col">
        <div class="px-6 py-4 border-b border-gray-200">
          <h3 class="text-lg font-semibold text-gray-900">Apply Standard Columns to out/rpt Tables</h3>
        </div>

        <div class="flex-1 overflow-y-auto p-6">
          <div v-if="store.isApplying" class="flex items-center justify-center py-8">
            <div class="animate-spin h-8 w-8 border-2 border-primary-500 border-t-transparent rounded-full"></div>
          </div>

          <div v-else-if="store.applyResult" class="space-y-4">
            <!-- Summary -->
            <div class="bg-gray-50 rounded-lg p-4">
              <h4 class="font-medium text-gray-900 mb-2">Summary</h4>
              <div class="grid grid-cols-2 gap-2 text-sm">
                <div>Standard columns: {{ store.applyResult.summary.standard_columns_loaded }}</div>
                <div>Column mappings: {{ store.applyResult.summary.column_mappings }}</div>
                <div>Out/Rpt columns: {{ store.applyResult.summary.out_rpt_columns_found }}</div>
                <div>Matched: {{ store.applyResult.summary.matched_columns }}</div>
              </div>
            </div>

            <!-- Descriptions to add -->
            <div v-if="store.applyResult.descriptions_to_add.length > 0">
              <h4 class="font-medium text-gray-900 mb-2">
                Descriptions to Add ({{ store.applyResult.descriptions_to_add.length }})
              </h4>
              <div class="max-h-40 overflow-y-auto border rounded-lg">
                <table class="min-w-full text-sm">
                  <thead class="bg-gray-50">
                    <tr>
                      <th class="px-3 py-2 text-left">Table</th>
                      <th class="px-3 py-2 text-left">Column</th>
                      <th class="px-3 py-2 text-left">Description</th>
                    </tr>
                  </thead>
                  <tbody class="divide-y">
                    <tr v-for="(item, idx) in store.applyResult.descriptions_to_add" :key="idx">
                      <td class="px-3 py-2">{{ item.table_name }}</td>
                      <td class="px-3 py-2">{{ item.column_name }}</td>
                      <td class="px-3 py-2">{{ item.description }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            <!-- FKs to add -->
            <div v-if="store.applyResult.fks_to_add.length > 0">
              <h4 class="font-medium text-gray-900 mb-2">
                FK Relationships to Add ({{ store.applyResult.fks_to_add.length }})
              </h4>
              <div class="max-h-40 overflow-y-auto border rounded-lg">
                <table class="min-w-full text-sm">
                  <thead class="bg-gray-50">
                    <tr>
                      <th class="px-3 py-2 text-left">Source</th>
                      <th class="px-3 py-2 text-left">Target</th>
                    </tr>
                  </thead>
                  <tbody class="divide-y">
                    <tr v-for="(item, idx) in store.applyResult.fks_to_add" :key="idx">
                      <td class="px-3 py-2">{{ item.table_name }}.{{ item.column_name }}</td>
                      <td class="px-3 py-2">{{ item.target_table }}.{{ item.target_column }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            <!-- Nothing to apply -->
            <div
              v-if="store.applyResult.descriptions_to_add.length === 0 && store.applyResult.fks_to_add.length === 0"
              class="text-center py-8 text-gray-500"
            >
              <div class="text-4xl mb-2">✓</div>
              <p>All out/rpt tables are already up to date!</p>
            </div>

            <!-- Applied results (after execute) -->
            <div v-if="!store.applyResult.dry_run" class="bg-green-50 border border-green-200 rounded-lg p-4">
              <div class="flex items-center gap-2 text-green-700">
                <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7" />
                </svg>
                <span class="font-medium">Changes Applied Successfully!</span>
              </div>
              <div class="text-sm text-green-600 mt-1">
                {{ store.applyResult.summary.descriptions_applied }} descriptions,
                {{ store.applyResult.summary.fks_applied }} FK relationships
              </div>
            </div>
          </div>
        </div>

        <div class="px-6 py-4 border-t border-gray-200 flex justify-end gap-3">
          <button
            @click="closeApplyModal"
            class="px-4 py-2 text-gray-600 hover:text-gray-800 border border-gray-300 rounded-lg hover:bg-gray-50"
          >
            Close
          </button>
          <button
            v-if="store.applyResult?.dry_run && (store.applyResult.descriptions_to_add.length > 0 || store.applyResult.fks_to_add.length > 0)"
            @click="handleApplyExecute"
            :disabled="store.isApplying"
            class="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50"
          >
            Apply Changes
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
