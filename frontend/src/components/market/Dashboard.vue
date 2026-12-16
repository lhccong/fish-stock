<script setup lang="ts">
import { computed } from 'vue'
import {
  Activity,
  ChartNoAxesCombined,
  Layers,
  ChevronRight,
  SlidersHorizontal,
  ArrowUpRight,
} from '@lucide/vue'
import { type Market, pct, ratio, num, price, color } from '@/lib/market'
import { useDesk } from '@/lib/store'
import Spark from './Spark.vue'
const props = defineProps<{ m: Market }>()
const store = useDesk()
const recent = computed(() => props.m.history.slice(-10))
const previous = computed(() => recent.value.at(-2))
const change = computed(() => props.m.consensus - (previous.value?.consensus ?? props.m.consensus))
const indexPct = computed(() => {
  const a = props.m.index_trend
  return a.at(-2) ? a.at(-1)! / a.at(-2)! - 1 : null
})
const score = computed(() => 50 * (props.m.rising / props.m.active + props.m.above / props.m.eligible))
</script>
<template>
  <section class="banner panel" aria-label="市场状态">
    <svg class="surface" viewBox="0 0 700 140" preserveAspectRatio="none" aria-hidden="true">
      <path
        v-for="i in 23"
        :key="i"
        :d="
          'M -10 ' +
          (168 - i * 2.7) +
          ' Q 128 ' +
          (125 - i * 5) +
          ' 251 ' +
          (76 + i * 2.5) +
          ' T 500 ' +
          (62 - i * 2.6) +
          ' T 750 ' +
          (52 + i * 5)
        "
        stroke="currentColor"
        stroke-width="0.85"
        fill="none"
      />
    </svg>
    <div class="environment">
      <svg class="gauge" viewBox="0 0 100 74" aria-hidden="true">
        <g v-for="i in 31" :key="i" :transform="'rotate(' + (-107 + ((i - 1) * 214) / 30) + ' 50 52)'">
          <rect
            x="48.4"
            y="6"
            width="3.2"
            height="11"
            rx="1.5"
            :fill="i <= score * 0.31 ? 'currentColor' : '#354460'"
          />
        </g>
        <g :transform="'rotate(' + (-107 + score * 2.14) + ' 50 52)'">
          <path d="M49 24L46 52H54L51 24Z" fill="#dfecff" />
          <circle cx="50" cy="52" r="5" fill="#dfecff" />
        </g>
      </svg>
      <div>
        <div class="kicker">市场环境</div>
        <strong>{{ m.state }}</strong>
      </div>
    </div>
    <div class="signal-text">
      <div>
        <span class="signal-label"><span class="dot"></span>收盘信号</span><b>沪深 A 股</b
        ><span class="small-divider"></span
        ><span>日线 {{ num(m.coverage?.valid ?? m.expected) }} / {{ num(m.expected) }} 只</span>
      </div>
      <div>
        上涨占比 <b>{{ pct(m.rising / m.active, 1, false) }}</b><i />涨跌幅中位数
        <b :class="color(m.median)">{{ pct(m.median) }}</b><i />近 {{ Math.min(5, recent.length) }} 日偏弱
        <b>{{ recent.slice(-5).filter((r) => r.state === '偏弱').length }} 天</b>
      </div>
    </div>
    <button class="ghost-action evidence" @click="store.dialog = 'basis'">
      查看依据 <ChevronRight :size="15" />
    </button>
  </section>
  <div class="metrics">
    <div class="panel metric blue">
      <div class="kicker"><Activity />站上 20 日线</div>
      <strong>{{ (ratio(m.above, m.eligible) * 100).toFixed(1) }}<em>%</em></strong>
      <small>{{ num(m.above) }} / {{ num(m.eligible) }} 只</small>
      <Spark :values="recent.map((h) => h.above / h.eligible)" />
    </div>
    <div class="panel metric violet">
      <div class="kicker"><Layers />多策略共振</div>
      <strong>{{ num(m.consensus) }}<em>只</em></strong>
      <small v-if="previous"
        >较前一日 <b :class="color(change)">{{ change > 0 ? '+' : '' }}{{ change }}</b> 只</small
      >
      <small v-else>至少两项策略命中</small>
      <Spark :values="recent.map((h) => h.consensus)" bars />
    </div>
    <div class="panel metric cyan">
      <div class="kicker"><ChartNoAxesCombined />沪深 300</div>
      <strong>{{ price(m.index_close) }}</strong>
      <small
        ><b :class="color(indexPct)">{{ pct(indexPct) }}</b> <span class="index-close">日涨跌</span></small
      >
      <Spark :values="m.index_trend" />
    </div>
    <button class="panel metric gold" @click="store.dialog = 'settings'" title="查看因子与策略">
      <div class="kicker"><SlidersHorizontal />多因子评分 <ArrowUpRight class="open-icon" /></div>
      <strong>{{ m.factors.length }}<em>因子</em></strong>
      <small>{{ m.strategies.length - m.disabled.length }} / {{ m.strategies.length }} 套策略启用</small>
      <div class="segments" aria-label="八因子等权"><i v-for="s in m.factors" :key="s" /></div>
    </button>
  </div>
</template>
