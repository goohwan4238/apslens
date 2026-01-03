<script setup lang="ts">
import { ref, computed, watch, nextTick } from 'vue'
import Prism from 'prismjs'
import 'prismjs/components/prism-sql'
import 'prismjs/themes/prism-tomorrow.css'

export interface ApprovalRequestData {
  type: 'approval_request'
  tool: string
  message: string
  allowed_decisions: string[]
  details: {
    sql: string
    explanation?: string
  }
  thread_id: string
}

const props = defineProps<{
  show: boolean
  request: ApprovalRequestData | null
  processing?: boolean
}>()

const emit = defineEmits<{
  approve: []
  edit: [editedSql: string]
  reject: [feedback: string]
  close: []
}>()

// 편집 모드 상태
const isEditing = ref(false)
const editedSql = ref('')
const validationError = ref<string | null>(null)
const validating = ref(false)

// 거부 피드백
const showFeedback = ref(false)
const feedback = ref('')

// SQL 편집 영역 참조
const sqlEditorRef = ref<HTMLTextAreaElement | null>(null)

// SQL 원본 (하이라이팅용)
const originalSql = computed(() => props.request?.details?.sql || '')

// 수정된 SQL 미리보기
const previewSql = computed(() => {
  if (isEditing.value && editedSql.value) {
    return editedSql.value
  }
  return originalSql.value
})

// props.request 변경 시 초기화
watch(() => props.request, (newRequest) => {
  if (newRequest) {
    editedSql.value = newRequest.details?.sql || ''
    isEditing.value = false
    showFeedback.value = false
    feedback.value = ''
    validationError.value = null
  }
})

// 편집 모드 시작
const startEditing = () => {
  isEditing.value = true
  editedSql.value = originalSql.value
  nextTick(() => {
    sqlEditorRef.value?.focus()
  })
}

// 편집 취소
const cancelEditing = () => {
  isEditing.value = false
  editedSql.value = originalSql.value
  validationError.value = null
}

// SQL 검증
const validateSql = async (sql: string): Promise<boolean> => {
  validating.value = true
  validationError.value = null

  try {
    const response = await fetch('/api/chat/approve/validate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sql })
    })

    if (!response.ok) {
      validationError.value = '서버 오류가 발생했습니다.'
      return false
    }

    const result = await response.json()
    if (!result.is_valid) {
      validationError.value = result.error
      return false
    }
    return true
  } catch (err) {
    validationError.value = '검증 중 오류가 발생했습니다.'
    return false
  } finally {
    validating.value = false
  }
}

// 승인 처리
const handleApprove = () => {
  emit('approve')
}

// 수정 후 승인
const handleEdit = async () => {
  const isValid = await validateSql(editedSql.value)
  if (isValid) {
    emit('edit', editedSql.value)
  }
}

// 거부 처리
const handleReject = () => {
  if (!showFeedback.value) {
    showFeedback.value = true
    return
  }
  emit('reject', feedback.value)
}

// 다이얼로그 닫기
const handleClose = () => {
  emit('close')
}

// SQL 하이라이팅
const highlightedSql = computed(() => {
  if (!previewSql.value) return ''
  return Prism.highlight(previewSql.value, Prism.languages.sql, 'sql')
})
</script>

<template>
  <Teleport to="body">
    <div v-if="show && request" class="approval-overlay" @click.self="handleClose">
      <div class="approval-dialog">
        <!-- 헤더 -->
        <div class="dialog-header">
          <div class="header-title">
            <span class="icon">&#128274;</span>
            <h3>SQL 실행 승인 요청</h3>
          </div>
          <button @click="handleClose" class="close-btn">&times;</button>
        </div>

        <!-- 메시지 -->
        <div class="dialog-message">
          <p>{{ request.message }}</p>
          <p v-if="request.details?.explanation" class="explanation">
            {{ request.details.explanation }}
          </p>
        </div>

        <!-- SQL 표시/편집 영역 -->
        <div class="sql-section">
          <div class="sql-header">
            <span class="label">SQL 쿼리</span>
            <button
              v-if="!isEditing"
              @click="startEditing"
              class="edit-btn"
            >
              수정
            </button>
            <template v-else>
              <button @click="cancelEditing" class="cancel-btn">취소</button>
            </template>
          </div>

          <!-- 읽기 모드: 하이라이팅된 SQL -->
          <div v-if="!isEditing" class="sql-display">
            <pre><code class="language-sql" v-html="highlightedSql"></code></pre>
          </div>

          <!-- 편집 모드: 텍스트에어리어 -->
          <div v-else class="sql-editor">
            <textarea
              ref="sqlEditorRef"
              v-model="editedSql"
              class="sql-textarea"
              rows="10"
              placeholder="SQL 쿼리를 수정하세요..."
            ></textarea>
          </div>

          <!-- 검증 오류 표시 -->
          <div v-if="validationError" class="validation-error">
            {{ validationError }}
          </div>
        </div>

        <!-- 피드백 섹션 (거부 시) -->
        <div v-if="showFeedback" class="feedback-section">
          <label>거부 사유 (선택사항)</label>
          <textarea
            v-model="feedback"
            placeholder="거부 사유를 입력하면 더 나은 대안을 제시받을 수 있습니다."
            rows="3"
          ></textarea>
        </div>

        <!-- 액션 버튼 -->
        <div class="dialog-actions">
          <button
            v-if="request.allowed_decisions.includes('reject')"
            @click="handleReject"
            class="btn btn-reject"
            :disabled="processing"
          >
            {{ processing ? '처리 중...' : (showFeedback ? '거부 확인' : '거부') }}
          </button>

          <button
            v-if="request.allowed_decisions.includes('edit') && isEditing"
            @click="handleEdit"
            :disabled="validating || !editedSql.trim() || processing"
            class="btn btn-edit"
          >
            {{ processing ? '실행 중...' : (validating ? '검증 중...' : '수정 후 실행') }}
          </button>

          <button
            v-if="request.allowed_decisions.includes('approve')"
            @click="handleApprove"
            class="btn btn-approve"
            :disabled="isEditing || processing"
          >
            {{ processing ? '실행 중...' : '실행' }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.approval-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.5);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
}

.approval-dialog {
  background: white;
  border-radius: 12px;
  box-shadow: 0 20px 40px rgba(0, 0, 0, 0.2);
  width: 90%;
  max-width: 700px;
  max-height: 80vh;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

.dialog-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 16px 20px;
  border-bottom: 1px solid #e5e7eb;
  background: #f9fafb;
}

.header-title {
  display: flex;
  align-items: center;
  gap: 8px;
}

.header-title .icon {
  font-size: 20px;
}

.header-title h3 {
  margin: 0;
  font-size: 18px;
  font-weight: 600;
  color: #111827;
}

.close-btn {
  background: none;
  border: none;
  font-size: 24px;
  cursor: pointer;
  color: #6b7280;
  padding: 4px;
  line-height: 1;
}

.close-btn:hover {
  color: #374151;
}

.dialog-message {
  padding: 16px 20px;
  background: #fef3c7;
  border-bottom: 1px solid #fcd34d;
}

.dialog-message p {
  margin: 0;
  color: #92400e;
  font-size: 14px;
}

.dialog-message .explanation {
  margin-top: 8px;
  color: #78350f;
  font-style: italic;
}

.sql-section {
  flex: 1;
  overflow: auto;
  padding: 16px 20px;
}

.sql-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 8px;
}

.sql-header .label {
  font-size: 13px;
  font-weight: 600;
  color: #374151;
}

.edit-btn,
.cancel-btn {
  background: #e0e7ff;
  color: #4338ca;
  border: none;
  padding: 4px 12px;
  border-radius: 4px;
  font-size: 12px;
  cursor: pointer;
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
  border-radius: 8px;
  overflow: hidden;
}

.sql-display pre {
  margin: 0;
  padding: 16px;
  overflow-x: auto;
}

.sql-display code {
  font-family: 'Fira Code', 'Monaco', 'Consolas', monospace;
  font-size: 13px;
  line-height: 1.6;
}

.sql-editor {
  border: 1px solid #d1d5db;
  border-radius: 8px;
  overflow: hidden;
}

.sql-textarea {
  width: 100%;
  padding: 12px;
  border: none;
  font-family: 'Fira Code', 'Monaco', 'Consolas', monospace;
  font-size: 13px;
  line-height: 1.6;
  resize: vertical;
  background: #1e1e1e;
  color: #d4d4d4;
}

.sql-textarea:focus {
  outline: none;
  box-shadow: 0 0 0 2px #3b82f6;
}

.validation-error {
  margin-top: 8px;
  padding: 8px 12px;
  background: #fef2f2;
  border: 1px solid #fecaca;
  border-radius: 4px;
  color: #dc2626;
  font-size: 13px;
}

.feedback-section {
  margin: 0 20px 16px;
  padding: 12px;
  background: #f9fafb;
  border-radius: 8px;
}

.feedback-section label {
  display: block;
  font-size: 13px;
  font-weight: 600;
  color: #374151;
  margin-bottom: 8px;
}

.feedback-section textarea {
  width: 100%;
  padding: 8px;
  border: 1px solid #e5e7eb;
  border-radius: 4px;
  font-size: 13px;
  resize: vertical;
}

.feedback-section textarea:focus {
  outline: none;
  border-color: #3b82f6;
}

.dialog-actions {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  padding: 16px 20px;
  border-top: 1px solid #e5e7eb;
  background: #f9fafb;
}

.btn {
  padding: 10px 20px;
  border-radius: 8px;
  border: none;
  cursor: pointer;
  font-size: 14px;
  font-weight: 500;
  transition: all 0.15s ease;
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
  background: #3b82f6;
  color: white;
}

.btn-approve:hover:not(:disabled) {
  background: #2563eb;
}
</style>
