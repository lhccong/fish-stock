<script setup lang="ts">
import { computed } from 'vue'
import { dailyBars, useLive } from '@/lib/live'
import { color, money, pct, price, type Detail } from '@/lib/market'
import Candles from './Candles.vue'
import Intraday from './Intraday.vue'

const props = defineProps<{ detail: Detail }>()
const live = useLive()
const quote = computed(() => live.selected!)
const snapshot = computed(() => live.snapshot!)
const tabs = [
  ['timeline', '分时走势'],
  ['minute', '1 分钟 K'],
  ['day', '动态日 K'],
] as const
const minute = computed(() => live.interval === 'minute')
const points = computed(() => snapshot.value.timeline ?? [])
const bars = computed(() =>
  minute.value
    ? snapshot.value.minutes
    : dailyBars(props.detail.bars, props.detail.continuous, quote.value, snapshot.value.previous_date),
)
const stats = computed(() => {
  const q = quote.value
  const colored = (value: number) => color(value - q.preclose)
  const lots = (q.volume ?? 0) / 100
  return [
    ['今开', price(q.open), colored(q.open)],
    ['昨收', price(q.preclose)],
    ['最高', price(q.high), colored(q.high)],
    ['最低', price(q.low), colored(q.low)],
    [
      '成交量',
      q.volume == null
        ? '—'
        : (lots >= 10000 ? (lots / 10000).toFixed(2) + '万' : lots.toLocaleString('zh-CN')) + '手',
    ],
    ['成交额', money(q.amount ?? null).replace(' ', '')],
    ['换手率', pct(q.turn, 2, false)],
    ['量比', price(q.volume_ratio)],
    ['振幅', pct((q.high - q.low) / q.preclose, 2, false)],
    ['市盈率(TTM)', price(q.pe_ttm)],
    ['市净率', price(q.pb)],
    ['总市值', money(q.market_cap ?? null).replace(' ', '')],
  ]
})
</script>
<template>
  <div class="live-chart">
    <dl class="trend-stats">
      <div v-for="[name, value, tone] in stats" :key="name">
        <dt>{{ name }}</dt>
        <dd :class="tone">{{ value }}</dd>
      </div>
    </dl>
    <div class="live-period">
      <button
        v-for="[id, name] in tabs"
        :key="id"
        :aria-pressed="live.interval === id"
        @click="live.interval = id"
      >
        {{ name }}
      </button>
      <div v-if="live.interval === 'timeline'" class="trend-legend">
        <span>股价</span>
        <span title="累计成交额 ÷ 累计成交股数">均价 {{ price(points.at(-1)?.average) }}</span>
      </div>
    </div>
    <template v-if="live.interval === 'timeline'">
      <Intraday v-if="points.length" :points="points" :preclose="quote.preclose" />
      <div v-else class="waiting">
        {{ live.switching ? '正在获取分时走势…' : '暂无有效分时数据，可切换到动态日 K' }}
      </div>
    </template>
    <div v-else-if="bars.length" class="live-candles">
      <div class="live-legend">
        <span v-if="minute">{{ bars.length }} 根 · 末根 {{ bars.at(-1)?.date.slice(11, 16) }}</span>
        <span v-else>{{ bars.length === 1 ? '仅今日' : '历史日线来自 BaoStock' }} · 不复权</span>
        <b v-if="bars.length >= 5">MA5</b><b v-if="bars.length >= 20">MA20</b>
      </div>
      <Candles :bars="bars" :minute="minute" :latest="quote.close" />
      <small
        >虚线为最新价。{{
          minute ? '横轴沿用上游分钟时间，末根可能继续变化。' : '今日 K 线尚未收盘。'
        }}</small
      >
    </div>
    <div v-else class="waiting">
      {{ live.switching ? '正在获取分钟 K 线…' : '暂无有效分钟数据，可切换到动态日 K' }}
    </div>
  </div>
</template>
<style scoped>
.trend-stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  column-gap: 20px;
  row-gap: 5px;
  border-block: 1px solid var(--border);
  padding: 9px 0;
  font-size: 12px;
  white-space: nowrap;
}
.trend-stats div,
.live-period,
.trend-legend,
.trend-legend span,
.live-legend {
  display: flex;
  align-items: center;
}
.trend-stats div {
  justify-content: space-between;
  gap: 3px;
}
.trend-stats dt {
  color: var(--muted-foreground);
  font-size: 11px;
}
.trend-stats dd {
  text-align: right;
  font-weight: 600;
}
.live-period {
  gap: 20px;
  border-bottom: 1px solid var(--border);
}
.live-period button {
  font-size: 14px;
  color: var(--muted-foreground);
  line-height: 36px;
  border-bottom: 2px solid transparent;
  white-space: nowrap;
}
.live-period button[aria-pressed='true'] {
  color: var(--accent);
  border-color: var(--accent);
  font-weight: 650;
}
.live-period button:hover {
  color: var(--accent);
}
.trend-legend {
  gap: 12px;
  margin-left: auto;
  font-size: 12px;
  color: var(--trend-flat);
  white-space: nowrap;
}
.trend-legend span::before {
  content: '';
  width: 12px;
  height: 2px;
  background: var(--trend-blue);
  margin-right: 4px;
}
.trend-legend span + span::before {
  background: var(--trend-orange);
}
.waiting {
  display: grid;
  place-items: center;
  min-height: 300px;
  font-size: 13px;
  color: var(--muted-foreground);
}
.live-candles {
  padding: 12px 0 0;
  --border: var(--trend-grid);
}
.live-legend {
  gap: 8px;
  color: var(--muted-foreground);
  font-size: 12px;
}
.live-legend b {
  color: var(--trend-ma5);
  font-weight: 500;
}
.live-legend b + b {
  color: var(--trend-ma20);
}
@media (max-width: 558px) {
  .trend-stats {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    column-gap: 24px;
    row-gap: 2px;
  }
  .live-period {
    gap: 12px;
  }
  .live-period button {
    font-size: 12px;
  }
  .trend-legend {
    font-size: 11px;
    gap: 7px;
  }
  .trend-legend span::before {
    width: 8px;
  }
}
@media (max-width: 380px) {
  .trend-legend span:first-child {
    display: none;
  }
  .live-period {
    gap: 8px;
  }
}
</style>
