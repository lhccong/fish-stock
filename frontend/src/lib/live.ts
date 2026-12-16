import { useDocumentVisibility } from '@vueuse/core'
import { defineStore } from 'pinia'
import { computed, ref, shallowRef, watch } from 'vue'
import { api, type Bar } from './market'
import { useDesk } from './store'

export type Quote = Bar & {
  pct: number
  time: string
  delayed: boolean
  amount?: number | null
  turn?: number | null
  pe_ttm?: number | null
  market_cap?: number | null
  pb?: number | null
  volume_ratio?: number | null
}
export type TrendPoint = { date: string; price: number; average: number | null; volume: number }
export type Candle = Omit<Bar, 'preclose'>
export const session = {
  before: '尚未开盘 · 09:30 开始刷新',
  lunch: '午间休市 · 13:00 恢复刷新',
  closed: '已收盘 · 盘中刷新已暂停',
  holiday: '休市日 · 盘中刷新已暂停',
  open: '交易中',
  busy: '等待行情采集',
  limited: '访问受限 · 今日停止刷新',
  error: '盘中行情暂不可用',
}
export type LiveJob = {
  status: keyof typeof session
  run_id: string
  as_of: string
  trade_date: string
  previous_date: string | null
  retry_after: number
  coverage: { valid: number; expected: number }
  warnings: string[]
  source: string
}
export type LiveSnapshot = LiveJob & {
  quotes: Record<string, Quote>
  missing: Record<string, string>
  minutes: Candle[]
  timeline: TrendPoint[]
  minutes_as_of?: string
}

export async function readLiveJob<T extends LiveJob>(
  path: string,
  body: { run_id: string },
  signal: AbortSignal,
) {
  const { id } = await api<{ id: string }>(path, 'POST', body, signal)
  for (;;) {
    await new Promise((resolve) => setTimeout(resolve, 250))
    signal.throwIfAborted()
    const result = await api<T | { status: 'running' }>('/market/live/' + id, 'GET', undefined, signal)
    if (result.status === 'running') continue
    if (result.run_id !== body.run_id) throw new Error('盘中行情版本已变化')
    return result
  }
}

export function dailyBars(bars: Bar[], continuous: boolean, quote: Quote, previous: string | null) {
  // Never bridge gaps in local history, or splice a raw price into a continuous series.
  return !continuous && previous && bars.at(-1)?.date === previous && previous < quote.date
    ? [...bars, quote]
    : [quote]
}

// A fresh quote may be accompanied by an older minute series. Never roll the chart back silently.
export function keepLatestMinutes(
  previous: LiveSnapshot | undefined,
  next: LiveSnapshot,
  code: string,
  series: 'minutes' | 'timeline' = 'minutes',
) {
  if (
    !previous ||
    previous.run_id !== next.run_id ||
    previous.trade_date !== next.trade_date ||
    !previous.quotes[code] ||
    !next.quotes[code] ||
    next.status !== 'open'
  )
    return next
  // The two detail endpoints have separate short-lived caches.
  const newerQuote = previous.quotes[code]
  if (newerQuote.time > next.quotes[code].time && !newerQuote.delayed) {
    next = {
      ...next,
      quotes: { ...next.quotes, [code]: newerQuote },
      warnings: [...next.warnings, '报价沿用 ' + newerQuote.time.slice(11, 19) + ' 的较新快照'],
    }
  }
  const last = previous[series]?.at(-1)
  const incoming = next[series]?.at(-1)
  if (!last || !incoming || incoming.date >= last.date) return next
  const captured = previous.minutes_as_of ?? previous.as_of
  const age = Date.parse(next.as_of) - Date.parse(captured)
  if (age < 0 || age > 90000) return next
  return {
    ...next,
    [series]: previous[series],
    minutes_as_of: captured,
    warnings: [
      ...next.warnings,
      (series === 'timeline' ? '分时图' : '分钟线') + '暂用 ' + captured.slice(11, 19) + ' 采集结果',
    ],
  }
}

export const useLive = defineStore('live', () => {
  const desk = useDesk()
  const quotesEnabled = ref(false)
  const limitsEnabled = ref(false)
  const inLimits = computed(() => desk.view === 'limits')
  const enabled = computed(() => (inLimits.value ? limitsEnabled.value : quotesEnabled.value))
  const interval = ref<'timeline' | 'minute' | 'day'>('timeline')
  const switching = ref(false)
  watch(
    () => desk.selected,
    () => {
      interval.value = 'timeline'
    },
  )
  const snapshot = shallowRef<LiveSnapshot>()
  const error = ref('')
  const visibility = useDocumentVisibility()
  const latest = computed(() => !!desk.market && desk.market.date === desk.dates.at(-1))
  const request = computed(() => {
    if (!enabled.value || !latest.value || visibility.value !== 'visible' || !desk.market) return ''
    const detail = !!desk.selected
    if (!detail && (!['center', 'watch'].includes(desk.view) || desk.reading || desk.dialog)) return ''
    const codes = detail ? [desk.selected] : desk.items.map((stock) => stock.code)
    const minutes = detail && interval.value === 'minute'
    const timeline = detail && !minutes
    return codes.length ? JSON.stringify({ codes, minutes, timeline, run_id: desk.market.run_id }) : ''
  })

  try {
    quotesEnabled.value = localStorage.getItem('xingpan-live') === '1'
    limitsEnabled.value = localStorage.getItem('xingpan-limits-live') === '1'
  } catch {
    /* session only */
  }

  function toggle() {
    const setting = inLimits.value ? limitsEnabled : quotesEnabled
    setting.value = !setting.value
    interval.value = 'timeline'
    try {
      localStorage.setItem(inLimits.value ? 'xingpan-limits-live' : 'xingpan-live', enabled.value ? '1' : '0')
    } catch {
      /* session only */
    }
  }

  // One subscription for the whole workbench. The open sheet takes priority over the covered list.
  watch(
    request,
    (key, oldKey, cleanup) => {
      // Keep the header in place while switching feeds for the same stock.
      switching.value = !!(
        key &&
        oldKey &&
        desk.selected &&
        snapshot.value?.quotes[desk.selected] &&
        snapshot.value.run_id === desk.market?.run_id &&
        JSON.parse(oldKey).codes.length === 1
      )
      if (!switching.value) snapshot.value = undefined
      error.value = ''
      if (!key) return
      const body = JSON.parse(key)
      const controller = new AbortController()
      let timer = 0
      cleanup(() => {
        clearTimeout(timer)
        controller.abort()
      })
      async function poll() {
        const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(55000)])
        let seconds = 15
        try {
          const result = await readLiveJob<LiveSnapshot>('/market/live', body, signal)
          if (controller.signal.aborted || key !== request.value) return
          seconds = result.retry_after
          const keepQuote =
            switching.value &&
            result.status === 'busy' &&
            snapshot.value?.trade_date === result.trade_date &&
            Date.parse(result.as_of) - Date.parse(snapshot.value.as_of) < 10000
          if (!keepQuote) {
            switching.value = false
            snapshot.value =
              body.minutes || body.timeline
                ? keepLatestMinutes(
                    snapshot.value,
                    result,
                    body.codes[0],
                    body.minutes ? 'minutes' : 'timeline',
                  )
                : result
            error.value = ''
          }
        } catch (e) {
          if (controller.signal.aborted) return
          switching.value = false
          snapshot.value = undefined
          error.value =
            e instanceof Error && e.message.includes('最新收盘') ? e.message : '盘中连接失败，稍后重试'
        }
        if (!controller.signal.aborted) timer = window.setTimeout(poll, Math.max(1, seconds) * 1000)
      }
      void poll()
    },
    { immediate: true },
  )

  const active = computed(() => snapshot.value?.status === 'open')
  const selected = computed(() => snapshot.value?.quotes[desk.selected])
  const status = computed(() => {
    if (!latest.value) return '历史日期 · 仅显示收盘数据'
    if (switching.value) return '正在切换行情…'
    if (error.value) return error.value
    const s = snapshot.value
    if (!s) return request.value ? '正在获取盘中行情…' : '等待选择股票'
    if (!active.value) return [session[s.status], ...s.warnings].join(' · ')
    const delayed = Object.values(s.quotes).some((q) => q.delayed)
    const parts = [
      ...(desk.selected ? [] : [s.trade_date]),
      delayed ? '行情延迟' : '交易中',
      s.source,
      '采集 ' + s.as_of.slice(11, 19),
      s.coverage.valid + '/' + s.coverage.expected + ' 只',
      '约每 5 秒刷新',
      ...new Set(Object.values(s.missing)),
      ...s.warnings,
    ]
    return parts.join(' · ')
  })
  return { enabled, toggle, latest, snapshot, active, selected, status, interval, switching }
})
