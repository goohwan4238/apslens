import { createRouter, createWebHistory } from 'vue-router'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: '/',
      name: 'chat',
      component: () => import('@/views/ChatView.vue')
    },
    {
      path: '/deep-chat',
      name: 'deep-chat',
      component: () => import('@/views/DeepChatView.vue')
    },
    {
      path: '/history',
      name: 'history',
      component: () => import('@/views/HistoryView.vue')
    },
    {
      path: '/schema',
      name: 'schema',
      component: () => import('@/views/SchemaView.vue')
    },
    {
      path: '/prompts',
      name: 'prompts',
      component: () => import('@/views/PromptsView.vue')
    },
    {
      path: '/keyword-mappings',
      name: 'keyword-mappings',
      component: () => import('@/views/KeywordMappingsView.vue')
    },
    {
      path: '/fk-relationships',
      name: 'fk-relationships',
      component: () => import('@/views/FKRelationshipsView.vue')
    },
    {
      path: '/standard-columns',
      name: 'standard-columns',
      component: () => import('@/views/StandardColumnsView.vue')
    },
    {
      path: '/dashboard',
      name: 'dashboard',
      component: () => import('@/views/DashboardView.vue')
    },
    {
      path: '/settings/targets',
      name: 'targets',
      component: () => import('@/views/TargetsView.vue')
    },
    {
      path: '/domain-knowledge/glossary',
      name: 'glossary',
      component: () => import('@/views/GlossaryView.vue')
    },
    {
      path: '/domain-knowledge/column-codes',
      name: 'column-codes',
      component: () => import('@/views/ColumnCodesView.vue')
    }
  ]
})

export default router
