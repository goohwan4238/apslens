<script setup lang="ts">
/**
 * SQLApprovalDialog - SQL 실행 승인 다이얼로그
 *
 * Deep Agent V3의 SQL 실행 승인/수정/거부 UI.
 */

import { ref, computed, watch, nextTick } from 'vue'
import Prism from 'prismjs'
import 'prismjs/components/prism-sql'
import 'prismjs/themes/prism-tomorrow.css'

interface SQLApprovalRequest {
  type: 'sql'
  tool: string
  message: string
  allowedDecisions: string[]
  details: {
    question: string
    domain_context?: string
  }
  previewResult?: {
    row_count: number
    columns: string[]
    success: boolean
  }
  currentTodo?: {
    id: string
    description: string
  }
  threadId: string
}

const props = defineProps<{
  show: boolean
  request: SQLApprovalRequest | null
  processing?: boolean
  sql?: string
}>()

const emit = defineEmits<{
  approve: []
  edit: [editedSql: string]
  reject: [feedback: string]
  close: []
}>()

const isEditing = ref(false)
const editedSql = ref('')
const validationError = ref<string | null>(null)
const validating = ref(false)
const showFeedback = ref(false)
const feedback = ref('')
const sqlEditorRef = ref<HTMLTextAreaElement | null>(null)

const originalSql = computed(() => props.sql || '')

const previewSql = computed(() => {
  if (isEditing.value && editedSql.value) {
    return editedSql.value
  }
  return originalSql.value
})

const highlightedSql = computed(() => {
  if (!previewSql.value) return ''
  return Prism.highlight(previewSql.value, Prism.languages.sql, 'sql')
})

watch(() => props.request, (newRequest) => {
  if (newRequest) {
    editedSql.value = props.sql || ''
    isEditing.value = false
    showFeedback.value = false
    feedback.value = ''
    validationError.value = null
  }
})

const startEditing = () => {
  isEditing.value = true
  editedSql.value = originalSql.value
  nextTick(() => {
    sqlEditorRef.value?.focus()
  })
}

const cancelEditing = () => {
  isEditing.value = false
  editedSql.value = originalSql.value
  validationError.value = null
}

const validateSql = async (sql: string): Promise<boolean> => {
  validating.value = true
  validationError.value = null

  try {
    const response = await fetch('/api/deep/chat/validate-sql', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sql })
    })

    if (!response.ok) {
      validationError.value = 'Server error'
      return false
    }

    const result = await response.json()
    if (!result.is_valid) {
      validationError.value = result.error
      return false
    }
    return true
  } catch (err) {
    validationError.value = 'Validation error'
    return false
  } finally {
    validating.value = false
  }
}

const handleApprove = () => {
  emit('approve')
}

const handleEdit = async () => {
  const isValid = await validateSql(editedSql.value)
  if (isValid) {
    emit('edit', editedSql.value)
  }
}

const handleReject = () => {
  if (!showFeedback.value) {
    showFeedback.value = true
    return
  }
  emit('reject', feedback.value)
}

const handleClose = () => {
  emit('close')
}
</script>

<template>
  <Teleport to="body">
    <div v-if="show && request" class="sql-overlay" @click.self="handleClose">
      <div class="sql-dialog">
        <!-- Header -->
        <div class="dialog-header">
          <div class="header-content">
            <div class="header-icon">
              <svg class="w-6 h-6 text-blue-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 7v10c0 2.21 3.582 4 8 4s8-1.79 8-4V7M4 7c0 2.21 3.582 4 8 4s8-1.79 8-4M4 7c0-2.21 3.582-4 8-4s8 1.79 8 4m0 5c0 2.21-3.582 4-8 4s-8-1.79-8-4" />
              </svg>
            </div>
            <div>
              <h3 class="text-lg font-semibold text-gray-900">SQL 실행 승인</h3>
              <p class="text-sm text-gray-500">{{ request.message }}</p>
            </div>
          </div>
          <button @click="handleClose" class="close-btn">
            <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        </div>

        <!-- Current Todo -->
        <div v-if="request.currentTodo" class="current-todo">
          <span class="todo-label">현재 작업:</span>
          <span class="todo-desc">{{ request.currentTodo.description }}</span>
        </div>

        <!-- Question Context -->
        <div class="question-context">
          <span class="context-label">질문:</span>
          <span class="context-value">{{ request.details.question }}</span>
        </div>

        <!-- SQL Section -->
        <div class="sql-section">
          <div class="sql-header">
            <span class="sql-label">생성된 SQL</span>
            <div class="sql-actions">
              <button
                v-if="!isEditing"
                @click="startEditing"
                class="edit-btn"
              >
                <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z" />
                </svg>
                수정
              </button>
              <button
                v-else
                @click="cancelEditing"
                class="cancel-btn"
              >
                취소
              </button>
            </div>
          </div>

          <!-- Read Mode -->
          <div v-if="!isEditing" class="sql-display">
            <pre><code class="language-sql" v-html="highlightedSql"></code></pre>
          </div>

          <!-- Edit Mode -->
          <div v-else class="sql-editor">
            <textarea
              ref="sqlEditorRef"
              v-model="editedSql"
              class="sql-textarea"
              rows="12"
              placeholder="SQL query..."
            ></textarea>
          </div>

          <div v-if="validationError" class="validation-error">
            <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
            {{ validationError }}
          </div>

          <!-- Preview Result -->
          <div v-if="request.previewResult" class="preview-result">
            <div class="preview-header">
              <span class="preview-label">실행 결과 미리보기</span>
              <span
                class="preview-status"
                :class="request.previewResult.success ? 'status-success' : 'status-error'"
              >
                {{ request.previewResult.success ? '성공' : '실패' }}
              </span>
            </div>
            <div class="preview-info">
              <div class="info-item">
                <span class="info-label">행 수:</span>
                <span class="info-value">{{ request.previewResult.row_count.toLocaleString() }}개</span>
              </div>
              <div v-if="request.previewResult.columns?.length" class="info-item">
                <span class="info-label">컬럼:</span>
                <span class="info-value">{{ request.previewResult.columns.slice(0, 5).join(', ') }}{{ request.previewResult.columns.length > 5 ? ` 외 ${request.previewResult.columns.length - 5}개` : '' }}</span>
              </div>
            </div>
          </div>
        </div>

        <!-- Feedback Section -->
        <div v-if="showFeedback" class="feedback-section">
          <label class="feedback-label">거부 사유 (선택)</label>
          <textarea
            v-model="feedback"
            class="feedback-textarea"
            rows="2"
            placeholder="거부 사유를 입력하면 더 나은 대안을 제시받을 수 있습니다."
          ></textarea>
        </div>

        <!-- Actions -->
        <div class="dialog-actions">
          <button
            @click="handleReject"
            :disabled="processing"
            class="btn btn-reject"
          >
            {{ showFeedback ? '거부 확인' : '거부' }}
          </button>

          <button
            v-if="isEditing"
            @click="handleEdit"
            :disabled="validating || !editedSql.trim() || processing"
            class="btn btn-edit"
          >
            {{ validating ? '검증 중...' : '수정 후 실행' }}
          </button>

          <button
            @click="handleApprove"
            :disabled="isEditing || processing"
            class="btn btn-approve"
          >
            {{ processing ? '실행 중...' : '실행' }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.sql-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.6);
  backdrop-filter: blur(4px);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
  animation: fadeIn 0.2s ease-out;
}

@keyframes fadeIn {
  from { opacity: 0; }
  to { opacity: 1; }
}

.sql-dialog {
  background: white;
  border-radius: 16px;
  box-shadow: 0 25px 50px -12px rgba(0, 0, 0, 0.25);
  width: 90%;
  max-width: 800px;
  max-height: 85vh;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  animation: slideUp 0.3s ease-out;
}

@keyframes slideUp {
  from {
    opacity: 0;
    transform: translateY(20px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

.dialog-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  padding: 20px 24px;
  border-bottom: 1px solid #e5e7eb;
}

.header-content {
  display: flex;
  gap: 12px;
}

.header-icon {
  width: 40px;
  height: 40px;
  background: #eff6ff;
  border-radius: 10px;
  display: flex;
  align-items: center;
  justify-content: center;
}

.close-btn {
  padding: 8px;
  color: #6b7280;
  border-radius: 8px;
  transition: all 0.15s;
}

.close-btn:hover {
  background: #f3f4f6;
  color: #374151;
}

.current-todo {
  padding: 12px 24px;
  background: #f0f9ff;
  border-bottom: 1px solid #bae6fd;
  display: flex;
  gap: 8px;
  font-size: 14px;
}

.todo-label {
  color: #0369a1;
  font-weight: 500;
}

.todo-desc {
  color: #0c4a6e;
}

.question-context {
  padding: 12px 24px;
  background: #fefce8;
  border-bottom: 1px solid #fef08a;
  display: flex;
  gap: 8px;
  font-size: 14px;
}

.context-label {
  color: #854d0e;
  font-weight: 500;
}

.context-value {
  color: #713f12;
}

.sql-section {
  flex: 1;
  overflow: auto;
  padding: 20px 24px;
}

.sql-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
}

.sql-label {
  font-size: 13px;
  font-weight: 600;
  color: #374151;
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.sql-actions {
  display: flex;
  gap: 8px;
}

.edit-btn,
.cancel-btn {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 6px 12px;
  font-size: 13px;
  border-radius: 6px;
  transition: all 0.15s;
}

.edit-btn {
  background: #e0e7ff;
  color: #4338ca;
}

.edit-btn:hover {
  background: #c7d2fe;
}

.cancel-btn {
  background: #f3f4f6;
  color: #6b7280;
}

.cancel-btn:hover {
  background: #e5e7eb;
}

.sql-display {
  background: #1e1e1e;
  border-radius: 12px;
  overflow: hidden;
}

.sql-display pre {
  margin: 0;
  padding: 20px;
  overflow-x: auto;
}

.sql-display code {
  font-family: 'JetBrains Mono', 'Fira Code', monospace;
  font-size: 14px;
  line-height: 1.7;
}

.sql-editor {
  border: 2px solid #6366f1;
  border-radius: 12px;
  overflow: hidden;
}

.sql-textarea {
  width: 100%;
  padding: 16px;
  border: none;
  font-family: 'JetBrains Mono', 'Fira Code', monospace;
  font-size: 14px;
  line-height: 1.7;
  resize: none;
  background: #1e1e1e;
  color: #d4d4d4;
}

.sql-textarea:focus {
  outline: none;
}

.validation-error {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 12px;
  padding: 12px 16px;
  background: #fef2f2;
  border: 1px solid #fecaca;
  border-radius: 8px;
  color: #dc2626;
  font-size: 13px;
}

.feedback-section {
  padding: 16px 24px;
  background: #fef9c3;
  border-top: 1px solid #fef08a;
}

.feedback-label {
  display: block;
  font-size: 13px;
  font-weight: 600;
  color: #854d0e;
  margin-bottom: 8px;
}

.feedback-textarea {
  width: 100%;
  padding: 10px 12px;
  border: 1px solid #fde047;
  border-radius: 8px;
  font-size: 14px;
  resize: none;
}

.feedback-textarea:focus {
  outline: none;
  border-color: #facc15;
  box-shadow: 0 0 0 3px rgba(250, 204, 21, 0.2);
}

.dialog-actions {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  padding: 20px 24px;
  border-top: 1px solid #e5e7eb;
  background: #f9fafb;
}

.btn {
  padding: 12px 24px;
  border-radius: 10px;
  font-size: 14px;
  font-weight: 600;
  transition: all 0.15s;
  cursor: pointer;
  border: none;
}

.btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.btn-reject {
  background: #fef2f2;
  color: #dc2626;
}

.btn-reject:hover:not(:disabled) {
  background: #fecaca;
}

.btn-edit {
  background: #e0e7ff;
  color: #4338ca;
}

.btn-edit:hover:not(:disabled) {
  background: #c7d2fe;
}

.btn-approve {
  background: #2563eb;
  color: white;
  box-shadow: 0 4px 6px -1px rgba(37, 99, 235, 0.3);
}

.btn-approve:hover:not(:disabled) {
  background: #1d4ed8;
  box-shadow: 0 6px 8px -1px rgba(37, 99, 235, 0.4);
}

.preview-result {
  margin-top: 16px;
  padding: 16px;
  background: #f0fdf4;
  border: 1px solid #bbf7d0;
  border-radius: 10px;
}

.preview-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
}

.preview-label {
  font-size: 13px;
  font-weight: 600;
  color: #166534;
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.preview-status {
  padding: 4px 10px;
  border-radius: 9999px;
  font-size: 12px;
  font-weight: 600;
}

.status-success {
  background: #dcfce7;
  color: #166534;
}

.status-error {
  background: #fef2f2;
  color: #dc2626;
}

.preview-info {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.info-item {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
}

.info-label {
  color: #6b7280;
  min-width: 60px;
}

.info-value {
  color: #111827;
  font-weight: 500;
}
</style>
