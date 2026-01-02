<script setup lang="ts">
import { ref, watch, computed } from 'vue'
import { usePromptsStore, type Prompt, type PromptTestRequest } from '@/stores/prompts'

const props = defineProps<{
  prompt: Prompt
}>()

const emit = defineEmits<{
  updated: []
}>()

const store = usePromptsStore()

// Local editing state
const editedContent = ref('')
const editedTemperature = ref(0)
const editedDescription = ref('')
const changeReason = ref('')
const showTestPanel = ref(false)
const testQuestion = ref('')

// Track if there are unsaved changes
const hasChanges = computed(() => {
  return (
    editedContent.value !== props.prompt.content ||
    editedTemperature.value !== props.prompt.temperature ||
    editedDescription.value !== (props.prompt.description || '')
  )
})

// Reset local state when prompt changes
watch(
  () => props.prompt,
  (newPrompt) => {
    editedContent.value = newPrompt.content
    editedTemperature.value = newPrompt.temperature
    editedDescription.value = newPrompt.description || ''
    changeReason.value = ''
    store.clearTestResult()
  },
  { immediate: true }
)

const handleSave = async () => {
  try {
    await store.updatePrompt(props.prompt.key, {
      content: editedContent.value,
      temperature: editedTemperature.value,
      description: editedDescription.value,
      change_reason: changeReason.value || undefined,
    })
    changeReason.value = ''
    emit('updated')
  } catch (err) {
    // Error is handled by store
  }
}

const handleTest = async () => {
  const request: PromptTestRequest = {
    prompt_content: editedContent.value,
    temperature: editedTemperature.value,
    test_question: testQuestion.value || undefined,
  }
  await store.testPrompt(props.prompt.key, request)
}

const handleReset = () => {
  editedContent.value = props.prompt.content
  editedTemperature.value = props.prompt.temperature
  editedDescription.value = props.prompt.description || ''
  changeReason.value = ''
}

// Extract variables from prompt content
const extractedVariables = computed(() => {
  const matches = editedContent.value.match(/\{(\w+)\}/g)
  if (!matches) return []
  return [...new Set(matches.map(m => m.slice(1, -1)))]
})
</script>

<template>
  <div class="max-w-4xl">
    <!-- Header -->
    <div class="flex items-center justify-between mb-6">
      <div>
        <h1 class="text-2xl font-bold text-gray-900">{{ prompt.name }}</h1>
        <p class="text-sm text-gray-500 mt-1">
          <span class="font-mono bg-gray-100 px-2 py-0.5 rounded">{{ prompt.key }}</span>
          <span class="mx-2">|</span>
          Version {{ prompt.current_version }}
        </p>
      </div>
      <div class="flex gap-2">
        <button
          v-if="hasChanges"
          @click="handleReset"
          class="px-4 py-2 text-gray-600 hover:text-gray-800 border border-gray-300 rounded-lg hover:bg-gray-50"
        >
          Reset
        </button>
        <button
          @click="handleSave"
          :disabled="store.isSaving || !hasChanges"
          :class="[
            'px-4 py-2 rounded-lg font-medium transition-colors',
            hasChanges
              ? 'bg-primary-600 text-white hover:bg-primary-700'
              : 'bg-gray-100 text-gray-400 cursor-not-allowed'
          ]"
        >
          <span v-if="store.isSaving" class="animate-spin mr-2">...</span>
          Save Changes
        </button>
      </div>
    </div>

    <!-- Error Alert -->
    <div v-if="store.error" class="mb-4 p-4 bg-red-50 border border-red-200 rounded-lg text-red-700">
      <button @click="store.clearError" class="float-right text-red-500 hover:text-red-700">x</button>
      {{ store.error }}
    </div>

    <!-- Description -->
    <div class="mb-6">
      <label class="block text-sm font-medium text-gray-700 mb-2">Description</label>
      <input
        v-model="editedDescription"
        type="text"
        placeholder="Brief description of what this prompt does..."
        class="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
      />
    </div>

    <!-- Temperature Slider -->
    <div class="mb-6">
      <label class="block text-sm font-medium text-gray-700 mb-2">
        Temperature: {{ editedTemperature.toFixed(1) }}
      </label>
      <input
        v-model.number="editedTemperature"
        type="range"
        min="0"
        max="2"
        step="0.1"
        class="w-full h-2 bg-gray-200 rounded-lg appearance-none cursor-pointer"
      />
      <div class="flex justify-between text-xs text-gray-500 mt-1">
        <span>0.0 (Deterministic)</span>
        <span>1.0 (Balanced)</span>
        <span>2.0 (Creative)</span>
      </div>
    </div>

    <!-- Prompt Content Editor -->
    <div class="mb-6">
      <label class="block text-sm font-medium text-gray-700 mb-2">Prompt Content</label>
      <textarea
        v-model="editedContent"
        rows="16"
        class="w-full px-4 py-3 font-mono text-sm border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500 resize-y"
        placeholder="Enter prompt content..."
      ></textarea>
    </div>

    <!-- Variables -->
    <div v-if="extractedVariables.length > 0" class="mb-6">
      <label class="block text-sm font-medium text-gray-700 mb-2">Template Variables</label>
      <div class="flex flex-wrap gap-2">
        <span
          v-for="variable in extractedVariables"
          :key="variable"
          class="px-3 py-1 bg-blue-50 text-blue-700 rounded-full text-sm font-mono"
        >
          {{ variable }}
        </span>
      </div>
    </div>

    <!-- Change Reason -->
    <div v-if="hasChanges" class="mb-6">
      <label class="block text-sm font-medium text-gray-700 mb-2">Change Reason (Optional)</label>
      <input
        v-model="changeReason"
        type="text"
        placeholder="Describe why you're making this change..."
        class="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
      />
    </div>

    <!-- Test Panel Toggle -->
    <div class="border-t pt-6">
      <button
        @click="showTestPanel = !showTestPanel"
        class="flex items-center gap-2 text-gray-600 hover:text-gray-800"
      >
        <span :class="['transform transition-transform', showTestPanel ? 'rotate-90' : '']">▶</span>
        <span class="font-medium">Test Prompt</span>
      </button>

      <!-- Test Panel Content -->
      <div v-if="showTestPanel" class="mt-4 p-4 bg-gray-50 rounded-lg">
        <div class="mb-4">
          <label class="block text-sm font-medium text-gray-700 mb-2">Test Question</label>
          <input
            v-model="testQuestion"
            type="text"
            placeholder="Enter a test question (e.g., '가장 많이 팔린 상품은?')..."
            class="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
          />
        </div>

        <button
          @click="handleTest"
          :disabled="store.isTesting"
          class="px-4 py-2 bg-green-600 text-white rounded-lg hover:bg-green-700 disabled:opacity-50"
        >
          <span v-if="store.isTesting" class="animate-spin mr-2">...</span>
          Run Test
        </button>

        <!-- Test Result -->
        <div v-if="store.testResult" class="mt-4">
          <div
            :class="[
              'p-4 rounded-lg',
              store.testResult.success ? 'bg-green-50 border border-green-200' : 'bg-red-50 border border-red-200'
            ]"
          >
            <div class="flex items-center justify-between mb-2">
              <span :class="store.testResult.success ? 'text-green-700' : 'text-red-700'" class="font-medium">
                {{ store.testResult.success ? 'Success' : 'Failed' }}
              </span>
              <span v-if="store.testResult.execution_time_ms" class="text-sm text-gray-500">
                {{ store.testResult.execution_time_ms }}ms
              </span>
            </div>
            <pre
              v-if="store.testResult.output"
              class="text-sm bg-white p-3 rounded border overflow-x-auto whitespace-pre-wrap"
            >{{ store.testResult.output }}</pre>
            <p v-if="store.testResult.error" class="text-red-600 text-sm">
              {{ store.testResult.error }}
            </p>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
