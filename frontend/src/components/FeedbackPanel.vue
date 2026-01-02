<script setup lang="ts">
import { ref, computed } from 'vue'

const props = defineProps<{
  queryHistoryId: string | null
  currentSql?: string
}>()

const emit = defineEmits<{
  (e: 'submitted'): void
}>()

const rating = ref<number>(0)
const hoveredRating = ref<number>(0)
const feedbackType = ref<'thumbs_up' | 'thumbs_down' | null>(null)
const comment = ref('')
const correctedSql = ref('')
const correctionReason = ref('')
const showCorrectionModal = ref(false)
const isSubmitting = ref(false)
const submitted = ref(false)
const error = ref<string | null>(null)

const displayRating = computed(() => hoveredRating.value || rating.value)

const setRating = (value: number) => {
  rating.value = value
}

const setFeedbackType = (type: 'thumbs_up' | 'thumbs_down') => {
  if (feedbackType.value === type) {
    feedbackType.value = null
  } else {
    feedbackType.value = type
  }
}

const openCorrectionModal = () => {
  correctedSql.value = props.currentSql || ''
  showCorrectionModal.value = true
}

const closeCorrectionModal = () => {
  showCorrectionModal.value = false
}

const submitFeedback = async () => {
  if (!props.queryHistoryId) {
    error.value = 'No query history ID available'
    return
  }

  if (!rating.value && !feedbackType.value && !comment.value && !correctedSql.value) {
    error.value = 'Please provide at least one form of feedback'
    return
  }

  isSubmitting.value = true
  error.value = null

  try {
    const response = await fetch('/api/feedback', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        query_id: props.queryHistoryId,
        rating: rating.value || null,
        is_correct: feedbackType.value !== 'thumbs_down',
        feedback_type: feedbackType.value,
        comment: comment.value || null,
        corrected_sql: correctedSql.value || null,
        correction_reason: correctionReason.value || null,
      }),
    })

    if (!response.ok) {
      const data = await response.json()
      throw new Error(data.detail || 'Failed to submit feedback')
    }

    submitted.value = true
    emit('submitted')

    // Reset after submission
    setTimeout(() => {
      rating.value = 0
      feedbackType.value = null
      comment.value = ''
      correctedSql.value = ''
      correctionReason.value = ''
    }, 2000)
  } catch (err) {
    error.value = err instanceof Error ? err.message : 'Failed to submit feedback'
  } finally {
    isSubmitting.value = false
  }
}

const submitCorrection = async () => {
  if (!props.queryHistoryId || !correctedSql.value) return

  isSubmitting.value = true
  error.value = null

  try {
    const response = await fetch('/api/feedback', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        query_id: props.queryHistoryId,
        feedback_type: 'correction',
        is_correct: false,
        corrected_sql: correctedSql.value,
        correction_reason: correctionReason.value || null,
      }),
    })

    if (!response.ok) {
      const data = await response.json()
      throw new Error(data.detail || 'Failed to submit correction')
    }

    showCorrectionModal.value = false
    submitted.value = true
    emit('submitted')
  } catch (err) {
    error.value = err instanceof Error ? err.message : 'Failed to submit correction'
  } finally {
    isSubmitting.value = false
  }
}
</script>

<template>
  <div v-if="queryHistoryId && !submitted" class="feedback-panel mt-3 p-3 bg-gray-50 rounded-lg border border-gray-200">
    <div class="flex items-center justify-between flex-wrap gap-2">
      <!-- Rating Section -->
      <div class="flex items-center gap-4">
        <!-- Star Rating -->
        <div class="flex items-center gap-1">
          <span class="text-xs text-gray-500 mr-2">Rate:</span>
          <button
            v-for="star in 5"
            :key="star"
            @click="setRating(star)"
            @mouseenter="hoveredRating = star"
            @mouseleave="hoveredRating = 0"
            class="text-lg transition-colors focus:outline-none"
            :class="star <= displayRating ? 'text-yellow-400' : 'text-gray-300 hover:text-yellow-200'"
          >
            ★
          </button>
        </div>

        <!-- Thumbs Up/Down -->
        <div class="flex items-center gap-1 border-l border-gray-300 pl-4">
          <button
            @click="setFeedbackType('thumbs_up')"
            class="p-1.5 rounded hover:bg-green-100 transition-colors"
            :class="feedbackType === 'thumbs_up' ? 'bg-green-100 text-green-600' : 'text-gray-400'"
            title="Correct result"
          >
            👍
          </button>
          <button
            @click="setFeedbackType('thumbs_down')"
            class="p-1.5 rounded hover:bg-red-100 transition-colors"
            :class="feedbackType === 'thumbs_down' ? 'bg-red-100 text-red-600' : 'text-gray-400'"
            title="Incorrect result"
          >
            👎
          </button>
        </div>
      </div>

      <!-- Action Buttons -->
      <div class="flex items-center gap-2">
        <button
          v-if="currentSql"
          @click="openCorrectionModal"
          class="text-xs text-blue-600 hover:text-blue-700 px-2 py-1 rounded hover:bg-blue-50 transition-colors"
        >
          ✏️ Correct SQL
        </button>
        <button
          @click="submitFeedback"
          :disabled="isSubmitting || (!rating && !feedbackType && !comment)"
          class="text-xs bg-primary-600 text-white px-3 py-1.5 rounded hover:bg-primary-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
        >
          {{ isSubmitting ? 'Submitting...' : 'Submit Feedback' }}
        </button>
      </div>
    </div>

    <!-- Comment Input (optional) -->
    <div v-if="feedbackType === 'thumbs_down'" class="mt-2">
      <input
        v-model="comment"
        type="text"
        placeholder="What was wrong? (optional)"
        class="w-full text-sm px-3 py-2 border border-gray-300 rounded focus:outline-none focus:ring-2 focus:ring-primary-500"
      />
    </div>

    <!-- Error Message -->
    <div v-if="error" class="mt-2 text-xs text-red-600">
      {{ error }}
    </div>
  </div>

  <!-- Success Message -->
  <div v-else-if="submitted" class="mt-3 p-2 bg-green-50 rounded-lg border border-green-200 text-green-700 text-sm">
    ✅ Thank you for your feedback!
  </div>

  <!-- SQL Correction Modal -->
  <Teleport to="body">
    <div
      v-if="showCorrectionModal"
      class="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50"
      @click.self="closeCorrectionModal"
    >
      <div class="bg-white rounded-lg shadow-xl w-full max-w-2xl mx-4 max-h-[90vh] overflow-y-auto">
        <div class="p-4 border-b border-gray-200">
          <h3 class="text-lg font-semibold">Correct SQL Query</h3>
          <p class="text-sm text-gray-500 mt-1">
            Provide the corrected SQL query to help improve future results
          </p>
        </div>

        <div class="p-4 space-y-4">
          <!-- Original SQL -->
          <div>
            <label class="block text-sm font-medium text-gray-700 mb-1">Original SQL</label>
            <pre class="p-3 bg-gray-100 rounded text-sm overflow-x-auto">{{ currentSql }}</pre>
          </div>

          <!-- Corrected SQL -->
          <div>
            <label class="block text-sm font-medium text-gray-700 mb-1">Corrected SQL</label>
            <textarea
              v-model="correctedSql"
              rows="5"
              class="w-full px-3 py-2 border border-gray-300 rounded font-mono text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
              placeholder="Enter the corrected SQL query..."
            ></textarea>
          </div>

          <!-- Correction Reason -->
          <div>
            <label class="block text-sm font-medium text-gray-700 mb-1">
              Reason for Correction <span class="text-gray-400">(optional)</span>
            </label>
            <input
              v-model="correctionReason"
              type="text"
              class="w-full px-3 py-2 border border-gray-300 rounded text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
              placeholder="e.g., Wrong table join, missing WHERE clause..."
            />
          </div>

          <!-- Error -->
          <div v-if="error" class="text-sm text-red-600">
            {{ error }}
          </div>
        </div>

        <div class="p-4 border-t border-gray-200 flex justify-end gap-2">
          <button
            @click="closeCorrectionModal"
            class="px-4 py-2 text-gray-600 hover:text-gray-800 transition-colors"
          >
            Cancel
          </button>
          <button
            @click="submitCorrection"
            :disabled="isSubmitting || !correctedSql"
            class="px-4 py-2 bg-primary-600 text-white rounded hover:bg-primary-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
          >
            {{ isSubmitting ? 'Submitting...' : 'Submit Correction' }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.feedback-panel {
  animation: fadeIn 0.3s ease-in-out;
}

@keyframes fadeIn {
  from {
    opacity: 0;
    transform: translateY(-5px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}
</style>
