<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount, watch } from 'vue'
import { init, use, graphic, type ECharts } from 'echarts/core'
import { BarChart, LineChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, AxisPointerComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { tradingLabels, trendData, sessionSlot } from '@/lib/intraday'
import { pct, price, num } from '@/lib/market'
import type { TrendPoint } from '@/lib/live'

use([BarChart, LineChart, GridComponent, TooltipComponent, AxisPointerComponent, CanvasRenderer])
const props = defineProps<{ points: TrendPoint[]; preclose: number }>()
const el = ref<HTMLDivElement>()
let chart: ECharts | undefined
let observer: ResizeObserver | undefined

function draw() {
  if (!chart || !el.value) return
  const style = getComputedStyle(el.value)
  const token = (key: string) => style.getPropertyValue('--' + key).trim()
  const blue = token('trend-blue'),
    orange = token('trend-orange')
  const up = token('rise'),
    down = token('fall'),
    flat = token('trend-flat')
  const gridColor = token('trend-grid')
  const { slots, level, price: tickPrice, radius } = trendData(props.points, props.preclose)
  const compact = chart.getWidth() < 460
  const size = compact ? 10 : 12
  const left = Math.max(compact ? 38 : 52, price(props.preclose + radius).length * size * 0.58 + 9)
  const right = Math.max(compact ? 48 : 61, pct(radius / props.preclose).length * size * 0.58 + 10)
  const lineStyle = { color: gridColor, type: 'dashed', width: 1 }
  const guide = { type: 'line', lineStyle: { color: flat, width: 1, type: 'dashed' } }
  const timeAxis = {
    type: 'category',
    data: tradingLabels,
    boundaryGap: false,
    axisLine: { show: false },
    axisTick: { show: false },
    axisPointer: guide,
    splitLine: { show: true, interval: 119, lineStyle },
  }
  const axis = (percent: boolean) => ({
    type: 'value',
    min: -3,
    max: 3,
    interval: 1,
    position: percent ? 'right' : 'left',
    splitLine: { show: !percent, lineStyle },
    axisLine: { show: false },
    axisTick: { show: false },
    axisLabel: {
      margin: 6,
      fontSize: size,
      color: (tick: number) => (tick > 0 ? up : tick < 0 ? down : flat),
      formatter: (tick: number) =>
        percent ? pct((tick * radius) / (3 * props.preclose)) : price(tickPrice(tick)),
    },
  })
  let previous = props.preclose
  const volumes = slots.map((point) => {
    if (!point) return null
    const color = point.price > previous ? up : point.price < previous ? down : flat
    previous = point.price
    return { value: point.volume, itemStyle: { color, opacity: 0.76 } }
  })
  const first = slots.findIndex(Boolean)
  const last = sessionSlot(props.points.at(-1)!.date)
  chart.setOption({
    animation: false,
    grid: [
      { left, right, top: 14, bottom: 86, outerBoundsMode: 'none' },
      { left, right, height: 50, bottom: 5, outerBoundsMode: 'none' },
    ],
    xAxis: [
      { ...timeAxis, axisLabel: { interval: 119, fontSize: size, color: flat, margin: 8 } },
      { ...timeAxis, gridIndex: 1, axisLabel: { show: false } },
    ],
    yAxis: [
      axis(false),
      axis(true),
      {
        gridIndex: 1,
        type: 'value',
        min: 0,
        splitNumber: 1,
        axisLabel: { show: false },
        splitLine: { show: false },
      },
    ],
    axisPointer: { link: [{ xAxisIndex: 'all' }] },
    tooltip: {
      trigger: 'axis',
      confine: true,
      renderMode: 'richText',
      backgroundColor: token('popover'),
      borderColor: gridColor,
      textStyle: { color: token('foreground'), fontSize: 12, lineHeight: 20 },
      formatter: (items: { dataIndex: number }[]) => {
        const point = slots[items[0]?.dataIndex]
        if (!point) return ''
        return [
          point.date.slice(11, 16),
          '成交价  ' + price(point.price),
          '涨跌幅  ' + pct(point.price / props.preclose - 1),
          '均价  ' + price(point.average),
          '成交量  ' + num(point.volume / 100) + ' 手',
        ].join('\n')
      },
    },
    series: [
      {
        name: '成交价',
        type: 'line',
        data: slots.map((p) => p && level(p.price)),
        symbol: 'circle',
        showAllSymbol: true,
        symbolSize: (_value: number, params: { dataIndex: number }) =>
          params.dataIndex === first ? 6 : params.dataIndex === last ? 4 : 0,
        itemStyle: { color: token('card'), borderColor: blue, borderWidth: 1.6 },
        lineStyle: { color: blue, width: 1.6 },
        areaStyle: {
          origin: 'start',
          opacity: 1,
          color: new graphic.LinearGradient(0, 0, 0, 1, [
            { offset: 0, color: token('trend-shade-top') },
            { offset: 1, color: token('trend-shade-bottom') },
          ]),
        },
      },
      {
        name: '均价',
        type: 'line',
        data: slots.map((p) => (p?.average == null ? null : level(p.average))),
        symbol: 'none',
        lineStyle: { color: orange, width: 1.45 },
        z: 4,
      },
      { name: '成交量', type: 'bar', xAxisIndex: 1, yAxisIndex: 2, data: volumes, barWidth: '74%' },
    ],
  })
}

onMounted(() => {
  chart = init(el.value!)
  draw()
  observer = new ResizeObserver(() => {
    chart?.resize()
    draw()
  })
  observer.observe(el.value!)
})
watch(() => [props.points, props.preclose], draw)
onBeforeUnmount(() => {
  observer?.disconnect()
  chart?.dispose()
})
</script>
<template>
  <div
    ref="el"
    role="img"
    class="intraday-chart"
    aria-label="当日分时走势、成交均价和成交量，左侧价格，右侧涨跌幅"
  />
</template>
<style scoped>
.intraday-chart {
  height: 366px;
  width: 100%;
}
@media (max-width: 520px) {
  .intraday-chart {
    height: 298px;
  }
}
</style>
