import { computed, onUnmounted, ref, shallowRef, watch } from 'vue'
import { useDocumentVisibility, useIntervalFn } from '@vueuse/core'
import { readLiveJob, session, type LiveJob } from '@/lib/live'
import { useDesk } from '@/lib/store'

export type TailStock = {
  code: string
  name: string
  time: string
  close: number
  pct: number
  turn: number
  market_cap: number
  volume_ratio: number
  volumes: number[]
  previous_ma: number[]
  ma: number[]
  last_closes: number[]
  minute: string
  stock_pct: number
  index_pct: number
  wins: number
}

type TailResult = LiveJob & {
  started_at: string
  sample: number
  processed: number
  pending: number
  missing_count: number
  cursor: string | null
  excluded: Record<string, number>
  items: TailStock[]
}

export function tailClock(now: number) {
  const local = new Date(now + 8 * 3600000).toISOString()
  const time = local.slice(11, 19)
  const phase = time < '14:30' ? 'before' : time >= '15:00' ? 'closed' : 'open'
  return { time, day: local.slice(0, 10), phase }
}

export function outcome(data: Pick<TailResult, 'items' | 'coverage' | 'missing_count'>) {
  if (data.items.length) return ''
  if (!data.coverage.expected) return '没有股票通过日线初筛'
  if (data.missing_count) return '已核实范围内未命中，部分行情缺失'
  return '本轮没有股票满足全部条件'
}

// Retain a completed snapshot across navigation, never across dates or versions.
const last = shallowRef<TailResult>()

export function useTail(runId: string) {
  const desk = useDesk()
  const visibility = useDocumentVisibility()
  const now = ref(Date.now())
  useIntervalFn(() => {
    now.value = Date.now()
  }, 1000)
  const stamp = computed(() => now.value + desk.serverOffset)
  const clock = computed(() => tailClock(stamp.value))
  const historical = computed(() => desk.market?.date !== desk.dates.at(-1))
  const phase = computed(() => {
    if (historical.value) return 'history'
    if (desk.today !== clock.value.day) return 'changed'
    if (desk.todayStatus === 'holiday') return 'holiday'
    if (desk.todayStatus === 'published') return 'closed'
    return clock.value.phase
  })
  const ready = computed(
    () =>
      phase.value === 'open' &&
      visibility.value === 'visible' &&
      !desk.busy &&
      !desk.selected &&
      !desk.dialog,
  )
  const result = computed(() =>
    !historical.value && last.value?.trade_date === clock.value.day && last.value.run_id === runId
      ? last.value
      : undefined,
  )
  const running = ref(false)
  const progress = shallowRef<TailResult>()
  const message = ref('')
  let request: AbortController | undefined
  let timer = 0
  function stop() {
    if (!running.value) return
    request?.abort()
    clearTimeout(timer)
    running.value = false
    progress.value = undefined
    message.value = '本轮筛选已停止'
  }
  watch(ready, (ok) => {
    if (!ok) stop()
  })
  onUnmounted(stop)

  function start() {
    if (running.value || !ready.value) return
    running.value = true
    message.value = ''
    progress.value = undefined
    const controller = new AbortController()
    request = controller
    async function step(cursor?: string) {
      if (controller.signal.aborted || !ready.value) return
      try {
        const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(55000)])
        const body = { run_id: runId, cursor }
        const data = await readLiveJob<TailResult>('/market/tail', body, signal)
        if (controller.signal.aborted || !ready.value) return
        if (data.trade_date !== clock.value.day || data.trade_date !== data.as_of.slice(0, 10))
          throw new Error('行情日期不一致，请重新筛选')
        if (data.status === 'busy' && data.retry_after <= 3) {
          timer = window.setTimeout(() => step(cursor), data.retry_after * 1000)
          return
        }
        if (data.status !== 'open') {
          if (data.status === 'holiday') void desk.refreshCalendar()
          if (data.status === 'busy') throw new Error('采集暂不可用，' + data.retry_after + ' 秒后可重试')
          throw new Error(data.warnings.join(' · ') || session[data.status])
        }
        if (!cursor && desk.todayStatus === 'unknown') void desk.refreshCalendar()
        if (data.previous_date !== desk.market?.date) throw new Error('收盘基准已变更，请重新加载')
        if (data.cursor) {
          progress.value = data
          timer = window.setTimeout(() => step(data.cursor!), data.retry_after * 1000)
          return
        }
        last.value = data
        running.value = false
      } catch (error) {
        if (controller.signal.aborted) return
        message.value = error instanceof Error ? error.message : '筛选失败，请稍后重试'
        running.value = false
      }
    }
    void step()
  }
  return { start, stop, ready, phase, clock, stamp, message, running, progress, result }
}
