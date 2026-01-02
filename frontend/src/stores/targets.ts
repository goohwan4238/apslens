import { defineStore } from 'pinia'
import { ref, computed } from 'vue'

export interface TargetDatabase {
  id: string
  name: string
  display_name: string
  description?: string
  connection_url: string
  sync_connection_url?: string
  db_type: string
  schema_name: string
  is_active: boolean
  is_default: boolean
  metadata: Record<string, unknown>
  created_at?: string
  updated_at?: string
}

export interface TargetDatabaseCreate {
  name: string
  display_name: string
  description?: string
  connection_url: string
  sync_connection_url?: string
  db_type?: string
  schema_name?: string
  is_default?: boolean
  metadata?: Record<string, unknown>
}

export interface TargetDatabaseUpdate {
  display_name?: string
  description?: string
  connection_url?: string
  sync_connection_url?: string
  db_type?: string
  schema_name?: string
  is_active?: boolean
  metadata?: Record<string, unknown>
}

export interface ConnectionTestResult {
  success: boolean
  message: string
  details?: Record<string, unknown>
  latency_ms?: number
}

export interface TargetStats {
  target_id: string
  target_name: string
  display_name: string
  table_count: number
  column_count: number
  schema_description_count: number
  fk_relationship_count: number
  keyword_mapping_count: number
  query_history_count: number
  golden_sample_count: number
  last_sync_at?: string
}

export const useTargetsStore = defineStore('targets', () => {
  const targets = ref<TargetDatabase[]>([])
  const currentTarget = ref<TargetDatabase | null>(null)
  const currentStats = ref<TargetStats | null>(null)
  const isLoading = ref(false)
  const isSaving = ref(false)
  const isTesting = ref(false)
  const error = ref<string | null>(null)
  const testResult = ref<ConnectionTestResult | null>(null)

  // Get sorted active targets
  const activeTargets = computed(() => {
    return targets.value
      .filter(t => t.is_active)
      .sort((a, b) => {
        // Default first, then alphabetically
        if (a.is_default && !b.is_default) return -1
        if (!a.is_default && b.is_default) return 1
        return a.display_name.localeCompare(b.display_name)
      })
  })

  // Get the default target
  const defaultTarget = computed(() => {
    return targets.value.find(t => t.is_default && t.is_active) || null
  })

  // Fetch all targets
  const fetchTargets = async (includeInactive = false) => {
    isLoading.value = true
    error.value = null

    try {
      const response = await fetch(`/api/targets?include_inactive=${includeInactive}`)
      if (!response.ok) {
        throw new Error('Failed to fetch targets')
      }

      const data = await response.json()
      targets.value = data.targets

      // Set current target to default if not set
      if (!currentTarget.value && defaultTarget.value) {
        currentTarget.value = defaultTarget.value
      }
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error fetching targets:', err)
    } finally {
      isLoading.value = false
    }
  }

  // Fetch default target
  const fetchDefaultTarget = async () => {
    isLoading.value = true
    error.value = null

    try {
      const response = await fetch('/api/targets/default')
      if (!response.ok) {
        if (response.status === 404) {
          // No default target configured
          return null
        }
        throw new Error('Failed to fetch default target')
      }

      const target = await response.json()
      currentTarget.value = target
      return target
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error fetching default target:', err)
      return null
    } finally {
      isLoading.value = false
    }
  }

  // Fetch a specific target
  const fetchTarget = async (targetId: string) => {
    isLoading.value = true
    error.value = null

    try {
      const response = await fetch(`/api/targets/${targetId}`)
      if (!response.ok) {
        throw new Error(`Failed to fetch target: ${targetId}`)
      }

      return await response.json() as TargetDatabase
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error fetching target:', err)
      return null
    } finally {
      isLoading.value = false
    }
  }

  // Create a new target
  const createTarget = async (data: TargetDatabaseCreate) => {
    isSaving.value = true
    error.value = null

    try {
      const response = await fetch('/api/targets', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(data),
      })

      if (!response.ok) {
        const errorData = await response.json()
        throw new Error(errorData.detail || 'Failed to create target')
      }

      const newTarget = await response.json()
      targets.value.push(newTarget)

      // If this is the new default, update current target
      if (newTarget.is_default) {
        currentTarget.value = newTarget
      }

      return newTarget
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error creating target:', err)
      throw err
    } finally {
      isSaving.value = false
    }
  }

  // Update a target
  const updateTarget = async (targetId: string, data: TargetDatabaseUpdate) => {
    isSaving.value = true
    error.value = null

    try {
      const response = await fetch(`/api/targets/${targetId}`, {
        method: 'PUT',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(data),
      })

      if (!response.ok) {
        throw new Error('Failed to update target')
      }

      const updatedTarget = await response.json()

      // Update in list
      const index = targets.value.findIndex(t => t.id === targetId)
      if (index >= 0) {
        targets.value[index] = updatedTarget
      }

      // Update current target if this is it
      if (currentTarget.value?.id === targetId) {
        currentTarget.value = updatedTarget
      }

      return updatedTarget
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error updating target:', err)
      throw err
    } finally {
      isSaving.value = false
    }
  }

  // Delete a target
  const deleteTarget = async (targetId: string) => {
    isSaving.value = true
    error.value = null

    try {
      const response = await fetch(`/api/targets/${targetId}`, {
        method: 'DELETE',
      })

      if (!response.ok) {
        const errorData = await response.json()
        throw new Error(errorData.detail || 'Failed to delete target')
      }

      // Remove from list
      targets.value = targets.value.filter(t => t.id !== targetId)

      // Clear current target if this was it
      if (currentTarget.value?.id === targetId) {
        currentTarget.value = defaultTarget.value
      }

      return true
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error deleting target:', err)
      throw err
    } finally {
      isSaving.value = false
    }
  }

  // Set a target as default
  const setDefault = async (targetId: string) => {
    isSaving.value = true
    error.value = null

    try {
      const response = await fetch(`/api/targets/${targetId}/set-default`, {
        method: 'POST',
      })

      if (!response.ok) {
        throw new Error('Failed to set default target')
      }

      const updatedTarget = await response.json()

      // Update all targets' is_default flag
      targets.value = targets.value.map(t => ({
        ...t,
        is_default: t.id === targetId,
      }))

      currentTarget.value = updatedTarget

      return updatedTarget
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error setting default target:', err)
      throw err
    } finally {
      isSaving.value = false
    }
  }

  // Test connection
  const testConnection = async (targetId: string, connectionUrl?: string) => {
    isTesting.value = true
    testResult.value = null
    error.value = null

    try {
      const response = await fetch(`/api/targets/${targetId}/test`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(connectionUrl ? { connection_url: connectionUrl } : {}),
      })

      if (!response.ok) {
        throw new Error('Failed to test connection')
      }

      testResult.value = await response.json()
      return testResult.value
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error testing connection:', err)
      throw err
    } finally {
      isTesting.value = false
    }
  }

  // Get target statistics
  const fetchTargetStats = async (targetId: string) => {
    isLoading.value = true
    error.value = null

    try {
      const response = await fetch(`/api/targets/${targetId}/stats`)
      if (!response.ok) {
        throw new Error('Failed to fetch target stats')
      }

      currentStats.value = await response.json()
      return currentStats.value
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error fetching target stats:', err)
      return null
    } finally {
      isLoading.value = false
    }
  }

  // Select a target as current
  const selectTarget = (target: TargetDatabase | null) => {
    currentTarget.value = target
  }

  // Get current target ID (for API calls)
  const getCurrentTargetId = () => {
    return currentTarget.value?.id || null
  }

  const clearError = () => {
    error.value = null
  }

  const clearTestResult = () => {
    testResult.value = null
  }

  return {
    // State
    targets,
    currentTarget,
    currentStats,
    isLoading,
    isSaving,
    isTesting,
    error,
    testResult,

    // Computed
    activeTargets,
    defaultTarget,

    // Actions
    fetchTargets,
    fetchDefaultTarget,
    fetchTarget,
    createTarget,
    updateTarget,
    deleteTarget,
    setDefault,
    testConnection,
    fetchTargetStats,
    selectTarget,
    getCurrentTargetId,
    clearError,
    clearTestResult,
  }
})
