<script setup lang="ts">
import { ref, computed, watch, onActivated } from 'vue'
import { Search, Star, ChartCandlestick } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { api, pct, color, price, money, type Match } from '@/lib/market'
import { useDesk } from '@/lib/store'
import { rules, checklist, type Notes, type Pick } from './notebook'
import { initial, decide, defense } from './decision'
import { readTrades, statistics, reviewMode } from './records'
const { data, preferred } = defineProps<{ data: Notes; preferred: string }>()
const emit = defineEmits<{ screen: [id: string] }>()
const desk = useDesk()
const code = defineModel<string>('code', { required: true })
const query = ref(''),
  matches = ref<Match[]>([]),
  stock = ref<Pick>(),
  busy = ref(false),
  error = ref(''),
  searched = ref(false)
const form = ref(initial())
const journal = ref(readTrades(data.day))
const action = computed(
  () =>
    stock.value &&
    decide(stock.value, data.stats.phase, {
      ...form.value,
      modePause: !!form.value.mode && reviewMode(journal.value, form.value.mode).pause,
    }),
)
const hint = computed(() => stock.value && defense(stock.value, form.value.mode))
const name = (id: string) => data.modes.find((m) => m.id === id)?.title
const choices = computed(() => data.modes.filter((m) => form.value.held || stock.value?.modes.includes(m.id)))
const quick = computed(() =>
  [
    ...new Set([...desk.codes, ...data.leaders.map((x) => x.code), ...data.groups.map((x) => x.leader.code)]),
  ].slice(0, 8),
)
function display(c: string) {
  return (
    data.leaders.find((x) => x.code === c)?.name ||
    data.groups.find((g) => g.leader.code === c)?.leader.name ||
    c
  )
}
let seq = 0,
  find = 0
watch(query, async (q, _, cleanup) => {
  const id = ++find
  matches.value = []
  searched.value = false
  if (!q.trim()) return
  const timer = window.setTimeout(async () => {
    try {
      const response = await api<{ items: Match[] }>(
        '/stocks/search?run_id=' + data.run_id + '&q=' + encodeURIComponent(q.trim()),
      )
      if (id === find) {
        matches.value = response.items
        searched.value = true
      }
    } catch (e) {
      if (id === find) error.value = (e as Error).message
    }
  }, 160)
  cleanup(() => clearTimeout(timer))
})
function select(c: string) {
  query.value = ''
  code.value = c
}
function reset(held: boolean) {
  const m = stock.value?.modes || []
  form.value = {
    ...initial(),
    held,
    mode: held
      ? ''
      : m.includes(preferred)
        ? preferred
        : m.find((id) => !['stairs', 'bounce'].includes(id)) || m[0] || '',
    losses: statistics(readTrades(data.day)).streak,
  }
}
async function load() {
  const id = ++seq
  query.value = ''
  stock.value = undefined
  if (!code.value) return
  busy.value = true
  error.value = ''
  try {
    const r = await api<{ items: Pick[] }>(
      '/mentors/yeren/screen?run_id=' + data.run_id + '&code=' + code.value,
    )
    if (id === seq) {
      stock.value = r.items[0]
      reset(false)
    }
  } catch (e) {
    if (id === seq) error.value = (e as Error).message
  } finally {
    if (id === seq) busy.value = false
  }
}
watch([code, () => preferred], load, { immediate: true })
let priorStreak = statistics(readTrades(data.day)).streak
onActivated(() => {
  journal.value = readTrades(data.day)
  const current = statistics(journal.value).streak
  if (current !== priorStreak) form.value.losses = current
  priorStreak = current
})
function changeMode() {
  form.value.checks = checklist.map(() => false)
  if (!form.value.held) form.value.anchor = 0
}
function setAnchor() {
  if (hint.value) form.value.anchor = Number(hint.value.toFixed(2))
}
</script>
<template>
  <section class="panel mn-box">
    <div class="mn-line mn-search">
      <Search :size="18" class="chosen" /><input
        type="search"
        maxlength="40"
        placeholder="输入股票名称、代码或拼音首字母"
        v-model="query"
        @keydown.enter="matches.length && select(matches[0].code)"
        @keydown.esc="query = ''"
      />
      <button class="ghost-action" @click="emit('screen', 'watch')"><Star />自选复核</button>
    </div>
    <div class="mn-tags" v-if="query">
      <button v-for="m in matches" :key="m.code" @click="select(m.code)">{{ m.name }} {{ m.code }}</button>
      <small v-if="searched && !matches.length">当日无匹配证券</small>
    </div>
    <div v-else-if="quick.length" class="mn-tags">
      <small>自选与梯队</small
      ><button v-for="c in quick" :key="c" @click="select(c)">{{ display(c) }}</button>
    </div>
    <p v-if="error" role="alert">
      {{ error }} <button class="chosen" @click="load" v-if="code">重试</button>
    </p>
    <p v-else-if="busy">正在读取个股…</p>
    <p v-else-if="!stock">选择一只股票，检查新开仓条件或已有持仓的卖点。每次切换标的后重新填写计划。</p>
  </section>
  <div v-if="stock && action" class="mn-pair">
    <section class="panel mn-box">
      <div class="spread">
        <h2>
          {{ stock.name }} <small>{{ stock.code }}</small>
        </h2>
        <div class="mn-line">
          <button class="ghost-action" @click="desk.open(stock.code)"><ChartCandlestick />K 线</button>
          <button aria-label="切换自选" class="ghost-action" @click="desk.star(stock.code)">
            <Star :fill="desk.codes.includes(stock.code) ? 'currentColor' : 'none'" />
          </button>
        </div>
      </div>
      <strong class="mn-price" :class="color(stock.pct)"
        >{{ price(stock.close) }}　{{ pct(stock.pct) }}</strong
      >
      <p>
        {{ stock.industry || '行业未知' }} · {{ stock.board ? '同业有涨停群' : '暂无同业聚集证据' }} ·
        {{ stock.height ? stock.height + ' 连板' : '未封板' }}
      </p>
      <div v-if="stock.valid">
        <div class="mn-spread">
          <span>量价与位置</span><b>{{ stock.volumePrice }} · {{ stock.stage }}</b>
        </div>
        <div class="mn-spread">
          <span>开盘溢价 / 量比</span><b>{{ pct(stock.gap) }} / {{ price(stock.q) }}</b>
        </div>
        <div class="mn-spread">
          <span>成交额 / 总市值</span><b>{{ money(stock.amount) }} / {{ money(stock.cap) }}</b>
        </div>
        <div class="mn-spread">
          <span>昨连板 / 今日首封 / 炸板</span
          ><b
            >{{ stock.prevHeight }} / {{ stock.firstTime?.replace(/(..)(..)(..)/, '$1:$2:$3') || '—' }} /
            {{ stock.opened ?? '—' }}</b
          >
        </div>
        <div class="mn-spread">
          <span>5 日涨幅 / 低点距前 60 日高点</span><b>{{ pct(stock.ret5) }} / {{ pct(stock.drawdown) }}</b>
        </div>
        <div class="mn-spread">
          <span>MA5 / 10 / 20 / 75</span
          ><b
            >{{ price(stock.ma5) }} / {{ price(stock.ma10) }} / {{ price(stock.ma20) }} /
            {{ price(stock.ma75) }}</b
          >
        </div>
        <div class="mn-spread">
          <span>昨日低点 / 当日低点</span><b>{{ price(stock.divLow) }} / {{ price(stock.low) }}</b>
        </div>
        <p>
          {{ stock.above ? 'MA20 走平或向上' : 'MA20 向下，不做波段' }}。{{
            stock.todayCross ? '今日金叉，等待次日收阳并高于今日收盘。' : ''
          }}{{ stock.arc }}
        </p>
      </div>
      <p v-else>当日停牌、ST 或连续有效窗口不足，不作形态判断。</p>
      <h3>战法命中</h3>
      <div class="mn-tags">
        <button v-for="id in stock.modes" :key="id" @click="emit('screen', id)">{{ name(id) }} ↗</button>
        <small v-if="!stock.modes.length">无可用命中</small>
      </div>
      <h3 class="mt-4">持仓预警</h3>
      <p :class="{ 'mn-alert': stock.risks.length }">
        {{
          stock.risks.join(' · ') ||
          (stock.valid ? '没有命中当日预警，仍需检查原防守位。' : '自动预警不可用。')
        }}
      </p>
      <small
        >成交额无法确认主力意图。市值、首封和炸板仅在封板池匹配时提供。{{
          data.stats.seals < data.stats.up ? '当日封板覆盖不完整。' : ''
        }}</small
      >
    </section>
    <section class="panel mn-box">
      <div class="mn-switch">
        <button :aria-pressed="!form.held" @click="form.held && reset(false)">空仓 · 查买点</button>
        <button :aria-pressed="form.held" @click="!form.held && reset(true)">持仓 · 查卖点</button>
      </div>
      <div class="mn-call" aria-live="polite">
        <h2>
          {{ action.action }} <small>{{ data.stats.phase }} · 模拟判断</small>
        </h2>
        <p>{{ action.reason }}</p>
        <small v-if="form.held"
          >浮动盈亏 {{ form.cost ? pct(action.rate) : '—' }} {{ action.freeze ? ' · 暂停新开仓' : '' }}</small
        >
        <small v-else
          >以收盘价为参考 · 计划盈亏比 {{ action.rr === null ? '—' : price(action.rr) + ' : 1' }} · 优先
          ≥3</small
        >
      </div>
      <div class="mn-fields">
        <label
          >{{ form.held ? '原持仓战法' : '命中战法'
          }}<select v-model="form.mode" @change="changeMode">
            <option value="">通用检查</option>
            <option v-for="m in choices" :key="m.id" :value="m.id">{{ m.title }}</option>
          </select></label
        >
        <label
          >{{ form.held ? '已有' : '计划' }}仓位 %<input
            type="number"
            v-model.number="form.weight"
            min="0"
            max="100"
        /></label>
        <label v-if="form.held"
          >成本价<input type="number" v-model.number="form.cost" step="0.01" min="0"
        /></label>
        <label v-if="form.held">已持交易日<input type="number" v-model.number="form.days" min="0" /></label>
        <label>防守位<input type="number" v-model.number="form.anchor" step="0.01" min="0" /></label>
        <label>目标价<input type="number" v-model.number="form.target" step="0.01" min="0" /></label>
        <label
          >单笔止损 %<select v-model.number="form.limit">
            <option v-for="n in [5, 6, 7]" :key="n">{{ n }}</option>
          </select></label
        >
        <label>阶段回撤 %<input type="number" v-model.number="form.drawdown" min="0" max="100" /></label>
        <label>连续亏损笔数<input type="number" v-model.number="form.losses" min="0" /></label>
      </div>
      <button v-if="hint && !form.held" class="mn-link mt-3" @click="setAnchor">
        填入战法参考防守位 {{ price(hint) }}
      </button>
      <p v-if="form.mode">第 {{ rules[form.mode][0] }} 页 · {{ rules[form.mode][2] }}</p>
      <small>0 价视为未填。连亏取截至当日的本机日志，需按实际修正。账户暂停线取笔记区间下限。</small>
      <template v-if="form.held">
        <label class="mn-check"><input type="checkbox" v-model="form.invalidated" />已确认买入逻辑失效</label>
        <label class="mn-check"
          ><input type="checkbox" v-model="form.weakRebound" />已确认跌破 10 日线且反抽无力</label
        >
      </template>
      <template v-else>
        <h3 class="mt-4">开仓五问 <small>第 18–19、35–38 页</small></h3>
        <label class="mn-check" v-for="(q, i) in checklist" :key="q"
          ><input type="checkbox" v-model="form.checks[i]" />{{ q }}</label
        >
      </template>
      <Button variant="secondary" size="sm" class="mt-4" @click="reset(form.held)">重置本次检查</Button>
    </section>
  </div>
</template>
