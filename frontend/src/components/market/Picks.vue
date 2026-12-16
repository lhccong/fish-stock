<script setup lang="ts">
import { computed, ref } from 'vue'
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  ChevronRight,
  ChevronLeft,
  Star,
  Filter,
  RotateCw,
  Settings2,
  Info,
  Inbox,
  Check,
  Search,
  Layers3,
} from '@lucide/vue'
import { getCoreRowModel, useVueTable, type ColumnDef } from '@tanstack/vue-table'
import { Table, TableBody, TableRow, TableHead, TableCell, TableHeader } from '@/components/ui/table'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { Button } from '@/components/ui/button'
import { useDesk } from '@/lib/store'
import { useLive } from '@/lib/live'
import LiveToggle from './LiveToggle.vue'
import { type Market, type Stock, pct, price, color, num } from '@/lib/market'
import Spark from './Spark.vue'
const props = defineProps<{ m: Market }>()
const desk = useDesk()
const live = useLive()
const showLive = computed(() => live.active && !desk.selected)
const quotes = computed(() => live.snapshot?.quotes ?? {})
const tabs = computed(() => [
  { id: 'consensus', title: '共振池', enabled: true, count: props.m.consensus },
  ...props.m.strategies,
])
const draft = ref(''),
  venue = ref(''),
  filterOpen = ref(false)
const filterCount = computed(() => Number(!!desk.exchange) + Number(!!desk.query))
function clearFilter() {
  draft.value = ''
  venue.value = ''
  apply()
}
function apply() {
  desk.query = draft.value.trim()
  desk.exchange = venue.value
  desk.page = 1
  filterOpen.value = false
  void desk.list()
}
function order(key: string) {
  if (key === desk.sort && !desk.desc) {
    desk.sort = 'default'
    desk.desc = true
  } else {
    desk.desc = key === desk.sort ? !desk.desc : true
    desk.sort = key
  }
  desk.page = 1
  void desk.list()
}
const columns: ColumnDef<Stock>[] = [
  { id: 'code', header: '股票名称' },
  { id: 'last', header: '最新价', enableSorting: false },
  { id: 'today', header: '今日涨跌幅', enableSorting: false },
  { id: 'close', header: '收盘价' },
  { id: 'pct', header: '涨跌幅' },
  { id: 'trend', header: '20 日走势', enableSorting: false },
  { id: 'q', header: '量比' },
  { id: 'n', header: '命中策略' },
  { id: 'score', header: '综合评分' },
  { id: 'star', header: '自选', enableSorting: false },
]
const table = useVueTable({
  get data() {
    return desk.items
  },
  columns,
  manualPagination: true,
  manualSorting: true,
  getCoreRowModel: getCoreRowModel(),
  getRowId: (r) => r.code,
})
const pages = computed(() => Math.max(1, Math.ceil(desk.total / desk.size)))
function move(n: number) {
  desk.page = n
  void desk.list()
}
function title(id: string) {
  return props.m.strategies.find((s) => s.id === id)?.title
}
function ordered(hits: string[]) {
  return hits.includes(desk.strategy) ? [desk.strategy, ...hits.filter((x) => x !== desk.strategy)] : hits
}
</script>
<template>
  <section class="panel list-panel">
    <div class="list-title">
      <h2>
        {{ desk.watch ? '自选股票' : '策略选股'
        }}<span class="total-label" v-if="desk.watch">{{ desk.codes.length }}</span>
      </h2>
      <div class="list-actions">
        <LiveToggle />
        <Popover
          v-model:open="filterOpen"
          @update:open="
            (open) => {
              if (open) {
                venue = desk.exchange
                draft = desk.query
              }
            }
          "
        >
          <PopoverTrigger class="ghost-action" :class="{ chosen: filterCount }"
            ><Filter />筛选{{ filterCount ? ' · ' + filterCount : '' }}</PopoverTrigger
          >
          <PopoverContent align="end" class="filter-menu">
            <h3>筛选股票</h3>
            <form @submit.prevent="apply">
              <label
                ><Search :size="16" /><input
                  v-model="draft"
                  placeholder="股票名称、代码或首字母"
                  maxlength="40"
              /></label>
              <div class="venues">
                <button
                  type="button"
                  v-for="(v, k) in { '': '全部', SH: '沪市', SZ: '深市' }"
                  :key="k"
                  @click="venue = String(k)"
                  :class="{ chosen: venue === k }"
                >
                  {{ v }}<Check v-if="venue === k" :size="12" />
                </button>
              </div>
              <div class="row-end">
                <Button variant="ghost" type="button" @click="clearFilter">重置</Button
                ><Button type="submit">应用筛选</Button>
              </div>
            </form>
          </PopoverContent>
        </Popover>
        <template v-if="!desk.watch">
          <button class="ghost-action" :disabled="desk.busy" @click="desk.start(m.disabled)">
            <RotateCw />重算
          </button>
          <button class="ghost-action" @click="desk.dialog = 'settings'">
            <Settings2 /><span>策略设置</span>
          </button>
        </template>
      </div>
    </div>
    <Tabs v-if="!desk.watch" :model-value="desk.strategy" @update:model-value="(s) => desk.choose(String(s))">
      <div class="tab-scroll">
        <TabsList class="strategy-tabs" aria-label="选股策略">
          <TabsTrigger v-for="tab in tabs" :key="tab.id" :disabled="!tab.enabled" :value="tab.id">
            <Layers3 v-if="tab.id === 'consensus'" :size="16" />{{ tab.title
            }}<span>{{ tab.enabled ? tab.count : '停' }}</span>
          </TabsTrigger>
        </TabsList>
      </div>
    </Tabs>
    <div class="list-description">
      <Info :size="15" />
      <span v-if="desk.watch"
        >自选保存在本机。{{
          desk.codes.length > desk.total && !filterCount
            ? '当日无记录的自选股不在表中显示。'
            : '点击星标可移出自选。'
        }}</span
      >
      <span v-else>{{ desk.rule?.desc ?? '同一交易日命中至少 2 套策略，按命中数和综合评分排序' }}</span>
      <span v-if="filterCount" class="filter-summary"
        >{{ desk.exchange }} {{ desk.query }}<button @click="clearFilter">清除</button></span
      >
      <small
        >共 <b>{{ num(desk.total) }}</b> 只</small
      >
    </div>
    <div v-if="live.enabled && !desk.selected" class="live-summary">
      {{ live.status
      }}<span v-if="showLive">排序、策略和评分沿用 {{ m.date }} 收盘结果。</span>
    </div>
    <Table class="stocks" :class="{ reading: desk.reading, streaming: showLive }" aria-label="股票候选列表">
      <TableHeader>
        <TableRow v-for="group in table.getHeaderGroups()" :key="group.id">
          <TableHead
            v-for="h in group.headers.filter((h) => showLive || !['last', 'today'].includes(h.id))"
            :key="h.id"
            :class="'col-' + h.id"
            :aria-sort="desk.sort === h.id ? (desk.desc ? 'descending' : 'ascending') : undefined"
          >
            <button
              v-if="h.column.columnDef.enableSorting !== false"
              @click="order(h.id)"
              :class="{ sorted: desk.sort === h.id }"
            >
              {{ showLive && h.id === 'pct' ? '收盘涨跌幅' : h.column.columnDef.header }}
              <component
                :is="desk.sort !== h.id ? ArrowUpDown : desk.desc ? ArrowDown : ArrowUp"
                :size="12"
              />
            </button>
            <span v-else>{{ h.column.columnDef.header }}</span>
          </TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        <TableRow
          v-for="{ original: r } in table.getRowModel().rows"
          :key="r.code"
          @click="desk.open(r.code)"
        >
          <TableCell class="col-code">
            <button class="identity" @click.stop="desk.open(r.code)">
              <strong>{{ r.name }}</strong>
              <small
                ><span :class="r.code.slice(-2)">{{ r.code.slice(-2) === 'SH' ? '沪' : '深' }}</span
                >{{ r.code.slice(0, 6) }}</small
              >
            </button>
          </TableCell>
          <template v-if="showLive">
            <TableCell class="col-last" :class="color(quotes[r.code]?.pct)">
              {{ price(quotes[r.code]?.close) }}
              <small v-if="quotes[r.code]">{{ quotes[r.code].time.slice(11, 19) }}</small>
            </TableCell>
            <TableCell class="col-today" :class="color(quotes[r.code]?.pct)">
              {{ pct(quotes[r.code]?.pct) }}
              <small v-if="quotes[r.code]?.delayed">延迟</small>
              <small v-else-if="!quotes[r.code]" :title="live.snapshot?.missing[r.code]">暂无报价</small>
            </TableCell>
          </template>
          <TableCell class="col-close">{{ price(r.close) }}</TableCell>
          <TableCell class="col-pct" :class="color(r.pct)">{{ r.trading ? pct(r.pct) : '停牌' }}</TableCell>
          <TableCell class="col-trend"
            ><Spark :class="color(r.trend.at(-1)! - r.trend[0])" :values="r.trend" mini
          /></TableCell>
          <TableCell class="col-q">{{ price(r.q) }}</TableCell>
          <TableCell class="col-n">
            <div class="badges" :title="r.hits.map(title).join(' · ')">
              <span v-for="key in ordered(r.hits).slice(0, 2)" :key="key" class="badge" :class="key">{{
                title(key)
              }}</span>
              <span class="badge more" v-if="r.n > 2">+{{ r.n - 2 }}</span>
              <span v-else-if="!r.n" class="muted">{{ r.eligible ? '未命中' : '未入池' }}</span>
            </div>
          </TableCell>
          <TableCell class="col-score"
            ><div class="score">
              <div v-if="r.score != null"><i :style="{ width: r.score + '%' }" /></div>
              {{ price(r.score, 1) }}
            </div></TableCell
          >
          <TableCell class="col-star">
            <button
              class="star"
              :aria-label="(desk.codes.includes(r.code) ? '移出自选 ' : '加入自选 ') + r.name"
              :aria-pressed="desk.codes.includes(r.code)"
              @click.stop="desk.star(r.code)"
            >
              <Star :size="17" />
            </button>
          </TableCell>
        </TableRow>
      </TableBody>
    </Table>
    <div v-if="!desk.items.length" class="empty">
      <Inbox :size="32" />
      <span v-if="desk.reading">读取中…</span>
      <template v-else-if="desk.watch && !desk.codes.length"
        ><p>还没有自选股，点击股票右侧的星标即可加入。</p>
        <Button @click="desk.go('center')">去选股</Button></template
      >
      <span v-else>{{ filterCount ? '当前筛选下没有股票' : '当日没有匹配的股票' }}</span>
    </div>
    <div v-if="desk.total" class="page-line">
      <span>共 {{ num(desk.total) }} 只</span>
      <div>
        <button :disabled="desk.page <= 1" aria-label="上一页" @click="move(desk.page - 1)">
          <ChevronLeft :size="16" />
        </button>
        <span>{{ desk.page }} / {{ pages }}</span>
        <button :disabled="desk.page >= pages" aria-label="下一页" @click="move(desk.page + 1)">
          <ChevronRight :size="16" />
        </button>
      </div>
    </div>
  </section>
</template>
<style>
.live-summary {
  padding: 0 20px 12px;
  font-size: 12px;
  color: var(--accent);
  line-height: 1.8;
}
.live-summary span {
  color: var(--muted-foreground);
  display: block;
}
.stocks.streaming th:is(.col-last, .col-today) {
  color: var(--accent);
}
.stocks.streaming td:is(.col-last, .col-today) {
  font-weight: 600;
}
.stocks.streaming :is(.col-last, .col-today) small {
  font-size: 11px;
}
.col-last small,
.col-today small {
  display: block;
}
@media (max-width: 1240px) {
  .stocks.streaming :is(.col-close, .col-pct) {
    display: none;
  }
}
@media (max-width: 520px) {
  .list-title,
  .list-actions {
    flex-wrap: wrap;
    row-gap: 8px;
  }
  .list-actions .ghost-action {
    padding-inline: 6px;
  }
  .live-summary {
    padding: 0 12px 8px;
    font-size: 11px;
  }
}
</style>
