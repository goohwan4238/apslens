<script setup lang="ts">
import { ref, watch, computed } from 'vue'
import { useStandardColumnsStore, type StandardColumn } from '@/stores/standardColumns'

const props = defineProps<{
  column: StandardColumn
}>()

const emit = defineEmits<{
  (e: 'updated'): void
  (e: 'delete', id: string): void
}>()

const store = useStandardColumnsStore()

// Local form state
const form = ref({
  synonyms: '',
  description: '',
  keywords: '',
  fk_target_table: '',
  fk_target_column: '',
  display_column: '',
})

// Initialize form when column changes
watch(() => props.column, (column) => {
  if (column) {
    form.value = {
      synonyms: column.synonyms?.join(', ') || '',
      description: column.description || '',
      keywords: column.keywords?.join(', ') || '',
      fk_target_table: column.fk_target_table || '',
      fk_target_column: column.fk_target_column || '',
      display_column: column.display_column || '',
    }
  }
}, { immediate: true })

const hasChanges = computed(() => {
  const c = props.column
  const f = form.value
  return (
    f.synonyms !== (c.synonyms?.join(', ') || '') ||
    f.description !== (c.description || '') ||
    f.keywords !== (c.keywords?.join(', ') || '') ||
    f.fk_target_table !== (c.fk_target_table || '') ||
    f.fk_target_column !== (c.fk_target_column || '') ||
    f.display_column !== (c.display_column || '')
  )
})

const handleSave = async () => {
  try {
    await store.updateColumn(props.column.id, {
      synonyms: form.value.synonyms.split(',').map(s => s.trim()).filter(s => s),
      description: form.value.description || undefined,
      keywords: form.value.keywords.split(',').map(s => s.trim()).filter(s => s),
      fk_target_table: form.value.fk_target_table || undefined,
      fk_target_column: form.value.fk_target_column || undefined,
      display_column: form.value.display_column || undefined,
    })
    emit('updated')
  } catch (err) {
    // Error is handled by store
  }
}

const handleDelete = () => {
  emit('delete', props.column.id)
}
</script>

<template>
  <div class="bg-white rounded-lg shadow-sm border border-gray-200">
    <div class="px-6 py-4 border-b border-gray-200 flex items-center justify-between">
      <div>
        <h3 class="text-lg font-semibold text-gray-900">{{ column.base_column }}</h3>
        <p class="text-sm text-gray-500 mt-1">Standard Column Definition</p>
      </div>
      <div class="flex items-center gap-2">
        <span
          :class="[
            'px-2 py-1 text-xs font-medium rounded',
            column.is_active ? 'bg-green-100 text-green-700' : 'bg-gray-100 text-gray-600'
          ]"
        >
          {{ column.is_active ? 'Active' : 'Inactive' }}
        </span>
      </div>
    </div>

    <div class="p-6 space-y-6">
      <!-- Synonyms -->
      <div>
        <label class="block text-sm font-medium text-gray-700 mb-1">
          Synonyms
          <span class="text-gray-400 font-normal">(comma-separated)</span>
        </label>
        <input
          v-model="form.synonyms"
          type="text"
          placeholder="from_item_id, to_item_id, demand_item_id"
          class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
        />
        <p class="text-xs text-gray-500 mt-1">
          Column name variants that should match this standard column
        </p>
      </div>

      <!-- Description -->
      <div>
        <label class="block text-sm font-medium text-gray-700 mb-1">Description</label>
        <textarea
          v-model="form.description"
          rows="2"
          placeholder="Column description in Korean or English"
          class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
        ></textarea>
      </div>

      <!-- Keywords -->
      <div>
        <label class="block text-sm font-medium text-gray-700 mb-1">
          Keywords
          <span class="text-gray-400 font-normal">(comma-separated)</span>
        </label>
        <input
          v-model="form.keywords"
          type="text"
          placeholder="제품, 아이템, 품목"
          class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
        />
      </div>

      <!-- FK Target -->
      <div class="grid grid-cols-3 gap-4">
        <div>
          <label class="block text-sm font-medium text-gray-700 mb-1">FK Target Table</label>
          <input
            v-model="form.fk_target_table"
            type="text"
            placeholder="odv_item_master"
            class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
          />
        </div>
        <div>
          <label class="block text-sm font-medium text-gray-700 mb-1">FK Target Column</label>
          <input
            v-model="form.fk_target_column"
            type="text"
            placeholder="item_id"
            class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
          />
        </div>
        <div>
          <label class="block text-sm font-medium text-gray-700 mb-1">Display Column</label>
          <input
            v-model="form.display_column"
            type="text"
            placeholder="item_name"
            class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
          />
        </div>
      </div>

      <!-- Error message -->
      <div v-if="store.error" class="p-3 bg-red-50 border border-red-200 rounded-lg text-red-700 text-sm">
        {{ store.error }}
      </div>

      <!-- Actions -->
      <div class="flex items-center justify-between pt-4 border-t border-gray-200">
        <button
          @click="handleDelete"
          class="px-4 py-2 text-red-600 hover:text-red-700 hover:bg-red-50 rounded-lg transition-colors"
        >
          Delete
        </button>
        <button
          @click="handleSave"
          :disabled="!hasChanges || store.isSaving"
          class="px-6 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
        >
          <span v-if="store.isSaving">Saving...</span>
          <span v-else>Save Changes</span>
        </button>
      </div>
    </div>
  </div>
</template>
