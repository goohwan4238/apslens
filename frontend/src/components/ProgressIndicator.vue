<script setup lang="ts">
import { computed, ref, watch, onMounted, onUnmounted } from 'vue'

interface ProgressStep {
  node: string
  status: 'pending' | 'running' | 'completed' | 'failed'
  message?: string
}

const props = withDefaults(defineProps<{
  steps: ProgressStep[]
  collapsible?: boolean
  defaultExpanded?: boolean
}>(), {
  collapsible: false,
  defaultExpanded: true,
})

// 접기/펼치기 상태
const isExpanded = ref(props.defaultExpanded)

const nodeLabels: Record<string, string> = {
  // LangGraph 노드
  schema_search: '스키마 검색',
  query_rewrite: '질문 분석',
  query_generate: 'SQL 생성',
  query_validate: '쿼리 검증',
  query_execute: '쿼리 실행',
  result_evaluate: '결과 평가',
  visualize: '시각화 생성',
  response_generate: '응답 생성',
  error_handler: '오류 처리',
  // Deep Agent 노드
  glossary_pre_search: '용어 검색',
  generate_alternatives: '대안 생성',
}

// 경과 시간 측정
const startTime = ref<number>(Date.now())
const elapsedSeconds = ref<number>(0)
let timerInterval: number | null = null

// 경과 시간 포맷팅 (초 단위)
const formattedTime = computed(() => {
  const secs = elapsedSeconds.value
  if (secs < 60) {
    return `${secs}s`
  }
  const mins = Math.floor(secs / 60)
  const remainingSecs = secs % 60
  return `${mins}m ${remainingSecs}s`
})

// 현재 실행 중인 단계 찾기
const currentStep = computed(() => {
  const running = props.steps.find(s => s.status === 'running')
  if (running) return running

  // running이 없으면 마지막 completed 단계 반환
  const completed = props.steps.filter(s => s.status === 'completed')
  return completed.length > 0 ? completed[completed.length - 1] : props.steps[0]
})

// 완료된 단계 수
const completedCount = computed(() =>
  props.steps.filter(s => s.status === 'completed').length
)

// 전체 단계 수
const totalSteps = computed(() => props.steps.length)

// 진행률 (%)
const progressPercent = computed(() =>
  totalSteps.value > 0 ? Math.round((completedCount.value / totalSteps.value) * 100) : 0
)

// 현재 단계 라벨
const currentLabel = computed(() => {
  if (!currentStep.value) return '준비 중...'
  return nodeLabels[currentStep.value.node] || currentStep.value.node
})

// 실행 중 여부
const isRunning = computed(() =>
  props.steps.some(s => s.status === 'running')
)

// 타이머 시작/중지
const startTimer = () => {
  startTime.value = Date.now()
  elapsedSeconds.value = 0
  if (timerInterval) clearInterval(timerInterval)
  timerInterval = window.setInterval(() => {
    elapsedSeconds.value = Math.floor((Date.now() - startTime.value) / 1000)
  }, 1000)
}

const stopTimer = () => {
  if (timerInterval) {
    clearInterval(timerInterval)
    timerInterval = null
  }
}

// steps 변경 감지하여 타이머 제어
watch(() => props.steps, (newSteps) => {
  const hasRunning = newSteps.some(s => s.status === 'running')
  if (hasRunning && !timerInterval) {
    startTimer()
  } else if (!hasRunning && timerInterval) {
    stopTimer()
  }
}, { deep: true, immediate: true })

onMounted(() => {
  if (isRunning.value) {
    startTimer()
  }
})

onUnmounted(() => {
  stopTimer()
})
</script>

<template>
  <div class="progress-indicator" :class="{ 'collapsible': collapsible }">
    <!-- 헤더 (collapsible일 때 클릭 가능) -->
    <div
      class="progress-header"
      :class="{ 'clickable': collapsible }"
      @click="collapsible && (isExpanded = !isExpanded)"
    >
      <div class="progress-content">
        <!-- 심플한 점멸 아이콘 -->
        <span :class="['progress-dot', { 'blinking': isRunning }]"></span>

        <!-- 현재 단계 텍스트 -->
        <span class="progress-text">
          {{ collapsible ? '실행 로그' : currentLabel }}
        </span>

        <!-- 진행률 표시 -->
        <span class="progress-count">
          ({{ completedCount }}/{{ totalSteps }})
        </span>

        <!-- 경과 시간 (진행 중일 때만) -->
        <span v-if="!collapsible" class="elapsed-time">
          {{ formattedTime }}
        </span>

        <!-- 접기/펼치기 아이콘 -->
        <span v-if="collapsible" class="collapse-icon">
          {{ isExpanded ? '▼' : '▶' }}
        </span>
      </div>

      <!-- 프로그레스 바 (진행 중일 때만) -->
      <div v-if="!collapsible" class="progress-bar-container">
        <div
          class="progress-bar"
          :style="{ width: `${progressPercent}%` }"
        ></div>
      </div>
    </div>

    <!-- 확장된 스텝 목록 (collapsible 모드에서 펼쳐졌을 때) -->
    <div v-if="collapsible && isExpanded" class="steps-list">
      <div
        v-for="step in steps"
        :key="step.node"
        class="step-item"
        :class="step.status"
      >
        <span class="step-icon">
          {{ step.status === 'completed' ? '✓' : step.status === 'failed' ? '✗' : '○' }}
        </span>
        <span class="step-label">{{ nodeLabels[step.node] || step.node }}</span>
        <span v-if="step.message" class="step-message">{{ step.message }}</span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.progress-indicator {
  background: linear-gradient(135deg, #f8fafc 0%, #f1f5f9 100%);
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 12px 16px;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.05);
}

.progress-content {
  display: flex;
  align-items: center;
  gap: 10px;
}

/* 심플한 점 아이콘 */
.progress-dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background-color: #94a3b8;
  flex-shrink: 0;
}

/* 진행 중일 때 파란색 점멸 */
.progress-dot.blinking {
  background-color: #3b82f6;
  animation: blink 1s ease-in-out infinite;
}

@keyframes blink {
  0%, 100% {
    opacity: 1;
  }
  50% {
    opacity: 0.3;
  }
}

.progress-text {
  font-size: 0.9rem;
  font-weight: 500;
  color: #334155;
  min-width: 80px;
  transition: all 0.3s ease;
}

.progress-count {
  font-size: 0.75rem;
  color: #94a3b8;
  font-weight: 500;
}

.elapsed-time {
  font-size: 0.75rem;
  color: #64748b;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  min-width: 45px;
}

.progress-bar-container {
  flex: 1;
  height: 6px;
  background: #e2e8f0;
  border-radius: 3px;
  overflow: hidden;
  min-width: 80px;
}

.progress-bar {
  height: 100%;
  background: linear-gradient(90deg, #3b82f6 0%, #60a5fa 100%);
  border-radius: 3px;
  transition: width 0.4s ease-out;
  position: relative;
}

/* 프로그레스 바 반짝임 */
.progress-bar::after {
  content: '';
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: linear-gradient(
    90deg,
    transparent 0%,
    rgba(255, 255, 255, 0.4) 50%,
    transparent 100%
  );
  animation: shimmer 1.5s infinite;
}

@keyframes shimmer {
  0% {
    transform: translateX(-100%);
  }
  100% {
    transform: translateX(100%);
  }
}

/* Collapsible 모드 스타일 */
.progress-indicator.collapsible {
  padding: 8px 12px;
}

.progress-header.clickable {
  cursor: pointer;
}

.progress-header.clickable:hover {
  opacity: 0.8;
}

.collapse-icon {
  font-size: 0.7rem;
  color: #64748b;
  margin-left: auto;
}

.steps-list {
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px solid #e2e8f0;
}

.step-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 0;
  font-size: 0.8rem;
}

.step-item.completed {
  color: #10b981;
}

.step-item.failed {
  color: #ef4444;
}

.step-item.pending,
.step-item.running {
  color: #64748b;
}

.step-icon {
  width: 16px;
  text-align: center;
}

.step-label {
  font-weight: 500;
}

.step-message {
  color: #94a3b8;
  font-size: 0.75rem;
  margin-left: auto;
}
</style>
