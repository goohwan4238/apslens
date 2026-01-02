import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { useTargetsStore } from './targets'

export interface KeywordMapping {
  id: string
  canonical_keyword: string
  synonyms: string[]
  mapped_tables: string[]
  priority: number
  description?: string
  is_active: boolean
  metadata: Record<string, unknown>
  created_at?: string
  updated_at?: string
  current_version: number
}

export interface KeywordMappingHistory {
  id: string
  keyword_mapping_id: string
  version: number
  synonyms: string[]
  mapped_tables: string[]
  priority: number
  change_reason?: string
  changed_by?: string
  created_at?: string
}

export interface KeywordMappingCreateRequest {
  canonical_keyword: string
  synonyms?: string[]
  mapped_tables: string[]
  priority?: number
  description?: string
  metadata?: Record<string, unknown>
}

export interface KeywordMappingUpdateRequest {
  synonyms?: string[]
  mapped_tables?: string[]
  priority?: number
  description?: string
  metadata?: Record<string, unknown>
  change_reason?: string
  changed_by?: string
}

export interface HybridSearchResult {
  table_name: string
  combined_score: number
  keyword_score: number
  vector_score: number
  matched_keywords: string[]
  content?: string
}

export const useKeywordMappingsStore = defineStore('keywordMappings', () => {
  const mappings = ref<KeywordMapping[]>([])
  const currentMapping = ref<KeywordMapping | null>(null)
  const currentHistory = ref<KeywordMappingHistory[]>([])
  const searchResults = ref<HybridSearchResult[]>([])
  const isLoading = ref(false)
  const isSaving = ref(false)
  const isSearching = ref(false)
  const error = ref<string | null>(null)

  const sortedMappings = computed(() => {
    return [...mappings.value].sort((a, b) => {
      // Sort by priority (desc), then by canonical_keyword (asc)
      if (b.priority !== a.priority) {
        return b.priority - a.priority
      }
      return a.canonical_keyword.localeCompare(b.canonical_keyword)
    })
  })

  const fetchMappings = async () => {
    isLoading.value = true
    error.value = null

    try {
      const targetsStore = useTargetsStore()
      const targetId = targetsStore.getCurrentTargetId()
      const url = targetId ? `/api/keyword-mappings?target_id=${targetId}` : '/api/keyword-mappings'
      const response = await fetch(url)
      if (!response.ok) {
        throw new Error('Failed to fetch keyword mappings')
      }

      const data = await response.json()
      mappings.value = data.mappings
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error fetching keyword mappings:', err)
    } finally {
      isLoading.value = false
    }
  }

  const fetchMapping = async (canonicalKeyword: string) => {
    isLoading.value = true
    error.value = null

    try {
      const response = await fetch(`/api/keyword-mappings/${encodeURIComponent(canonicalKeyword)}`)
      if (!response.ok) {
        throw new Error(`Failed to fetch keyword mapping: ${canonicalKeyword}`)
      }

      currentMapping.value = await response.json()
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error fetching keyword mapping:', err)
    } finally {
      isLoading.value = false
    }
  }

  const createMapping = async (create: KeywordMappingCreateRequest) => {
    isSaving.value = true
    error.value = null

    try {
      const targetsStore = useTargetsStore()
      const targetId = targetsStore.getCurrentTargetId()
      const url = targetId
        ? `/api/keyword-mappings?target_id=${targetId}`
        : '/api/keyword-mappings'

      const response = await fetch(url, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(create),
      })

      if (!response.ok) {
        const errorData = await response.json().catch(() => ({}))
        throw new Error(errorData.detail || 'Failed to create keyword mapping')
      }

      const createdMapping = await response.json()
      mappings.value.push(createdMapping)
      currentMapping.value = createdMapping

      return createdMapping
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error creating keyword mapping:', err)
      throw err
    } finally {
      isSaving.value = false
    }
  }

  const updateMapping = async (canonicalKeyword: string, update: KeywordMappingUpdateRequest) => {
    isSaving.value = true
    error.value = null

    try {
      const response = await fetch(`/api/keyword-mappings/${encodeURIComponent(canonicalKeyword)}`, {
        method: 'PUT',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(update),
      })

      if (!response.ok) {
        throw new Error('Failed to update keyword mapping')
      }

      const updatedMapping = await response.json()
      currentMapping.value = updatedMapping

      // Update in list
      const index = mappings.value.findIndex(m => m.canonical_keyword === canonicalKeyword)
      if (index >= 0) {
        mappings.value[index] = updatedMapping
      }

      return updatedMapping
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error updating keyword mapping:', err)
      throw err
    } finally {
      isSaving.value = false
    }
  }

  const deleteMapping = async (canonicalKeyword: string) => {
    isSaving.value = true
    error.value = null

    try {
      const response = await fetch(`/api/keyword-mappings/${encodeURIComponent(canonicalKeyword)}`, {
        method: 'DELETE',
      })

      if (!response.ok) {
        throw new Error('Failed to delete keyword mapping')
      }

      // Remove from list
      mappings.value = mappings.value.filter(m => m.canonical_keyword !== canonicalKeyword)

      if (currentMapping.value?.canonical_keyword === canonicalKeyword) {
        currentMapping.value = null
      }
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error deleting keyword mapping:', err)
      throw err
    } finally {
      isSaving.value = false
    }
  }

  const fetchHistory = async (canonicalKeyword: string) => {
    isLoading.value = true
    error.value = null

    try {
      const response = await fetch(`/api/keyword-mappings/${encodeURIComponent(canonicalKeyword)}/history`)
      if (!response.ok) {
        throw new Error('Failed to fetch history')
      }

      const data = await response.json()
      currentHistory.value = data.history
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error fetching history:', err)
    } finally {
      isLoading.value = false
    }
  }

  const rollback = async (canonicalKeyword: string, version: number, reason?: string) => {
    isSaving.value = true
    error.value = null

    try {
      const response = await fetch(`/api/keyword-mappings/${encodeURIComponent(canonicalKeyword)}/rollback/${version}`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          change_reason: reason || `Rollback to version ${version}`,
        }),
      })

      if (!response.ok) {
        throw new Error('Failed to rollback')
      }

      const updatedMapping = await response.json()
      currentMapping.value = updatedMapping

      // Refresh history
      await fetchHistory(canonicalKeyword)

      return updatedMapping
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error rolling back:', err)
      throw err
    } finally {
      isSaving.value = false
    }
  }

  const hybridSearch = async (query: string, keywordWeight = 0.4, vectorWeight = 0.6, topK = 5) => {
    isSearching.value = true
    error.value = null

    try {
      const params = new URLSearchParams({
        query,
        keyword_weight: keywordWeight.toString(),
        vector_weight: vectorWeight.toString(),
        top_k: topK.toString(),
      })

      const response = await fetch(`/api/keyword-mappings/search/hybrid?${params}`)
      if (!response.ok) {
        throw new Error('Failed to perform hybrid search')
      }

      const data = await response.json()
      searchResults.value = data.results
      return data.results
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error performing hybrid search:', err)
      throw err
    } finally {
      isSearching.value = false
    }
  }

  const clearError = () => {
    error.value = null
  }

  const clearSearchResults = () => {
    searchResults.value = []
  }

  return {
    // State
    mappings,
    currentMapping,
    currentHistory,
    searchResults,
    isLoading,
    isSaving,
    isSearching,
    error,

    // Computed
    sortedMappings,

    // Actions
    fetchMappings,
    fetchMapping,
    createMapping,
    updateMapping,
    deleteMapping,
    fetchHistory,
    rollback,
    hybridSearch,
    clearError,
    clearSearchResults,
  }
})
