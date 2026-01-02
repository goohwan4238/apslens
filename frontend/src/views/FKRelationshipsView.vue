<script setup lang="ts">
import { ref, computed, onMounted, watch } from 'vue'
import { useTargetsStore } from '@/stores/targets'

const targetsStore = useTargetsStore()

interface FKRelationship {
  id: string
  source_table: string
  source_column: string
  target_table: string
  target_column: string
  display_column: string | null
  inference_method: string
  confidence: number
  is_verified: boolean
  is_active: boolean
  is_codes_reference: boolean
  metadata: Record<string, any>
  created_at: string | null
  updated_at: string | null
}

interface SyncResult {
  created: number
  updated: number
  skipped: number
}

// State
const relationships = ref<FKRelationship[]>([])
const loading = ref(true)
const syncing = ref(false)
const syncResult = ref<SyncResult | null>(null)
const showSyncResult = ref(false)
const error = ref<string | null>(null)

// Filters
const searchQuery = ref('')
const filterMethod = ref<string>('all')
const filterVerified = ref<string>('all')
const showInactive = ref(false)

// Modal state
const showCreateModal = ref(false)
const showEditModal = ref(false)
const editingFK = ref<FKRelationship | null>(null)

// Form state
const formData = ref({
  source_table: '',
  source_column: '',
  target_table: '',
  target_column: 'id',
  display_column: '',
  metadata: {} as Record<string, any>,
})

// Computed
const filteredRelationships = computed(() => {
  let result = relationships.value

  // Filter by active status
  if (!showInactive.value) {
    result = result.filter(fk => fk.is_active)
  }

  // Filter by search query
  if (searchQuery.value.trim()) {
    const query = searchQuery.value.toLowerCase()
    result = result.filter(fk =>
      fk.source_table.toLowerCase().includes(query) ||
      fk.source_column.toLowerCase().includes(query) ||
      fk.target_table.toLowerCase().includes(query) ||
      fk.display_column?.toLowerCase().includes(query)
    )
  }

  // Filter by inference method
  if (filterMethod.value !== 'all') {
    result = result.filter(fk => fk.inference_method === filterMethod.value)
  }

  // Filter by verified status
  if (filterVerified.value !== 'all') {
    const isVerified = filterVerified.value === 'verified'
    result = result.filter(fk => fk.is_verified === isVerified)
  }

  return result
})

const groupedByTable = computed(() => {
  const groups: Record<string, FKRelationship[]> = {}
  for (const fk of filteredRelationships.value) {
    if (!groups[fk.source_table]) {
      groups[fk.source_table] = []
    }
    groups[fk.source_table].push(fk)
  }
  return groups
})

const stats = computed(() => {
  const total = relationships.value.length
  const verified = relationships.value.filter(fk => fk.is_verified).length
  const inferred = relationships.value.filter(fk => fk.inference_method !== 'manual').length
  const codesRefs = relationships.value.filter(fk => fk.is_codes_reference).length
  return { total, verified, inferred, codesRefs }
})

// Methods
const fetchRelationships = async () => {
  loading.value = true
  error.value = null
  try {
    const targetId = targetsStore.getCurrentTargetId()
    const params = new URLSearchParams({ active_only: (!showInactive.value).toString() })
    if (targetId) params.append('target_id', targetId)
    const response = await fetch(`/api/schema/fk-relationships?${params}`)
    if (!response.ok) throw new Error('Failed to fetch FK relationships')
    relationships.value = await response.json()
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Unknown error'
  } finally {
    loading.value = false
  }
}

// Watch for target changes and reload data
watch(() => targetsStore.currentTarget, fetchRelationships)

const syncRelationships = async () => {
  syncing.value = true
  error.value = null
  try {
    const targetId = targetsStore.getCurrentTargetId()
    const url = targetId ? `/api/schema/fk-relationships/sync?target_id=${targetId}` : '/api/schema/fk-relationships/sync'
    const response = await fetch(url, {
      method: 'POST',
    })
    if (!response.ok) throw new Error('Failed to sync FK relationships')
    syncResult.value = await response.json()
    showSyncResult.value = true
    await fetchRelationships()
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Unknown error'
  } finally {
    syncing.value = false
  }
}

const verifyRelationship = async (fk: FKRelationship) => {
  try {
    const response = await fetch(
      `/api/schema/fk-relationships/${fk.source_table}/${fk.source_column}/verify`,
      { method: 'POST' }
    )
    if (!response.ok) throw new Error('Failed to verify')
    const updated = await response.json()
    const index = relationships.value.findIndex(r => r.id === fk.id)
    if (index !== -1) {
      relationships.value[index] = updated
    }
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Unknown error'
  }
}

const deleteRelationship = async (fk: FKRelationship) => {
  if (!confirm(`Delete FK relationship: ${fk.source_table}.${fk.source_column} -> ${fk.target_table}?`)) {
    return
  }
  try {
    const response = await fetch(
      `/api/schema/fk-relationships/${fk.source_table}/${fk.source_column}`,
      { method: 'DELETE' }
    )
    if (!response.ok) throw new Error('Failed to delete')
    relationships.value = relationships.value.filter(r => r.id !== fk.id)
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Unknown error'
  }
}

const openCreateModal = () => {
  formData.value = {
    source_table: '',
    source_column: '',
    target_table: '',
    target_column: 'id',
    display_column: '',
    metadata: {},
  }
  showCreateModal.value = true
}

const openEditModal = (fk: FKRelationship) => {
  editingFK.value = fk
  formData.value = {
    source_table: fk.source_table,
    source_column: fk.source_column,
    target_table: fk.target_table,
    target_column: fk.target_column,
    display_column: fk.display_column || '',
    metadata: fk.metadata || {},
  }
  showEditModal.value = true
}

const createRelationship = async () => {
  try {
    const response = await fetch('/api/schema/fk-relationships', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        source_table: formData.value.source_table,
        source_column: formData.value.source_column,
        target_table: formData.value.target_table,
        target_column: formData.value.target_column,
        display_column: formData.value.display_column || null,
        metadata: Object.keys(formData.value.metadata).length > 0 ? formData.value.metadata : null,
      }),
    })
    if (!response.ok) {
      const err = await response.json()
      throw new Error(err.detail || 'Failed to create')
    }
    const created = await response.json()
    relationships.value.push(created)
    showCreateModal.value = false
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Unknown error'
  }
}

const updateRelationship = async () => {
  if (!editingFK.value) return
  try {
    const response = await fetch(
      `/api/schema/fk-relationships/${editingFK.value.source_table}/${editingFK.value.source_column}`,
      {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          target_table: formData.value.target_table,
          target_column: formData.value.target_column,
          display_column: formData.value.display_column || null,
          metadata: Object.keys(formData.value.metadata).length > 0 ? formData.value.metadata : null,
        }),
      }
    )
    if (!response.ok) throw new Error('Failed to update')
    const updated = await response.json()
    const index = relationships.value.findIndex(r => r.id === editingFK.value!.id)
    if (index !== -1) {
      relationships.value[index] = updated
    }
    showEditModal.value = false
    editingFK.value = null
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Unknown error'
  }
}

const getMethodBadgeClass = (method: string) => {
  switch (method) {
    case 'ddl': return 'bg-green-100 text-green-700'
    case 'naming': return 'bg-blue-100 text-blue-700'
    case 'manual': return 'bg-purple-100 text-purple-700'
    case 'data': return 'bg-orange-100 text-orange-700'
    default: return 'bg-gray-100 text-gray-700'
  }
}

const getConfidenceClass = (confidence: number) => {
  if (confidence >= 0.9) return 'text-green-600'
  if (confidence >= 0.7) return 'text-blue-600'
  if (confidence >= 0.5) return 'text-yellow-600'
  return 'text-red-600'
}

onMounted(() => {
  fetchRelationships()
})
</script>

<template>
  <div>
    <!-- Header -->
    <div class="flex justify-between items-center mb-6">
      <div>
        <h1 class="text-2xl font-bold">FK Relationships</h1>
        <p class="text-sm text-gray-500 mt-1">Manage foreign key relationships for SQL generation</p>
      </div>
      <div class="flex items-center gap-2">
        <button
          @click="openCreateModal"
          class="bg-green-600 text-white px-4 py-2 rounded-lg hover:bg-green-700 flex items-center gap-2"
        >
          <span>+</span>
          Add FK
        </button>
        <button
          @click="syncRelationships"
          :disabled="syncing"
          class="bg-primary-600 text-white px-4 py-2 rounded-lg hover:bg-primary-700 disabled:opacity-50 flex items-center gap-2"
        >
          <span v-if="syncing" class="animate-spin">&#8635;</span>
          <span v-else>&#9889;</span>
          Auto Infer
        </button>
      </div>
    </div>

    <!-- Stats Cards -->
    <div class="grid grid-cols-4 gap-4 mb-6">
      <div class="bg-white rounded-lg shadow p-4">
        <div class="text-2xl font-bold text-gray-800">{{ stats.total }}</div>
        <div class="text-sm text-gray-500">Total FKs</div>
      </div>
      <div class="bg-white rounded-lg shadow p-4">
        <div class="text-2xl font-bold text-green-600">{{ stats.verified }}</div>
        <div class="text-sm text-gray-500">Verified</div>
      </div>
      <div class="bg-white rounded-lg shadow p-4">
        <div class="text-2xl font-bold text-blue-600">{{ stats.inferred }}</div>
        <div class="text-sm text-gray-500">Auto Inferred</div>
      </div>
      <div class="bg-white rounded-lg shadow p-4">
        <div class="text-2xl font-bold text-purple-600">{{ stats.codesRefs }}</div>
        <div class="text-sm text-gray-500">Codes References</div>
      </div>
    </div>

    <!-- Filters -->
    <div class="bg-white rounded-lg shadow p-4 mb-6">
      <div class="flex flex-wrap items-center gap-4">
        <!-- Search -->
        <div class="flex-1 min-w-[200px]">
          <div class="relative">
            <span class="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400">&#128269;</span>
            <input
              v-model="searchQuery"
              type="text"
              placeholder="Search tables or columns..."
              class="w-full pl-10 pr-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
            />
          </div>
        </div>

        <!-- Method Filter -->
        <div>
          <select
            v-model="filterMethod"
            class="px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
          >
            <option value="all">All Methods</option>
            <option value="ddl">DDL</option>
            <option value="naming">Naming</option>
            <option value="manual">Manual</option>
            <option value="data">Data</option>
          </select>
        </div>

        <!-- Verified Filter -->
        <div>
          <select
            v-model="filterVerified"
            class="px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
          >
            <option value="all">All Status</option>
            <option value="verified">Verified</option>
            <option value="unverified">Unverified</option>
          </select>
        </div>

        <!-- Show Inactive -->
        <label class="flex items-center gap-2 text-sm text-gray-600">
          <input v-model="showInactive" type="checkbox" class="rounded" @change="fetchRelationships" />
          Show Inactive
        </label>
      </div>
    </div>

    <!-- Error Alert -->
    <div v-if="error" class="bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded-lg mb-6 flex justify-between">
      <span>{{ error }}</span>
      <button @click="error = null" class="text-red-700 hover:text-red-900">&times;</button>
    </div>

    <!-- Loading -->
    <div v-if="loading" class="text-center py-12">
      <div class="animate-spin h-8 w-8 border-4 border-primary-500 border-t-transparent rounded-full mx-auto"></div>
      <p class="mt-4 text-gray-500">Loading FK relationships...</p>
    </div>

    <!-- Empty State -->
    <div v-else-if="relationships.length === 0" class="text-center py-12 text-gray-500">
      <div class="text-4xl mb-4">&#128279;</div>
      <p class="mb-4">No FK relationships found.</p>
      <button
        @click="syncRelationships"
        class="text-primary-600 hover:text-primary-700 font-medium"
      >
        Run Auto Inference to detect FK relationships
      </button>
    </div>

    <!-- FK Table Grouped by Source Table -->
    <div v-else class="space-y-4">
      <div
        v-for="(fks, tableName) in groupedByTable"
        :key="tableName"
        class="bg-white rounded-lg shadow overflow-hidden"
      >
        <!-- Table Header -->
        <div class="bg-gray-50 px-4 py-3 border-b border-gray-200">
          <div class="flex items-center gap-2">
            <span class="text-lg">&#128202;</span>
            <span class="font-semibold text-gray-800">{{ tableName }}</span>
            <span class="text-sm text-gray-500">({{ fks.length }} FK{{ fks.length > 1 ? 's' : '' }})</span>
          </div>
        </div>

        <!-- FK Rows -->
        <table class="w-full">
          <thead class="bg-gray-50 text-sm text-gray-600">
            <tr>
              <th class="px-4 py-2 text-left">Source Column</th>
              <th class="px-4 py-2 text-left">Target</th>
              <th class="px-4 py-2 text-left">Display Column</th>
              <th class="px-4 py-2 text-center">Method</th>
              <th class="px-4 py-2 text-center">Confidence</th>
              <th class="px-4 py-2 text-center">Status</th>
              <th class="px-4 py-2 text-center w-32">Actions</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="fk in fks"
              :key="fk.id"
              :class="[
                'border-t border-gray-100 hover:bg-gray-50',
                !fk.is_active ? 'opacity-50' : ''
              ]"
            >
              <td class="px-4 py-3">
                <code class="text-sm bg-gray-100 px-2 py-0.5 rounded">{{ fk.source_column }}</code>
              </td>
              <td class="px-4 py-3">
                <div class="flex items-center gap-2">
                  <span class="text-gray-400">&#8594;</span>
                  <code class="text-sm bg-blue-50 text-blue-700 px-2 py-0.5 rounded">
                    {{ fk.target_table }}.{{ fk.target_column }}
                  </code>
                  <span
                    v-if="fk.is_codes_reference"
                    class="text-xs bg-purple-100 text-purple-700 px-1.5 py-0.5 rounded"
                    title="References codes table"
                  >
                    codes
                  </span>
                </div>
              </td>
              <td class="px-4 py-3 text-sm text-gray-600">
                {{ fk.display_column || '-' }}
                <span
                  v-if="fk.metadata?.category"
                  class="ml-2 text-xs text-gray-400"
                >({{ fk.metadata.category }})</span>
              </td>
              <td class="px-4 py-3 text-center">
                <span
                  :class="['text-xs px-2 py-1 rounded-full', getMethodBadgeClass(fk.inference_method)]"
                >
                  {{ fk.inference_method }}
                </span>
              </td>
              <td class="px-4 py-3 text-center">
                <span :class="['font-medium', getConfidenceClass(fk.confidence)]">
                  {{ (fk.confidence * 100).toFixed(0) }}%
                </span>
              </td>
              <td class="px-4 py-3 text-center">
                <button
                  v-if="fk.is_verified"
                  class="text-green-600"
                  title="Verified"
                >
                  &#10003;
                </button>
                <button
                  v-else
                  @click="verifyRelationship(fk)"
                  class="text-gray-400 hover:text-green-600"
                  title="Click to verify"
                >
                  &#9675;
                </button>
              </td>
              <td class="px-4 py-3 text-center">
                <div class="flex justify-center gap-2">
                  <button
                    @click="openEditModal(fk)"
                    class="text-gray-400 hover:text-primary-600"
                    title="Edit"
                  >
                    &#9998;
                  </button>
                  <button
                    @click="deleteRelationship(fk)"
                    class="text-gray-400 hover:text-red-600"
                    title="Delete"
                  >
                    &#128465;
                  </button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- Create Modal -->
    <Teleport to="body">
      <div
        v-if="showCreateModal"
        class="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50"
        @click.self="showCreateModal = false"
      >
        <div class="bg-white rounded-lg shadow-xl w-full max-w-lg mx-4">
          <div class="px-6 py-4 border-b border-gray-200">
            <h3 class="text-lg font-semibold">Add FK Relationship</h3>
          </div>
          <div class="px-6 py-4 space-y-4">
            <div class="grid grid-cols-2 gap-4">
              <div>
                <label class="block text-sm font-medium text-gray-700 mb-1">Source Table</label>
                <input
                  v-model="formData.source_table"
                  type="text"
                  class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
                  placeholder="e.g., projects"
                />
              </div>
              <div>
                <label class="block text-sm font-medium text-gray-700 mb-1">Source Column</label>
                <input
                  v-model="formData.source_column"
                  type="text"
                  class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
                  placeholder="e.g., customer_id"
                />
              </div>
            </div>
            <div class="grid grid-cols-2 gap-4">
              <div>
                <label class="block text-sm font-medium text-gray-700 mb-1">Target Table</label>
                <input
                  v-model="formData.target_table"
                  type="text"
                  class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
                  placeholder="e.g., customers"
                />
              </div>
              <div>
                <label class="block text-sm font-medium text-gray-700 mb-1">Target Column</label>
                <input
                  v-model="formData.target_column"
                  type="text"
                  class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
                  placeholder="e.g., id"
                />
              </div>
            </div>
            <div>
              <label class="block text-sm font-medium text-gray-700 mb-1">Display Column (for JOIN)</label>
              <input
                v-model="formData.display_column"
                type="text"
                class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
                placeholder="e.g., customer_name"
              />
              <p class="text-xs text-gray-500 mt-1">The column to display when JOINing (e.g., name, code_name)</p>
            </div>
          </div>
          <div class="px-6 py-4 border-t border-gray-200 flex justify-end gap-3">
            <button
              @click="showCreateModal = false"
              class="px-4 py-2 text-gray-600 hover:text-gray-800"
            >
              Cancel
            </button>
            <button
              @click="createRelationship"
              class="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700"
            >
              Create
            </button>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- Edit Modal -->
    <Teleport to="body">
      <div
        v-if="showEditModal && editingFK"
        class="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50"
        @click.self="showEditModal = false"
      >
        <div class="bg-white rounded-lg shadow-xl w-full max-w-lg mx-4">
          <div class="px-6 py-4 border-b border-gray-200">
            <h3 class="text-lg font-semibold">Edit FK Relationship</h3>
            <p class="text-sm text-gray-500 mt-1">
              {{ editingFK.source_table }}.{{ editingFK.source_column }}
            </p>
          </div>
          <div class="px-6 py-4 space-y-4">
            <div class="grid grid-cols-2 gap-4">
              <div>
                <label class="block text-sm font-medium text-gray-700 mb-1">Target Table</label>
                <input
                  v-model="formData.target_table"
                  type="text"
                  class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
                />
              </div>
              <div>
                <label class="block text-sm font-medium text-gray-700 mb-1">Target Column</label>
                <input
                  v-model="formData.target_column"
                  type="text"
                  class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
                />
              </div>
            </div>
            <div>
              <label class="block text-sm font-medium text-gray-700 mb-1">Display Column</label>
              <input
                v-model="formData.display_column"
                type="text"
                class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
              />
            </div>
          </div>
          <div class="px-6 py-4 border-t border-gray-200 flex justify-end gap-3">
            <button
              @click="showEditModal = false; editingFK = null"
              class="px-4 py-2 text-gray-600 hover:text-gray-800"
            >
              Cancel
            </button>
            <button
              @click="updateRelationship"
              class="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700"
            >
              Save
            </button>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- Sync Result Modal -->
    <Teleport to="body">
      <div
        v-if="showSyncResult && syncResult"
        class="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50"
        @click.self="showSyncResult = false"
      >
        <div class="bg-white rounded-lg shadow-xl w-full max-w-md mx-4">
          <div class="px-6 py-4 border-b border-gray-200 bg-green-50">
            <div class="flex items-center gap-3">
              <span class="text-2xl">&#9889;</span>
              <h3 class="text-lg font-semibold">Auto Inference Complete</h3>
            </div>
          </div>
          <div class="px-6 py-4">
            <div class="grid grid-cols-3 gap-4 text-center">
              <div class="bg-green-50 rounded-lg p-3">
                <div class="text-2xl font-bold text-green-600">{{ syncResult.created }}</div>
                <div class="text-sm text-gray-500">Created</div>
              </div>
              <div class="bg-blue-50 rounded-lg p-3">
                <div class="text-2xl font-bold text-blue-600">{{ syncResult.updated }}</div>
                <div class="text-sm text-gray-500">Updated</div>
              </div>
              <div class="bg-gray-50 rounded-lg p-3">
                <div class="text-2xl font-bold text-gray-600">{{ syncResult.skipped }}</div>
                <div class="text-sm text-gray-500">Skipped</div>
              </div>
            </div>
          </div>
          <div class="px-6 py-4 border-t border-gray-200 flex justify-end">
            <button
              @click="showSyncResult = false"
              class="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700"
            >
              Close
            </button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>
