<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { ChevronRight, CircleHelp, LoaderCircle, RefreshCw, Radio, Sunrise, ListChecks } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import LimitWatch from '@/components/market/LimitWatch.vue'
import { color, money, pct, price, type Market } from '@/lib/market'
import { useDesk } from '@/lib/store'
import { evaluate, type Review, type Result } from './screen'
import { useMorning } from './useMorning'
import ReviewSheet from './ReviewSheet.vue'
import './preopen.css'

const { market } = defineProps<{ market: Market }>()
const desk = useDesk()
const { data, error, loading, automatic, seconds, canSample, refresh } = useMorning(market.run_id)
const tab = ref('预筛')
const boardId = ref('')
const selected = ref('')
const search = ref('')
const help = ref(false)
const showRank = ref(false)
const sortBy = ref<'change' | 'flow'>('change')
const page = ref(1)
const pageSize = 12
const board = computed(() => data.value?.ranks?.boards.find((b) => b.id === group.value?.id))
const group = computed(() => data.value?.groups.find((g) => g.id === boardId.value) ?? data.value?.groups[0])
const ranking = computed(() =>
  data.value?.ranks?.boards
    .slice()
    .sort(
      (a, b) =>
        a[sortBy.value === 'flow' ? 'flow_rank' : 'change_rank'] -
        b[sortBy.value === 'flow' ? 'flow_rank' : 'change_rank'],
    )
    .slice(0, sortBy.value === 'flow' ? 8 : 10),
)
const saved = reactive<{ catalysts: Record<string, string>; notes: Record<string, Review> }>({
  catalysts: {},
  notes: {},
})
const storageKey = 'xingpan-preopen-v1-' + desk.today + '-' + market.run_id
try {
  const value = JSON.parse(localStorage.getItem(storageKey) || 'null')
  if (value?.catalysts && value?.notes) Object.assign(saved, value)
} catch {
  desk.notify('未能恢复本地核对记录')
}
watch(saved, () => {
  try {
    localStorage.setItem(storageKey, JSON.stringify(saved))
  } catch {
    desk.notify('核对记录仅在本次页面保留')
  }
})
const catalyst = computed({
  get: () => saved.catalysts[group.value?.id ?? ''] ?? '',
  set: (v: string) => {
    if (group.value) saved.catalysts[group.value.id] = v
  },
})
const key = (code: string) => group.value?.id + '-' + code
const statusRank: Record<string, number> = { 已通过: 0, 待核对: 1, 待竞价: 2, 未通过: 3 }
function compare(a: Result, b: Result) {
  return (
    statusRank[a.stage] - statusRank[b.stage] ||
    a.failed.length - b.failed.length ||
    b.score - a.score ||
    b.s.height - a.s.height ||
    (b.s.quote?.amount ?? 0) - (a.s.quote?.amount ?? 0) ||
    a.s.code.localeCompare(b.s.code)
  )
}
const results = computed(() => {
  const g = group.value
  return g ? g.items.map((s) => evaluate(s, g, catalyst.value, saved.notes[key(s.code)])).sort(compare) : []
})
const focus = computed(() => results.value.find((r) => r.s.code === selected.value))
function review(code: string) {
  saved.notes[key(code)] ??= {}
  selected.value = code
}
const screens = computed<Record<string, Result[]>>(() => ({
  预筛: results.value.filter((r) => r.dailyPass),
  已通过: results.value.filter((r) => r.stage === '已通过'),
  待核对: results.value.filter((r) => r.stage === '待核对' || r.stage === '待竞价'),
  全部: results.value,
}))
const filtered = computed(() =>
  screens.value[tab.value].filter((r) =>
    (r.s.name + r.s.code).toUpperCase().includes(search.value.trim().toUpperCase()),
  ),
)
const pages = computed(() => Math.max(1, Math.ceil(filtered.value.length / pageSize)))
const rows = computed(() => filtered.value.slice((page.value - 1) * pageSize, page.value * pageSize))
watch(pages, (n) => (page.value = Math.min(n, page.value)))
watch([tab, search], () => (page.value = 1))
watch(
  () => group.value?.id,
  () => {
    selected.value = ''
    tab.value = '预筛'
    search.value = ''
    page.value = 1
  },
)
const time = (s?: string | null) => s?.slice(11, 19) ?? '—'
const busy = computed(() => !!loading.value || desk.busy)
const stage = computed(() =>
  seconds.value < 33600
    ? '等待竞价'
    : seconds.value < 33900
      ? '集合竞价'
      : seconds.value < 34200
        ? '竞价确认'
        : '今日回看',
)
const hints = {
  unknown: '交易日尚未核验。获取主线时会先核对今天及上一交易日。',
  stale: '本地收盘数据与上一交易日不符，请先更新数据。',
  holiday: '今天休市，不采集竞价行情。',
  missing: '尚未获取概念榜。获取后会按近 3 日涨幅和近 5 日主力净额取交集。',
  ready: '两榜没有同时满足条件的概念，今天暂无主线候选。',
}
</script>
<template>
  <section class="morning" aria-label="今日盘前选股">
    <div class="morning-tools">
      <div>
        <Sunrise :size="19" /><strong>{{ stage }}</strong
        ><span>沪深 A 股 · 基准 {{ market.date }} 收盘</span>
      </div>
      <div>
        <button class="ghost-action" :aria-expanded="help" @click="help = !help"><CircleHelp />公式</button>
        <button
          class="ghost-action"
          :disabled="busy || ['holiday', 'stale'].includes(data?.status || '')"
          @click="refresh('sectors')"
        >
          <RefreshCw :class="{ 'animate-spin': loading === 'sectors' }" />{{
            data?.ranks ? '更新主线' : '获取主线'
          }}
        </button>
        <button
          v-if="seconds < 34200 && group"
          class="ghost-action"
          :aria-pressed="automatic"
          @click="automatic = !automatic"
        >
          <Radio />自动采集
        </button>
        <Button v-if="group && seconds < 34200" :disabled="busy || !canSample" @click="refresh('auction')">
          <LoaderCircle v-if="loading === 'auction'" class="animate-spin" />{{
            seconds < 33900 ? '观察买盘' : data?.auction_at ? '更新竞价' : '获取竞价'
          }}
        </Button>
      </div>
    </div>
    <div v-if="help" class="morning-help panel">
      <h3>筛选公式 · preopen-v1</h3>
      <p>
        按自在量化的开盘啦概念排名。3 日涨幅按每日涨幅复合，5 日主力净额求和。取涨幅前 10 与净流入前 8
        的交集，再要求昨日最高至少 2 连板、首板至少 2 只，并人工确认隔夜催化。仅统计昨日有效沪深非 ST
        成分，排名可能与同花顺不同。
      </p>
      <p>
        昨日 1 或 2 连板看晋级，高开 2%–5%、量比 &gt;3、昨日换手 3%–8%。昨日未封板看首板启动，高开
        1.5%–4%、量比 &gt;2、昨日换手 2%–6%。两类均要求竞价量 ≥ 昨量 5%、成交额 ≥5000 万元、五档委比 &gt;60%。
      </p>
      <p>
        昨收高于上行 MA20，MA5 高于 MA10，排除连续 3 天各跌至少 3%。均线以昨收锚定连续价格。近 3
        日个股资金、大单承接须人工核对。加分项每项 1 分，只用于同状态排序。点击“核对”查看每项数值与阈值。
      </p>
      <p>
        09:20–09:25 不接受撤单，观察未匹配买量变化，不能据此判断撤单或资金身份。09:25 至 09:30
        读取腾讯证券竞价快照，开盘后只回看本地记录。量比缺失时，已有连续五日竞价量则用今日竞价量除以前五日竞价均量，否则需人工核对。人工核对仅保存在本浏览器，未核实的条件不计通过。仅供研究，不进入收盘评分或模拟交易。
      </p>
    </div>
    <div v-if="error" role="alert" class="notice error">
      {{ error }}<span v-if="data?.ranks"> · 保留原快照</span
      ><button class="ml-auto" @click="refresh()">重新读取</button>
    </div>
    <div v-if="loading === 'sectors'" class="notice" role="status">
      正在串行核对日历、五日概念行情和交集成分…
    </div>
    <div v-for="w in data?.warnings" :key="w" class="morning-issue">{{ w }}</div>
    <div v-if="!data && loading" class="empty panel">加载本地盘前数据…</div>
    <template v-if="data">
      <div v-if="group && seconds >= 34200 && !data.auction_at" class="notice">
        今天未采集 09:25 快照，仅展示收盘预筛。下次请在 09:20 前开启自动采集并保持页面可见。
      </div>
      <div v-if="!group" class="morning-empty panel">
        <Sunrise :size="32" />
        <h2>
          {{
            data.status === 'holiday'
              ? '今日休市'
              : data.status === 'ready'
                ? '双榜交集为空'
                : '09:20 · 确定主线'
          }}
        </h2>
        <p>{{ hints[data.status] }}</p>
        <small v-if="['unknown', 'missing'].includes(data.status)"
          >09:25 后按最终竞价量价筛选，未采集时不会用盘中成交量替代。</small
        >
      </div>
      <div class="morning-body" :class="{ 'ranks-only': !group }" v-if="data.ranks">
        <div class="morning-side">
          <div class="morning-main panel" v-if="board && group">
            <div class="spread">
              <h3>主线候选</h3>
              <small>双榜交集 {{ data.groups.length }}</small>
            </div>
            <div v-if="data.groups.length > 1" class="morning-boards">
              <button
                v-for="b in data.ranks.boards.filter((x) => x.both)"
                :key="b.id"
                :aria-pressed="group.id === b.id"
                @click="boardId = b.id"
              >
                {{ b.name }}
              </button>
            </div>
            <h2>{{ board.name }}</h2>
            <div class="morning-ranks">
              <div>
                <small>3 日涨幅 · 第 {{ board.change_rank }}</small
                ><b :class="color(board.change)">{{ pct(board.change) }}</b>
              </div>
              <div>
                <small>5 日净额 · 第 {{ board.flow_rank }}</small
                ><b :class="color(board.flow)">{{ money(board.flow) }}</b>
              </div>
            </div>
            <div class="morning-ladder">
              <b>{{ group.height }} 连板</b><span>首板 {{ group.first }} 只</span
              ><span :class="group.ladder ? 'positive' : 'rise'">{{
                group.ladder ? '梯队完整' : '梯队不足'
              }}</span>
            </div>
            <label
              >隔夜催化<select v-model="catalyst">
                <option value="">待核对</option>
                <option v-for="x in ['政策利好', '行业利好', '产业订单', '涨价题材', '无催化']" :key="x">
                  {{ x }}
                </option>
              </select></label
            >
          </div>
          <div class="panel morning-ranklist" :class="{ expanded: showRank || !group }">
            <div class="spread">
              <h3>概念双榜</h3>
              <small>{{ data.ranks.valid }} / {{ data.ranks.total }} 个</small>
              <button v-if="group" @click="showRank = !showRank">{{ showRank ? '收起' : '展开' }}</button>
            </div>
            <div class="morning-rankinner">
              <Tabs v-model="sortBy"
                ><TabsList
                  ><TabsTrigger value="change">3 日涨幅</TabsTrigger
                  ><TabsTrigger value="flow">5 日主力净额</TabsTrigger></TabsList
                ></Tabs
              >
              <div v-for="b in ranking" :key="b.id" :class="{ overlap: b.both }">
                <small>{{ sortBy === 'flow' ? b.flow_rank : b.change_rank }}</small>
                <span>{{ b.name }}</span>
                <b :class="color(b[sortBy])">{{ sortBy === 'flow' ? money(b.flow) : pct(b.change) }}</b>
              </div>
            </div>
            <small>{{ data.ranks.source }} · {{ time(data.ranks.as_of) }}</small>
          </div>
        </div>
        <div v-if="group" class="morning-stock panel">
          <div class="morning-stats">
            <div>
              <small>有效成分 / 原始</small
              ><strong
                >{{ group.items.length }} <i>/ {{ group.total }}</i></strong
              >
            </div>
            <div>
              <small>昨日预筛</small><strong>{{ screens['预筛'].length }}</strong>
            </div>
            <div>
              <small>竞价覆盖</small
              ><strong
                >{{ data.auction_at ? group.priced : '—' }} <i>/ {{ group.items.length }}</i></strong
              >
            </div>
            <div>
              <small>全部通过</small
              ><strong>{{ data.auction_at && group.priced ? screens['已通过'].length : '—' }}</strong>
            </div>
          </div>
          <div class="morning-time">
            <span
              >{{ automatic ? (seconds < 33600 ? '已预约 09:20 · ' : '自动采集中 · ') : ''
              }}{{
                data.auction_at
                  ? '腾讯竞价 · 采集于 ' + time(data.auction_at)
                  : seconds < 33900
                    ? '09:25 后确认竞价量价'
                    : '尚未采集最终竞价'
              }}</span
            >
            <span>{{
              data.last_observed
                ? '买盘 ' + time(data.last_observed) + ' · ' + group.observed + ' 只'
                : seconds >= 33900
                  ? '未观测盘前买盘'
                  : '09:20 起可自动观察买盘'
            }}</span>
          </div>
          <div v-if="!data.auction_at && seconds < 34200" class="morning-issue">
            保持页面可见。09:20 起由自在量化采样，09:25 后由腾讯证券确认。{{
              automatic ? '离开本页将停止自动采集。' : '可开启自动采集或手动获取。'
            }}
          </div>
          <div class="morning-filters">
            <Tabs v-model="tab"
              ><TabsList aria-label="筛选结果"
                ><TabsTrigger v-for="(list, label) in screens" :value="String(label)" :key="label"
                  >{{ label }} {{ list.length }}</TabsTrigger
                ></TabsList
              ></Tabs
            >
            <input v-model="search" type="search" placeholder="代码 / 名称" aria-label="搜索板块成员" />
          </div>
          <Table v-if="rows.length">
            <TableHeader
              ><TableRow>
                <TableHead>股票</TableHead><TableHead class="m-mid">类型</TableHead
                ><TableHead>竞价涨幅</TableHead> <TableHead class="m-wide">量比</TableHead
                ><TableHead class="m-mid">占昨量</TableHead> <TableHead class="m-mid">竞价额</TableHead
                ><TableHead class="m-wide">委比</TableHead> <TableHead class="m-mid">加分</TableHead
                ><TableHead>核对</TableHead>
              </TableRow></TableHeader
            >
            <TableBody>
              <TableRow v-for="r in rows" :key="r.s.code" @click="review(r.s.code)">
                <TableCell
                  ><div class="morning-name">
                    <LimitWatch :stock="r.s" /><button
                      @click.stop="desk.open(r.s.code)"
                      :title="'查看行情 ' + r.s.name"
                    >
                      {{ r.s.name }}<small>{{ r.s.code }}</small>
                    </button>
                  </div></TableCell
                >
                <TableCell class="m-mid">{{
                  r.s.height > 2 ? '高位板' : r.leader ? r.s.height + '进' + (r.s.height + 1) : '首板'
                }}</TableCell>
                <TableCell :class="color(r.gap)">{{ pct(r.gap) }}</TableCell><TableCell class="m-wide">{{
                  price(r.ratio)
                }}</TableCell>
                <TableCell class="m-mid">{{ pct(r.share, 1, false) }}</TableCell><TableCell class="m-mid">{{
                  money(r.s.quote?.amount ?? null)
                }}</TableCell>
                <TableCell class="m-wide">{{ pct(r.imbalance, 1) }}</TableCell><TableCell class="m-mid"
                  >{{ r.score }} / 4</TableCell
                >
                <TableCell
                  ><button
                    class="morning-check"
                    :aria-label="'核对 ' + r.s.name"
                    :data-status="r.stage"
                    @click.stop="review(r.s.code)"
                  >
                    {{ r.stage }}<ChevronRight :size="14" /><small v-if="r.failed.length">{{
                      r.failed[0][0]
                    }}</small>
                  </button></TableCell
                >
              </TableRow>
            </TableBody>
          </Table>
          <div class="empty" v-else>
            <ListChecks :size="23" />{{
              search
                ? '未找到匹配股票'
                : tab === '已通过' && !data.auction_at
                  ? '等待 09:25 最终竞价'
                  : '当前筛选没有符合条件的股票'
            }}
          </div>
          <div class="morning-page">
            <small>共 {{ filtered.length }} 只 · 点名称看行情，点行核对</small>
            <button :disabled="page === 1" @click="page--">上一页</button>{{ page }} / {{ pages
            }}<button :disabled="page >= pages" @click="page++">下一页</button>
          </div>
        </div>
        <ReviewSheet
          v-if="focus && group && board"
          :result="focus"
          :note="saved.notes[key(selected)]"
          :group="group"
          :board="board"
          :data="data"
          @close="selected = ''"
        />
      </div>
    </template>
  </section>
</template>
