<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { useStorage } from '@vueuse/core'
import {
  AlarmClock,
  ArrowRight,
  ChartNoAxesColumnIncreasing,
  ChartSpline,
  ChevronDown,
  Clock3,
  ListChecks,
  LoaderCircle,
  ScanSearch,
  Square,
  TrendingUp,
  X,
} from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { api, color, money, num, pct, price, type Market } from '@/lib/market'
import { useDesk } from '@/lib/store'
import LimitWatch from './LimitWatch.vue'
import { outcome, useTail, type TailStock } from './tail'

const { market } = defineProps<{ market: Market }>()
const desk = useDesk()
const { start, stop, ready, phase, clock, stamp, message, running, progress, result } = useTail(market.run_id)
const tab = ref('picks')
const expanded = ref('')
async function expand(code: string) {
  expanded.value = expanded.value === code ? '' : code
  if (!expanded.value) return
  await nextTick()
  document.querySelector('.tail .evidence')?.scrollIntoView({ block: 'nearest' })
}
function run() {
  tab.value = 'picks'
  expanded.value = ''
  start()
}
const status = computed(
  () =>
    ({
      history: '历史日期仅可查看跟踪记录',
      changed: '交易日已变化，请刷新日历',
      before: '等待 14:30 开始',
      closed: '今日筛选已结束',
      holiday: '今日休市',
      open: running.value ? '正在筛选' : '可开始筛选',
    })[phase.value],
)
const rules = [
  { title: '台阶放量', icon: ChartNoAxesColumnIncreasing, text: '前日成交量 < 昨日成交量 < 今日累计成交量' },
  { title: '均线向上', icon: TrendingUp, text: 'MA5 > MA10 > MA20，三条均线均高于昨日' },
  {
    title: '站稳均线',
    icon: ChartSpline,
    text: '最新价和最近两根已结束分钟 K 的收盘价均高于当时的三条日均线',
  },
  { title: '分时跑赢沪深 300', icon: ListChecks, text: '最近 5 个对齐分钟至少 3 分钟涨幅领先，且末分钟领先' },
]
const thresholds = [
  ['今日涨幅', '+3% ~ +5%'],
  ['盘中量比', '> 1'],
  ['总市值', '50 ~ 200 亿'],
  ['换手率', '5% ~ 10%'],
]
const empty = computed(() => {
  if (result.value) return outcome(result.value)
  if (message.value) return '本轮没有可展示的结果'
  if (phase.value !== 'open') return status.value
  return '点击「开始筛选」核对今日行情'
})
const summary = computed(() => (running.value ? progress.value : result.value))
const estimate = computed(() => {
  const scan = progress.value
  if (!scan) return ''
  const batches = Math.ceil((scan.coverage.expected - scan.processed) / 20)
  const seconds = (batches + scan.pending) * scan.retry_after
  if (seconds <= 0) return ''
  const close = Date.parse(scan.trade_date + 'T15:00:00+08:00')
  if (Date.parse(scan.as_of) + seconds * 1000 >= close) return '剩余时间不足，15:00 将停止筛选'
  return '剩余请求至少等待 ' + seconds + ' 秒，另需网络和分时复核时间'
})
const trackingKey = (r: { code: string; time: string }) => r.time.slice(0, 10) + '-' + r.code
type Note = Pick<TailStock, 'name' | 'code' | 'time' | 'close'>
type Exit = { opening: number | null; exit_date: string | null; reason: string }
const notes = useStorage<Note[]>('xingpan-tail-notes-v1', [], undefined, {
  onError: () => desk.notify('当前浏览器无法保存跟踪记录'),
})
const exits = ref<Record<string, Exit>>({})
const tracked = (r: TailStock) => notes.value.some((n) => trackingKey(n) === trackingKey(r))
function fresh(row: TailStock) {
  return ready.value && !running.value && stamp.value - Date.parse(row.time) <= 90000
}
function track(row: TailStock) {
  if (!fresh(row) || tracked(row)) return
  const { code, name, close, time } = row
  notes.value.unshift({ code, name, close, time })
  desk.notify('已记录尾盘参考价，下一交易日跟踪退出')
}
watch(
  [tab, () => desk.dates.at(-1), () => desk.todayStatus, () => clock.value.day],
  async ([view], _, cleanup) => {
    if (view !== 'notes') return
    const controller = new AbortController()
    cleanup(() => controller.abort())
    for (const r of notes.value) {
      const day = r.time.slice(0, 10)
      if (controller.signal.aborted || day >= clock.value.day) continue
      if (day >= desk.dates.at(-1)! && desk.todayStatus !== 'before_close' && desk.todayStatus !== 'pending')
        continue
      const key = trackingKey(r)
      try {
        const data = await api<Exit>(
          '/market/tail/exit?entry=' + day + '&code=' + r.code,
          'GET',
          undefined,
          controller.signal,
        )
        if (!controller.signal.aborted) exits.value[key] = data
      } catch {
        if (!controller.signal.aborted)
          exits.value[key] = { opening: null, exit_date: null, reason: '读取失败，请重新查看' }
      }
    }
  },
)
function reminder(r: Note) {
  const day = r.time.slice(0, 10)
  if (day === clock.value.day) return '下一交易日退出'
  if (day < desk.dates.at(-1)!) return '核对次日行情…'
  if (desk.todayStatus === 'holiday') return '休市，等待下一交易日'
  return '核对退出日，更新收盘数据后查看'
}
</script>

<template>
  <section class="tail" aria-label="当天尾盘选股">
    <div class="panel tail-head">
      <div class="tail-line">
        <div>
          <div class="tail-title">
            <Clock3 :size="19" />
            <h2>14:30 – 15:00</h2>
            <span :class="{ available: phase === 'open' }">{{ status }}</span>
          </div>
          <p>上海时间 {{ clock.day }} {{ clock.time }} · 沪深 A 股 · 收盘基准 {{ market.date }}</p>
        </div>
        <Button v-if="phase === 'history'" @click="desk.load()">返回最新收盘日<ArrowRight /></Button>
        <Button v-else-if="phase === 'changed'" @click="desk.boot()">刷新日历</Button>
        <Button v-else-if="running" variant="secondary" @click="stop"><Square />停止筛选</Button>
        <Button v-else :disabled="!ready" @click="run">
          <ScanSearch />{{ result ? '重新筛选' : '开始筛选' }}
        </Button>
      </div>
      <dl class="thresholds">
        <div v-for="[label, value] in thresholds" :key="label">
          <dt>{{ label }}</dt>
          <dd>{{ value }}</dd>
        </div>
      </dl>
    </div>

    <div class="tail-grid">
      <div class="panel tail-results">
        <Tabs v-model="tab">
          <TabsList aria-label="尾盘记录">
            <TabsTrigger value="picks"
              >尾盘候选 <b>{{ running ? '…' : (result?.items.length ?? '—') }}</b></TabsTrigger
            >
            <TabsTrigger value="notes"
              >次日跟踪 <b>{{ notes.length }}</b></TabsTrigger
            >
          </TabsList>
        </Tabs>
        <template v-if="tab === 'picks'">
          <div v-if="message" class="notice error" role="alert">
            {{ message }}{{ result ? '，保留上次结果' : '' }}
          </div>
          <div v-if="summary" class="tail-summary">
            <div>
              连续成交 {{ num(summary.sample) }} 只 · 日线初筛 {{ num(summary.coverage.expected) }} 只 ·
              已核实 {{ num(summary.coverage.valid) }} 只 · 缺失 {{ num(summary.missing_count) }} 只
            </div>
            <template v-if="!running">
              <p>
                腾讯证券 · {{ summary.trade_date }} 采集 {{ summary.started_at.slice(11, 19) }} –
                {{ summary.as_of.slice(11, 19) }}
              </p>
              <p v-for="warning in summary.warnings" :key="warning" class="caution">{{ warning }}</p>
              <details v-if="Object.keys(summary.excluded).length">
                <summary>查看未入选原因</summary>
                <span v-for="(count, reason) in summary.excluded" :key="reason"
                  >{{ reason }} {{ count }} 只</span
                >
              </details>
            </template>
          </div>
          <div v-if="running" role="status" class="empty">
            <LoaderCircle class="animate-spin" :size="28" />
            <template v-if="progress">
              <strong v-if="progress.processed < progress.coverage.expected">
                核对报价 {{ progress.processed }} / {{ progress.coverage.expected }}
              </strong>
              <strong v-else>正在对齐沪深 300 分时 · 剩余 {{ progress.pending }} 只</strong>
              <progress :max="progress.coverage.expected" :value="progress.processed - progress.pending" />
              <p>{{ estimate }}</p>
              <small>每批最多 20 只，请保持页面可见</small>
            </template>
            <strong v-else>核对交易日历和日线样本…</strong>
          </div>
          <div v-else-if="empty" class="empty" role="status">
            <ScanSearch :size="34" />
            <strong>{{ empty }}</strong>
            <p v-if="!result && !message">分批筛选可能需要几分钟，15:00 停止，收盘后不补算。</p>
          </div>
          <Table v-else-if="result" aria-label="尾盘候选股票">
            <TableHeader>
              <TableRow>
                <TableHead>股票</TableHead><TableHead>最新价</TableHead><TableHead>涨幅</TableHead>
                <TableHead class="wide">量比</TableHead><TableHead class="wide">换手</TableHead>
                <TableHead class="wide">总市值</TableHead>
                <TableHead>依据</TableHead><TableHead>自选</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              <template v-for="r in result.items" :key="r.code">
                <TableRow>
                  <TableCell
                    ><button class="tail-stock" @click="desk.open(r.code)">
                      {{ r.name }}<small>{{ r.code }}</small>
                    </button></TableCell
                  >
                  <TableCell :class="color(r.pct)">{{ price(r.close) }}</TableCell>
                  <TableCell :class="color(r.pct)">{{ pct(r.pct) }}</TableCell>
                  <TableCell class="wide">{{ price(r.volume_ratio) }}</TableCell>
                  <TableCell class="wide">{{ pct(r.turn, 2, false) }}</TableCell>
                  <TableCell class="wide">{{ money(r.market_cap) }}</TableCell>
                  <TableCell
                    ><button
                      :aria-label="'查看入选依据 ' + r.name"
                      :aria-expanded="expanded === r.code"
                      @click="expand(r.code)"
                    >
                      <ChevronDown :size="17" /></button
                  ></TableCell>
                  <TableCell><LimitWatch :stock="r" /></TableCell>
                </TableRow>
                <TableRow v-if="expanded === r.code">
                  <TableCell colspan="8" class="evidence">
                    <strong
                      >报价 {{ r.time.slice(11, 19) }} · 量比 {{ price(r.volume_ratio) }} · 换手
                      {{ pct(r.turn, 2, false) }} · 总市值 {{ money(r.market_cap) }}</strong
                    >
                    <p>成交量（股） {{ r.volumes.map(num).join(' → ') }}</p>
                    <p>MA5 / 10 / 20　{{ r.ma.map((v) => price(v, 3)).join(' / ') }}</p>
                    <p>昨日同口径　{{ r.previous_ma.map((v) => price(v, 3)).join(' / ') }}</p>
                    <p>最近两分钟收盘　{{ r.last_closes.map((v) => price(v)).join(' → ') }}</p>
                    <p>
                      {{ r.minute }} 个股 {{ pct(r.stock_pct) }} · 沪深 300 {{ pct(r.index_pct) }} · 近 5
                      分钟领先 {{ r.wins }} 次
                    </p>
                    <Button
                      size="sm"
                      variant="secondary"
                      :disabled="tracked(r) || !fresh(r)"
                      @click="track(r)"
                    >
                      <AlarmClock />{{ tracked(r) ? '已跟踪' : fresh(r) ? '记录次日跟踪' : '报价已过期' }}
                    </Button>
                  </TableCell>
                </TableRow>
              </template>
            </TableBody>
          </Table>
        </template>
        <template v-else>
          <div class="tail-summary">
            当日按尾盘报价记录，下一交易日按开盘价复核。仅保存在当前浏览器，不计费用、不产生委托。
          </div>
          <div v-if="!notes.length" class="empty">
            <AlarmClock :size="32" /><strong>暂无跟踪记录</strong>
            <p>展开候选股的「依据」，记录尾盘参考价。</p>
          </div>
          <div v-for="r in notes" :key="trackingKey(r)" class="note-row">
            <div>
              <strong>{{ r.name }} · {{ r.code }}</strong>
              <p>{{ r.time.slice(0, 19).replace('T', ' ') }} 尾盘参考 {{ price(r.close) }}</p>
              <p v-if="exits[trackingKey(r)]">
                {{ exits[trackingKey(r)].exit_date }}
                {{ exits[trackingKey(r)].reason || '次日开盘参考 ' + price(exits[trackingKey(r)].opening) }}
              </p>
              <p v-else class="caution">{{ reminder(r) }}</p>
            </div>
            <button
              :aria-label="'移除跟踪 ' + r.name"
              @click="notes = notes.filter((n) => trackingKey(n) !== trackingKey(r))"
            >
              <X :size="16" />
            </button>
          </div>
        </template>
      </div>
      <aside class="panel tail-rules">
        <h3>确认条件</h3>
        <div v-for="rule in rules" :key="rule.title">
          <component :is="rule.icon" :size="18" />
          <div>
            <strong>{{ rule.title }}</strong>
            <p>{{ rule.text }}</p>
          </div>
        </div>
        <div class="discipline">
          <AlarmClock :size="18" />
          <div>
            <strong>当日记录，次日退出</strong>
            <p>按下一交易日跟踪。若停牌或开盘跌停，标明无法确认退出。</p>
          </div>
        </div>
      </aside>
    </div>
    <p class="tail-source">
      BaoStock 上一交易日非 ST 名单及连续 20 日日线 · 腾讯证券当日快照和分钟 K ·
      分批采集，报价可能延迟。放量仅反映成交变化，无法确认资金身份。
    </p>
  </section>
</template>

<style scoped>
.tail,
.tail-grid {
  display: grid;
  gap: var(--gap);
  grid-template-columns: minmax(0, 1fr);
}
.tail p,
.tail-summary,
dt {
  color: var(--muted-foreground);
  line-height: 1.7;
  font-size: 13px;
}
.tail-title,
.tail-line,
.note-row,
.tail-rules > div {
  display: flex;
  gap: 12px;
  align-items: center;
}
.tail-line,
.note-row {
  justify-content: space-between;
  padding: 20px 24px;
}
.tail-line p {
  margin-top: 4px;
}
.tail-title > svg,
.tail-rules svg,
.tail-stock:hover,
.tail-results summary {
  color: var(--accent);
}
.tail-title h2 {
  font-size: 21px;
}
.tail-title span {
  color: var(--muted-foreground);
  font-size: 13px;
}
.tail-title span.available {
  color: var(--fall);
}
.thresholds {
  border-top: 1px solid var(--border);
  padding: 18px 0;
  display: grid;
  grid-template-columns: repeat(4, 1fr);
}
.thresholds > div {
  padding-inline: 24px;
  border-left: 1px solid var(--border);
}
.thresholds > div:first-child {
  border: 0;
}
dd {
  font-size: clamp(18px, 1.5vw, 24px);
  font-weight: 600;
  margin-top: 3px;
}
.thresholds > div:first-child dd {
  color: var(--rise);
}
.tail-grid {
  grid-template-columns: minmax(0, 1fr) minmax(280px, 26%);
  align-items: start;
}
.tail-results {
  min-width: 0;
  overflow: hidden;
}
.tail-results :deep([role='tablist']) {
  display: flex;
  width: 100%;
  justify-content: start;
  padding: 0 20px;
  gap: 24px;
  height: 56px;
  border-radius: 0;
  border-bottom: 1px solid var(--border);
  background: transparent;
}
.tail-results :deep([role='tab']) {
  border: 0;
  border-bottom: 2px solid transparent;
  background: transparent;
  border-radius: 0;
  padding-inline: 0;
  flex: none;
  font-size: 15px;
  color: var(--muted-foreground);
  box-shadow: none;
}
.tail-results :deep([role='tab'][data-state='active']) {
  color: var(--accent);
  border-color: currentColor;
}
.tail-results .empty {
  min-height: 330px;
  padding: 20px;
  gap: 10px;
}
.empty strong {
  color: var(--foreground);
  font-weight: 500;
  font-size: 16px;
}
progress {
  accent-color: var(--primary);
}
.tail-summary {
  padding: 14px 20px;
  border-bottom: 1px solid var(--border);
}
.tail-summary span {
  display: inline-block;
  margin-right: 16px;
}
.tail-results .notice {
  margin: 12px;
}
.tail .caution {
  color: var(--board-highlight);
}
.tail-results :deep(th),
.tail-results :deep(td) {
  text-align: right;
}
.tail-results :deep(th:first-child),
.tail-results :deep(td:first-child) {
  text-align: left;
  padding-left: 18px;
}
.tail-results :deep(th:nth-last-child(-n + 2)),
.tail-results :deep(td:nth-last-child(-n + 2)) {
  text-align: center;
}
.tail-stock {
  font-weight: 600;
  text-align: left;
}
.tail-stock small {
  display: block;
  font-weight: 400;
}
.tail-results button[aria-expanded] {
  padding: 6px;
  color: var(--accent);
}
.tail-results button[aria-expanded='true'] {
  transform: rotate(180deg);
}
.tail-results :deep(td.evidence) {
  padding: 14px 18px;
  font-size: 13px;
  text-align: left;
  white-space: normal;
  background: var(--hover);
  line-height: 1.8;
}
.evidence button {
  margin-top: 8px;
}
.note-row + .note-row {
  border-top: 1px solid var(--border);
}
.tail-rules {
  padding: 18px 20px;
}
.tail-rules > div {
  align-items: flex-start;
  gap: 10px;
  margin-top: 16px;
}
.tail-rules svg {
  flex-shrink: 0;
  margin-top: 2px;
}
.tail-rules p {
  margin-top: 3px;
}
.tail-rules .discipline {
  border-top: 1px solid var(--border);
  padding-top: 16px;
}
.tail-rules .discipline svg {
  color: var(--board-highlight);
}
.tail .tail-source {
  font-size: 12px;
}
@media (max-width: 1180px) {
  .tail-grid {
    grid-template-columns: minmax(0, 1fr);
  }
  .tail-rules {
    display: grid;
    grid-template-columns: repeat(2, 1fr);
    column-gap: 20px;
  }
  .tail-rules h3,
  .discipline {
    grid-column: 1 / -1;
  }
  .tail-results .empty {
    min-height: 220px;
  }
}
@media (max-width: 740px) {
  .wide {
    display: none;
  }
  .tail-line {
    align-items: stretch;
    flex-direction: column;
    padding: 16px;
  }
  .tail-title {
    gap: 8px;
    flex-wrap: wrap;
  }
  .tail-title h2 {
    font-size: 18px;
  }
  .thresholds {
    grid-template-columns: repeat(2, 1fr);
    row-gap: 16px;
    padding-block: 14px;
  }
  .thresholds > div {
    padding-inline: 16px;
  }
  .thresholds > div:nth-child(odd) {
    border-left: 0;
  }
  .tail-rules {
    display: block;
  }
  .tail-results :deep(th),
  .tail-results :deep(td) {
    padding-inline: 4px;
    font-size: 12px;
  }
  .tail-results :deep(th:first-child),
  .tail-results :deep(td:first-child) {
    padding-left: 10px;
  }
  .tail-results .empty {
    min-height: 180px;
  }
  .tail-results :deep(td.evidence) {
    padding: 10px;
    scroll-margin-bottom: 115px;
  }
  .tail-stock {
    max-width: 82px;
    white-space: normal;
  }
  .tail-stock small {
    font-size: 10px;
  }
  .note-row,
  .tail-summary {
    padding: 12px;
  }
}
</style>
