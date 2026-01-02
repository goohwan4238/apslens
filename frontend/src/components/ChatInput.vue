<script setup lang="ts">
import { ref } from 'vue'

const props = defineProps<{
  disabled?: boolean
}>()

const emit = defineEmits<{
  send: [message: string]
}>()

const message = ref('')

const handleSubmit = () => {
  const trimmed = message.value.trim()
  if (trimmed && !props.disabled) {
    emit('send', trimmed)
    message.value = ''
  }
}

const handleKeydown = (e: KeyboardEvent) => {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault()
    handleSubmit()
  }
}
</script>

<template>
  <form @submit.prevent="handleSubmit" class="flex gap-3">
    <div class="flex-1 relative">
      <textarea
        v-model="message"
        @keydown="handleKeydown"
        :disabled="disabled"
        placeholder="Ask a question about your data... (e.g., 'Show me top 10 customers by revenue')"
        rows="2"
        class="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-transparent resize-none disabled:bg-gray-100 disabled:cursor-not-allowed"
      ></textarea>
    </div>
    <button
      type="submit"
      :disabled="disabled || !message.trim()"
      class="px-6 py-3 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors flex items-center gap-2"
    >
      <span v-if="disabled" class="animate-spin">⟳</span>
      <span v-else>➤</span>
      Send
    </button>
  </form>
</template>
