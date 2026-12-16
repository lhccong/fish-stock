<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { color, price, pct, short } from '@/lib/market'
import { cash, type Ledger } from './lab'
const { state } = defineProps<{ state: Ledger }>()
const tab = ref(0),
  cursor = ref(-1),
  filter = ref(false)
watch(
  () => state,
  () => {
    cursor.value = -1
    filter.value = false
  },
)
const series = computed(() => {
  const base = state.curve[0].index
  const values = state.curve.map((p) => ({
    day: p.day,
    r: p.value / state.config.capital - 1,
    b: base && p.index ? p.index / base - 1 : null,
  }))
  const all = values.flatMap((v) => [v.r, v.b ?? 0, 0])
  const peak = Math.max(...all, 0.001)
  const trough = Math.min(...all, -0.001)
  // Reserve room on both sides of zero for the three axis labels.
  const max = Math.max(peak, -trough * 0.18)
  const min = Math.min(trough, -peak * 0.18)
  const y = (v: number) => 10 + ((max - v) * 156) / (max - min)
  const x = (i: number) => (i * 900) / Math.max(1, values.length - 1)
  const line = (k: 'r' | 'b') =>
    values
      .map((v, i) =>
        v[k] === null ? '' : (i === 0 || values[i - 1][k] === null ? 'M' : 'L') + x(i) + ',' + y(v[k]!),
      )
      .join(' ')
  return { values, max, min, y, x, base: y(0), fund: line('r'), bench: line('b') }
})
const idx = computed(() =>
  cursor.value < 0 ? state.curve.length - 1 : Math.min(cursor.value, state.curve.length - 1),
)
const point = computed(() => series.value.values[idx.value])
function hover(e: PointerEvent) {
  const r = (e.currentTarget as HTMLElement).getBoundingClientRect()
  cursor.value = Math.max(0, Math.round(((e.clientX - r.left) / r.width) * (state.curve.length - 1)))
}
const trades = computed(() => [...state.trades].reverse().filter((t) => !filter.value || t.rejected))
const positions = computed(() => Object.values(state.positions))
</script>
<template>
  <section class="panel lab-box">
    <div class="lab-head">
      <h3>累计收益 <small>与沪深 300 对照</small></h3>
      <div class="lab-line">
        <small>{{ point.day }}</small><span class="chosen">● 组合 {{ pct(point.r) }}</span
        ><span style="color: #ffc269">● 沪深 300 {{ pct(point.b) }}</span>
      </div>
    </div>
    <div v-if="state.curve.length > 1" class="lab-chart">
      <div>
        <small>{{ pct(series.max, 1) }}</small><small :style="{ top: series.base / 1.76 + '%' }">0%</small
        ><small>{{ pct(series.min, 1) }}</small>
      </div>
      <svg
        viewBox="0 0 900 176"
        role="img"
        aria-label="组合与沪深 300 累计收益曲线"
        preserveAspectRatio="none"
        @pointermove="hover"
        @pointerdown="hover"
        @pointerleave="cursor = -1"
      >
        <defs>
          <linearGradient id="nav-fill" x2="0" y2="100%">
            <stop stop-color="#648fff" stop-opacity=".28" />
            <stop offset="100%" stop-color="#648fff" stop-opacity="0" />
          </linearGradient>
        </defs>
        <path :d="series.fund + ' L900,176 L0,176 Z'" fill="url(#nav-fill)" />
        <path v-for="n in [10, 49, 88, 127, 166]" :key="n" :d="'M0 ' + n + 'h900'" stroke="#283752" />
        <path :d="'M0 ' + series.base + 'h900'" stroke="#607290" stroke-dasharray="4 5" />
        <path
          :d="series.bench"
          fill="none"
          stroke="#ffc269"
          stroke-width="1.6"
          vector-effect="non-scaling-stroke"
        />
        <path
          :d="series.fund"
          fill="none"
          stroke="#7eacff"
          stroke-width="2.4"
          vector-effect="non-scaling-stroke"
        />
        <path :d="'M' + series.x(idx) + ' 0 v176'" stroke="#90a7d0" stroke-dasharray="3 3" />
      </svg>
      <div>
        <small
          v-for="i in [...new Set([0, Math.floor(state.curve.length / 2), state.curve.length - 1])]"
          :key="i"
          >{{ short(state.curve[i].day) }}</small
        >
      </div>
    </div>
    <p v-else>账户已建立，推进到下一交易日后展示收益曲线。</p>
    <div class="lab-head">
      <small
        >扣费后已实现 {{ cash(state.stats.realized) }} 元 · 费用及滑点 {{ cash(state.stats.fees) }} 元 ·
        不可用调整权益 {{ cash(state.reserve) }} 元</small
      ><small>双边成交额 / 初始资金 {{ price(state.stats.turnover) }} 倍</small>
    </div>
    <details v-if="state.warnings.length" class="lab-warn">
      <summary>{{ state.warnings.length }} 条数据或权益调整提示，展开核查</summary>
      <p v-for="w in state.warnings" :key="w">{{ w }}</p>
    </details>
  </section>
  <section class="panel lab-box">
    <div class="lab-tabs">
      <button
        v-for="(item, i) in [
          '成交与未成交 ' + state.trades.length,
          '持仓 ' + positions.length,
          '每日权重',
          '待撮合 ' + state.pending.length,
        ]"
        :key="i"
        :aria-pressed="tab === i"
        @click="tab = i"
      >
        {{ item }}
      </button>
    </div>
    <template v-if="tab === 0">
      <div class="lab-head">
        <small>按成交日倒序 · 价格为开盘价，费用含滑点</small
        ><label><input type="checkbox" v-model="filter" /> 仅未成交 {{ state.stats.unfilled }}</label>
      </div>
      <div class="lab-table">
        <table>
          <thead>
            <tr>
              <th>股票</th>
              <th>信号日</th>
              <th>撮合日</th>
              <th>买卖</th>
              <th>股数</th>
              <th>成交价</th>
              <th>费用</th>
              <th>已实现盈亏</th>
              <th>触发 / 未成交原因</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(t, i) in trades" :key="i">
              <td>
                {{ t.name }} <small>{{ t.code }}</small>
              </td>
              <td>{{ t.signal }}</td>
              <td>{{ t.day }}</td>
              <td :class="t.side === 'buy' ? 'rise' : 'fall'">{{ t.side === 'buy' ? '买入' : '卖出' }}</td>
              <td>{{ t.qty }}</td>
              <td>{{ price(t.price) }}</td>
              <td>{{ price(t.fee) }}</td>
              <td :class="color(t.profit)">{{ cash(t.profit) }}</td>
              <td :class="{ 'lab-warn': t.rejected }">{{ t.rejected || t.reason }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-if="!trades.length">暂无对应记录。</p>
    </template>
    <template v-if="tab === 1">
      <div class="lab-table">
        <table>
          <thead>
            <tr>
              <th>股票</th>
              <th>首次买入</th>
              <th>持有日</th>
              <th>股数</th>
              <th>含费成本</th>
              <th>末价</th>
              <th>调整权益</th>
              <th>浮动盈亏</th>
              <th>收益率</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="p in positions" :key="p.code">
              <td>
                {{ p.name }} <small>{{ p.code }}</small>
              </td>
              <td>{{ p.date }}</td>
              <td>{{ p.age }}</td>
              <td>{{ p.qty }}</td>
              <td>{{ price(p.basis / p.qty) }}</td>
              <td>{{ price(p.last) }}{{ p.stale ? '*' : '' }}</td>
              <td>{{ cash(p.adjustment) }}</td>
              <td :class="color(p.profit)">{{ cash(p.profit) }}</td>
              <td :class="color(p.rate)">{{ pct(p.rate) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p>{{ positions.length ? '* 表示停牌或缺失，按末价估值。未平仓不计入胜率。' : '当前空仓。' }}</p>
    </template>
    <div v-if="tab === 2" class="lab-scroll">
      <details v-for="p in [...state.curve].reverse()" :key="p.day" class="lab-member">
        <summary>{{ p.day }}　净值 {{ cash(p.value) }}　持仓 {{ Object.keys(p.weights).length }} 只</summary>
        <p>
          现金 {{ cash(p.cash) }} 元
          <span v-if="p.skipped" class="lab-warn"> · {{ p.skipped }}</span>
          <span v-else-if="p.signals != null"> · 信号 {{ p.signals }} 个</span>
          <span v-if="p.orders != null"> · 委托 {{ p.orders }} 笔</span>
          · {{ p.run_id.slice(0, 8) }}
        </p>
        <div class="lab-line">
          <span v-for="(w, code) in p.weights" :key="code" class="lab-chip"
            >{{ code }} {{ pct(w, 1, false) }}</span
          >
        </div>
      </details>
    </div>
    <template v-if="tab === 3">
      <p>最后收盘日提交的委托等待下一交易日，未计入成交。</p>
      <p v-for="o in state.pending" :key="o.code">
        {{ o.name }} · {{ o.code }}　{{ o.side === 'buy' ? '买入' : '卖出' }} {{ o.qty }} 股　{{ o.reason }}
      </p>
    </template>
  </section>
</template>
