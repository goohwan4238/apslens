<script setup lang="ts">
import { computed, ref, watch, onMounted, onUnmounted } from 'vue'

interface ReActStep {
  step_number: number
  phase: 'planning' | 'thinking' | 'action' | 'observation' | 'complete' | 'unknown'
  thought?: string | null
  action?: string | null
  tool_name?: string | null
  observation?: string | null
  summary: string
}

const props = withDefaults(defineProps<{
  steps: ReActStep[]
  isComplete?: boolean
  collapsible?: boolean
  defaultExpanded?: boolean
  isLoading?: boolean  // 처리 시작 대기 상태
}>(), {
  isComplete: false,
  collapsible: false,
  defaultExpanded: true,
  isLoading: false
})

// 접힘/펼침 상태
const isExpanded = ref(props.defaultExpanded)

// Timer for elapsed time
const startTime = ref<number>(Date.now())
const elapsedSeconds = ref<number>(0)
let timerInterval: number | null = null

const formattedTime = computed(() => {
  const secs = elapsedSeconds.value
  if (secs < 60) {
    return `${secs}s`
  }
  const mins = Math.floor(secs / 60)
  const remainingSecs = secs % 60
  return `${mins}m ${remainingSecs}s`
})

// Is processing active? - isComplete prop을 우선 확인
const isActive = computed(() => {
  if (props.isComplete) return false
  // 로딩 중이면 active
  if (props.isLoading) return true
  if (props.steps.length === 0) return false
  const lastStep = props.steps[props.steps.length - 1]
  return lastStep.phase !== 'complete'
})

// 마지막 스텝인지 확인
const isLastStep = (index: number) => {
  return index === props.steps.length - 1
}

// Timer control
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

// 헤더 클릭 핸들러
const toggleExpanded = () => {
  if (props.collapsible) {
    isExpanded.value = !isExpanded.value
  }
}

// Watch for step changes
watch(() => props.steps.length, () => {
  if (props.steps.length > 0 && !timerInterval && isActive.value) {
    startTimer()
  }
})

// Watch for loading state - start timer when loading begins
watch(() => props.isLoading, (loading) => {
  if (loading && !timerInterval) {
    startTimer()
  }
})

// Watch for completion - stop timer when done
watch(isActive, (active) => {
  if (!active) {
    stopTimer()
  }
})

// Watch isComplete prop directly
watch(() => props.isComplete, (complete) => {
  if (complete) {
    stopTimer()
  }
})

// collapsible이 아닐 때는 항상 펼침
watch(() => props.collapsible, (newVal) => {
  if (!newVal) {
    isExpanded.value = true
  }
})

onMounted(() => {
  if ((props.steps.length > 0 || props.isLoading) && isActive.value) {
    startTimer()
  }
})

onUnmounted(() => {
  stopTimer()
})

// 내용 포맷팅 - JSON을 보기 좋게 정리
const formatContent = (content: string | null | undefined): string => {
  if (!content) return ''

  // JSON 문자열인 경우 파싱 시도
  if (content.startsWith('{') || content.startsWith('[')) {
    try {
      const parsed = JSON.parse(content)
      // 핵심 정보만 추출
      if (parsed.sql) {
        return `SQL: ${parsed.sql.substring(0, 100)}${parsed.sql.length > 100 ? '...' : ''}`
      }
      if (parsed.matched_terms) {
        return `Found ${parsed.matched_terms.length} terms`
      }
      if (parsed.chart_type) {
        return `Chart: ${parsed.chart_type}`
      }
      // 그 외에는 요약
      return JSON.stringify(parsed).substring(0, 150) + '...'
    } catch {
      // JSON 파싱 실패시 그대로 반환
    }
  }
  return content
}

// 이모지 제거
const removeEmoji = (text: string): string => {
  return text.replace(/[\u{1F300}-\u{1F9FF}]|[\u{2600}-\u{26FF}]|[\u{2700}-\u{27BF}]|[\u{1F600}-\u{1F64F}]|[\u{1F680}-\u{1F6FF}]|[\u{1F1E0}-\u{1F1FF}]|[\u{1F900}-\u{1F9FF}]|[\u{1FA00}-\u{1FA6F}]|[\u{1FA70}-\u{1FAFF}]|[\u{231A}-\u{231B}]|[\u{23E9}-\u{23F3}]|[\u{23F8}-\u{23FA}]|[\u{25AA}-\u{25AB}]|[\u{25B6}]|[\u{25C0}]|[\u{25FB}-\u{25FE}]|[\u{2614}-\u{2615}]|[\u{2648}-\u{2653}]|[\u{267F}]|[\u{2693}]|[\u{26A1}]|[\u{26AA}-\u{26AB}]|[\u{26BD}-\u{26BE}]|[\u{26C4}-\u{26C5}]|[\u{26CE}]|[\u{26D4}]|[\u{26EA}]|[\u{26F2}-\u{26F3}]|[\u{26F5}]|[\u{26FA}]|[\u{26FD}]|[\u{2702}]|[\u{2705}]|[\u{2708}-\u{270D}]|[\u{270F}]|[\u{2712}]|[\u{2714}]|[\u{2716}]|[\u{271D}]|[\u{2721}]|[\u{2728}]|[\u{2733}-\u{2734}]|[\u{2744}]|[\u{2747}]|[\u{274C}]|[\u{274E}]|[\u{2753}-\u{2755}]|[\u{2757}]|[\u{2763}-\u{2764}]|[\u{2795}-\u{2797}]|[\u{27A1}]|[\u{27B0}]|[\u{27BF}]|[\u{2934}-\u{2935}]|[\u{2B05}-\u{2B07}]|[\u{2B1B}-\u{2B1C}]|[\u{2B50}]|[\u{2B55}]|[\u{3030}]|[\u{303D}]|[\u{3297}]|[\u{3299}]|📋|📊|🔍|💡|🤔|🎯|⚡/gu, '').trim()
}

// 간단한 Markdown 파싱 (bold, italic만 - 코드블록 제외)
const parseMarkdown = (text: string | null | undefined): string => {
  if (!text) return ''

  // 이모지 제거 후 처리
  let cleaned = removeEmoji(text)

  return cleaned
    // **bold** -> <strong>bold</strong>
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    // *italic* -> <em>italic</em> (단, ** 내부는 제외)
    .replace(/(?<!\*)\*([^*]+)\*(?!\*)/g, '<em>$1</em>')
    // 줄바꿈 유지
    .replace(/\n/g, '<br>')
}
</script>

<template>
  <div class="react-log" :class="{ 'react-log--collapsed': !isExpanded }">
    <!-- Header -->
    <button
      class="log-header"
      :class="{ 'log-header--clickable': collapsible }"
      @click="toggleExpanded"
      :disabled="!collapsible"
    >
      <div class="log-header-left">
        <span class="log-chevron">{{ isExpanded ? '▼' : '▶' }}</span>
        <span class="log-title">ReAct Log</span>
        <span class="log-count">({{ steps.length }} steps)</span>
      </div>
      <span v-if="isActive" class="log-time">{{ formattedTime }}</span>
      <span v-else-if="steps.length > 0" class="log-done">Done</span>
    </button>

    <!-- Body -->
    <div v-show="isExpanded" class="log-body">
      <div class="log-steps">
        <!-- 로딩 상태: 처리 시작 대기 중 -->
        <div v-if="isLoading && steps.length === 0" class="log-step log-step--active">
          <span class="step-phase">[...]</span>
          <div class="step-body">
            <span class="step-loading">계획 수립 중...</span>
          </div>
        </div>

        <TransitionGroup name="step-fade">
          <div
            v-for="(step, index) in steps"
            :key="step.step_number"
            class="log-step"
            :class="{ 'log-step--active': isActive && isLastStep(index) }"
          >
            <!-- 한 줄 형태: [phase] tool_name: content -->
            <span class="step-phase">[{{ step.phase.toUpperCase().slice(0, 3) }}]</span>

            <div class="step-body">
              <!-- Planning: 계획 수립 (LLM의 첫 번째 reasoning) -->
              <template v-if="step.phase === 'planning'">
                <span class="step-text">{{ step.summary }}</span>
                <span v-if="step.thought" class="step-thought" v-html="parseMarkdown(step.thought)"></span>
              </template>

              <!-- Action: 도구 호출 -->
              <template v-else-if="step.phase === 'action'">
                <span class="step-action-desc">{{ step.summary }}</span>
                <code class="step-tool">{{ step.tool_name }}</code>
              </template>

              <!-- Observation: 도구 결과 -->
              <template v-else-if="step.phase === 'observation'">
                <span class="step-obs-prefix">{{ step.summary }}</span>
                <span class="step-arrow">→</span>
                <span class="step-result" v-html="parseMarkdown(formatContent(step.observation))"></span>
              </template>

              <!-- Thinking: 추론 -->
              <template v-else-if="step.phase === 'thinking'">
                <span class="step-thought" v-html="parseMarkdown(step.thought || step.summary)"></span>
              </template>

              <!-- 기타 -->
              <template v-else>
                <span class="step-text" v-html="parseMarkdown(step.summary)"></span>
              </template>
            </div>
          </div>
        </TransitionGroup>
      </div>
    </div>
  </div>
</template>

<style scoped>
.react-log {
  background: #f8f9fa;
  border: 1px solid #e9ecef;
  border-radius: 6px;
  font-size: 12px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  overflow: hidden;
}

/* Header */
.log-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  width: 100%;
  padding: 6px 10px;
  background: #f1f3f4;
  border: none;
  border-bottom: 1px solid #e9ecef;
  text-align: left;
  color: #495057;
  cursor: default;
}

.log-header--clickable {
  cursor: pointer;
}

.log-header--clickable:hover {
  background: #e9ecef;
}

.log-header-left {
  display: flex;
  align-items: center;
  gap: 6px;
}

.log-chevron {
  font-size: 10px;
  color: #868e96;
}

.log-title {
  font-weight: 600;
  color: #495057;
}

.log-count {
  color: #868e96;
}

.log-time {
  color: #868e96;
  font-variant-numeric: tabular-nums;
}

.log-done {
  color: #40c057;
  font-weight: 500;
}

/* Body */
.log-body {
  max-height: 280px;
  overflow-y: auto;
}

.log-steps {
  display: flex;
  flex-direction: column;
}

/* Step - 한 줄 형태 */
.log-step {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 4px 10px;
  border-bottom: 1px solid #f1f3f4;
  line-height: 1.5;
}

.log-step:last-child {
  border-bottom: none;
}

.log-step--active {
  background: #fff9db;
  animation: blink 1s ease-in-out infinite;
}

/* Phase 라벨 */
.step-phase {
  flex-shrink: 0;
  width: 36px;
  color: #868e96;
  font-size: 10px;
}

/* Step body */
.step-body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4px;
}

.step-action-desc {
  color: #495057;
  margin-right: 4px;
}

.step-obs-prefix {
  color: #495057;
  font-weight: 500;
}

.step-tool {
  color: #364fc7;
  background: #e7f5ff;
  padding: 1px 4px;
  border-radius: 3px;
  font-size: 11px;
}

.step-arrow {
  color: #868e96;
}

.step-result {
  color: #495057;
  word-break: break-word;
}

.step-thought {
  color: #495057;
  word-break: break-word;
}

.step-detail {
  color: #868e96;
  font-size: 11px;
  word-break: break-word;
}

.step-thought-detail {
  color: #495057;
  font-size: 11px;
  word-break: break-word;
  margin-left: 4px;
}

.step-text {
  color: #495057;
}

/* 로딩 상태 */
.step-loading {
  color: #495057;
  animation: pulse 1.5s ease-in-out infinite;
}

@keyframes pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.4; }
}

/* Markdown 인라인 스타일 */
:deep(strong) {
  font-weight: 600;
  color: #212529;
}

:deep(em) {
  font-style: italic;
}

:deep(.inline-code) {
  background: #e7f5ff;
  color: #364fc7;
  padding: 1px 4px;
  border-radius: 3px;
  font-size: 11px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
}

/* Animations */
@keyframes blink {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.6; }
}

.step-fade-enter-active {
  transition: all 0.15s ease;
}

.step-fade-enter-from {
  opacity: 0;
}
</style>
