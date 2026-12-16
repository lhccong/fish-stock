<script setup lang="ts">
import { ref, computed, watch, onMounted, onUnmounted, defineAsyncComponent } from 'vue'
import { parseDate } from '@internationalized/date'
import {
  ChartNoAxesCombined,
  LayoutGrid,
  Layers3,
  BookOpenText,
  Star,
  Settings2,
  Database,
  RefreshCw,
  Search,
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  CloudDownload,
  X,
  PanelLeft,
  LoaderCircle,
  UserRoundSearch,
  History,
  WalletCards,
  Flame,
  Trophy,
  ArrowUpDown,
  Sunrise,
  Clock3,
} from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { Calendar } from '@/components/ui/calendar'
import { useDesk } from '@/lib/store'
import { titles, type Page } from '@/lib/market'
import Dashboard from '@/components/market/Dashboard.vue'
import Picks from '@/components/market/Picks.vue'
import Panels from '@/components/market/Panels.vue'
import StockSheet from '@/components/market/StockSheet.vue'
import Review from '@/components/market/Review.vue'

const store = useDesk()
const Mentor = defineAsyncComponent(() => import('@/components/mentor/Mentor.vue'))
const LimitBoard = defineAsyncComponent(() => import('@/components/market/LimitBoard.vue'))
const Preopen = defineAsyncComponent(() => import('@/components/preopen/Preopen.vue'))
const morningBase = computed(() => store.dates.filter((day) => day < store.today).at(-1))
watch(
  () => [store.view, store.day, morningBase.value, store.booting],
  () => {
    if (store.view === 'preopen' && !store.booting && morningBase.value && store.day !== morningBase.value)
      void store.load(morningBase.value)
  },
)
const TailBoard = defineAsyncComponent(() => import('@/components/market/TailBoard.vue'))
const Lab = defineAsyncComponent(() => import('@/components/lab/Lab.vue'))
const minimized = ref(false)
const calendar = ref(false)
const beforeClose = computed(() => !!store.pendingDay && store.todayStatus === 'before_close')
const todayLabel = computed(
  () =>
    ({
      published: '已发布',
      before_close: '尚未收盘',
      pending: '待更新',
      unknown: '点击今天核验交易日',
      holiday: '休市',
    })[store.todayStatus],
)
watch(calendar, (open) => {
  if (open) void store.refreshCalendar()
})
function selectDay(day?: string) {
  calendar.value = false
  if (day) void store.chooseDay(day)
}
const navigation: [Page, typeof LayoutGrid][] = [
  ['overview', LayoutGrid],
  ['center', Layers3],
  ['preopen', Sunrise],
  ['tail', Clock3],
  ['mentor', UserRoundSearch],
  ['limits', ArrowUpDown],
  ['themes', Flame],
  ['dragon', Trophy],
  ['backtest', History],
  ['paper', WalletCards],
  ['review', BookOpenText],
  ['watch', Star],
]
function keys(e: KeyboardEvent) {
  if (
    e.key === '/' &&
    !(e.target as HTMLElement)?.matches('input,textarea') &&
    store.market &&
    !store.selected &&
    !store.dialog
  ) {
    e.preventDefault()
    store.dialog = 'search'
  }
}
onMounted(() => {
  const initial = location.hash.slice(1) as Page
  if (Object.hasOwn(titles, initial)) store.view = initial
  void store.boot()
  document.addEventListener('keydown', keys)
})
onUnmounted(() => document.removeEventListener('keydown', keys))
</script>

<template>
  <div class="shell" :class="{ compact: minimized }">
    <aside class="rail">
      <div class="brand"><img src="/mark.svg" alt="" width="35" height="35" /><strong>星盘研选</strong></div>
      <nav aria-label="主导航">
        <small>研究工作台</small>
        <button
          v-for="[key, icon] in navigation"
          :key="key"
          :title="titles[key]"
          :data-lab="['tail', 'limits', 'backtest', 'paper', 'dragon', 'themes'].includes(key)"
          :class="{ active: store.view === key }"
          @click="store.go(key)"
        >
          <component :is="icon" /><span>{{ titles[key] }}</span>
          <b v-if="key === 'watch' && store.codes.length">{{ store.codes.length }}</b>
        </button>
        <div class="tools">
          <small>管理</small>
          <button title="策略管理" :disabled="!store.market" @click="store.dialog = 'settings'">
            <Settings2 /><span>策略管理</span>
          </button>
          <button title="数据中心" @click="store.dialog = 'source'"><Database /><span>数据中心</span></button>
        </div>
      </nav>
      <div class="rail-bottom">
        <button class="source-link" title="查看数据源" @click="store.dialog = 'source'">
          <div>
            <i class="dot" :class="{ pending: store.busy || !store.market }" /><span>{{
              store.busy ? '正在同步' : store.market ? '本地数据就绪' : '等待同步'
            }}</span>
          </div>
          <small>BaoStock <span>·</span> 沪深 A 股</small>
        </button>
        <div class="rail-foot">
          <span>仅供研究使用</span
          ><button aria-label="切换侧栏" @click="minimized = !minimized"><PanelLeft :size="16" /></button>
        </div>
      </div>
    </aside>
    <div class="work">
      <header class="topbar">
        <div class="heading">
          <img class="mobile-logo" src="/mark.svg" width="30" alt="" />
          <h1>{{ titles[store.view] }}</h1>
        </div>
        <div v-if="store.view === 'preopen'" class="day-switch px-3">
          <span class="date-button"><CalendarDays />今日 {{ store.today }}</span>
          <small>上海时间</small>
        </div>
        <div v-else-if="store.day" class="day-switch">
          <button
            aria-label="上一交易日"
            :disabled="store.current <= 0"
            @click="selectDay(store.selectableDays[store.current - 1])"
          >
            <ChevronLeft />
          </button>
          <Popover v-model:open="calendar">
            <PopoverTrigger class="date-button"
              ><CalendarDays /><span v-if="['limits', 'tail'].includes(store.view) && store.market"
                >收盘日</span
              >{{ store.day }}
              <span>{{
                '日一二三四五六'[new Date(store.day + 'T12:00:00').getDay()].replace(/^/, '周')
              }}</span></PopoverTrigger
            >
            <PopoverContent class="w-auto p-1" align="start">
              <Calendar
                locale="zh-CN"
                :week-starts-on="1"
                calendar-label="交易日"
                :default-placeholder="parseDate(store.day)"
                :min-value="parseDate(store.selectableDays[0])"
                :max-value="parseDate(store.selectableDays.at(-1)!)"
                :model-value="parseDate(store.day)"
                :is-date-disabled="(d) => !store.selectableDays.includes(d.toString())"
                @update:model-value="(v) => selectDay(v?.toString())"
              />
              <div class="calendar-foot">
                <button
                  :disabled="store.todayStatus === 'holiday' || store.checkingDay"
                  @click="selectDay(store.today)"
                >
                  今天 · {{ store.today.slice(5) }}
                </button>
                <span>{{ todayLabel }}</span>
              </div>
            </PopoverContent>
          </Popover>
          <button
            aria-label="下一交易日"
            :disabled="store.current >= store.selectableDays.length - 1"
            @click="selectDay(store.selectableDays[store.current + 1])"
          >
            <ChevronRight />
          </button>
          <button
            class="today-button"
            :aria-pressed="store.day === store.today"
            :disabled="store.todayStatus === 'holiday' || store.checkingDay"
            :title="store.today + ' · ' + todayLabel"
            @click="selectDay(store.today)"
          >
            <LoaderCircle v-if="store.checkingDay" class="animate-spin" />
            <template v-else>{{ store.todayStatus === 'holiday' ? '休市' : '今天' }}</template>
          </button>
        </div>
        <div class="top-actions">
          <button
            class="search-trigger"
            aria-label="搜索股票"
            :disabled="!store.market"
            @click="store.dialog = 'search'"
          >
            <Search /><span>名称 / 代码 / 首字母</span><kbd>/</kbd>
          </button>
          <button class="mobile-source icon-button" aria-label="数据中心" @click="store.dialog = 'source'">
            <Database />
          </button>
          <Button class="primary-action" :disabled="store.busy || beforeClose" @click="store.start()"
            ><RefreshCw :class="{ 'animate-spin': store.busy }" />{{
              store.busy ? '更新中' : '更新数据'
            }}</Button
          >
        </div>
      </header>
      <main>
        <div class="notice" v-if="store.checkingDay" role="status">正在核对今天的交易日历…</div>
        <div class="notice" v-if="store.busy" role="status">
          <LoaderCircle class="animate-spin" :size="16" />{{ store.progress
          }}<span v-if="store.market">当前展示 {{ store.market.date }} 收盘结果</span>
        </div>
        <div class="notice error" v-if="store.error" role="alert">
          {{ store.error
          }}<button class="ml-auto" aria-label="关闭提示" @click="store.error = ''"><X :size="16" /></button>
        </div>
        <div
          v-if="store.view === 'preopen' && store.dates.length && (!morningBase || store.day !== morningBase)"
          class="notice"
          role="status"
        >
          {{ morningBase ? '正在切换到上一收盘日…' : '缺少前一交易日的收盘结果，请更新数据。' }}
        </div>
        <template v-else-if="store.market">
          <div v-for="w in store.market.warnings" class="notice" :key="w">{{ w }}</div>
          <Dashboard v-if="store.view === 'center' || store.view === 'overview'" :m="store.market" />
          <Picks v-if="store.view === 'center' || store.watch" :m="store.market" />
          <Mentor v-else-if="store.view === 'mentor'" :key="store.market.run_id" :market="store.market" />
          <Preopen
            v-else-if="store.view === 'preopen'"
            :key="store.today + store.market.run_id"
            :market="store.market"
          />
          <LimitBoard v-else-if="store.view === 'limits'" :market="store.market" />
          <TailBoard v-else-if="store.view === 'tail'" :key="store.market.run_id" :market="store.market" />
          <Lab
            v-else-if="['backtest', 'paper', 'dragon', 'themes'].includes(store.view)"
            :market="store.market"
          />
          <Review v-else :m="store.market" />
          <footer>
            <span>BaoStock · 沪深 A 股日线 · 仅供研究</span
            ><span>日线采集于 {{ store.market.as_of.slice(0, 16).replace('T', ' ') }} · 历史重建</span>
          </footer>
        </template>
        <section v-else-if="store.pendingDay" class="pending-close panel" role="status">
          <CalendarDays :size="32" />
          <div>
            <small>沪深 A 股 · {{ store.pendingDay }}</small>
            <h2>{{ beforeClose ? '今天尚未收盘' : '今天的收盘结果尚未发布' }}</h2>
            <p v-if="beforeClose">上海时间 15:00 后可更新数据。盘中行情可在最近收盘日查看。</p>
            <p v-else>更新并核验当日行情后，即可查看{{ titles[store.view] }}。</p>
          </div>
          <div class="pending-actions">
            <Button v-if="!beforeClose" :disabled="store.busy" @click="store.start()">
              <RefreshCw :class="{ 'animate-spin': store.busy }" />{{
                store.busy ? '更新中' : '更新今天的数据'
              }}
            </Button>
            <Button variant="secondary" @click="store.load()">查看 {{ store.dates.at(-1) }} 收盘结果</Button>
          </div>
        </section>
        <div v-else-if="store.booting" class="welcome">
          <LoaderCircle class="animate-spin" :size="30" />加载收盘结果…
        </div>
        <div v-else class="welcome panel">
          <ChartNoAxesCombined :size="52" />
          <h2>建立本地研究池</h2>
          <p>
            首次使用将从 BaoStock 免费获取最近 90 个交易日的沪深行情。<br />数据按日保存，中断后可继续，完成后即可离线查看。
          </p>
          <Button :disabled="store.busy" @click="store.start()"
            ><CloudDownload />{{ store.busy ? '正在采集行情' : '同步收盘数据' }}</Button
          >
          <button v-if="store.error" @click="store.boot()">重新连接本地服务</button>
        </div>
      </main>
    </div>
    <Panels />
    <StockSheet />
    <Transition
      ><div v-if="store.toast" class="toast" role="status">{{ store.toast }}</div></Transition
    >
  </div>
</template>
