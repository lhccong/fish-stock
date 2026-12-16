import { computed, onMounted, onUnmounted, ref, shallowRef } from 'vue'
import { api } from '@/lib/market'
import { useDesk } from '@/lib/store'
import type { Morning } from './screen'

type Action = 'sectors' | 'auction'
type Job = {
  status: string
  trade_date: string
  run_id: string
  warnings: string[]
  retry_after: number
  source: string
}

export function useMorning(run: string) {
  const desk = useDesk()
  const data = shallowRef<Morning>()
  const error = ref('')
  const loading = ref<'read' | Action | ''>('')
  const automatic = ref(false)
  const request = new AbortController()
  const signal = request.signal
  const seconds = ref(0)
  let offset = 0
  let timer = 0
  const next = ref(0)
  const during = computed(() => seconds.value >= 33600 && seconds.value < 34200)
  const canSample = computed(
    () =>
      during.value &&
      seconds.value >= next.value &&
      data.value?.status === 'ready' &&
      !!data.value.groups.length,
  )
  async function refresh(kind?: Action) {
    if (loading.value || signal.aborted) return
    loading.value = kind || 'read'
    error.value = ''
    try {
      if (kind) {
        const { id } = await api<{ id: string }>('/market/preopen', 'POST', { kind, run_id: run }, signal)
        const start = Date.now()
        while (true) {
          await new Promise((resolve) => setTimeout(resolve, 400))
          const job = await api<Job>('/market/live/' + id, 'GET', undefined, signal)
          if (Date.now() - start > 310000) throw new Error('采集超时，请稍后重新读取')
          if (job.status === 'running') continue
          if (job.status === 'holiday') break
          if (job.status === 'limited') {
            if (kind === 'auction' && job.source === '自在量化') {
              next.value = 33910
              error.value = '今日买盘观察已限流，09:25 后仍可获取腾讯竞价快照'
              return
            }
            throw new Error('上游访问受限，今日暂停该来源')
          }
          if (job.status === 'busy') {
            if (automatic.value && kind === 'auction') {
              next.value = seconds.value + Math.max(3, job.retry_after)
              return
            }
            throw new Error('采集繁忙或刷新过快，请稍候再试')
          }
          if (job.status !== 'success' || job.run_id !== run || job.trade_date !== desk.today)
            throw new Error(job.warnings?.[0] || '盘前数据未更新')
          break
        }
      }
      const snapshot = await api<Morning>('/market/preopen?run_id=' + run, 'GET', undefined, signal)
      if (signal.aborted) return
      if (snapshot.trade_date !== desk.today || snapshot.run_id !== run) {
        await desk.refreshCalendar()
        throw new Error('日期或收盘版本已切换，请刷新')
      }
      data.value = snapshot
      offset = Date.parse(snapshot.as_of) - Date.now()
      updateClock()
      if (snapshot.last_observed && seconds.value < 33900) {
        const last = (Date.parse(snapshot.last_observed) - Date.parse(desk.today + 'T00:00:00+08:00')) / 1000
        next.value = Math.min(33910, last + 82)
      }
      if (snapshot.auction_at || snapshot.status !== 'ready') automatic.value = false
    } catch (e) {
      if (kind === 'auction' && seconds.value < 33900) next.value = 33910
      else automatic.value = false
      if (!signal.aborted) error.value = (e as Error).message
    } finally {
      loading.value = ''
    }
  }
  function updateClock() {
    const now = Date.now() + offset
    seconds.value = Math.floor((now - Date.parse(desk.today + 'T00:00:00+08:00')) / 1000)
  }
  function tick() {
    if (!data.value) return
    updateClock()
    if (seconds.value >= 34200) automatic.value = false
    if (
      !automatic.value ||
      !during.value ||
      document.hidden ||
      desk.busy ||
      desk.selected ||
      loading.value ||
      seconds.value < next.value
    )
      return
    next.value = seconds.value < 33900 ? Math.min(33910, seconds.value + 82) : seconds.value + 20
    void refresh('auction')
  }
  onMounted(() => {
    void refresh()
    timer = window.setInterval(tick, 1000)
  })
  onUnmounted(() => {
    request.abort()
    clearInterval(timer)
  })
  return { data, error, loading, automatic, seconds, canSample, refresh }
}
