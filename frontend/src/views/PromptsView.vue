<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { usePromptsStore } from '@/stores/prompts'
import PromptEditor from '@/components/PromptEditor.vue'
import PromptHistory from '@/components/PromptHistory.vue'

const store = usePromptsStore()
const selectedPromptKey = ref<string | null>(null)
const activeTab = ref<'editor' | 'history'>('editor')

onMounted(async () => {
  await store.fetchPrompts()
})

const selectPrompt = async (key: string) => {
  selectedPromptKey.value = key
  await store.fetchPrompt(key)
  activeTab.value = 'editor'
}

const handlePromptUpdated = async () => {
  if (selectedPromptKey.value) {
    await store.fetchHistory(selectedPromptKey.value)
  }
}
</script>

<template>
  <div class="flex h-full">
    <!-- Sidebar: Prompt List -->
    <div class="w-72 bg-white border-r border-gray-200 flex flex-col">
      <div class="p-4 border-b border-gray-200">
        <h2 class="text-lg font-semibold text-gray-900">Prompts</h2>
        <p class="text-sm text-gray-500 mt-1">Manage LLM prompts</p>
      </div>

      <div v-if="store.isLoading && store.prompts.length === 0" class="flex-1 flex items-center justify-center">
        <div class="animate-spin h-6 w-6 border-2 border-primary-500 border-t-transparent rounded-full"></div>
      </div>

      <div v-else class="flex-1 overflow-y-auto">
        <button
          v-for="prompt in store.sortedPrompts"
          :key="prompt.key"
          @click="selectPrompt(prompt.key)"
          :class="[
            'w-full px-4 py-3 text-left border-b border-gray-100 hover:bg-gray-50 transition-colors',
            selectedPromptKey === prompt.key ? 'bg-primary-50 border-l-4 border-l-primary-500' : ''
          ]"
        >
          <div class="font-medium text-gray-900">{{ prompt.name }}</div>
          <div class="text-sm text-gray-500 mt-1">
            <span class="font-mono text-xs bg-gray-100 px-1 py-0.5 rounded">{{ prompt.key }}</span>
            <span class="ml-2">v{{ prompt.current_version }}</span>
          </div>
        </button>
      </div>
    </div>

    <!-- Main Content -->
    <div class="flex-1 flex flex-col bg-gray-50">
      <div v-if="!selectedPromptKey" class="flex-1 flex items-center justify-center text-gray-500">
        <div class="text-center">
          <div class="text-5xl mb-4">📝</div>
          <p>Select a prompt to view and edit</p>
        </div>
      </div>

      <template v-else>
        <!-- Tabs -->
        <div class="bg-white border-b border-gray-200 px-6">
          <nav class="flex gap-6">
            <button
              @click="activeTab = 'editor'"
              :class="[
                'py-4 px-1 border-b-2 font-medium text-sm transition-colors',
                activeTab === 'editor'
                  ? 'border-primary-500 text-primary-600'
                  : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300'
              ]"
            >
              Editor
            </button>
            <button
              @click="activeTab = 'history'; store.fetchHistory(selectedPromptKey!)"
              :class="[
                'py-4 px-1 border-b-2 font-medium text-sm transition-colors',
                activeTab === 'history'
                  ? 'border-primary-500 text-primary-600'
                  : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300'
              ]"
            >
              History
            </button>
          </nav>
        </div>

        <!-- Tab Content -->
        <div class="flex-1 overflow-y-auto p-6">
          <PromptEditor
            v-if="activeTab === 'editor' && store.currentPrompt"
            :prompt="store.currentPrompt"
            @updated="handlePromptUpdated"
          />
          <PromptHistory
            v-if="activeTab === 'history' && selectedPromptKey"
            :prompt-key="selectedPromptKey"
            :history="store.currentHistory"
            @rollback="handlePromptUpdated"
          />
        </div>
      </template>
    </div>
  </div>
</template>
