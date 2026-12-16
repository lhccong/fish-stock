<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { init, use, type ECharts } from 'echarts/core'
import { BarChart, LineChart, CandlestickChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, AxisPointerComponent, MarkLineComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import type { Candle } from '@/lib/live'
use([
  BarChart,
  LineChart,
  CandlestickChart,
  GridComponent,
  TooltipComponent,
  AxisPointerComponent,
  MarkLineComponent,
  CanvasRenderer,
])
const props = defineProps<{ bars: Candle[]; continuous?: boolean; minute?: boolean; latest?: number }>()
const el = ref<HTMLDivElement>()
let chart: ECharts | undefined, observer: ResizeObserver | undefined
const ma = (values: number[], days: number) =>
  values.map((_, i) =>
    i < days - 1 ? null : +(values.slice(i - days + 1, i + 1).reduce((a, b) => a + b, 0) / days).toFixed(3),
  )
function draw() {
  if (!chart) return
  const style = getComputedStyle(document.documentElement)
  const token = (k: string) => style.getPropertyValue('--' + k).trim()
  const red = token('rise'),
    green = token('fall'),
    muted = token('muted-foreground')
  const data = props.bars,
    dates = data.map((b) => (props.minute ? b.date.slice(11, 16) : b.date.slice(5)))
  const prices = data.map((b) => (b.trading ? [b.open, b.close, b.low, b.high] : ['-', '-', '-', '-']))
  const closes = data.map((b) => b.close)
  const latest = props.latest
  const right = latest == null ? 12 : 16 + latest.toFixed(2).length * 8
  const traded = data.filter((b) => b.trading)
  const axis = { type: 'category', data: dates, axisTick: { show: false }, axisLine: { show: false } }
  const y = {
    scale: true,
    // The snapshot can arrive ahead of the minute candle. Keep its marker in view.
    min: latest != null && traded.every((b) => b.low > latest) ? latest : undefined,
    max: latest != null && traded.every((b) => b.high < latest) ? latest : undefined,
    splitNumber: 4,
    axisLabel: { color: muted, fontSize: 11 },
    splitLine: { lineStyle: { color: token('border'), type: 'dashed' } },
  }
  chart.setOption(
    {
      animation: false,
      backgroundColor: 'transparent',
      grid: [
        { top: 12, bottom: 92, left: 54, right },
        { height: 46, bottom: 24, left: 54, right },
      ],
      xAxis: [
        { ...axis, axisLabel: { show: false } },
        { ...axis, gridIndex: 1, axisLabel: { color: muted, fontSize: 10, hideOverlap: true } },
      ],
      yAxis: [y, { gridIndex: 1, splitNumber: 1, axisLabel: { show: false }, splitLine: { show: false } }],
      axisPointer: { link: [{ xAxisIndex: 'all' }] },
      tooltip: {
        trigger: 'axis',
        confine: true,
        backgroundColor: token('popover'),
        borderColor: token('border'),
        textStyle: { color: token('foreground'), fontSize: 12 },
      },
      series: [
        {
          type: 'candlestick',
          name: props.minute ? '1 分钟 K' : '日 K',
          data: prices,
          barMaxWidth: 18,
          markLine:
            props.latest == null
              ? undefined
              : {
                  symbol: 'none',
                  silent: true,
                  lineStyle: { color: token('accent'), type: 'dashed', opacity: 0.8 },
                  label: {
                    position: 'end',
                    formatter: props.latest.toFixed(2),
                    color: token('foreground'),
                    backgroundColor: token('popover'),
                    padding: [2, 4],
                  },
                  data: [{ yAxis: props.latest }],
                },
          itemStyle: { color: red, color0: green, borderColor: red, borderColor0: green },
        },
        ...(props.continuous ? [5, 20, 10, 75] : [5, 20])
          .filter((n) => n <= data.length)
          .map((n, i) => ({
            type: 'line',
            name: 'MA' + n,
            data: ma(closes, n),
            symbol: 'none',
            lineStyle: { width: 1.35 },
            color: ['#ffc269', '#bd9aff', '#74b5ff', '#53d2c9'][i],
          })),
        {
          type: 'bar',
          barMaxWidth: 18,
          name: '成交量（股）',
          xAxisIndex: 1,
          yAxisIndex: 1,
          data: data.map((b) => ({
            value: b.volume,
            itemStyle: { color: b.close >= b.open ? red : green, opacity: 0.65 },
          })),
        },
      ],
    },
    true,
  )
}
onMounted(() => {
  chart = init(el.value!)
  draw()
  observer = new ResizeObserver(() => chart?.resize())
  observer.observe(el.value!)
})
watch(() => [props.bars, props.minute, props.latest], draw)
onBeforeUnmount(() => {
  observer?.disconnect()
  chart?.dispose()
})
</script>
<template>
  <div
    ref="el"
    role="img"
    :aria-label="
      minute
        ? '今日一分钟 K 线与成交量'
        : latest != null
          ? '盘中日 K 线与成交量'
          : continuous
            ? '连续价格日线与成交量'
            : '未复权日线与成交量'
    "
    class="candles"
  />
</template>
