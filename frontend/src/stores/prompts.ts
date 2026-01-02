import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { useTargetsStore } from './targets'

export interface Prompt {
  id: string
  target_id?: string | null
  key: string
  name: string
  description?: string
  content: string
  temperature: number
  is_active: boolean
  metadata: Record<string, unknown>
  created_at?: string
  updated_at?: string
  current_version: number
}

export interface PromptHistory {
  id: string
  prompt_id: string
  version: number
  content: string
  temperature: number
  metadata: Record<string, unknown>
  change_reason?: string
  changed_by?: string
  created_at?: string
}

export interface PromptUpdateRequest {
  name?: string
  description?: string
  content?: string
  temperature?: number
  metadata?: Record<string, unknown>
  change_reason?: string
  changed_by?: string
}

export interface PromptTestRequest {
  prompt_content?: string
  temperature?: number
  test_input?: Record<string, unknown>
  test_question?: string
}

export interface PromptTestResponse {
  success: boolean
  output?: string
  error?: string
  tokens_used?: number
  execution_time_ms?: number
}

export const usePromptsStore = defineStore('prompts', () => {
  const prompts = ref<Prompt[]>([])
  const currentPrompt = ref<Prompt | null>(null)
  const currentHistory = ref<PromptHistory[]>([])
  const isLoading = ref(false)
  const isSaving = ref(false)
  const isTesting = ref(false)
  const error = ref<string | null>(null)
  const testResult = ref<PromptTestResponse | null>(null)

  const sortedPrompts = computed(() => {
    return [...prompts.value].sort((a, b) => a.key.localeCompare(b.key))
  })

  // Helper to get current target_id
  const getTargetIdParam = () => {
    const targetsStore = useTargetsStore()
    const targetId = targetsStore.getCurrentTargetId()
    return targetId ? `target_id=${targetId}` : ''
  }

  const fetchPrompts = async () => {
    isLoading.value = true
    error.value = null

    try {
      const targetParam = getTargetIdParam()
      const url = targetParam ? `/api/prompts?${targetParam}` : '/api/prompts'
      const response = await fetch(url)
      if (!response.ok) {
        throw new Error('Failed to fetch prompts')
      }

      const data = await response.json()
      prompts.value = data.prompts
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error fetching prompts:', err)
    } finally {
      isLoading.value = false
    }
  }

  const fetchPrompt = async (key: string) => {
    isLoading.value = true
    error.value = null

    try {
      const targetParam = getTargetIdParam()
      const url = targetParam ? `/api/prompts/${key}?${targetParam}` : `/api/prompts/${key}`
      const response = await fetch(url)
      if (!response.ok) {
        throw new Error(`Failed to fetch prompt: ${key}`)
      }

      currentPrompt.value = await response.json()
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error fetching prompt:', err)
    } finally {
      isLoading.value = false
    }
  }

  const updatePrompt = async (key: string, update: PromptUpdateRequest) => {
    isSaving.value = true
    error.value = null

    try {
      const targetParam = getTargetIdParam()
      const url = targetParam ? `/api/prompts/${key}?${targetParam}` : `/api/prompts/${key}`
      const response = await fetch(url, {
        method: 'PUT',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(update),
      })

      if (!response.ok) {
        throw new Error('Failed to update prompt')
      }

      const updatedPrompt = await response.json()
      currentPrompt.value = updatedPrompt

      // Refresh prompts list to include the new target-specific prompt
      await fetchPrompts()

      return updatedPrompt
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error updating prompt:', err)
      throw err
    } finally {
      isSaving.value = false
    }
  }

  const fetchHistory = async (key: string) => {
    isLoading.value = true
    error.value = null

    try {
      const targetParam = getTargetIdParam()
      const url = targetParam ? `/api/prompts/${key}/history?${targetParam}` : `/api/prompts/${key}/history`
      const response = await fetch(url)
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

  const rollback = async (key: string, version: number, reason?: string) => {
    isSaving.value = true
    error.value = null

    try {
      const targetParam = getTargetIdParam()
      const url = targetParam
        ? `/api/prompts/${key}/rollback/${version}?${targetParam}`
        : `/api/prompts/${key}/rollback/${version}`
      const response = await fetch(url, {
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

      const updatedPrompt = await response.json()
      currentPrompt.value = updatedPrompt

      // Refresh history
      await fetchHistory(key)

      return updatedPrompt
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error rolling back:', err)
      throw err
    } finally {
      isSaving.value = false
    }
  }

  const testPrompt = async (key: string, request: PromptTestRequest) => {
    isTesting.value = true
    testResult.value = null
    error.value = null

    try {
      const targetParam = getTargetIdParam()
      const url = targetParam ? `/api/prompts/${key}/test?${targetParam}` : `/api/prompts/${key}/test`
      const response = await fetch(url, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(request),
      })

      if (!response.ok) {
        throw new Error('Failed to test prompt')
      }

      testResult.value = await response.json()
      return testResult.value
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Unknown error'
      console.error('Error testing prompt:', err)
      throw err
    } finally {
      isTesting.value = false
    }
  }

  const clearTestResult = () => {
    testResult.value = null
  }

  const clearError = () => {
    error.value = null
  }

  return {
    // State
    prompts,
    currentPrompt,
    currentHistory,
    isLoading,
    isSaving,
    isTesting,
    error,
    testResult,

    // Computed
    sortedPrompts,

    // Actions
    fetchPrompts,
    fetchPrompt,
    updatePrompt,
    fetchHistory,
    rollback,
    testPrompt,
    clearTestResult,
    clearError,
  }
})
