import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { useTargetsStore } from './targets'

export interface SchemaDescription {
  id: string
  table_name: string
  column_name?: string | null
  description: string
  keywords: string[]
  created_at?: string
  updated_at?: string
}

export interface TableDescriptions {
  table_name: string
  table_description: SchemaDescription | null
  column_descriptions: SchemaDescription[]
}

export interface DescriptionSaveRequest {
  description: string
  keywords: string[]
}

export interface DescriptionSaveResponse {
  success: boolean
  description: SchemaDescription
  vector_updated: boolean
}

export interface ImportResult {
  success: boolean
  total_rows: number
  imported: number
  updated: number
  skipped: number
  errors: string[]
}

export const useSchemaDescriptionsStore = defineStore('schemaDescriptions', () => {
  const descriptions = ref<SchemaDescription[]>([])
  const tableDescriptions = ref<Map<string, TableDescriptions>>(new Map())
  const isLoading = ref(false)
  const isSaving = ref(false)
  const error = ref<string | null>(null)

  // Group descriptions by table
  const descriptionsByTable = computed(() => {
    const grouped = new Map<string, SchemaDescription[]>()
    for (const desc of descriptions.value) {
      const list = grouped.get(desc.table_name) || []
      list.push(desc)
      grouped.set(desc.table_name, list)
    }
    return grouped
  })

  const fetchAllDescriptions = async () => {
    isLoading.value = true
    error.value = null

    try {
      const targetsStore = useTargetsStore()
      const targetId = targetsStore.getCurrentTargetId()
      const url = targetId ? `/api/schema/descriptions?target_id=${targetId}` : '/api/schema/descriptions'
      const response = await fetch(url)
      if (!response.ok) {
        throw new Error('Failed to fetch descriptions')
      }

      descriptions.value = await response.json()
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error fetching descriptions:', err)
    } finally {
      isLoading.value = false
    }
  }

  const fetchTableDescriptions = async (tableName: string): Promise<TableDescriptions | null> => {
    isLoading.value = true
    error.value = null

    try {
      const response = await fetch(`/api/schema/descriptions/${encodeURIComponent(tableName)}`)
      if (!response.ok) {
        throw new Error(`Failed to fetch descriptions for table: ${tableName}`)
      }

      const data: TableDescriptions = await response.json()
      tableDescriptions.value.set(tableName, data)
      return data
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error fetching table descriptions:', err)
      return null
    } finally {
      isLoading.value = false
    }
  }

  const saveTableDescription = async (
    tableName: string,
    description: string,
    keywords: string[]
  ): Promise<DescriptionSaveResponse | null> => {
    isSaving.value = true
    error.value = null

    try {
      const response = await fetch(`/api/schema/descriptions/${encodeURIComponent(tableName)}`, {
        method: 'PUT',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ description, keywords }),
      })

      if (!response.ok) {
        const errorData = await response.json().catch(() => ({}))
        throw new Error(errorData.detail || 'Failed to save table description')
      }

      const result: DescriptionSaveResponse = await response.json()

      // Update local cache
      await fetchTableDescriptions(tableName)
      await fetchAllDescriptions()

      return result
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error saving table description:', err)
      throw err
    } finally {
      isSaving.value = false
    }
  }

  const saveColumnDescription = async (
    tableName: string,
    columnName: string,
    description: string,
    keywords: string[]
  ): Promise<DescriptionSaveResponse | null> => {
    isSaving.value = true
    error.value = null

    try {
      const response = await fetch(
        `/api/schema/descriptions/${encodeURIComponent(tableName)}/${encodeURIComponent(columnName)}`,
        {
          method: 'PUT',
          headers: {
            'Content-Type': 'application/json',
          },
          body: JSON.stringify({ description, keywords }),
        }
      )

      if (!response.ok) {
        const errorData = await response.json().catch(() => ({}))
        throw new Error(errorData.detail || 'Failed to save column description')
      }

      const result: DescriptionSaveResponse = await response.json()

      // Update local cache
      await fetchTableDescriptions(tableName)
      await fetchAllDescriptions()

      return result
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error saving column description:', err)
      throw err
    } finally {
      isSaving.value = false
    }
  }

  const deleteTableDescription = async (tableName: string): Promise<boolean> => {
    isSaving.value = true
    error.value = null

    try {
      const response = await fetch(`/api/schema/descriptions/${encodeURIComponent(tableName)}`, {
        method: 'DELETE',
      })

      if (!response.ok) {
        throw new Error('Failed to delete table description')
      }

      // Update local cache
      await fetchTableDescriptions(tableName)
      await fetchAllDescriptions()

      return true
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error deleting table description:', err)
      throw err
    } finally {
      isSaving.value = false
    }
  }

  const deleteColumnDescription = async (tableName: string, columnName: string): Promise<boolean> => {
    isSaving.value = true
    error.value = null

    try {
      const response = await fetch(
        `/api/schema/descriptions/${encodeURIComponent(tableName)}/${encodeURIComponent(columnName)}`,
        {
          method: 'DELETE',
        }
      )

      if (!response.ok) {
        throw new Error('Failed to delete column description')
      }

      // Update local cache
      await fetchTableDescriptions(tableName)
      await fetchAllDescriptions()

      return true
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error deleting column description:', err)
      throw err
    } finally {
      isSaving.value = false
    }
  }

  const getDescription = (tableName: string, columnName?: string | null): SchemaDescription | undefined => {
    const tableData = tableDescriptions.value.get(tableName)
    if (!tableData) return undefined

    if (columnName) {
      return tableData.column_descriptions.find(d => d.column_name === columnName)
    } else {
      return tableData.table_description || undefined
    }
  }

  const clearError = () => {
    error.value = null
  }

  const exportToExcel = async (): Promise<void> => {
    try {
      const targetsStore = useTargetsStore()
      const targetId = targetsStore.getCurrentTargetId()
      const apiUrl = targetId ? `/api/schema/descriptions/export?target_id=${targetId}` : '/api/schema/descriptions/export'
      const response = await fetch(apiUrl)
      if (!response.ok) {
        throw new Error('Failed to export descriptions')
      }

      // Get filename from Content-Disposition header
      const contentDisposition = response.headers.get('Content-Disposition')
      let filename = 'schema_descriptions.xlsx'
      if (contentDisposition) {
        const match = contentDisposition.match(/filename="(.+)"/)
        if (match) {
          filename = match[1]
        }
      }

      // Download the file
      const blob = await response.blob()
      const url = window.URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = filename
      document.body.appendChild(a)
      a.click()
      window.URL.revokeObjectURL(url)
      document.body.removeChild(a)
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error exporting descriptions:', err)
      throw err
    }
  }

  const importFromExcel = async (file: File): Promise<ImportResult> => {
    isLoading.value = true
    error.value = null

    try {
      const targetsStore = useTargetsStore()
      const targetId = targetsStore.getCurrentTargetId()

      const formData = new FormData()
      formData.append('file', file)

      const apiUrl = targetId ? `/api/schema/descriptions/import?target_id=${targetId}` : '/api/schema/descriptions/import'
      const response = await fetch(apiUrl, {
        method: 'POST',
        body: formData,
      })

      if (!response.ok) {
        const errorData = await response.json().catch(() => ({}))
        throw new Error(errorData.detail || 'Failed to import descriptions')
      }

      const result: ImportResult = await response.json()

      // Refresh descriptions after import
      await fetchAllDescriptions()

      return result
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error importing descriptions:', err)
      throw err
    } finally {
      isLoading.value = false
    }
  }

  return {
    // State
    descriptions,
    tableDescriptions,
    isLoading,
    isSaving,
    error,

    // Computed
    descriptionsByTable,

    // Actions
    fetchAllDescriptions,
    fetchTableDescriptions,
    saveTableDescription,
    saveColumnDescription,
    deleteTableDescription,
    deleteColumnDescription,
    getDescription,
    clearError,
    exportToExcel,
    importFromExcel,
  }
})
