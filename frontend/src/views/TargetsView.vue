<script setup lang="ts">
import { ref, onMounted, computed } from 'vue'
import { useTargetsStore, type TargetDatabase, type TargetDatabaseCreate, type TargetDatabaseUpdate } from '@/stores/targets'

const store = useTargetsStore()

const showCreateModal = ref(false)
const showEditModal = ref(false)
const showDeleteConfirm = ref(false)
const selectedTarget = ref<TargetDatabase | null>(null)

// Form data
const formData = ref<TargetDatabaseCreate>({
  name: '',
  display_name: '',
  description: '',
  connection_url: '',
  db_type: 'postgresql',
  schema_name: 'public',
  is_default: false,
})

const resetForm = () => {
  formData.value = {
    name: '',
    display_name: '',
    description: '',
    connection_url: '',
    db_type: 'postgresql',
    schema_name: 'public',
    is_default: false,
  }
}

onMounted(async () => {
  await store.fetchTargets(true) // Include inactive
})

const openCreateModal = () => {
  resetForm()
  showCreateModal.value = true
}

const openEditModal = (target: TargetDatabase) => {
  selectedTarget.value = target
  formData.value = {
    name: target.name,
    display_name: target.display_name,
    description: target.description || '',
    connection_url: target.connection_url,
    db_type: target.db_type,
    schema_name: target.schema_name,
    is_default: target.is_default,
  }
  showEditModal.value = true
}

const openDeleteConfirm = (target: TargetDatabase) => {
  selectedTarget.value = target
  showDeleteConfirm.value = true
}

const handleCreate = async () => {
  try {
    await store.createTarget(formData.value)
    showCreateModal.value = false
    resetForm()
  } catch (err) {
    console.error('Error creating target:', err)
  }
}

const handleUpdate = async () => {
  if (!selectedTarget.value) return

  try {
    const updateData: TargetDatabaseUpdate = {
      display_name: formData.value.display_name,
      description: formData.value.description || undefined,
      connection_url: formData.value.connection_url,
      db_type: formData.value.db_type,
      schema_name: formData.value.schema_name,
    }
    await store.updateTarget(selectedTarget.value.id, updateData)
    showEditModal.value = false
    selectedTarget.value = null
  } catch (err) {
    console.error('Error updating target:', err)
  }
}

const handleDelete = async () => {
  if (!selectedTarget.value) return

  try {
    await store.deleteTarget(selectedTarget.value.id)
    showDeleteConfirm.value = false
    selectedTarget.value = null
  } catch (err) {
    console.error('Error deleting target:', err)
  }
}

const handleSetDefault = async (target: TargetDatabase) => {
  try {
    await store.setDefault(target.id)
  } catch (err) {
    console.error('Error setting default:', err)
  }
}

const handleTestConnection = async (target: TargetDatabase) => {
  try {
    await store.testConnection(target.id)
  } catch (err) {
    console.error('Error testing connection:', err)
  }
}

const handleViewStats = async (target: TargetDatabase) => {
  selectedTarget.value = target
  await store.fetchTargetStats(target.id)
}

const maskConnectionUrl = (url: string) => {
  try {
    // Mask the password in the connection URL
    const match = url.match(/^(postgresql\+asyncpg:\/\/[^:]+:)([^@]+)(@.+)$/)
    if (match) {
      return `${match[1]}****${match[3]}`
    }
    return url.replace(/:\/\/([^:]+):([^@]+)@/, '://$1:****@')
  } catch {
    return '***'
  }
}
</script>

<template>
  <div class="space-y-6">
    <!-- Header -->
    <div class="flex justify-between items-center">
      <div>
        <h1 class="text-2xl font-bold text-gray-900">Target Databases</h1>
        <p class="mt-1 text-sm text-gray-500">
          Manage database connections for SQL query generation
        </p>
      </div>
      <button
        @click="openCreateModal"
        class="inline-flex items-center px-4 py-2 border border-transparent text-sm font-medium rounded-md shadow-sm text-white bg-primary-600 hover:bg-primary-700 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-primary-500"
      >
        <svg xmlns="http://www.w3.org/2000/svg" class="h-5 w-5 mr-2" fill="none" viewBox="0 0 24 24" stroke="currentColor">
          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 4v16m8-8H4" />
        </svg>
        Add Target
      </button>
    </div>

    <!-- Error Message -->
    <div v-if="store.error" class="bg-red-50 border border-red-200 rounded-md p-4">
      <div class="flex">
        <div class="flex-shrink-0">
          <svg class="h-5 w-5 text-red-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
          </svg>
        </div>
        <div class="ml-3">
          <p class="text-sm text-red-700">{{ store.error }}</p>
        </div>
        <div class="ml-auto">
          <button @click="store.clearError" class="text-red-500 hover:text-red-700">
            <svg class="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        </div>
      </div>
    </div>

    <!-- Loading -->
    <div v-if="store.isLoading" class="flex justify-center py-12">
      <div class="animate-spin h-8 w-8 border-4 border-primary-500 border-t-transparent rounded-full"></div>
    </div>

    <!-- Target Cards -->
    <div v-else class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
      <div
        v-for="target in store.targets"
        :key="target.id"
        class="bg-white rounded-lg shadow-sm border border-gray-200 hover:shadow-md transition-shadow"
        :class="{ 'ring-2 ring-primary-500': target.is_default }"
      >
        <div class="p-6">
          <!-- Header -->
          <div class="flex items-start justify-between">
            <div>
              <h3 class="text-lg font-semibold text-gray-900">{{ target.display_name }}</h3>
              <p class="text-sm text-gray-500 font-mono">{{ target.name }}</p>
            </div>
            <div class="flex items-center space-x-2">
              <span
                v-if="target.is_default"
                class="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-primary-100 text-primary-800"
              >
                Default
              </span>
              <span
                :class="[
                  'inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium',
                  target.is_active ? 'bg-green-100 text-green-800' : 'bg-gray-100 text-gray-800',
                ]"
              >
                {{ target.is_active ? 'Active' : 'Inactive' }}
              </span>
            </div>
          </div>

          <!-- Description -->
          <p v-if="target.description" class="mt-2 text-sm text-gray-600">
            {{ target.description }}
          </p>

          <!-- Connection Info -->
          <div class="mt-4 space-y-2">
            <div class="flex items-center text-sm text-gray-500">
              <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4 mr-2" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 7v10c0 2.21 3.582 4 8 4s8-1.79 8-4V7M4 7c0 2.21 3.582 4 8 4s8-1.79 8-4M4 7c0-2.21 3.582-4 8-4s8 1.79 8 4" />
              </svg>
              <span class="font-mono text-xs truncate">{{ maskConnectionUrl(target.connection_url) }}</span>
            </div>
            <div class="flex items-center text-sm text-gray-500">
              <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4 mr-2" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 11H5m14 0a2 2 0 012 2v6a2 2 0 01-2 2H5a2 2 0 01-2-2v-6a2 2 0 012-2m14 0V9a2 2 0 00-2-2M5 11V9a2 2 0 012-2m0 0V5a2 2 0 012-2h6a2 2 0 012 2v2M7 7h10" />
              </svg>
              <span>{{ target.db_type }} / {{ target.schema_name }}</span>
            </div>
          </div>

          <!-- Actions -->
          <div class="mt-6 flex flex-wrap gap-2">
            <button
              @click="handleTestConnection(target)"
              :disabled="store.isTesting"
              class="inline-flex items-center px-3 py-1.5 border border-gray-300 text-xs font-medium rounded-md text-gray-700 bg-white hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-primary-500 disabled:opacity-50"
            >
              <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4 mr-1" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
              </svg>
              Test
            </button>
            <button
              v-if="!target.is_default && target.is_active"
              @click="handleSetDefault(target)"
              :disabled="store.isSaving"
              class="inline-flex items-center px-3 py-1.5 border border-gray-300 text-xs font-medium rounded-md text-gray-700 bg-white hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-primary-500 disabled:opacity-50"
            >
              Set Default
            </button>
            <button
              @click="openEditModal(target)"
              class="inline-flex items-center px-3 py-1.5 border border-gray-300 text-xs font-medium rounded-md text-gray-700 bg-white hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-primary-500"
            >
              <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4 mr-1" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z" />
              </svg>
              Edit
            </button>
            <button
              v-if="!target.is_default"
              @click="openDeleteConfirm(target)"
              class="inline-flex items-center px-3 py-1.5 border border-red-300 text-xs font-medium rounded-md text-red-700 bg-white hover:bg-red-50 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-red-500"
            >
              <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4 mr-1" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" />
              </svg>
              Delete
            </button>
          </div>

          <!-- Test Result -->
          <div v-if="store.testResult && selectedTarget?.id === target.id" class="mt-4 p-3 rounded-md" :class="store.testResult.success ? 'bg-green-50' : 'bg-red-50'">
            <div class="flex items-center">
              <svg v-if="store.testResult.success" class="h-5 w-5 text-green-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7" />
              </svg>
              <svg v-else class="h-5 w-5 text-red-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12" />
              </svg>
              <span class="ml-2 text-sm" :class="store.testResult.success ? 'text-green-700' : 'text-red-700'">
                {{ store.testResult.message }}
                <span v-if="store.testResult.latency_ms" class="text-gray-500">({{ store.testResult.latency_ms }}ms)</span>
              </span>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- Empty State -->
    <div v-if="!store.isLoading && store.targets.length === 0" class="text-center py-12">
      <svg xmlns="http://www.w3.org/2000/svg" class="mx-auto h-12 w-12 text-gray-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 7v10c0 2.21 3.582 4 8 4s8-1.79 8-4V7M4 7c0 2.21 3.582 4 8 4s8-1.79 8-4M4 7c0-2.21 3.582-4 8-4s8 1.79 8 4" />
      </svg>
      <h3 class="mt-2 text-sm font-medium text-gray-900">No targets configured</h3>
      <p class="mt-1 text-sm text-gray-500">Get started by adding a target database.</p>
      <button
        @click="openCreateModal"
        class="mt-4 inline-flex items-center px-4 py-2 border border-transparent text-sm font-medium rounded-md shadow-sm text-white bg-primary-600 hover:bg-primary-700"
      >
        Add Target
      </button>
    </div>

    <!-- Create Modal -->
    <div v-if="showCreateModal" class="fixed inset-0 bg-gray-500 bg-opacity-75 flex items-center justify-center z-50">
      <div class="bg-white rounded-lg shadow-xl max-w-lg w-full mx-4">
        <div class="px-6 py-4 border-b border-gray-200">
          <h3 class="text-lg font-medium text-gray-900">Add Target Database</h3>
        </div>
        <div class="px-6 py-4 space-y-4">
          <div>
            <label class="block text-sm font-medium text-gray-700">Name (identifier)</label>
            <input
              v-model="formData.name"
              type="text"
              placeholder="e.g., vmsworks_prod"
              pattern="^[a-z0-9_]+$"
              class="mt-1 block w-full border-gray-300 rounded-md shadow-sm focus:ring-primary-500 focus:border-primary-500 sm:text-sm"
            />
            <p class="mt-1 text-xs text-gray-500">Lowercase letters, numbers, and underscores only</p>
          </div>
          <div>
            <label class="block text-sm font-medium text-gray-700">Display Name</label>
            <input
              v-model="formData.display_name"
              type="text"
              placeholder="e.g., VMS Works Production"
              class="mt-1 block w-full border-gray-300 rounded-md shadow-sm focus:ring-primary-500 focus:border-primary-500 sm:text-sm"
            />
          </div>
          <div>
            <label class="block text-sm font-medium text-gray-700">Connection URL</label>
            <input
              v-model="formData.connection_url"
              type="text"
              placeholder="postgresql+asyncpg://user:pass@host:5432/db"
              class="mt-1 block w-full border-gray-300 rounded-md shadow-sm focus:ring-primary-500 focus:border-primary-500 sm:text-sm font-mono text-xs"
            />
          </div>
          <div class="grid grid-cols-2 gap-4">
            <div>
              <label class="block text-sm font-medium text-gray-700">DB Type</label>
              <select
                v-model="formData.db_type"
                class="mt-1 block w-full border-gray-300 rounded-md shadow-sm focus:ring-primary-500 focus:border-primary-500 sm:text-sm"
              >
                <option value="postgresql">PostgreSQL</option>
                <option value="mysql">MySQL</option>
                <option value="mssql">SQL Server</option>
              </select>
            </div>
            <div>
              <label class="block text-sm font-medium text-gray-700">Schema</label>
              <input
                v-model="formData.schema_name"
                type="text"
                class="mt-1 block w-full border-gray-300 rounded-md shadow-sm focus:ring-primary-500 focus:border-primary-500 sm:text-sm"
              />
            </div>
          </div>
          <div>
            <label class="block text-sm font-medium text-gray-700">Description</label>
            <textarea
              v-model="formData.description"
              rows="2"
              class="mt-1 block w-full border-gray-300 rounded-md shadow-sm focus:ring-primary-500 focus:border-primary-500 sm:text-sm"
            ></textarea>
          </div>
          <div class="flex items-center">
            <input
              v-model="formData.is_default"
              type="checkbox"
              id="is_default"
              class="h-4 w-4 text-primary-600 focus:ring-primary-500 border-gray-300 rounded"
            />
            <label for="is_default" class="ml-2 block text-sm text-gray-900">Set as default target</label>
          </div>
        </div>
        <div class="px-6 py-4 bg-gray-50 flex justify-end space-x-3 rounded-b-lg">
          <button
            @click="showCreateModal = false"
            class="px-4 py-2 border border-gray-300 rounded-md text-sm font-medium text-gray-700 hover:bg-gray-50"
          >
            Cancel
          </button>
          <button
            @click="handleCreate"
            :disabled="store.isSaving || !formData.name || !formData.display_name || !formData.connection_url"
            class="px-4 py-2 border border-transparent rounded-md shadow-sm text-sm font-medium text-white bg-primary-600 hover:bg-primary-700 disabled:opacity-50"
          >
            {{ store.isSaving ? 'Creating...' : 'Create' }}
          </button>
        </div>
      </div>
    </div>

    <!-- Edit Modal -->
    <div v-if="showEditModal && selectedTarget" class="fixed inset-0 bg-gray-500 bg-opacity-75 flex items-center justify-center z-50">
      <div class="bg-white rounded-lg shadow-xl max-w-lg w-full mx-4">
        <div class="px-6 py-4 border-b border-gray-200">
          <h3 class="text-lg font-medium text-gray-900">Edit Target Database</h3>
        </div>
        <div class="px-6 py-4 space-y-4">
          <div>
            <label class="block text-sm font-medium text-gray-700">Name (identifier)</label>
            <input
              :value="formData.name"
              type="text"
              disabled
              class="mt-1 block w-full bg-gray-100 border-gray-300 rounded-md shadow-sm sm:text-sm"
            />
            <p class="mt-1 text-xs text-gray-500">Name cannot be changed after creation</p>
          </div>
          <div>
            <label class="block text-sm font-medium text-gray-700">Display Name</label>
            <input
              v-model="formData.display_name"
              type="text"
              class="mt-1 block w-full border-gray-300 rounded-md shadow-sm focus:ring-primary-500 focus:border-primary-500 sm:text-sm"
            />
          </div>
          <div>
            <label class="block text-sm font-medium text-gray-700">Connection URL</label>
            <input
              v-model="formData.connection_url"
              type="text"
              class="mt-1 block w-full border-gray-300 rounded-md shadow-sm focus:ring-primary-500 focus:border-primary-500 sm:text-sm font-mono text-xs"
            />
          </div>
          <div class="grid grid-cols-2 gap-4">
            <div>
              <label class="block text-sm font-medium text-gray-700">DB Type</label>
              <select
                v-model="formData.db_type"
                class="mt-1 block w-full border-gray-300 rounded-md shadow-sm focus:ring-primary-500 focus:border-primary-500 sm:text-sm"
              >
                <option value="postgresql">PostgreSQL</option>
                <option value="mysql">MySQL</option>
                <option value="mssql">SQL Server</option>
              </select>
            </div>
            <div>
              <label class="block text-sm font-medium text-gray-700">Schema</label>
              <input
                v-model="formData.schema_name"
                type="text"
                class="mt-1 block w-full border-gray-300 rounded-md shadow-sm focus:ring-primary-500 focus:border-primary-500 sm:text-sm"
              />
            </div>
          </div>
          <div>
            <label class="block text-sm font-medium text-gray-700">Description</label>
            <textarea
              v-model="formData.description"
              rows="2"
              class="mt-1 block w-full border-gray-300 rounded-md shadow-sm focus:ring-primary-500 focus:border-primary-500 sm:text-sm"
            ></textarea>
          </div>
        </div>
        <div class="px-6 py-4 bg-gray-50 flex justify-end space-x-3 rounded-b-lg">
          <button
            @click="showEditModal = false; selectedTarget = null"
            class="px-4 py-2 border border-gray-300 rounded-md text-sm font-medium text-gray-700 hover:bg-gray-50"
          >
            Cancel
          </button>
          <button
            @click="handleUpdate"
            :disabled="store.isSaving"
            class="px-4 py-2 border border-transparent rounded-md shadow-sm text-sm font-medium text-white bg-primary-600 hover:bg-primary-700 disabled:opacity-50"
          >
            {{ store.isSaving ? 'Saving...' : 'Save Changes' }}
          </button>
        </div>
      </div>
    </div>

    <!-- Delete Confirmation -->
    <div v-if="showDeleteConfirm && selectedTarget" class="fixed inset-0 bg-gray-500 bg-opacity-75 flex items-center justify-center z-50">
      <div class="bg-white rounded-lg shadow-xl max-w-md w-full mx-4">
        <div class="px-6 py-4">
          <div class="flex items-center">
            <div class="flex-shrink-0 h-10 w-10 rounded-full bg-red-100 flex items-center justify-center">
              <svg class="h-6 w-6 text-red-600" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
              </svg>
            </div>
            <div class="ml-4">
              <h3 class="text-lg font-medium text-gray-900">Delete Target</h3>
              <p class="mt-1 text-sm text-gray-500">
                Are you sure you want to delete <strong>{{ selectedTarget.display_name }}</strong>?
                This will also delete all associated schema descriptions, FK relationships, and keyword mappings.
              </p>
            </div>
          </div>
        </div>
        <div class="px-6 py-4 bg-gray-50 flex justify-end space-x-3 rounded-b-lg">
          <button
            @click="showDeleteConfirm = false; selectedTarget = null"
            class="px-4 py-2 border border-gray-300 rounded-md text-sm font-medium text-gray-700 hover:bg-gray-50"
          >
            Cancel
          </button>
          <button
            @click="handleDelete"
            :disabled="store.isSaving"
            class="px-4 py-2 border border-transparent rounded-md shadow-sm text-sm font-medium text-white bg-red-600 hover:bg-red-700 disabled:opacity-50"
          >
            {{ store.isSaving ? 'Deleting...' : 'Delete' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
