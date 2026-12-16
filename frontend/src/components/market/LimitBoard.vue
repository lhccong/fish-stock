<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'
import { ChartNoAxesColumnDecreasing, Info, Inbox, List, LoaderCircle, Radio } from '@lucide/vue'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { api, color, money, num, pct, price, type Market } from '@/lib/market'
import { useDesk } from '@/lib/store'
import { useLive } from '@/lib/live'
import { firstTime, kinds, ladder, record, topic, useLivePool, type Kind, type LimitResult } from './limits'
import LimitWatch from './LimitWatch.vue'

const { market } = defineProps<{ market: Market }>()
const desk = useDesk()
const kind = ref<Kind>('up')
const live = useLive()
const { pool, message, waiting } = useLivePool(kind)
const view = ref('ladder')
const result = shallowRef<LimitResult>()
const error = ref('')
const retry = ref(0)
const rows = computed(() => pool.value?.items ?? result.value?.boards[kind.value] ?? [])
const showFirst = computed(() => kind.value === 'up' || (kind.value === 'broken' && !!pool.value))
const groups = computed(() => ladder(rows.value))
const byCount = computed(() => kind.value === 'up' || kind.value === 'down')
const timed = computed(() => result.value?.boards.up.filter((r) => r.first).length)
const tagged = computed(() => result.value?.boards.up.filter((r) => r.tags?.length).length)

watch(
  [() => market.run_id, () => desk.intelEpoch, retry],
  async ([id], _, cleanup) => {
    result.value = undefined
    error.value = ''
    const request = new AbortController()
    cleanup(() => request.abort())
    try {
      const data = await api<LimitResult>('/market/limits?run_id=' + id, 'GET', undefined, request.signal)
      if (request.signal.aborted) return
      if (data.run_id !== id || data.trade_date !== market.date) throw new Error('交易日或收盘版本不一致')
      result.value = data
    } catch (e) {
      if (!request.signal.aborted) error.value = (e as Error).message
    }
  },
  { immediate: true },
)
</script>

<template>
  <section class="limits" aria-label="沪深 A 股涨跌停榜">
    <div class="limit-toolbar">
      <Tabs v-model="kind">
        <TabsList class="limit-switch" aria-label="榜单类型">
          <TabsTrigger v-for="(label, key) in kinds" :key="key" :value="key">{{ label }}</TabsTrigger>
        </TabsList>
      </Tabs>
      <Tabs v-model="view">
        <TabsList class="limit-switch" aria-label="展示方式">
          <TabsTrigger value="ladder"><ChartNoAxesColumnDecreasing />天梯</TabsTrigger>
          <TabsTrigger value="list"><List />列表</TabsTrigger>
        </TabsList>
      </Tabs>
      <button
        class="ghost-action limit-live"
        :aria-pressed="live.enabled"
        @click="live.toggle"
        :title="
          live.enabled ? '关闭实时榜单，查看已发布收盘结果' : '交易时段自动刷新，使用东方财富股池和新浪涨幅榜'
        "
      >
        <Radio />实时榜单
      </button>
      <div v-if="!waiting && (pool || result)" class="limit-status">
        <span v-if="!pool && kind === 'up' && rows.length" class="limit-coverage"
          >首封 {{ timed }}/{{ rows.length }} · 题材 {{ tagged }}/{{ rows.length }}</span
        >
        <span v-if="pool" aria-live="polite"
          >盘中{{ kinds[kind] }} · 共 <b>{{ rows.length }}</b> 只</span
        >
        <span v-else-if="result?.sample" aria-live="polite"
          >收盘估算 · 共 <b>{{ rows.length }}</b> 只</span
        >
        <span v-else>缺少有效样本</span>
        <Popover>
          <PopoverTrigger aria-label="查看榜单口径"><Info :size="16" /></PopoverTrigger>
          <PopoverContent align="end" class="limit-help">
            <template v-if="pool">
              <h3>盘中{{ kinds[kind] }} · {{ pool.trade_date }}</h3>
              <p>
                采集于 {{ pool.as_of.slice(11, 19) }}，上游数据可能延迟。仅保留
                {{ market.date }} 收盘名单中有最近五日日线的沪深非 ST 证券。
              </p>
              <p v-if="kind === 'rush'">
                从新浪财经涨幅前 80 名中筛选。最高价未触及估算涨停价，且从最新价再涨不超过
                {{ pool.rush_percent }}% 即可触板。超过 90 秒的报价不参与。
              </p>
              <p v-else>
                以东方财富当日股池为准。涨停按上游“几天几板”分组，连续板数另列。跌停按连续跌停天数分组。炸板股曾触及涨停，当前未封板。
              </p>
              <p>交易日历选择的是收盘基准。盘中榜单仅供观察，不写入收盘记录。</p>
            </template>
            <template v-else-if="result">
              <h3>统计口径 · {{ market.date }}</h3>
              <p>
                沪深 A 股日线 {{ num(market.coverage.valid) }}/{{ num(market.expected) }} 只，纳入
                {{ num(result.sample) }} 只。排除 ST、无有效交易及日线不足 6 个交易日的证券。
              </p>
              <p>
                按昨收估算主板 ±10%、创业板和科创板 ±20%
                的价格上限和下限，四舍五入到分。特殊交易安排可能导致偏差。
              </p>
              <p>
                涨停、跌停均看收盘价。天梯从当日向前累计同方向板数，允许合计
                {{ result.max_misses }} 个未封板日，遇无效交易中断。列表另列连续板数。
              </p>
              <p>
                炸板指最高价触及涨停价、收盘低于涨停价。冲刺指当日未触板、从收盘价再涨不超过
                {{ result.rush_percent }}% 即可触板。距板按涨停价除以收盘价减一计算。
              </p>
              <p>
                东方财富首封匹配 {{ timed }}/{{ result.boards.up.length }} 只，缺少快照或收盘价不符时显示“—”。
                <template v-if="result.themes"
                  >自在量化题材匹配 {{ tagged }}/{{ result.boards.up.length }} 只，采集于
                  {{ result.themes.time.slice(0, 19).replace('T', ' ') }}。</template
                >
                <template v-else>缺少当日自在量化题材快照。</template>
                缺少题材时显示当日行业。
              </p>
              <button
                v-if="
                  result.boards.up.length &&
                  (timed !== result.boards.up.length || tagged !== result.boards.up.length)
                "
                class="chosen"
                @click="desk.dialog = 'source'"
              >
                到数据中心查看补充选项
              </button>
            </template>
          </PopoverContent>
        </Popover>
      </div>
    </div>
    <div v-if="pool" class="pool-line">
      <strong><i class="dot" />{{ pool.trade_date }} 交易中</strong>
      <span
        >{{ pool.source }}{{ kind === 'rush' ? '涨幅前 80' : '股池' }} · 匹配 {{ pool.coverage.valid }}/{{
          pool.coverage.expected
        }}
        只</span
      >
      <span>采集 {{ pool.as_of.slice(11, 19) }} · 约 10 秒刷新 · 可能延迟</span>
      <span v-for="warning in pool.warnings" :key="warning">{{ warning }}</span>
    </div>
    <div v-else-if="message && !waiting" class="pool-line" role="status">
      {{ message }}<span v-if="result">当前显示 {{ market.date }} 收盘榜</span>
      <button v-if="!live.latest" class="chosen" @click="desk.load()">回到最新</button>
    </div>
    <div v-if="waiting" class="panel empty" role="status">
      <LoaderCircle class="animate-spin" :size="24" />{{ message }}
    </div>
    <div v-else-if="!pool && error" class="notice error" role="alert">
      {{ market.date }} 榜单读取失败 · {{ error }}
      <button class="ghost-action ml-auto" @click="retry++">重试</button>
    </div>
    <div v-else-if="!pool && !result" class="panel empty" role="status">
      <LoaderCircle class="animate-spin" :size="24" />正在读取 {{ market.date }} 收盘榜单…
    </div>
    <div v-else-if="!rows.length" class="panel empty">
      <Inbox :size="30" />
      <template v-if="pool"
        >{{ pool.trade_date }} 当前{{
          pool.coverage.expected && !pool.coverage.valid
            ? '没有匹配本地名单的有效报价'
            : '没有符合' + kinds[kind] + '条件的股票'
        }}</template
      >
      <template v-else
        >{{ market.date }}
        {{ result?.sample ? '没有符合' + kinds[kind] + '条件的股票' : '缺少有效交易样本' }}</template
      >
      <small v-if="kind === 'rush' && (pool || result?.sample)"
        >{{ pool ? '涨幅前 80 名中' : '当日' }}未触板，且{{ pool ? '最新价' : '收盘价' }}距涨停还需上涨
        {{ pool?.rush_percent ?? result?.rush_percent }}% 以内</small
      >
    </div>
    <div v-else-if="view === 'ladder'" class="limit-ladder">
      <div v-for="group in groups" :key="group.label" class="limit-tier">
        <h2 class="panel">
          <span
            >{{ group.label }}<small>{{ group.stocks.length }}只</small></span
          >
        </h2>
        <div class="limit-cards">
          <article class="panel limit-card" v-for="row in group.stocks" :key="row.code">
            <button
              class="limit-open"
              :title="row.name + ' ' + row.code + ' · ' + topic(row)"
              @click="desk.open(row.code)"
            >
              <strong>{{ row.name }}</strong>
              <span class="limit-quote" :class="color(row.pct)">
                <b>{{ price(row.close) }}</b><span>{{ pct(row.pct) }}</span>
              </span>
              <span class="limit-meta">
                <span v-if="kind === 'up'">{{ firstTime(row) }} 首封</span>
                <span v-else-if="kind === 'down'">成交 {{ money(row.amount) }}</span>
                <span v-else>涨停 {{ price(row.upper) }}</span>
                <em>{{ byCount ? '' : '距 ' }}{{ record(row) }}</em>
              </span>
              <span v-if="pool && kind === 'rush'" class="limit-topic"
                >报价 {{ row.time }} · {{ row.code }}</span
              >
              <span v-else class="limit-topic">{{ topic(row) }}</span>
            </button>
            <LimitWatch :stock="row" />
          </article>
        </div>
      </div>
    </div>
    <div v-else class="panel limit-list list-panel">
      <Table class="stocks" :aria-label="kinds[kind] + '列表'">
        <TableHeader>
          <TableRow>
            <TableHead class="col-code">股票名称</TableHead>
            <TableHead>{{ pool ? '最新价' : '收盘价' }}</TableHead>
            <TableHead>涨跌幅</TableHead>
            <TableHead>{{ byCount ? '板数' : '距涨停' }}</TableHead>
            <TableHead class="limit-extra">{{ byCount ? '连续板数' : '涨停价' }}</TableHead>
            <TableHead v-if="showFirst" class="limit-extra">首封时间</TableHead>
            <TableHead v-if="showFirst" class="limit-wide">炸板次数</TableHead>
            <TableHead class="limit-extra">成交额</TableHead>
            <TableHead class="limit-wide limit-reason">{{
              pool && kind === 'rush' ? '报价时间' : !pool && kind === 'up' ? '题材 / 行业' : '行业'
            }}</TableHead>
            <TableHead class="col-star">自选</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          <TableRow v-for="row in rows" :key="row.code" @click="desk.open(row.code)">
            <TableCell class="col-code">
              <button class="identity" @click.stop="desk.open(row.code)">
                <strong>{{ row.name }}</strong><small>{{ row.code }}</small>
              </button>
            </TableCell>
            <TableCell :class="color(row.pct)">{{ price(row.close) }}</TableCell>
            <TableCell :class="color(row.pct)">{{ pct(row.pct) }}</TableCell>
            <TableCell>
              <em>{{ record(row) }}</em>
              <small v-if="byCount && row.streak !== row.count" class="limit-streak"
                >连续 {{ row.streak }} 板</small
              >
            </TableCell>
            <TableCell class="limit-extra">{{ byCount ? row.streak : price(row.upper) }}</TableCell>
            <TableCell v-if="showFirst" class="limit-extra">{{ firstTime(row) }}</TableCell>
            <TableCell v-if="showFirst" class="limit-wide">{{ row.opened ?? '—' }}</TableCell>
            <TableCell class="limit-extra">{{ money(row.amount) }}</TableCell>
            <TableCell class="limit-wide limit-reason" :title="topic(row)">{{
              row.time ?? topic(row)
            }}</TableCell>
            <TableCell class="col-star"><LimitWatch :stock="row" /></TableCell>
          </TableRow>
        </TableBody>
      </Table>
    </div>
  </section>
</template>

<style scoped>
.limits {
  --spacing-board: 10px;
  --tier-width: 74px;
}
.limit-toolbar,
.limit-status,
.limit-quote,
.limit-meta {
  display: flex;
  align-items: center;
}
.limit-toolbar {
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 16px;
}
.limit-live[aria-pressed='true'] {
  color: var(--accent);
  border-color: var(--accent);
  background: var(--hover);
}
.pool-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px 16px;
  font-size: 13px;
  color: var(--muted-foreground);
  padding-bottom: 14px;
}
.pool-line strong {
  display: flex;
  align-items: center;
  gap: 9px;
  color: var(--foreground);
  font-weight: 550;
  padding-left: 4px;
}
.limit-switch {
  border-radius: 20px;
  background: var(--card);
  border: 1px solid var(--border);
  padding: 3px;
  height: 38px;
}
.limit-switch [role='tab'] {
  height: 100%;
  border: 0;
  border-radius: 16px;
  padding: 0 15px;
  color: var(--muted-foreground);
}
.limit-switch [role='tab']:hover,
.limit-status b,
.limit-help h3 {
  color: var(--foreground);
}
.limit-switch [role='tab'][data-state='active'] {
  color: var(--accent);
  background: color-mix(in srgb, var(--primary) 26%, var(--card));
  box-shadow: none;
  font-weight: 600;
}
.limit-status {
  margin-left: auto;
  color: var(--muted-foreground);
  font-size: 13px;
  gap: 6px;
}
.limit-status button {
  padding: 5px;
}
.limit-status button:hover {
  color: var(--accent);
}
.limit-coverage {
  margin-right: 10px;
  padding-right: 16px;
  border-right: 1px solid var(--border);
}
.limit-help {
  width: min(380px, calc(100vw - 24px));
  max-height: min(70dvh, var(--reka-popover-content-available-height));
  overflow: auto;
  font-size: 13px;
  line-height: 1.7;
  color: var(--muted-foreground);
}
.limit-help p {
  margin: 8px 0;
}
.limit-ladder,
.limit-tier,
.limit-cards {
  display: grid;
  gap: var(--spacing-board);
  min-width: 0;
}
.limit-tier {
  grid-template-columns: var(--tier-width) minmax(0, 1fr);
}
.limit-tier h2 {
  display: grid;
  justify-items: center;
  text-align: center;
  font-size: 17px;
  background: color-mix(in srgb, var(--card) 72%, var(--background));
}
.limit-tier h2 span {
  position: sticky;
  top: 8px;
  align-self: start;
  width: 100%;
  display: grid;
  align-content: center;
  gap: 3px;
  height: 110px;
}
.limit-tier small {
  font-size: 13px;
}
.limit-cards {
  grid-template-columns: repeat(auto-fill, minmax(166px, 1fr));
}
.limit-card {
  min-width: 0;
  position: relative;
  transition:
    border-color 0.16s,
    background-color 0.16s;
}
.limit-card:hover,
.limit-card:focus-within {
  background: var(--hover);
  border-color: color-mix(in srgb, var(--accent) 44%, var(--border));
}
.limit-open {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  text-align: left;
  width: 100%;
  padding: 10px 12px;
  height: 110px;
  border-radius: inherit;
  align-content: space-between;
}
.limit-open strong,
.limit-meta span,
.limit-topic,
.limit-list .limit-reason {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.limit-open strong {
  font-size: 15px;
  font-weight: 600;
  padding-right: 24px;
  line-height: 24px;
}
.limit-quote,
.limit-meta {
  gap: 3px;
  justify-content: space-between;
  white-space: nowrap;
}
.limit-quote {
  font-size: 14px;
  font-weight: 550;
}
.limit-quote b {
  font-size: 16px;
  font-weight: 650;
}
.limit-meta,
.limit-topic {
  font-size: 12px;
  color: var(--muted-foreground);
}
.limits em {
  font-style: normal;
  color: var(--board-highlight);
  font-weight: 500;
}
.limit-card .limit-watch {
  position: absolute;
  top: 6px;
  right: 6px;
}
.limit-list .limit-reason {
  max-width: 180px;
  text-align: left;
}
.limit-streak {
  display: none;
}
@media (max-width: 1150px) {
  .limit-wide {
    display: none;
  }
}
@media (max-width: 1120px) {
  .limit-coverage {
    display: none;
  }
}
@media (max-width: 840px) {
  .limits {
    --tier-width: 62px;
    --spacing-board: 8px;
  }
  .limit-tier h2 {
    font-size: 15px;
  }
  .limit-switch [role='tab'] {
    padding-inline: 12px;
  }
  .limit-open {
    padding-inline: 10px;
  }
  .limit-cards {
    grid-template-columns: repeat(auto-fill, minmax(148px, 1fr));
  }
}
@media (max-width: 740px) {
  .limit-toolbar {
    justify-content: space-between;
    row-gap: 10px;
    margin-bottom: 12px;
  }
  .limit-live {
    margin-right: auto;
  }
  .pool-line {
    font-size: 12px;
    column-gap: 12px;
  }
  .limit-status {
    font-size: 12px;
    justify-content: flex-end;
    gap: 2px;
  }
  .limit-extra {
    display: none;
  }
  .limit-streak {
    display: block;
    font-size: 11px;
  }
}
@media (max-width: 550px) {
  .limits {
    --tier-width: 46px;
    --spacing-board: 6px;
  }
  .limit-switch [role='tab'] {
    font-size: 13px;
    padding: 0 clamp(6px, 2.4vw, 12px);
    gap: 4px;
  }
  .limit-cards {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .limit-tier h2 {
    font-size: 13px;
  }
  .limit-tier small {
    font-size: 11px;
  }
  .limit-tier h2 span,
  .limit-open {
    height: 102px;
  }
  .limit-open {
    padding: 8px;
  }
  .limit-open strong,
  .limit-quote b {
    font-size: 14px;
  }
  .limit-quote {
    font-size: 13px;
  }
  .limit-meta,
  .limit-topic {
    font-size: 11px;
  }
  .limit-card .limit-watch {
    right: 2px;
    top: 4px;
  }
}
@media (max-width: 374px) {
  .limit-switch :deep(svg) {
    display: none;
  }
  .limit-tier {
    grid-template-columns: minmax(0, 1fr);
  }
  .limit-tier h2 span {
    height: auto;
    display: flex;
    gap: 6px;
    align-items: baseline;
    padding-left: 4px;
  }
  .limit-tier h2 {
    background: transparent;
    border: none;
  }
}
</style>
