import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { useTargetsStore } from './targets'

export interface StandardColumn {
  id: string
  target_id: string
  base_column: string
  synonyms: string[]
  description?: string
  keywords: string[]
  fk_target_table?: string
  fk_target_column?: string
  display_column?: string
  is_active: boolean
  created_at?: string
  updated_at?: string
}

export interface StandardColumnCreateRequest {
  target_id: string
  base_column: string
  synonyms?: string[]
  description?: string
  keywords?: string[]
  fk_target_table?: string
  fk_target_column?: string
  display_column?: string
}

export interface StandardColumnUpdateRequest {
  synonyms?: string[]
  description?: string
  keywords?: string[]
  fk_target_table?: string
  fk_target_column?: string
  display_column?: string
  is_active?: boolean
}

export interface ApplyResultItem {
  table_name: string
  column_name: string
  target_table?: string
  target_column?: string
  display_column?: string
  description?: string
}

export interface ApplyResult {
  dry_run: boolean
  summary: Record<string, unknown>
  descriptions_to_add: ApplyResultItem[]
  fks_to_add: ApplyResultItem[]
}

export const useStandardColumnsStore = defineStore('standardColumns', () => {
  const columns = ref<StandardColumn[]>([])
  const currentColumn = ref<StandardColumn | null>(null)
  const applyResult = ref<ApplyResult | null>(null)
  const isLoading = ref(false)
  const isSaving = ref(false)
  const isApplying = ref(false)
  const error = ref<string | null>(null)

  const sortedColumns = computed(() => {
    return [...columns.value].sort((a, b) =>
      a.base_column.localeCompare(b.base_column)
    )
  })

  const activeColumns = computed(() => {
    return columns.value.filter(c => c.is_active)
  })

  const fetchColumns = async () => {
    const targetsStore = useTargetsStore()
    const targetId = targetsStore.getCurrentTargetId()

    if (!targetId) {
      error.value = 'No target selected'
      return
    }

    isLoading.value = true
    error.value = null

    try {
      const response = await fetch(`/api/standard-columns?target_id=${targetId}`)
      if (!response.ok) {
        throw new Error('Failed to fetch standard columns')
      }

      const data = await response.json()
      columns.value = data.columns
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error fetching standard columns:', err)
    } finally {
      isLoading.value = false
    }
  }

  const fetchColumn = async (columnId: string) => {
    isLoading.value = true
    error.value = null

    try {
      const response = await fetch(`/api/standard-columns/${columnId}`)
      if (!response.ok) {
        throw new Error('Failed to fetch standard column')
      }

      currentColumn.value = await response.json()
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error fetching standard column:', err)
    } finally {
      isLoading.value = false
    }
  }

  const createColumn = async (create: StandardColumnCreateRequest) => {
    isSaving.value = true
    error.value = null

    try {
      const response = await fetch('/api/standard-columns', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(create),
      })

      if (!response.ok) {
        const errorData = await response.json().catch(() => ({}))
        throw new Error(errorData.detail || 'Failed to create standard column')
      }

      const createdColumn = await response.json()
      columns.value.push(createdColumn)
      currentColumn.value = createdColumn

      return createdColumn
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error creating standard column:', err)
      throw err
    } finally {
      isSaving.value = false
    }
  }

  const updateColumn = async (columnId: string, update: StandardColumnUpdateRequest) => {
    isSaving.value = true
    error.value = null

    try {
      const response = await fetch(`/api/standard-columns/${columnId}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(update),
      })

      if (!response.ok) {
        throw new Error('Failed to update standard column')
      }

      const updatedColumn = await response.json()
      currentColumn.value = updatedColumn

      // Update in list
      const index = columns.value.findIndex(c => c.id === columnId)
      if (index >= 0) {
        columns.value[index] = updatedColumn
      }

      return updatedColumn
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error updating standard column:', err)
      throw err
    } finally {
      isSaving.value = false
    }
  }

  const deleteColumn = async (columnId: string) => {
    isSaving.value = true
    error.value = null

    try {
      const response = await fetch(`/api/standard-columns/${columnId}`, {
        method: 'DELETE',
      })

      if (!response.ok) {
        throw new Error('Failed to delete standard column')
      }

      // Remove from list or mark as inactive
      const index = columns.value.findIndex(c => c.id === columnId)
      if (index >= 0) {
        columns.value[index].is_active = false
      }

      if (currentColumn.value?.id === columnId) {
        currentColumn.value = null
      }
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error deleting standard column:', err)
      throw err
    } finally {
      isSaving.value = false
    }
  }

  const applyColumns = async (dryRun: boolean = true) => {
    const targetsStore = useTargetsStore()
    const targetId = targetsStore.getCurrentTargetId()

    if (!targetId) {
      error.value = 'No target selected'
      return
    }

    isApplying.value = true
    error.value = null

    try {
      const response = await fetch(`/api/standard-columns/apply?target_id=${targetId}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ dry_run: dryRun }),
      })

      if (!response.ok) {
        throw new Error('Failed to apply standard columns')
      }

      applyResult.value = await response.json()
      return applyResult.value
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error applying standard columns:', err)
      throw err
    } finally {
      isApplying.value = false
    }
  }

  const clearError = () => {
    error.value = null
  }

  const clearApplyResult = () => {
    applyResult.value = null
  }

  return {
    // State
    columns,
    currentColumn,
    applyResult,
    isLoading,
    isSaving,
    isApplying,
    error,

    // Computed
    sortedColumns,
    activeColumns,

    // Actions
    fetchColumns,
    fetchColumn,
    createColumn,
    updateColumn,
    deleteColumn,
    applyColumns,
    clearError,
    clearApplyResult,
  }
})
