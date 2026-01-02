<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { RouterView } from 'vue-router'
import TargetSelector from '@/components/TargetSelector.vue'
import { useTargetsStore } from '@/stores/targets'

const showDataInfoMenu = ref(false)
const showDomainKnowledgeMenu = ref(false)

// Load targets on app start to ensure current target is available
onMounted(async () => {
  const targetsStore = useTargetsStore()
  await targetsStore.fetchTargets()
})

const closeDataInfoMenu = () => {
  showDataInfoMenu.value = false
}

const closeDomainKnowledgeMenu = () => {
  showDomainKnowledgeMenu.value = false
}
</script>

<template>
  <div class="min-h-screen bg-gray-50">
    <header class="bg-white border-b border-gray-200">
      <div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div class="flex justify-between items-center h-16">
          <div class="flex items-center">
            <h1 class="text-xl font-bold text-primary-600">MOZART Lens</h1>
            <span class="ml-2 text-sm text-gray-500">Natural Language SQL Query</span>
          </div>
          <nav class="flex items-center space-x-4">
            <router-link
              to="/"
              class="text-gray-600 hover:text-primary-600 px-3 py-2 rounded-md text-sm font-medium"
            >
              Chat
            </router-link>
            <router-link
              to="/history"
              class="text-gray-600 hover:text-primary-600 px-3 py-2 rounded-md text-sm font-medium"
            >
              History
            </router-link>
            <router-link
              to="/dashboard"
              class="text-gray-600 hover:text-primary-600 px-3 py-2 rounded-md text-sm font-medium"
            >
              Dashboard
            </router-link>

            <!-- Data Info Dropdown -->
            <div class="relative">
              <button
                @click="showDataInfoMenu = !showDataInfoMenu"
                @blur="setTimeout(() => closeDataInfoMenu(), 150)"
                class="text-gray-600 hover:text-primary-600 px-3 py-2 rounded-md text-sm font-medium inline-flex items-center"
              >
                Data Info
                <svg class="ml-1 w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 9l-7 7-7-7" />
                </svg>
              </button>
              <div
                v-if="showDataInfoMenu"
                class="absolute left-0 mt-1 w-48 bg-white rounded-md shadow-lg border border-gray-200 py-1 z-50"
              >
                <router-link
                  to="/schema"
                  @click="closeDataInfoMenu"
                  class="block px-4 py-2 text-sm text-gray-700 hover:bg-gray-100"
                >
                  Schema
                </router-link>
                <router-link
                  to="/keyword-mappings"
                  @click="closeDataInfoMenu"
                  class="block px-4 py-2 text-sm text-gray-700 hover:bg-gray-100"
                >
                  Keywords
                </router-link>
                <router-link
                  to="/fk-relationships"
                  @click="closeDataInfoMenu"
                  class="block px-4 py-2 text-sm text-gray-700 hover:bg-gray-100"
                >
                  FK Relations
                </router-link>
                <router-link
                  to="/standard-columns"
                  @click="closeDataInfoMenu"
                  class="block px-4 py-2 text-sm text-gray-700 hover:bg-gray-100"
                >
                  Std Columns
                </router-link>
              </div>
            </div>

            <!-- Domain Knowledge Dropdown -->
            <div class="relative">
              <button
                @click="showDomainKnowledgeMenu = !showDomainKnowledgeMenu"
                @blur="setTimeout(() => closeDomainKnowledgeMenu(), 150)"
                class="text-gray-600 hover:text-primary-600 px-3 py-2 rounded-md text-sm font-medium inline-flex items-center"
              >
                Domain
                <svg class="ml-1 w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 9l-7 7-7-7" />
                </svg>
              </button>
              <div
                v-if="showDomainKnowledgeMenu"
                class="absolute left-0 mt-1 w-48 bg-white rounded-md shadow-lg border border-gray-200 py-1 z-50"
              >
                <router-link
                  to="/domain-knowledge/glossary"
                  @click="closeDomainKnowledgeMenu"
                  class="block px-4 py-2 text-sm text-gray-700 hover:bg-gray-100"
                >
                  Glossary
                </router-link>
                <router-link
                  to="/domain-knowledge/column-codes"
                  @click="closeDomainKnowledgeMenu"
                  class="block px-4 py-2 text-sm text-gray-700 hover:bg-gray-100"
                >
                  Column Codes
                </router-link>
              </div>
            </div>

            <router-link
              to="/prompts"
              class="text-gray-600 hover:text-primary-600 px-3 py-2 rounded-md text-sm font-medium"
            >
              Prompts
            </router-link>

            <div class="ml-4 pl-4 border-l border-gray-200">
              <TargetSelector />
            </div>
          </nav>
        </div>
      </div>
    </header>

    <main class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
      <RouterView />
    </main>
  </div>
</template>
