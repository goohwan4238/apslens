<script setup lang="ts">
import { ref, computed, onMounted, watch } from 'vue'
import { useTargetsStore, type TargetDatabase } from '@/stores/targets'

const store = useTargetsStore()

const isOpen = ref(false)

const selectedTarget = computed(() => store.currentTarget)

const targets = computed(() => store.activeTargets)

const toggleDropdown = () => {
  isOpen.value = !isOpen.value
}

const selectTarget = (target: TargetDatabase) => {
  store.selectTarget(target)
  isOpen.value = false
}

const closeDropdown = (event: MouseEvent) => {
  const target = event.target as HTMLElement
  if (!target.closest('.target-selector')) {
    isOpen.value = false
  }
}

onMounted(async () => {
  await store.fetchTargets()
  document.addEventListener('click', closeDropdown)
})

// Clean up event listener
watch(isOpen, (newValue) => {
  if (!newValue) {
    document.removeEventListener('click', closeDropdown)
  } else {
    document.addEventListener('click', closeDropdown)
  }
})
</script>

<template>
  <div class="target-selector relative">
    <button
      @click="toggleDropdown"
      class="flex items-center space-x-2 px-3 py-2 rounded-md text-sm font-medium border border-gray-300 bg-white hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-primary-500"
      :class="{ 'ring-2 ring-primary-500': isOpen }"
    >
      <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4 text-gray-500" fill="none" viewBox="0 0 24 24" stroke="currentColor">
        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 7v10c0 2.21 3.582 4 8 4s8-1.79 8-4V7M4 7c0 2.21 3.582 4 8 4s8-1.79 8-4M4 7c0-2.21 3.582-4 8-4s8 1.79 8 4m0 5c0 2.21-3.582 4-8 4s-8-1.79-8-4" />
      </svg>
      <span class="max-w-32 truncate">
        {{ selectedTarget?.display_name || 'Select Target' }}
      </span>
      <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4 text-gray-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 9l-7 7-7-7" />
      </svg>
    </button>

    <transition
      enter-active-class="transition ease-out duration-100"
      enter-from-class="transform opacity-0 scale-95"
      enter-to-class="transform opacity-100 scale-100"
      leave-active-class="transition ease-in duration-75"
      leave-from-class="transform opacity-100 scale-100"
      leave-to-class="transform opacity-0 scale-95"
    >
      <div
        v-if="isOpen"
        class="absolute right-0 mt-2 w-64 rounded-md shadow-lg bg-white ring-1 ring-black ring-opacity-5 z-50"
      >
        <div class="py-1" role="menu" aria-orientation="vertical">
          <!-- Loading state -->
          <div v-if="store.isLoading" class="px-4 py-2 text-sm text-gray-500">
            Loading...
          </div>

          <!-- No targets -->
          <div v-else-if="targets.length === 0" class="px-4 py-2 text-sm text-gray-500">
            No targets configured
          </div>

          <!-- Target list -->
          <template v-else>
            <button
              v-for="target in targets"
              :key="target.id"
              @click="selectTarget(target)"
              class="w-full text-left px-4 py-2 text-sm hover:bg-gray-100 flex items-center justify-between"
              :class="{
                'bg-primary-50 text-primary-700': selectedTarget?.id === target.id,
                'text-gray-700': selectedTarget?.id !== target.id,
              }"
              role="menuitem"
            >
              <div class="flex flex-col">
                <span class="font-medium">{{ target.display_name }}</span>
                <span class="text-xs text-gray-500">{{ target.name }}</span>
              </div>
              <div class="flex items-center space-x-2">
                <span
                  v-if="target.is_default"
                  class="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium bg-primary-100 text-primary-800"
                >
                  Default
                </span>
                <svg
                  v-if="selectedTarget?.id === target.id"
                  xmlns="http://www.w3.org/2000/svg"
                  class="h-4 w-4 text-primary-600"
                  fill="none"
                  viewBox="0 0 24 24"
                  stroke="currentColor"
                >
                  <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7" />
                </svg>
              </div>
            </button>
          </template>

          <!-- Divider -->
          <div class="border-t border-gray-100 my-1"></div>

          <!-- Manage link -->
          <router-link
            to="/settings/targets"
            class="block px-4 py-2 text-sm text-gray-700 hover:bg-gray-100"
            @click="isOpen = false"
          >
            <div class="flex items-center">
              <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4 mr-2 text-gray-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z" />
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
              </svg>
              Manage Targets
            </div>
          </router-link>
        </div>
      </div>
    </transition>
  </div>
</template>
