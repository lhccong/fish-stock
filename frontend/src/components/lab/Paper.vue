<script setup lang="ts">
import { ref, shallowRef, computed, watch, onMounted } from 'vue'
import { ArrowRight, Plus, WalletCards, Search } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { api, pct, price, color, type Market, type Match } from '@/lib/market'
import { useDesk } from '@/lib/store'
import Ledger from './Ledger.vue'
import { type Book, type BookInfo, defaults, feeFields, cash } from './lab'
const { market } = defineProps<{ market: Market }>()
const desk = useDesk(),
  accounts = ref<BookInfo[]>([]),
  book = shallowRef<Book>()
const creating = ref(false),
  error = ref(''),
  busy = ref(false)
const config = ref({ ...defaults(), name: '模拟账户 1' })
const start = ref(market.date)
const query = ref(desk.paperCode),
  matches = ref<Match[]>([]),
  pick = ref<Match>(),
  side = ref<'buy' | 'sell'>('buy'),
  qty = ref(100)
desk.paperCode = ''
const aligned = computed(() => book.value?.run_id === market.run_id)
const nextDay = computed(() => {
  const day = book.value?.day
  return day && desk.dates.find((d) => d > day)
})
const held = computed(() => (book.value && pick.value ? book.value.positions[pick.value.code]?.qty || 0 : 0))
let seq = 0
watch(
  [query, () => book.value?.run_id],
  ([q, key], _, cleanup) => {
    const id = ++seq
    matches.value = []
    if (!q || !key) return
    const timer = window.setTimeout(async () => {
      try {
        const res = await api<{ items: Match[] }>(
          '/stocks/search?run_id=' + key + '&q=' + encodeURIComponent(q),
        )
        if (id === seq) matches.value = res.items
      } catch (e) {
        if (id === seq) error.value = (e as Error).message
      }
    }, 150)
    cleanup(() => clearTimeout(timer))
  },
  { immediate: true },
)
async function task(fn: () => Promise<void>) {
  if (busy.value) return
  error.value = ''
  busy.value = true
  try {
    await fn()
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
function clear() {
  pick.value = undefined
  side.value = 'buy'
  qty.value = 100
  query.value = ''
}
function choose(m: Match, dir: 'buy' | 'sell' = 'buy') {
  pick.value = m
  query.value = ''
  side.value = dir
  qty.value = dir === 'buy' ? (m.code.startsWith('688') ? 200 : 100) : held.value
}
function newForm() {
  config.value = { ...defaults(), name: '模拟账户 ' + (accounts.value.length + 1) }
  start.value = market.date
  creating.value = true
  error.value = ''
  pick.value = undefined
}
function bind(b: Book) {
  book.value = b
  const i = accounts.value.findIndex((t) => t.id === b.id)
  const brief = { name: b.name, day: b.day, id: b.id, revision: b.revision }
  if (i >= 0) accounts.value[i] = brief
  else accounts.value.unshift(brief)
  try {
    localStorage.setItem('xingpan-current-paper', b.id)
  } catch {
    /* current view only */
  }
  creating.value = false
}
async function open(key: string) {
  bind(await api<Book>('/lab/books/' + key))
}
function align() {
  if (book.value) return desk.load('', book.value.run_id)
}
function create() {
  void task(async () => {
    const run =
      start.value === market.date ? market : await api<Market>('/market/overview?date=' + start.value)
    bind(await api<Book>('/lab/books', 'POST', { ...config.value, run_id: run.run_id }))
    await align()
  })
}
function change(op: 'advance' | 'order' | 'cancel', code?: string) {
  const b = book.value
  if (!b) return
  void task(async () => {
    const trade = op === 'order' ? { code: pick.value?.code, side: side.value, qty: qty.value } : undefined
    const answer = await api<Book>('/lab/books/' + b.id, 'POST', {
      run_id: b.run_id,
      revision: b.revision,
      op,
      trade,
      code,
    })
    bind(answer)
    if (op === 'advance') {
      clear()
      await align()
      const records = answer.trades.filter((t) => t.day === answer.day)
      desk.notify(
        answer.day +
          ' · 成交 ' +
          records.filter((t) => !t.rejected).length +
          ' 笔，未成交 ' +
          records.filter((t) => t.rejected).length +
          ' 笔',
      )
    } else if (op === 'order') {
      clear()
      desk.notify('已提交本地模拟委托')
    }
  })
}
function selectBook(id: string) {
  clear()
  void task(async () => {
    await open(id)
    await align()
  })
}
onMounted(() =>
  task(async () => {
    accounts.value = (await api<{ items: BookInfo[] }>('/lab/books')).items
    if (!accounts.value.length) {
      newForm()
      return
    }
    let last = ''
    try {
      last = localStorage.getItem('xingpan-current-paper') || ''
    } catch {
      /* optional */
    }
    await open(accounts.value.find((a) => a.id === last)?.id || accounts.value[0].id)
  }),
)
</script>
<template>
  <div v-if="error" role="alert" class="panel lab-box lab-warn">
    {{ error }} <button v-if="book" @click="selectBook(book.id)" class="chosen">重新加载账户</button>
  </div>
  <form class="panel lab-box" v-if="creating" @submit.prevent="create">
    <h2 class="lab-line"><WalletCards class="chosen" :size="20" />新建模拟账户</h2>
    <p>从所选收盘日开始，手动推进交易日。用于历史回放或跟踪后续收盘行情，委托只在本地模拟。</p>
    <div class="lab-fields">
      <label>账户名称<input required type="text" maxlength="40" v-model="config.name" /></label>
      <label
        >起始日<select v-model="start">
          <option v-for="day in desk.dates" :key="day">{{ day }}</option>
        </select></label
      >
      <label
        >初始资金（元）<input
          type="number"
          v-model.number="config.capital"
          min="1000"
          max="1000000000"
          required
      /></label>
    </div>
    <details>
      <summary>模拟费用与滑点</summary>
      <div class="lab-fields">
        <label v-for="[key, label] in feeFields" :key="key"
          >{{ label }}<input type="number" v-model.number="config[key]" required min="0" max="100" step=".01"
        /></label>
      </div>
    </details>
    <div class="lab-head mt-4">
      <small>{{
        start === desk.dates.at(-1)
          ? '已选最新收盘日，委托需等下一交易日数据发布。选择更早的日期可立即回放。'
          : '推进后账户不会回退，可另建账户重演。'
      }}</small>
      <div class="lab-line">
        <button v-if="book" type="button" class="ghost-action" @click="creating = false">取消</button
        ><Button type="submit" :disabled="busy">创建账户</Button>
      </div>
    </div>
  </form>
  <template v-else-if="book">
    <section class="panel lab-box">
      <div class="lab-head">
        <div class="lab-line">
          <WalletCards :size="20" class="chosen" /><select
            aria-label="选择模拟账户"
            :value="book.id"
            :disabled="busy"
            @change="selectBook(($event.target as HTMLSelectElement).value)"
          >
            <option v-for="b in accounts" :key="b.id" :value="b.id">{{ b.name }} · {{ b.day }}</option>
          </select>
          <button class="ghost-action" @click="newForm" :disabled="busy"><Plus />新建账户</button>
        </div>
        <Button v-if="!aligned" :disabled="busy" @click="align">回到账户日期 {{ book.day }}</Button>
        <Button v-else :disabled="busy || !nextDay" @click="change('advance')"
          >{{ nextDay ? '推进至 ' + nextDay : '等待下一交易日' }}<ArrowRight
        /></Button>
      </div>
      <template v-if="aligned">
        <div class="lab-metrics">
          <div>
            总资产（元）<b>{{ cash(book.equity) }}</b>
          </div>
          <div>
            可用现金（元）<b>{{ cash(book.cash) }}</b>
          </div>
          <div>
            累计收益<b :class="color(book.stats.return_rate)">{{ pct(book.stats.return_rate) }}</b>
          </div>
          <div>
            最大回撤<b class="fall">{{ pct(book.stats.drawdown) }}</b>
          </div>
        </div>
        <small
          >当前为 {{ book.day }} 收盘。推进一天后按下一交易日开盘价撮合，自动保存且无法回退。佣金
          {{ book.config.commission }} 基点，最低 {{ book.config.minimum }} 元，卖出税费
          {{ book.config.tax }} 基点，单边滑点 {{ book.config.slip }} 基点。</small
        >
      </template>
      <p class="lab-warn" v-else>
        账户独立记账，顶部日历不会改写模拟进度。请先切换至账户使用的行情版本再操作。
      </p>
    </section>
    <template v-if="aligned">
      <div class="lab-split">
        <section class="panel lab-box">
          <h3>模拟委托 <small>仅本机 · 次日有效</small></h3>
          <div class="lab-search mt-3">
            <Search :size="15" /><input
              type="search"
              placeholder="输入股票代码、名称或拼音"
              maxlength="40"
              v-model.trim="query"
              @input="pick = undefined"
              @keydown.enter="matches.length && choose(matches[0])"
            />
          </div>
          <div v-if="query" class="lab-line lab-pills">
            <button v-for="m in matches.slice(0, 6)" :key="m.code" @click="choose(m)">
              {{ m.name }} {{ m.code }}
            </button>
          </div>
          <div v-if="pick" class="lab-head mt-3">
            <button class="lab-link" @click="desk.open(pick.code)">{{ pick.name }} {{ pick.code }}</button
            ><span>收盘 {{ price(pick.close) }} 元</span>
          </div>
          <div class="lab-tabs">
            <button :aria-pressed="side === 'buy'" @click="side = 'buy'">买入</button
            ><button :aria-pressed="side === 'sell'" @click="side = 'sell'">卖出</button>
          </div>
          <form @submit.prevent="change('order')">
            <div class="lab-fields">
              <label
                >委托股数<input
                  type="number"
                  v-model.number="qty"
                  :max="side === 'sell' ? held : 1000000"
                  min="1"
                  required
              /></label>
              <label
                >按收盘估算金额<b class="block mt-3">{{
                  pick ? cash(qty * pick.close) + ' 元' : '—'
                }}</b></label
              >
            </div>
            <div class="lab-head">
              <small>持有 {{ held }} 股 · 开盘资金不足则拒单</small
              ><Button :disabled="busy || !pick || (side === 'sell' && qty > held)" type="submit"
                >提交模拟{{ side === 'buy' ? '买入' : '卖出' }}</Button
              >
            </div>
          </form>
          <p>
            普通股买入按 100 股整数倍，科创板最低 200 股。涨停不买、跌停不卖，ST
            和停牌不成交。委托不预扣资金，先卖后买，未成交的委托当日失效。
          </p>
        </section>
        <section class="panel lab-box">
          <h3>
            待撮合 <small>{{ book.pending.length }} 笔</small>
          </h3>
          <div v-for="p in book.pending" :key="p.code" class="lab-head lab-member">
            <b>{{ p.name }}</b><span :class="p.side === 'buy' ? 'rise' : 'fall'"
              >{{ p.side === 'buy' ? '买入' : '卖出' }} {{ p.qty }} 股</span
            ><button class="ghost-action" :disabled="busy" @click="change('cancel', p.code)">撤单</button>
          </div>
          <p v-if="!book.pending.length">暂无委托，推进交易日将只更新持仓估值。</p>
          <h3 class="mt-4">
            当前持仓 <small>{{ Object.keys(book.positions).length }} 只</small>
          </h3>
          <article class="lab-head lab-member" v-for="p in book.positions" :key="p.code">
            <div>
              <button class="lab-link" @click="desk.open(p.code)">{{ p.name }} · {{ p.qty }} 股</button
              ><small>成本 {{ price(p.basis / p.qty) }} · 末价 {{ price(p.last) }}</small>
            </div>
            <b :class="color(p.profit)">{{ pct(p.rate) }}</b>
            <button
              class="ghost-action"
              @click="choose({ code: p.code, name: p.name, close: p.last, pct: null, spell: '' }, 'sell')"
            >
              卖出委托
            </button>
          </article>
          <p v-if="!Object.keys(book.positions).length">
            当前空仓。买入成交后，此处显示成本、股数及浮动收益。
          </p>
        </section>
      </div>
      <Ledger :state="book" />
    </template>
  </template>
  <small v-else-if="busy">读取本地账户…</small>
</template>
