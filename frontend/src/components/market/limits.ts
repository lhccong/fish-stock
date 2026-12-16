import { computed, ref, shallowRef, watch, type Ref } from 'vue'
import { useDocumentVisibility } from '@vueuse/core'
import { readLiveJob, session, useLive, type LiveJob } from '@/lib/live'
import { useDesk } from '@/lib/store'
import { pct, type Stock } from '@/lib/market'

export const kinds = { up: '涨停', down: '跌停', broken: '炸板', rush: '冲刺' }
export type Kind = keyof typeof kinds
export type LimitStock = Pick<Stock, 'code' | 'name' | 'close' | 'pct' | 'amount'> & {
  count: number | null
  span: number | null
  streak: number | null
  first: string | null
  opened: number | null
  industry: string | null
  time?: string
  tags?: string[]
  upper: number | null
  distance: number | null
}

type LivePool = LiveJob & { kind: Kind; items: LimitStock[]; rush_percent: number }

export function useLivePool(kind: Ref<Kind>) {
  const desk = useDesk()
  const live = useLive()
  const visible = useDocumentVisibility()
  const snapshot = shallowRef<LivePool>()
  const failure = ref('')
  const target = computed(() =>
    live.enabled && live.latest && desk.view === 'limits' && desk.market
      ? { run_id: desk.market.run_id, kind: kind.value }
      : null,
  )
  const paused = computed(() => visible.value !== 'visible' || !!desk.selected || !!desk.dialog)
  watch(
    [target, paused],
    ([body, pause], [prior], cleanup) => {
      if (
        body !== prior ||
        (!pause && snapshot.value && Date.now() - Date.parse(snapshot.value.as_of) > 20000)
      ) {
        snapshot.value = undefined
        failure.value = ''
      }
      if (!body || pause) return
      const request = new AbortController()
      let timer = 0
      cleanup(() => {
        request.abort()
        clearTimeout(timer)
      })
      const refresh = async () => {
        let seconds = 30
        try {
          const signal = AbortSignal.any([request.signal, AbortSignal.timeout(55000)])
          const data = await readLiveJob<LivePool>('/market/limits/live', body, signal)
          if (request.signal.aborted) return
          if (data.kind !== body.kind || data.trade_date !== data.as_of.slice(0, 10)) throw new Error()
          seconds = data.retry_after
          snapshot.value = data
          failure.value = ''
        } catch (e) {
          if (request.signal.aborted) return
          snapshot.value = undefined
          failure.value =
            e instanceof Error && e.message.includes('最新收盘') ? e.message : '实时榜单连接失败，稍后重试'
        }
        if (!request.signal.aborted) timer = window.setTimeout(refresh, Math.max(seconds, 1) * 1000)
      }
      void refresh()
    },
    { immediate: true },
  )
  const pool = computed(() => (snapshot.value?.status === 'open' ? snapshot.value : undefined))
  const waiting = computed(
    () =>
      !!target.value &&
      !failure.value &&
      (!snapshot.value || (snapshot.value.status === 'busy' && snapshot.value.retry_after <= 2)),
  )
  const message = computed(() => {
    if (!live.enabled) return ''
    if (!live.latest) return '历史日期，实时榜单已暂停'
    if (failure.value) return failure.value
    const data = snapshot.value
    if (!data) return '正在获取今日榜单…'
    return [session[data.status], ...data.warnings].join(' · ')
  })
  return { pool, message, waiting }
}

export type LimitResult = {
  run_id: string
  trade_date: string
  sample: number
  max_misses: number
  rush_percent: number
  themes: { time: string; source: string } | null
  boards: Record<Kind, LimitStock[]>
}

export function ladder(rows: LimitStock[]) {
  const groups = new Map<string, LimitStock[]>()
  for (const row of rows) {
    const label =
      row.count != null
        ? row.count + '板'
        : row.code.startsWith('30')
          ? '创业板'
          : row.code.startsWith('688')
            ? '科创板'
            : '主板'
    const group = groups.get(label)
    if (group) group.push(row)
    else groups.set(label, [row])
  }
  return Array.from(groups, ([label, stocks]) => ({ label, stocks }))
}

export function record(row: LimitStock) {
  if (row.count == null) return pct(row.distance, 2, false)
  return row.count === 1 ? '首板' : row.span + '天' + row.count + '板'
}

export function firstTime(row: LimitStock) {
  const time = row.first
  return time ? time.slice(0, 2) + ':' + time.slice(2, 4) + ':' + time.slice(4) : '—'
}

export function topic(row: LimitStock) {
  return row.tags?.join('+') || (row.industry ? '行业 · ' + row.industry : '行业未知')
}
