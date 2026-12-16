<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import { ChevronLeft, ChevronRight, ArrowUpRight } from '@lucide/vue'
import { api, pct, price, color } from '@/lib/market'
import { useDesk } from '@/lib/store'
import { rules, type Notes, type Pick } from './notebook'
const { data } = defineProps<{ data: Notes }>()
const emit = defineEmits<{ inspect: [code: string, mode: string] }>()
const mode = defineModel<string>('mode', { required: true })
const desk = useDesk()
const page = ref(1),
  items = ref<Pick[]>([]),
  total = ref(0),
  busy = ref(false),
  error = ref('')
const modes = computed(() => [
  ...data.modes,
  { id: 'risk', title: '卖点预警', count: data.risk_count },
  { id: 'gainers', title: '涨幅前 50', count: null },
  { id: 'watch', title: '自选复核', count: null },
])
const current = computed(() => modes.value.find((m) => m.id === mode.value)!)
const rule = computed(() => rules[mode.value])
function unavailable(id: string) {
  const s = data.stats
  if (id === 'arc' && s.cover < 76) return '历史不足 76 日，无法判断形态。'
  if (id === 'first' && !s.seals && s.up) return '暂无封板明细，无法确认开板。'
  if (['first', 'weak', 'retest', 'old', 'through', 'break'].includes(id) && !s.classified)
    return '缺少行业快照，无法核实同业响应。'
  return ''
}
const missing = computed(() => unavailable(mode.value))
let seq = 0
async function load() {
  const key = ++seq
  items.value = []
  error.value = ''
  busy.value = true
  try {
    const result = await api<{ items: Pick[]; total: number }>(
      '/mentors/yeren/screen?run_id=' + data.run_id + '&mode=' + mode.value + '&page=' + page.value,
    )
    if (key !== seq) return
    items.value = result.items
    total.value = result.total
    if (!items.value.length && page.value > 1) page.value = 1
  } catch (e) {
    if (key === seq) error.value = (e as Error).message
  } finally {
    if (key === seq) busy.value = false
  }
}
watch(mode, () => (page.value = 1))
watch([mode, page, () => (mode.value === 'watch' ? desk.codes.join(',') : '')], load, { immediate: true })
</script>
<template>
  <div class="mn-radar">
    <div class="panel mn-modes">
      <button v-for="m in modes" :key="m.id" :aria-pressed="mode === m.id" @click="mode = m.id">
        {{ m.title }} <small>{{ unavailable(m.id) ? '—' : m.count }}</small>
      </button>
    </div>
    <section class="panel mn-box">
      <div class="spread">
        <h3>
          {{ current.title }} <small>· 第 {{ rule[0] }} 页</small>
        </h3>
        <span class="mn-badge">{{ data.stats.phase }}期</span>
      </div>
      <p>程序筛查 · {{ rule[1] }}</p>
      <p><span class="chosen">人工复核</span> · {{ rule[2] }}</p>
      <p v-if="missing" class="mn-alert">{{ missing }}</p>
      <p
        v-else-if="
          (mode === 'first' && data.stats.seals < data.stats.up) ||
          (['weak', 'risk'].includes(mode) && data.stats.prior_seals < data.stats.all_previous_up)
        "
        class="mn-alert"
      >
        {{ mode === 'first' ? '今日' : '昨日' }}封板明细不完整，相关信号可能漏检。
      </p>
      <small
        >量比按当日量除以前 5 日均量。形态需最近 21
        日有效，按连板、成交额排序，涨幅榜除外。点击个股检查买卖条件。</small
      >
      <p v-if="error" role="alert">{{ error }} <button class="chosen" @click="load">重试</button></p>
      <p v-else-if="busy" role="status">正在筛查…</p>
      <p v-else-if="!items.length && !missing" class="mn-empty">
        {{ mode === 'watch' ? '当日暂无可复核的自选。' : '当日有效样本中没有命中。' }}
      </p>
      <template v-else-if="items.length">
        <div class="mn-result mn-label">
          <span>证券 / 代码</span><span>收盘</span><span>涨跌幅</span><span>量比</span><span>形态 / 预警</span
          ><span></span>
        </div>
        <button
          class="mn-result"
          v-for="stock in items"
          :key="stock.code"
          @click="emit('inspect', stock.code, mode)"
        >
          <span
            ><b>{{ stock.name }}</b
            ><small>{{ stock.code }}</small></span
          >
          <span>{{ price(stock.close) }}</span><span :class="color(stock.pct)">{{ pct(stock.pct) }}</span>
          <span>{{ price(stock.q) }}</span>
          <span
            >{{ mode === 'risk' ? stock.risks.join(' · ') : stock.arc || stock.volumePrice }}
            <small>{{ stock.industry || '行业未知' }}</small></span
          >
          <ArrowUpRight :size="15" class="chosen" />
        </button>
        <div class="spread mt-4">
          <small>共 {{ total }} 只</small>
          <div class="mn-line">
            <button aria-label="上页" class="ghost-action" :disabled="page <= 1" @click="page--">
              <ChevronLeft />
            </button>
            {{ page }} / {{ Math.ceil(total / 12) }}
            <button aria-label="下页" class="ghost-action" :disabled="page * 12 >= total" @click="page++">
              <ChevronRight />
            </button>
          </div>
        </div>
      </template>
    </section>
  </div>
</template>
