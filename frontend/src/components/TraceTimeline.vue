<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts'

import type { TraceSpan } from '../types'

const props = defineProps<{
  spans: TraceSpan[]
}>()

const chartRef = ref<HTMLDivElement | null>(null)
let chartInstance: echarts.ECharts | null = null

const renderChart = () => {
  if (!chartRef.value) {
    return
  }
  if (!chartInstance) {
    chartInstance = echarts.init(chartRef.value)
  }

  // Deduplicate by call-log id to avoid visual duplication during polling refreshes.
  const uniqueSpans = Array.from(new Map(props.spans.map((span) => [span.id, span])).values())
  const orderedSpans = uniqueSpans.sort((left, right) => left.start_ms - right.start_ms)
  const categories = orderedSpans.map((span) => span.label)
  const offsets = orderedSpans.map((span) => span.start_ms)
  const durations = orderedSpans.map((span) => Math.max(span.duration_ms, 1))

  chartInstance.setOption({
    backgroundColor: 'transparent',
    grid: { left: 180, right: 32, top: 32, bottom: 28 },
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      formatter: (params: any) => {
        const payload = Array.isArray(params) ? params[1] : params
        const data = orderedSpans[payload.dataIndex]
        if (!data) {
          return ''
        }
        return [
          `<strong>${data.label}</strong>`,
          `Node: ${data.node_id} (${data.node_type})`,
          `Kind: ${data.call_kind}`,
          `Offset: ${data.start_ms} ms`,
          `Duration: ${data.duration_ms} ms`,
          `Tokens: ${data.input_tokens} / ${data.output_tokens}`,
          `Parents: ${data.parent_nodes.join(', ') || '-'}`,
        ].join('<br/>')
      },
    },
    xAxis: {
      type: 'value',
      name: 'ms',
      axisLabel: { color: '#54625d' },
      splitLine: { lineStyle: { color: '#e3e9e4' } },
    },
    yAxis: {
      type: 'category',
      data: categories,
      inverse: true,
      axisLabel: { color: '#32413b', width: 160, overflow: 'truncate' },
    },
    series: [
      {
        name: 'offset',
        type: 'bar',
        stack: 'timeline',
        itemStyle: { color: 'transparent' },
        emphasis: { disabled: true },
        data: offsets,
      },
      {
        name: 'duration',
        type: 'bar',
        stack: 'timeline',
        data: durations,
        barWidth: 16,
        itemStyle: {
          borderRadius: [8, 8, 8, 8],
          color: (params: { dataIndex: number }) => {
            const span = orderedSpans[params.dataIndex]
            if (!span) return '#2e7d5b'
            if (span.call_kind === 'USER') return '#8fa8ff'
            if (span.call_kind === 'TOOL') return '#d79b57'
            return '#2e7d5b'
          },
        },
      },
    ],
  }, { notMerge: true, lazyUpdate: true })
}

onMounted(renderChart)
watch(() => props.spans, renderChart, { deep: true })
onBeforeUnmount(() => {
  chartInstance?.dispose()
  chartInstance = null
})
</script>

<template>
  <div ref="chartRef" class="trace-chart"></div>
</template>
