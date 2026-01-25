<script setup lang="ts">
import { ref, onMounted, watch, computed, onUnmounted, nextTick } from 'vue'
import * as echarts from 'echarts'

interface QueryResult {
  data: Record<string, unknown>[]
  columns: { name: string; type: string }[]
  row_count: number
  execution_time_ms: number
}

interface Visualization {
  type: string
  config: Record<string, unknown>
}

const props = withDefaults(defineProps<{
  result: QueryResult
  visualization?: Visualization
  showChartTab?: boolean  // 차트 탭 표시 여부 (기본: true, undefined)
}>(), {
  showChartTab: undefined  // undefined면 자동 판단
})

const chartRef = ref<HTMLDivElement | null>(null)
const activeTab = ref<'table' | 'chart'>('table')
let chartInstance: echarts.ECharts | null = null

// 차트 타입 변경 기능
const availableChartTypes = ['line', 'bar', 'stacked_bar', 'pie', 'scatter'] as const
type ChartType = typeof availableChartTypes[number]
const currentChartType = ref<ChartType>('line')

const chartTypeLabels: Record<ChartType, string> = {
  line: '📈 선',
  bar: '📊 막대',
  stacked_bar: '📊 누적막대',
  pie: '🥧 파이',
  scatter: '⚫ 산점도'
}

// Sorting
const sortColumn = ref<string | null>(null)
const sortDirection = ref<'asc' | 'desc'>('asc')

const toggleSort = (columnName: string) => {
  if (sortColumn.value === columnName) {
    // 같은 컬럼 클릭: 방향 토글 또는 정렬 해제
    if (sortDirection.value === 'asc') {
      sortDirection.value = 'desc'
    } else {
      // desc 상태에서 다시 클릭하면 정렬 해제
      sortColumn.value = null
      sortDirection.value = 'asc'
    }
  } else {
    // 다른 컬럼 클릭: 해당 컬럼으로 오름차순 정렬
    sortColumn.value = columnName
    sortDirection.value = 'asc'
  }
  // 정렬 변경 시 첫 페이지로 이동
  currentPage.value = 1
}

const getSortIcon = (columnName: string): string => {
  if (sortColumn.value !== columnName) return ''
  return sortDirection.value === 'asc' ? '▲' : '▼'
}

const sortedData = computed(() => {
  if (!sortColumn.value) {
    return props.result.data
  }

  const column = props.result.columns.find(c => c.name === sortColumn.value)
  const isNumeric = column ? isNumericColumn(column) : false

  return [...props.result.data].sort((a, b) => {
    const aVal = a[sortColumn.value!]
    const bVal = b[sortColumn.value!]

    // null/undefined 처리
    if (aVal == null && bVal == null) return 0
    if (aVal == null) return sortDirection.value === 'asc' ? 1 : -1
    if (bVal == null) return sortDirection.value === 'asc' ? -1 : 1

    let comparison = 0

    if (isNumeric) {
      // 숫자형 비교
      const aNum = typeof aVal === 'number' ? aVal : parseFloat(String(aVal))
      const bNum = typeof bVal === 'number' ? bVal : parseFloat(String(bVal))
      comparison = aNum - bNum
    } else {
      // 문자열 비교 (한글 정렬 지원)
      comparison = String(aVal).localeCompare(String(bVal), 'ko')
    }

    return sortDirection.value === 'asc' ? comparison : -comparison
  })
})

// Pagination
const currentPage = ref(1)
const pageSize = ref(20)

const totalPages = computed(() => {
  return Math.ceil(sortedData.value.length / pageSize.value)
})

const paginatedData = computed(() => {
  const start = (currentPage.value - 1) * pageSize.value
  const end = start + pageSize.value
  return sortedData.value.slice(start, end)
})

const goToPage = (page: number) => {
  if (page >= 1 && page <= totalPages.value) {
    currentPage.value = page
  }
}

const visiblePageNumbers = computed(() => {
  const pages: number[] = []
  const total = totalPages.value
  const current = currentPage.value

  if (total <= 7) {
    for (let i = 1; i <= total; i++) pages.push(i)
  } else {
    pages.push(1)
    if (current > 3) pages.push(-1) // ellipsis
    for (let i = Math.max(2, current - 1); i <= Math.min(total - 1, current + 1); i++) {
      pages.push(i)
    }
    if (current < total - 2) pages.push(-1) // ellipsis
    pages.push(total)
  }
  return pages
})

// 차트 표시 가능 여부
const hasChart = computed(() => {
  // 명시적으로 차트 숨김 요청
  if (props.showChartTab === false) {
    return false
  }

  // 시각화 설정 없음
  if (!props.visualization) {
    return false
  }

  // table/none 타입은 차트 없음
  if (props.visualization.type === 'table' || props.visualization.type === 'none') {
    return false
  }

  // 데이터 부족 (2행 미만은 차트에 부적합)
  if (!props.result?.data || props.result.data.length < 2) {
    return false
  }

  return true
})

// 차트 설정 생성 함수
const buildChartConfig = (chartType: ChartType) => {
  if (!props.visualization) return null

  const baseConfig = props.visualization.config as Record<string, unknown>
  const data = props.result.data
  const columns = props.result.columns

  // 디버그: 백엔드 config 확인
  console.log('[ResultViewer] baseConfig:', baseConfig)
  console.log('[ResultViewer] _grouping_applied:', baseConfig._grouping_applied)
  console.log('[ResultViewer] xAxis:', baseConfig.xAxis)
  console.log('[ResultViewer] series:', baseConfig.series)

  // 백엔드에서 그룹핑이 적용된 config가 있는 경우
  // _grouping_applied 플래그 확인하고 차트 타입 변환 시 재활용
  // pie, scatter는 그룹핑 구조를 지원하지 않으므로 제외
  const supportsGrouping = ['line', 'bar', 'stacked_bar'].includes(chartType)
  if (baseConfig._grouping_applied && supportsGrouping) {
    // 백엔드 config에서 필요한 정보 추출
    const backendSeries = baseConfig.series as Array<{name: string; data: number[]}>
    const backendXAxis = baseConfig.xAxis as {data: string[]}
    const backendLegend = baseConfig.legend as {data: string[]}

    if (backendSeries && backendXAxis) {
      console.log(`Using backend-generated grouped config for ${chartType}`, baseConfig)

      // 차트 타입에 맞게 시리즈 변환
      const convertedSeries = backendSeries.map(s => ({
        ...s,
        type: chartType === 'stacked_bar' ? 'bar' : chartType,
        ...(chartType === 'stacked_bar' && { stack: 'total' }),
        ...(chartType === 'line' && {
          smooth: false,
          symbol: 'circle',
          symbolSize: 6
        }),
        ...((chartType === 'bar' || chartType === 'stacked_bar') && {
          itemStyle: { borderRadius: chartType === 'stacked_bar' ? 0 : [4, 4, 0, 0] }
        }),
      }))

      return {
        title: baseConfig.title,
        tooltip: {
          trigger: 'axis',
          backgroundColor: 'rgba(255, 255, 255, 0.95)',
          borderColor: '#ccc',
          borderWidth: 1,
          textStyle: { color: '#333' },
          axisPointer: { type: chartType === 'bar' || chartType === 'stacked_bar' ? 'shadow' : 'line' }
        },
        grid: {
          left: '3%',
          right: '4%',
          bottom: '18%',
          containLabel: true
        },
        animation: true,
        xAxis: backendXAxis,
        yAxis: baseConfig.yAxis,
        legend: {
          show: true,
          bottom: 0,
          left: 'center',
          type: 'scroll',
          data: backendLegend?.data || backendSeries.map(s => s.name)
        },
        series: convertedSeries,
        _grouping_applied: true
      }
    }
  }

  // X축 컬럼 찾기 (첫 번째 컬럼)
  const xColumn = columns[0]?.name || ''

  // Y축 컬럼들 찾기 (X축이 아닌 컬럼들)
  // 1. 먼저 타입 기반으로 숫자형 컬럼 찾기
  let yColumns = columns
    .filter(col => col.name !== xColumn && isNumericColumn(col))
    .map(col => col.name)

  // 2. 타입 기반으로 못 찾으면, 첫 번째 컬럼 외 나머지 모든 컬럼 사용
  if (yColumns.length === 0 && columns.length > 1) {
    yColumns = columns.slice(1).map(col => col.name)
  }

  // 3. 디버그 로그
  console.log('Chart Config Debug:', {
    columns: columns.map(c => ({ name: c.name, type: c.type })),
    xColumn,
    yColumns,
    sampleData: data[0]
  })

  // X축 데이터
  const xData = data.map(row => String(row[xColumn] ?? ''))

  // 숫자 포맷 함수 (천자리 구분점)
  const formatNum = (val: number | string): string => {
    const num = typeof val === 'string' ? parseFloat(val) : val
    if (isNaN(num)) return String(val)
    return num.toLocaleString('ko-KR')
  }

  // 공통 설정
  const commonConfig = {
    title: baseConfig.title || { text: 'Query Results', left: 'center' },
    tooltip: {
      trigger: chartType === 'pie' ? 'item' : 'axis',
      backgroundColor: 'rgba(255, 255, 255, 0.95)',
      borderColor: '#ccc',
      borderWidth: 1,
      textStyle: { color: '#333' },
      valueFormatter: (value: number) => formatNum(value),
      ...(chartType !== 'pie' && {
        axisPointer: { type: chartType === 'bar' ? 'shadow' : 'line' }
      })
    },
    grid: {
      left: '3%',
      right: '4%',
      bottom: '15%',
      containLabel: true
    },
    animation: true
  }

  if (chartType === 'pie') {
    const valueColumn = yColumns[0] || columns[1]?.name || ''
    return {
      ...commonConfig,
      legend: {
        orient: 'vertical',
        left: 'left',
        top: 'middle'
      },
      series: [{
        type: 'pie',
        radius: ['40%', '70%'],
        center: ['60%', '50%'],
        avoidLabelOverlap: true,
        itemStyle: {
          borderRadius: 4,
          borderColor: '#fff',
          borderWidth: 2
        },
        label: {
          show: true,
          formatter: (params: { name: string; value: number; percent: number }) =>
            `${params.name}: ${formatNum(params.value)} (${params.percent.toFixed(1)}%)`
        },
        data: data.map(row => ({
          name: String(row[xColumn] ?? ''),
          value: row[valueColumn] ?? 0
        }))
      }]
    }
  }

  if (chartType === 'scatter') {
    const xNumColumn = yColumns[0] || ''
    const yNumColumn = yColumns[1] || yColumns[0] || ''
    return {
      ...commonConfig,
      xAxis: {
        type: 'value',
        name: xNumColumn,
        nameLocation: 'middle',
        nameGap: 30,
        axisLabel: {
          formatter: (value: number) => formatNum(value)
        }
      },
      yAxis: {
        type: 'value',
        name: yNumColumn,
        nameLocation: 'middle',
        nameGap: 40,
        axisLabel: {
          formatter: (value: number) => formatNum(value)
        }
      },
      series: [{
        type: 'scatter',
        data: data.map(row => [row[xNumColumn] ?? 0, row[yNumColumn] ?? 0]),
        symbolSize: 10
      }]
    }
  }

  // Line, Bar, or Stacked Bar chart
  const isStacked = chartType === 'stacked_bar'
  const actualChartType = isStacked ? 'bar' : chartType

  // 누적 막대 차트: 데이터 피벗 필요
  // 데이터 구조: [{ 조직명: 'A', 확도: '80%', 매출: 1000 }, ...]
  // 필요한 구조: X축=조직명, 시리즈=확도별, 값=매출
  if (isStacked && columns.length === 3) {
    // 3개 컬럼: X축 카테고리, 스택 카테고리, 값
    const xColumn = columns[0].name  // 조직명
    const stackColumn = columns[1].name  // 확도
    const valueColumn = columns[2].name  // 매출

    // 고유한 X축 값 추출
    const uniqueXValues = [...new Set(data.map(row => String(row[xColumn] ?? '')))]
    // 고유한 스택 카테고리 추출
    const uniqueStackValues = [...new Set(data.map(row => String(row[stackColumn] ?? '')))]

    console.log('Stacked Bar Pivot:', {
      xColumn, stackColumn, valueColumn,
      uniqueXValues, uniqueStackValues
    })

    // 데이터 피벗: 각 스택 카테고리별 시리즈 생성
    const stackedSeries = uniqueStackValues.map(stackValue => {
      const seriesData = uniqueXValues.map(xValue => {
        const row = data.find(r =>
          String(r[xColumn]) === xValue &&
          String(r[stackColumn]) === stackValue
        )
        return row ? (row[valueColumn] as number ?? 0) : 0
      })

      return {
        type: 'bar' as const,
        name: String(stackValue),
        data: seriesData,
        stack: 'total',
        emphasis: { focus: 'series' },
        itemStyle: { borderRadius: 0 }
      }
    })

    return {
      ...commonConfig,
      legend: {
        show: true,
        bottom: 0,
        data: uniqueStackValues
      },
      xAxis: {
        type: 'category',
        data: uniqueXValues,
        axisLabel: {
          rotate: uniqueXValues.length > 5 ? 30 : 0,
          interval: 0
        }
      },
      yAxis: {
        type: 'value',
        axisLabel: {
          formatter: (value: number) => value.toLocaleString('ko-KR')
        }
      },
      series: stackedSeries
    }
  }

  // 라인 차트 + 3개 컬럼: 피벗 적용 (날짜, 카테고리, 값 → 카테고리별 시리즈)
  // 데이터 구조: [{ 날짜: '2024-01-01', 제품명: 'A', 수요량: 100 }, ...]
  // 필요한 구조: X축=날짜, 시리즈=제품별, 값=수요량
  if (chartType === 'line' && columns.length === 3) {
    const xColumn = columns[0].name        // 날짜
    const seriesColumn = columns[1].name   // 제품명 (카테고리)
    const valueColumn = columns[2].name    // 수요량 (값)

    // 고유 X값 추출 (날짜)
    const uniqueXValues = [...new Set(data.map(row => String(row[xColumn] ?? '')))]
    // 고유 시리즈값 추출 (제품명)
    const uniqueSeriesValues = [...new Set(data.map(row => String(row[seriesColumn] ?? '')))]

    console.log('Line Chart Pivot:', {
      xColumn, seriesColumn, valueColumn,
      uniqueXValues, uniqueSeriesValues
    })

    // 각 시리즈별 데이터 생성
    const pivotedSeries = uniqueSeriesValues.map(seriesValue => {
      const seriesData = uniqueXValues.map(xValue => {
        const row = data.find(r =>
          String(r[xColumn]) === xValue &&
          String(r[seriesColumn]) === seriesValue
        )
        return row ? (row[valueColumn] as number ?? 0) : 0
      })

      return {
        type: 'line' as const,
        name: String(seriesValue),
        data: seriesData,
        smooth: false,
        symbol: 'circle',
        symbolSize: 6,
        lineStyle: { width: 2 }
      }
    })

    return {
      ...commonConfig,
      legend: {
        show: true,
        bottom: 0,
        data: uniqueSeriesValues
      },
      xAxis: {
        type: 'category',
        data: uniqueXValues,
        axisLabel: {
          rotate: uniqueXValues.length > 10 ? 30 : 0,
          interval: 0
        }
      },
      yAxis: {
        type: 'value',
        axisLabel: {
          formatter: (value: number) => value.toLocaleString('ko-KR')
        }
      },
      series: pivotedSeries
    }
  }

  // 일반 Line, Bar 또는 다중 숫자 컬럼 누적 막대
  const series = yColumns.map(yCol => ({
    type: actualChartType,
    name: yCol.replace(/_/g, ' '),
    data: data.map(row => row[yCol] ?? 0),
    smooth: false, // 직선 연결
    ...(isStacked && { stack: 'total' }), // 누적 막대
    ...(chartType === 'line' && {
      symbol: 'circle',
      symbolSize: 6,
      lineStyle: { width: 2 }
    }),
    ...((chartType === 'bar' || isStacked) && {
      itemStyle: { borderRadius: isStacked ? 0 : [4, 4, 0, 0] }
    }),
    label: {
      show: data.length <= 8 && yColumns.length === 1 && !isStacked,
      position: 'top',
      formatter: (params: { value: number }) => formatNum(params.value)
    }
  }))

  return {
    ...commonConfig,
    legend: {
      show: yColumns.length > 1 || isStacked,
      bottom: 0,
      data: yColumns.map(col => col.replace(/_/g, ' '))
    },
    xAxis: {
      type: 'category',
      data: xData,
      axisLabel: {
        rotate: data.length > 5 ? 30 : 0,
        interval: 0
      }
    },
    yAxis: {
      type: 'value',
      axisLabel: {
        formatter: (value: number) => value.toLocaleString('ko-KR')
      }
    },
    series
  }
}

const initChart = () => {
  if (!chartRef.value || !props.visualization || props.visualization.type === 'table') return

  if (chartInstance) {
    chartInstance.dispose()
  }

  chartInstance = echarts.init(chartRef.value)

  // 초기 차트 타입 설정
  if (props.visualization.type) {
    currentChartType.value = props.visualization.type as ChartType
  }

  // 차트 설정 생성 및 적용
  const config = buildChartConfig(currentChartType.value)
  if (config) {
    chartInstance.setOption(config)
  }
}

// 차트 타입 변경 시 재렌더링
const changeChartType = (newType: ChartType) => {
  currentChartType.value = newType
  if (chartInstance) {
    const config = buildChartConfig(newType)
    if (config) {
      chartInstance.setOption(config, true) // true = replace all options
    }
  }
}

onMounted(async () => {
  if (hasChart.value) {
    activeTab.value = 'chart' // Show chart tab first
    await nextTick() // Wait for DOM update
    initChart() // Then initialize chart with correct dimensions
  }
})

// visualization 또는 result가 변경되면 차트 재초기화
watch([() => props.visualization, () => props.result], ([newViz, newResult], [oldViz, oldResult]) => {
  // 새로운 데이터가 다른 경우에만 재초기화
  const vizChanged = JSON.stringify(newViz) !== JSON.stringify(oldViz)
  const resultChanged = JSON.stringify(newResult?.data) !== JSON.stringify(oldResult?.data)

  if (vizChanged || resultChanged) {
    // 이전 차트 정리
    if (chartInstance) {
      chartInstance.dispose()
      chartInstance = null
    }

    // 새 visualization이 있으면 차트 초기화
    if (hasChart.value) {
      nextTick(() => {
        initChart()
      })
    } else {
      // 차트가 없으면 테이블 탭으로 전환
      activeTab.value = 'table'
    }
  }
}, { deep: true })

// 결과 데이터 변경 시 정렬/페이지/차트타입 초기화
watch(() => props.result, (newResult, oldResult) => {
  // 데이터가 다른 경우에만 초기화 (같은 데이터면 유지)
  const isNewData = JSON.stringify(newResult?.data) !== JSON.stringify(oldResult?.data)
  if (isNewData) {
    sortColumn.value = null
    sortDirection.value = 'asc'
    currentPage.value = 1

    // 새 visualization이 있으면 차트 타입 업데이트
    if (props.visualization?.type) {
      currentChartType.value = props.visualization.type as ChartType
    }

    // 새 데이터에 차트가 있으면 차트 탭으로, 없으면 테이블 탭으로
    if (hasChart.value) {
      activeTab.value = 'chart'
    } else {
      activeTab.value = 'table'
    }
  }
}, { deep: true })

// Resize chart when tab becomes visible
watch(activeTab, (newTab) => {
  if (newTab === 'chart' && chartInstance) {
    // Use nextTick to ensure DOM is updated before resize
    setTimeout(() => {
      chartInstance?.resize()
    }, 100)
  }
})

// Handle window resize
const handleResize = () => {
  chartInstance?.resize()
}

onMounted(() => {
  window.addEventListener('resize', handleResize)
})

onUnmounted(() => {
  window.removeEventListener('resize', handleResize)
  chartInstance?.dispose()
})

// 통화/금액 관련 컬럼 패턴
const currencyPatterns = [
  /매출/i, /금액/i, /비용/i, /수익/i, /이익/i, /손실/i,
  /price/i, /amount/i, /cost/i, /revenue/i, /profit/i, /total/i,
  /sum/i, /avg/i, /평균/i, /합계/i, /단가/i, /가격/i
]

// 숫자형 컬럼 타입
const numericTypes = ['integer', 'bigint', 'smallint', 'numeric', 'decimal', 'real', 'double precision', 'float', 'int4', 'int8', 'float4', 'float8']

// 컬럼이 숫자형인지 확인
const isNumericColumn = (col: { name: string; type: string }): boolean => {
  const typeLower = col.type.toLowerCase()
  return numericTypes.some(t => typeLower.includes(t))
}

// 컬럼이 통화/금액인지 확인 (숫자형이면서 이름이 통화 패턴과 매칭)
const isCurrencyColumn = (col: { name: string; type: string }): boolean => {
  if (!isNumericColumn(col)) return false
  return currencyPatterns.some(pattern => pattern.test(col.name))
}

// ID 또는 연도 컬럼인지 확인 (천단위 구분자 제외 대상)
const isIdOrYearColumn = (col: { name: string; type: string }): boolean => {
  const nameLower = col.name.toLowerCase()
  return /^id$|_id$|^year$|^연도$|년도|year_|_year/i.test(nameLower)
}

// 숫자 포맷팅 (천단위 구분자)
const formatNumber = (value: number, col: { name: string; type: string }): string => {
  // ID나 연도는 천단위 구분자 없이 표시
  if (isIdOrYearColumn(col)) {
    return String(value)
  }

  // 정수형이면 천단위 구분자만
  if (Number.isInteger(value)) {
    return value.toLocaleString('ko-KR')
  }

  // 소수점이 있으면 적절히 표시
  return value.toLocaleString('ko-KR', {
    minimumFractionDigits: 0,
    maximumFractionDigits: 2
  })
}

const formatCellValue = (value: unknown, col?: { name: string; type: string }): string => {
  if (value === null || value === undefined) return '-'
  if (typeof value === 'object') return JSON.stringify(value)

  // 숫자형 값이고 컬럼 정보가 있으면 포맷팅
  if (col && typeof value === 'number') {
    return formatNumber(value, col)
  }

  // 문자열이지만 숫자로 파싱 가능한 경우
  if (col && typeof value === 'string' && isNumericColumn(col)) {
    const num = parseFloat(value)
    if (!isNaN(num)) {
      return formatNumber(num, col)
    }
  }

  return String(value)
}

// 컬럼의 정렬 클래스 결정
const getColumnAlignClass = (col: { name: string; type: string }): string => {
  if (isNumericColumn(col) && !isIdOrYearColumn(col)) {
    return 'text-right'
  }
  return 'text-left'
}
</script>

<template>
  <div class="bg-white border border-gray-200 rounded-lg overflow-hidden">
    <!-- Header -->
    <div class="flex justify-between items-center px-4 py-2 bg-gray-50 border-b border-gray-200">
      <div class="flex items-center gap-4">
        <span class="text-sm text-gray-600">
          {{ result.row_count }} rows in {{ result.execution_time_ms }}ms
        </span>
      </div>

      <!-- Tab switcher -->
      <div v-if="hasChart" class="flex gap-1">
        <button
          @click="activeTab = 'table'"
          :class="[
            'px-3 py-1 text-sm rounded',
            activeTab === 'table'
              ? 'bg-primary-100 text-primary-700'
              : 'text-gray-600 hover:bg-gray-100'
          ]"
        >
          📊 Table
        </button>
        <button
          @click="activeTab = 'chart'"
          :class="[
            'px-3 py-1 text-sm rounded',
            activeTab === 'chart'
              ? 'bg-primary-100 text-primary-700'
              : 'text-gray-600 hover:bg-gray-100'
          ]"
        >
          📈 Chart
        </button>
      </div>
    </div>

    <!-- Content -->
    <div class="p-4">
      <!-- Table View -->
      <div v-show="activeTab === 'table'">
        <div class="overflow-x-auto">
          <table class="w-full text-sm">
            <thead>
              <tr class="border-b border-gray-200">
                <th
                  v-for="col in result.columns"
                  :key="col.name"
                  @click="toggleSort(col.name)"
                  :class="[
                    'px-3 py-2 font-medium text-gray-700 bg-gray-50 whitespace-nowrap cursor-pointer hover:bg-gray-100 select-none transition-colors',
                    getColumnAlignClass(col)
                  ]"
                >
                  <div class="flex items-center gap-1" :class="{ 'justify-end': isNumericColumn(col) && !isIdOrYearColumn(col) }">
                    <span>{{ col.name }}</span>
                    <span v-if="sortColumn === col.name" class="text-[10px] text-blue-600 ml-0.5">
                      {{ getSortIcon(col.name) }}
                    </span>
                  </div>
                </th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="(row, index) in paginatedData"
                :key="index"
                class="border-b border-gray-100 hover:bg-gray-50"
              >
                <td
                  v-for="col in result.columns"
                  :key="col.name"
                  :class="[
                    'px-3 py-2 text-gray-600 whitespace-nowrap',
                    getColumnAlignClass(col)
                  ]"
                >
                  <span :class="{ 'text-gray-400 italic': row[col.name] === null }">
                    {{ formatCellValue(row[col.name], col) }}
                  </span>
                </td>
              </tr>
              <tr v-if="result.data.length === 0">
                <td :colspan="result.columns.length" class="px-3 py-8 text-center text-gray-500">
                  No results returned
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <!-- Pagination -->
        <div v-if="totalPages > 1" class="flex items-center justify-between mt-4 pt-3 border-t border-gray-200">
          <div class="text-sm text-gray-500">
            Showing {{ (currentPage - 1) * pageSize + 1 }}-{{ Math.min(currentPage * pageSize, result.data.length) }}
            of {{ result.data.length }} rows
          </div>

          <div class="flex items-center gap-1">
            <!-- Previous -->
            <button
              @click="goToPage(currentPage - 1)"
              :disabled="currentPage === 1"
              class="px-2 py-1 text-sm rounded hover:bg-gray-100 disabled:opacity-50 disabled:cursor-not-allowed"
            >
              ←
            </button>

            <!-- Page numbers -->
            <template v-for="page in visiblePageNumbers" :key="page">
              <span v-if="page === -1" class="px-2 text-gray-400">...</span>
              <button
                v-else
                @click="goToPage(page)"
                :class="[
                  'px-3 py-1 text-sm rounded',
                  currentPage === page
                    ? 'bg-primary-600 text-white'
                    : 'hover:bg-gray-100 text-gray-700'
                ]"
              >
                {{ page }}
              </button>
            </template>

            <!-- Next -->
            <button
              @click="goToPage(currentPage + 1)"
              :disabled="currentPage === totalPages"
              class="px-2 py-1 text-sm rounded hover:bg-gray-100 disabled:opacity-50 disabled:cursor-not-allowed"
            >
              →
            </button>

            <!-- Page size selector -->
            <select
              v-model="pageSize"
              @change="currentPage = 1"
              class="ml-4 text-sm border border-gray-300 rounded px-2 py-1"
            >
              <option :value="10">10 / page</option>
              <option :value="20">20 / page</option>
              <option :value="50">50 / page</option>
              <option :value="100">100 / page</option>
            </select>
          </div>
        </div>
      </div>

      <!-- Chart View -->
      <div v-show="activeTab === 'chart' && hasChart" class="w-full h-full flex flex-col" style="min-height: 420px;">
        <!-- 차트 타입 선택 (왼쪽 상단 콤보박스) -->
        <div class="flex items-center gap-2 mb-2">
          <label class="text-sm text-gray-500">차트 유형:</label>
          <select
            :value="currentChartType"
            @change="changeChartType(($event.target as HTMLSelectElement).value as ChartType)"
            class="text-sm border border-gray-300 rounded-md px-2 py-1 bg-white focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
          >
            <option v-for="type in availableChartTypes" :key="type" :value="type">
              {{ chartTypeLabels[type] }}
            </option>
          </select>
        </div>
        <!-- 차트 영역 (세로 중앙 정렬) -->
        <div class="flex-1 flex items-center justify-center">
          <div ref="chartRef" style="width: 100%; height: 380px;"></div>
        </div>
      </div>
    </div>
  </div>
</template>
