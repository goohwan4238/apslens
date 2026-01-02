<script setup lang="ts">
import { ref, onMounted, computed, watch } from 'vue'
import { useSchemaDescriptionsStore, type SchemaDescription, type ImportResult } from '@/stores/schemaDescriptions'
import { useTargetsStore } from '@/stores/targets'
import SchemaDescriptionEditor from '@/components/SchemaDescriptionEditor.vue'

const targetsStore = useTargetsStore()

interface Column {
  name: string
  type: string
  nullable: boolean
  isPrimaryKey: boolean
  isForeignKey: boolean
  description: string | null
}

interface Table {
  name: string
  schema: string
  description: string | null
  rowCount: number
  columns: Column[]
}

const tables = ref<Table[]>([])
const loading = ref(true)
const syncing = ref(false)
const expandedTable = ref<string | null>(null)

// FK relationships cache
interface FKRelationship {
  source_table: string
  source_column: string
  target_table: string
  target_column: string
  display_column: string | null
  is_verified: boolean
}
const fkRelationships = ref<Map<string, FKRelationship[]>>(new Map())

// Search filter
const searchQuery = ref('')

// Description editor state
const showEditor = ref(false)
const editingTable = ref<string>('')
const editingColumn = ref<string | null>(null)
const editingDescription = ref<SchemaDescription | null>(null)

// Excel export/import state
const exporting = ref(false)
const importing = ref(false)
const importResult = ref<ImportResult | null>(null)
const showImportResult = ref(false)
const fileInputRef = ref<HTMLInputElement | null>(null)

// Store
const descStore = useSchemaDescriptionsStore()

onMounted(async () => {
  await Promise.all([
    fetchTables(),
    descStore.fetchAllDescriptions(),
  ])
})

const fetchTables = async () => {
  loading.value = true
  try {
    const targetId = targetsStore.getCurrentTargetId()
    const url = targetId ? `/api/schema/tables?target_id=${targetId}` : '/api/schema/tables'
    const response = await fetch(url)
    if (response.ok) {
      const data = await response.json()
      // API returns array directly, map to frontend format
      tables.value = (data || []).map((t: any) => ({
        name: t.name,
        schema: t.schema_name || 'public',
        description: t.description,
        rowCount: t.row_count || 0,
        columns: (t.columns || []).map((c: any) => ({
          name: c.name,
          type: c.type,
          nullable: c.nullable,
          isPrimaryKey: c.is_primary_key || false,
          isForeignKey: false,
          description: c.description
        }))
      }))
    }
  } catch (error) {
    console.error('Failed to fetch tables:', error)
  } finally {
    loading.value = false
  }
}

// Watch for target changes and reload data
watch(() => targetsStore.currentTarget, async () => {
  await Promise.all([
    fetchTables(),
    descStore.fetchAllDescriptions(),
  ])
})

const syncSchema = async () => {
  syncing.value = true
  try {
    const targetId = targetsStore.getCurrentTargetId()
    const url = targetId ? `/api/schema/sync?target_id=${targetId}` : '/api/schema/sync'
    const response = await fetch(url, { method: 'POST' })
    if (response.ok) {
      const result = await response.json()
      console.log('Schema synced:', result)
      await fetchTables()
    }
  } catch (error) {
    console.error('Failed to sync schema:', error)
  } finally {
    syncing.value = false
  }
}

// Fetch FK relationships for a table
const fetchTableFKRelationships = async (tableName: string) => {
  try {
    const response = await fetch(`/api/schema/fk-relationships/${encodeURIComponent(tableName)}`)
    if (response.ok) {
      const data = await response.json()
      fkRelationships.value.set(tableName, data || [])
    }
  } catch (error) {
    console.error('Failed to fetch FK relationships:', error)
  }
}

// Check if a column has FK relationship
const getColumnFK = (tableName: string, columnName: string): FKRelationship | undefined => {
  const tableFKs = fkRelationships.value.get(tableName)
  return tableFKs?.find(fk => fk.source_column === columnName)
}

const toggleTable = async (tableName: string) => {
  if (expandedTable.value === tableName) {
    expandedTable.value = null
  } else {
    expandedTable.value = tableName
    // Load descriptions and FK relationships for this table
    await Promise.all([
      descStore.fetchTableDescriptions(tableName),
      fetchTableFKRelationships(tableName)
    ])
  }
}

const formatRowCount = (count: number) => {
  if (count >= 1000000) return `${(count / 1000000).toFixed(1)}M`
  if (count >= 1000) return `${(count / 1000).toFixed(1)}K`
  return count.toString()
}

// Get user description for table
const getTableDescription = (tableName: string): SchemaDescription | undefined => {
  // First try tableDescriptions (loaded when table is expanded)
  const tableData = descStore.tableDescriptions.get(tableName)
  if (tableData?.table_description) {
    return tableData.table_description
  }
  // Fallback to descriptions array (loaded on mount)
  return descStore.descriptions.find(d => d.table_name === tableName && !d.column_name)
}

// Get user description for column
const getColumnDescription = (tableName: string, columnName: string): SchemaDescription | undefined => {
  // First try tableDescriptions (loaded when table is expanded)
  const tableData = descStore.tableDescriptions.get(tableName)
  if (tableData) {
    const colDesc = tableData.column_descriptions.find(d => d.column_name === columnName)
    if (colDesc) return colDesc
  }
  // Fallback to descriptions array (loaded on mount)
  return descStore.descriptions.find(d => d.table_name === tableName && d.column_name === columnName)
}

// Filtered tables based on search query
const filteredTables = computed(() => {
  if (!searchQuery.value.trim()) {
    return tables.value
  }

  const query = searchQuery.value.toLowerCase().trim()

  return tables.value.filter(table => {
    // Match table name
    if (table.name.toLowerCase().includes(query)) {
      return true
    }

    // Match column names
    if (table.columns.some(col => col.name.toLowerCase().includes(query))) {
      return true
    }

    // Search in all descriptions (from descStore.descriptions which is loaded on mount)
    const tableDescriptions = descStore.descriptions.filter(d => d.table_name === table.name)

    for (const desc of tableDescriptions) {
      // Match description text
      if (desc.description?.toLowerCase().includes(query)) {
        return true
      }
      // Match keywords
      if (desc.keywords?.some(k => k.toLowerCase().includes(query))) {
        return true
      }
    }

    return false
  })
})

// Open editor for table description
const openTableEditor = (tableName: string) => {
  editingTable.value = tableName
  editingColumn.value = null
  editingDescription.value = getTableDescription(tableName) || null
  showEditor.value = true
}

// Open editor for column description
const openColumnEditor = (tableName: string, columnName: string) => {
  editingTable.value = tableName
  editingColumn.value = columnName
  editingDescription.value = getColumnDescription(tableName, columnName) || null
  showEditor.value = true
}

// Handle editor close
const handleEditorClose = () => {
  showEditor.value = false
  editingTable.value = ''
  editingColumn.value = null
  editingDescription.value = null
}

// Handle save complete
const handleSaved = async (response: { success: boolean; vectorUpdated: boolean }) => {
  if (response.success) {
    const tableName = editingTable.value
    showEditor.value = false
    // Refresh descriptions and FK relationships for the table
    await Promise.all([
      descStore.fetchTableDescriptions(tableName),
      fetchTableFKRelationships(tableName)
    ])
  }
}

// Export descriptions to Excel
const exportToExcel = async () => {
  exporting.value = true
  try {
    await descStore.exportToExcel()
  } catch (error) {
    console.error('Export failed:', error)
  } finally {
    exporting.value = false
  }
}

// Trigger file input click
const triggerFileInput = () => {
  fileInputRef.value?.click()
}

// Handle file selection for import
const handleFileSelect = async (event: Event) => {
  const target = event.target as HTMLInputElement
  const file = target.files?.[0]

  if (!file) return

  importing.value = true
  try {
    const result = await descStore.importFromExcel(file)
    importResult.value = result
    showImportResult.value = true

    // Refresh table data after import
    await fetchTables()

    // Refresh descriptions for expanded table
    if (expandedTable.value) {
      await descStore.fetchTableDescriptions(expandedTable.value)
    }
  } catch (error) {
    console.error('Import failed:', error)
    importResult.value = {
      success: false,
      total_rows: 0,
      imported: 0,
      updated: 0,
      skipped: 0,
      errors: [error instanceof Error ? error.message : 'Unknown error']
    }
    showImportResult.value = true
  } finally {
    importing.value = false
    // Reset file input
    if (target) {
      target.value = ''
    }
  }
}

// Close import result modal
const closeImportResult = () => {
  showImportResult.value = false
  importResult.value = null
}
</script>

<template>
  <div>
    <div class="flex justify-between items-center mb-6">
      <h1 class="text-2xl font-bold">Database Schema</h1>
      <div class="flex items-center gap-2">
        <!-- Export Button -->
        <button
          @click="exportToExcel"
          :disabled="exporting || loading"
          class="bg-green-600 text-white px-4 py-2 rounded-lg hover:bg-green-700 disabled:opacity-50 flex items-center gap-2"
          title="Export descriptions to Excel"
        >
          <span v-if="exporting" class="animate-spin">&#8635;</span>
          <span v-else>&#128229;</span>
          Export
        </button>

        <!-- Import Button -->
        <button
          @click="triggerFileInput"
          :disabled="importing || loading"
          class="bg-blue-600 text-white px-4 py-2 rounded-lg hover:bg-blue-700 disabled:opacity-50 flex items-center gap-2"
          title="Import descriptions from Excel"
        >
          <span v-if="importing" class="animate-spin">&#8635;</span>
          <span v-else>&#128228;</span>
          Import
        </button>

        <!-- Hidden file input -->
        <input
          ref="fileInputRef"
          type="file"
          accept=".xlsx,.xls"
          class="hidden"
          @change="handleFileSelect"
        />

        <!-- Sync Button -->
        <button
          @click="syncSchema"
          :disabled="syncing"
          class="bg-primary-600 text-white px-4 py-2 rounded-lg hover:bg-primary-700 disabled:opacity-50 flex items-center gap-2"
        >
          <span v-if="syncing" class="animate-spin">&#8635;</span>
          <span v-else>&#128260;</span>
          Sync Schema
        </button>
      </div>
    </div>

    <!-- Search Filter -->
    <div class="mb-4">
      <div class="relative">
        <span class="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400">&#128269;</span>
        <input
          v-model="searchQuery"
          type="text"
          placeholder="Search tables by name, description, or keywords..."
          class="w-full pl-10 pr-10 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500 focus:border-transparent"
        />
        <button
          v-if="searchQuery"
          @click="searchQuery = ''"
          class="absolute right-3 top-1/2 -translate-y-1/2 text-gray-400 hover:text-gray-600"
          title="Clear search"
        >
          &#10005;
        </button>
      </div>
      <div v-if="searchQuery && !loading" class="mt-2 text-sm text-gray-500">
        Found {{ filteredTables.length }} of {{ tables.length }} tables
      </div>
    </div>

    <div v-if="loading" class="text-center py-12">
      <div class="animate-spin h-8 w-8 border-4 border-primary-500 border-t-transparent rounded-full mx-auto"></div>
      <p class="mt-4 text-gray-500">Loading schema...</p>
    </div>

    <div v-else-if="tables.length === 0" class="text-center py-12 text-gray-500">
      <div class="text-4xl mb-4">&#128451;</div>
      <p>No tables found. Click "Sync Schema" to load database schema.</p>
    </div>

    <div v-else-if="filteredTables.length === 0" class="text-center py-12 text-gray-500">
      <div class="text-4xl mb-4">&#128269;</div>
      <p>No tables found matching "{{ searchQuery }}"</p>
      <button
        @click="searchQuery = ''"
        class="mt-4 text-primary-600 hover:text-primary-700 underline"
      >
        Clear search
      </button>
    </div>

    <div v-else class="space-y-2">
      <div
        v-for="table in filteredTables"
        :key="table.name"
        class="bg-white rounded-lg shadow overflow-hidden"
      >
        <!-- Table Header -->
        <div class="flex items-center">
          <button
            @click="toggleTable(table.name)"
            class="flex-1 px-4 py-3 flex justify-between items-center hover:bg-gray-50 transition-colors"
          >
            <div class="flex items-center gap-3">
              <span class="text-lg">&#128202;</span>
              <span class="font-medium">{{ table.name }}</span>
              <span class="text-sm text-gray-500">({{ table.columns.length }} columns)</span>
            </div>
            <div class="flex items-center gap-4">
              <span class="text-sm text-gray-500">~{{ formatRowCount(table.rowCount) }} rows</span>
              <span :class="['transform transition-transform', expandedTable === table.name ? 'rotate-180' : '']">
                &#9660;
              </span>
            </div>
          </button>
          <button
            @click.stop="openTableEditor(table.name)"
            class="px-3 py-3 text-gray-500 hover:text-primary-600 hover:bg-gray-50"
            title="Edit table description"
          >
            &#9998;
          </button>
        </div>

        <!-- Table Description (if exists) -->
        <div
          v-if="getTableDescription(table.name)"
          class="px-4 py-2 bg-blue-50 border-t border-blue-100"
        >
          <p class="text-sm text-blue-800">
            <span class="font-medium">Description:</span>
            {{ getTableDescription(table.name)?.description }}
          </p>
          <div
            v-if="getTableDescription(table.name)?.keywords?.length"
            class="mt-1 flex flex-wrap gap-1"
          >
            <span
              v-for="keyword in getTableDescription(table.name)?.keywords"
              :key="keyword"
              class="inline-block px-2 py-0.5 bg-blue-100 text-blue-700 text-xs rounded-full"
            >
              {{ keyword }}
            </span>
          </div>
        </div>

        <!-- Column Details -->
        <div v-if="expandedTable === table.name" class="border-t border-gray-100">
          <table class="w-full">
            <thead class="bg-gray-50">
              <tr>
                <th class="px-4 py-2 text-left text-sm font-medium text-gray-600">Column</th>
                <th class="px-4 py-2 text-left text-sm font-medium text-gray-600">Type</th>
                <th class="px-4 py-2 text-left text-sm font-medium text-gray-600">Nullable</th>
                <th class="px-4 py-2 text-left text-sm font-medium text-gray-600">Key</th>
                <th class="px-4 py-2 text-left text-sm font-medium text-gray-600">Description</th>
                <th class="px-4 py-2 text-center text-sm font-medium text-gray-600 w-12"></th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="column in table.columns"
                :key="column.name"
                class="border-t border-gray-100 hover:bg-gray-50"
              >
                <td class="px-4 py-2 font-mono text-sm">{{ column.name }}</td>
                <td class="px-4 py-2 text-sm text-gray-600">{{ column.type }}</td>
                <td class="px-4 py-2 text-sm">
                  <span :class="column.nullable ? 'text-gray-400' : 'text-red-500'">
                    {{ column.nullable ? 'NULL' : 'NOT NULL' }}
                  </span>
                </td>
                <td class="px-4 py-2 text-sm">
                  <span v-if="column.isPrimaryKey" class="text-yellow-600" title="Primary Key">&#128273; PK</span>
                  <span
                    v-if="getColumnFK(table.name, column.name)"
                    class="text-purple-600 ml-1"
                    :title="`FK → ${getColumnFK(table.name, column.name)?.target_table}.${getColumnFK(table.name, column.name)?.target_column}`"
                  >
                    &#128279; FK
                  </span>
                </td>
                <td class="px-4 py-2 text-sm text-gray-600 max-w-xs">
                  <div v-if="getColumnDescription(table.name, column.name)">
                    <span class="text-blue-700">
                      {{ getColumnDescription(table.name, column.name)?.description }}
                    </span>
                    <div
                      v-if="getColumnDescription(table.name, column.name)?.keywords?.length"
                      class="mt-0.5 flex flex-wrap gap-1"
                    >
                      <span
                        v-for="keyword in getColumnDescription(table.name, column.name)?.keywords"
                        :key="keyword"
                        class="inline-block px-1.5 py-0.5 bg-blue-100 text-blue-600 text-xs rounded"
                      >
                        {{ keyword }}
                      </span>
                    </div>
                  </div>
                  <span v-else class="text-gray-400">-</span>
                </td>
                <td class="px-4 py-2 text-center">
                  <button
                    @click="openColumnEditor(table.name, column.name)"
                    class="text-gray-400 hover:text-primary-600"
                    title="Edit column description"
                  >
                    &#9998;
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>

    <!-- Description Editor Modal -->
    <SchemaDescriptionEditor
      v-if="showEditor"
      :table-name="editingTable"
      :column-name="editingColumn"
      :existing-description="editingDescription"
      @close="handleEditorClose"
      @saved="handleSaved"
    />

    <!-- Import Result Modal -->
    <div
      v-if="showImportResult && importResult"
      class="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50"
      @click.self="closeImportResult"
    >
      <div class="bg-white rounded-lg shadow-xl max-w-md w-full mx-4 overflow-hidden">
        <!-- Header -->
        <div
          :class="[
            'px-6 py-4',
            importResult.success ? 'bg-green-50 border-b border-green-100' : 'bg-red-50 border-b border-red-100'
          ]"
        >
          <div class="flex items-center gap-3">
            <span class="text-2xl">{{ importResult.success ? '&#9989;' : '&#10060;' }}</span>
            <h3 class="text-lg font-semibold">
              {{ importResult.success ? 'Import Completed' : 'Import Failed' }}
            </h3>
          </div>
        </div>

        <!-- Content -->
        <div class="px-6 py-4 space-y-4">
          <!-- Statistics -->
          <div class="grid grid-cols-2 gap-4">
            <div class="bg-gray-50 rounded-lg p-3 text-center">
              <div class="text-2xl font-bold text-gray-800">{{ importResult.total_rows }}</div>
              <div class="text-sm text-gray-500">Total Rows</div>
            </div>
            <div class="bg-green-50 rounded-lg p-3 text-center">
              <div class="text-2xl font-bold text-green-600">{{ importResult.imported }}</div>
              <div class="text-sm text-gray-500">New</div>
            </div>
            <div class="bg-blue-50 rounded-lg p-3 text-center">
              <div class="text-2xl font-bold text-blue-600">{{ importResult.updated }}</div>
              <div class="text-sm text-gray-500">Updated</div>
            </div>
            <div class="bg-gray-50 rounded-lg p-3 text-center">
              <div class="text-2xl font-bold text-gray-500">{{ importResult.skipped }}</div>
              <div class="text-sm text-gray-500">Skipped</div>
            </div>
          </div>

          <p class="text-sm text-gray-600 text-center">
            Includes schema descriptions and FK relationships
          </p>

          <!-- Errors -->
          <div v-if="importResult.errors.length > 0" class="mt-4">
            <h4 class="text-sm font-medium text-red-600 mb-2">Errors:</h4>
            <div class="bg-red-50 rounded-lg p-3 max-h-40 overflow-y-auto">
              <ul class="text-sm text-red-700 space-y-1">
                <li v-for="(error, index) in importResult.errors" :key="index">
                  {{ error }}
                </li>
              </ul>
            </div>
          </div>
        </div>

        <!-- Footer -->
        <div class="px-6 py-4 bg-gray-50 border-t border-gray-100 flex justify-end">
          <button
            @click="closeImportResult"
            class="bg-primary-600 text-white px-6 py-2 rounded-lg hover:bg-primary-700"
          >
            Close
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
