import { defineStore } from 'pinia'
import { computed, ref, shallowRef } from 'vue'
import { api, type Detail, type Market, type Page, type Stock } from './market'

type Job = { id: string; status: string; message: string }
type Calendar = {
  dates: string[]
  as_of: string
  today: string
  today_status: 'published' | 'before_close' | 'pending' | 'holiday' | 'unknown'
  job: string | null
  last_job?: Job
}

async function verifyToday() {
  const signal = AbortSignal.timeout(55000)
  const { id } = await api<Job>('/calendar/today', 'POST', undefined, signal)
  for (;;) {
    await new Promise((resolve) => setTimeout(resolve, 300))
    const result = await api<Job>('/market/live/' + id, 'GET', undefined, signal)
    if (result.status === 'running') continue
    if (result.status === 'trading' || result.status === 'holiday') return
    if (result.status === 'busy') throw new Error('交易日历查询繁忙，请稍后重试')
    if (result.status === 'limited') throw new Error('交易日历访问受限，今日暂停查询')
    throw new Error('暂时无法核验今天是否为交易日，请稍后重试')
  }
}

export const useDesk = defineStore('desk', () => {
  const market = shallowRef<Market>(),
    dates = ref<string[]>([]),
    today = ref(''),
    serverOffset = ref(0),
    todayStatus = ref<Calendar['today_status']>('unknown'),
    pendingDay = ref(''),
    checkingDay = ref(false),
    codes = ref<string[]>([])
  const items = shallowRef<Stock[]>([]),
    total = ref(0),
    view = ref<Page>('center')
  const page = ref(1),
    size = ref(15),
    strategy = ref('consensus'),
    exchange = ref(''),
    query = ref(''),
    sort = ref('default'),
    desc = ref(true)
  const busy = ref(false),
    reading = ref(false),
    booting = ref(true),
    error = ref(''),
    progress = ref(''),
    toast = ref('')
  const dialog = ref<'basis' | 'settings' | 'source' | 'search' | ''>(''),
    selected = ref(''),
    detail = shallowRef<Detail>()
  let epoch = 0,
    tableSeq = 0,
    detailSeq = 0,
    flashTimer = 0
  const rule = computed(() => market.value?.strategies.find((s) => s.id === strategy.value))
  const seals = ref(false)
  const extra = ref<string[]>([])
  const extended = ref(false)
  const intelEpoch = ref(0)
  const paperCode = ref('')
  try {
    seals.value = localStorage.getItem('xingpan-seals') === '1'
    extra.value = ['dragon', 'themes'].filter((k) => localStorage.getItem('xingpan-' + k) === '1')
    extended.value = localStorage.getItem('xingpan-history') === '1'
  } catch {
    /* session only */
  }
  function toggleSource(k: string) {
    if (k === 'history') extended.value = !extended.value
    else extra.value = extra.value.includes(k) ? extra.value.filter((x) => x !== k) : [...extra.value, k]
    try {
      localStorage.setItem(
        'xingpan-' + k,
        (k === 'history' ? extended.value : extra.value.includes(k)) ? '1' : '0',
      )
    } catch {
      notify('该设置仅在本次会话生效')
    }
  }
  function setSeals(value: boolean) {
    seals.value = value
    try {
      localStorage.setItem('xingpan-seals', value ? '1' : '0')
    } catch {
      notify('当前浏览器仅在本次会话中保留选择')
    }
  }
  const watch = computed(() => view.value === 'watch')
  const label = computed(() => (watch.value ? '我的自选' : rule.value?.title || '共振池'))
  const day = computed(() => pendingDay.value || market.value?.date || '')
  // Keep unpublished days out of simulation, backtest and live quote baselines.
  const selectableDays = computed(() =>
    todayStatus.value === 'before_close' || todayStatus.value === 'pending'
      ? [...dates.value, today.value]
      : dates.value,
  )
  const current = computed(() => selectableDays.value.indexOf(day.value))
  let calendarTimer = 0
  function setCalendar(cal: Calendar) {
    dates.value = cal.dates
    today.value = cal.today
    todayStatus.value = cal.today_status
    clearTimeout(calendarTimer)
    const close = Date.parse(cal.today + 'T15:00:00+08:00')
    const now = Date.parse(cal.as_of)
    if (Number.isFinite(now)) serverOffset.value = now - Date.now()
    const next = now < close ? close : close + 9 * 3600000
    if (Number.isFinite(now) && next > now)
      calendarTimer = window.setTimeout(refreshCalendar, next - now + 1000)
  }
  async function refreshCalendar() {
    const seq = epoch
    try {
      const cal = await api<Calendar>('/calendar')
      if (seq !== epoch) return
      setCalendar(cal)
      if (pendingDay.value && (cal.today !== pendingDay.value || cal.today_status === 'published'))
        await load()
    } catch (e) {
      if (seq === epoch) fail(e)
    }
  }
  async function chooseDay(value: string) {
    if (value !== today.value) return load(value)
    const seq = ++epoch
    checkingDay.value = true
    try {
      let cal = await api<Calendar>('/calendar')
      if (seq !== epoch) return
      if (cal.today_status === 'unknown') {
        await verifyToday()
        if (seq !== epoch) return
        cal = await api<Calendar>('/calendar')
        if (seq !== epoch) return
      }
      setCalendar(cal)
      if (cal.today_status === 'holiday') return notify('今天休市，请选择已发布的交易日')
      if (cal.today_status === 'unknown') throw new Error('交易日历尚未就绪，请稍后重试')
      if (cal.today_status === 'published') return load(cal.today)
      // The tail screen observes today against the most recent published close.
      if (view.value === 'tail' && dates.value.length) return load()
      pendingDay.value = cal.today
      market.value = undefined
      selected.value = ''
      dialog.value = ''
      tableSeq++
      detailSeq++
      reading.value = false
      items.value = []
      total.value = 0
    } catch (e) {
      if (seq === epoch) fail(e)
    } finally {
      if (seq === epoch) checkingDay.value = false
    }
  }
  function notify(msg: string) {
    toast.value = msg
    clearTimeout(flashTimer)
    flashTimer = window.setTimeout(() => (toast.value = ''), 2400)
  }
  function fail(e: unknown) {
    error.value = e instanceof Error ? e.message : '本地服务连接失败'
  }
  function reset() {
    page.value = 1
    sort.value = 'default'
    desc.value = true
    exchange.value = ''
    query.value = ''
  }
  async function list() {
    const m = market.value
    if (!m) return
    const seq = ++tableSeq
    if (!['center', 'watch'].includes(view.value)) {
      reading.value = false
      return
    }
    reading.value = true
    const params = new URLSearchParams({
      run_id: m.run_id,
      page: String(page.value),
      size: String(size.value),
      strategy: watch.value ? 'watch' : strategy.value,
      sort: sort.value,
      desc: String(desc.value),
      market: exchange.value,
      q: query.value,
    })
    try {
      const res = await api<{ items: Stock[]; total: number }>('/signals?' + params)
      if (seq !== tableSeq || market.value?.run_id !== m.run_id) return
      items.value = res.items
      total.value = res.total
      if (page.value > 1 && !res.items.length) {
        page.value = 1
        await list()
      }
    } catch (e) {
      if (seq === tableSeq) {
        items.value = []
        total.value = 0
        fail(e)
      }
    } finally {
      if (seq === tableSeq) reading.value = false
    }
  }
  async function load(day = '', id = '') {
    const seq = ++epoch
    checkingDay.value = false
    try {
      const data = await api<Market>('/market/overview' + (id ? '?run_id=' + id : day ? '?date=' + day : ''))
      if (seq !== epoch) return
      pendingDay.value = ''
      market.value = data
      selected.value = ''
      detailSeq++
      items.value = []
      total.value = 0
      if (data.disabled.includes(strategy.value)) strategy.value = 'consensus'
      reset()
      await list()
    } catch (e) {
      if (seq === epoch) fail(e)
    }
  }
  function go(next: Page, key = 'consensus') {
    history.replaceState(null, '', next === 'center' ? location.pathname + location.search : '#' + next)
    view.value = next
    if (next === 'tail' && pendingDay.value && dates.value.length) void load()
    strategy.value = key
    reset()
    void list()
    window.scrollTo({ top: 0 })
  }
  function choose(key: string) {
    strategy.value = key
    page.value = 1
    sort.value = 'default'
    desc.value = true
    void list()
  }
  async function open(code: string) {
    if (!market.value) return
    const seq = ++detailSeq
    dialog.value = ''
    selected.value = code
    detail.value = undefined
    try {
      const data = await api<Detail>(
        '/signals/' +
          code +
          '?run_id=' +
          market.value.run_id +
          (view.value === 'mentor' ? '&continuous=true' : ''),
      )
      if (seq === detailSeq) detail.value = data
    } catch (e) {
      if (seq === detailSeq) {
        selected.value = ''
        fail(e)
      }
    }
  }
  async function star(code: string) {
    const added = codes.value.includes(code)
    try {
      codes.value = (await api<{ codes: string[] }>('/watchlist/' + code, added ? 'DELETE' : 'PUT')).codes
      notify(added ? '已移出自选' : '已加入自选')
      if (watch.value) await list()
    } catch (e) {
      fail(e)
    }
  }
  async function follow(id: string, seq = epoch) {
    busy.value = true
    try {
      for (;;) {
        const j = await api<Job>('/jobs/' + id)
        if (j.status === 'failed') {
          await refreshCalendar()
          throw new Error(j.message)
        }
        if (j.status === 'success') {
          setCalendar(await api<Calendar>('/calendar'))
          if (pendingDay.value) {
            if (dates.value.includes(pendingDay.value)) await load(pendingDay.value)
          } else if (seq === epoch) await load('', j.message)
          intelEpoch.value++
          notify('收盘结果已更新')
          break
        }
        progress.value = j.message
        await new Promise((resolve) => setTimeout(resolve, 1500))
      }
    } catch (e) {
      fail(e)
    } finally {
      busy.value = false
      progress.value = ''
    }
  }
  async function start(disabled?: string[], refresh = false) {
    if (busy.value) return
    const seq = epoch
    busy.value = true
    error.value = ''
    progress.value = '正在准备数据'
    dialog.value = ''
    try {
      const res = disabled
        ? await api<Job>('/jobs/recompute', 'POST', { run_id: market.value?.run_id, disabled })
        : await api<Job>('/jobs/sync', 'POST', {
            ...(pendingDay.value ? { end: pendingDay.value } : {}),
            refresh,
            seals: seals.value,
            intel: extra.value,
            ...(extended.value ? { days: 110, publish: 30 } : {}),
          })
      await follow(res.id, seq)
    } catch (e) {
      busy.value = false
      progress.value = ''
      fail(e)
    }
  }
  async function boot() {
    error.value = ''
    booting.value = true
    try {
      const [cal, fav] = await Promise.all([
        api<Calendar>('/calendar'),
        api<{ codes: string[] }>('/watchlist'),
      ])
      setCalendar(cal)
      codes.value = fav.codes
      if (dates.value.length) await load()
      if (cal.job) void follow(cal.job)
      else if (cal.last_job?.status === 'failed') error.value = cal.last_job.message
    } catch (e) {
      fail(e)
    } finally {
      booting.value = false
    }
  }
  return {
    market,
    seals,
    extra,
    extended,
    intelEpoch,
    toggleSource,
    paperCode,
    setSeals,
    dates,
    day,
    today,
    serverOffset,
    todayStatus,
    pendingDay,
    checkingDay,
    selectableDays,
    refreshCalendar,
    chooseDay,
    codes,
    items,
    total,
    view,
    page,
    size,
    strategy,
    exchange,
    query,
    sort,
    desc,
    busy,
    reading,
    booting,
    error,
    progress,
    toast,
    dialog,
    selected,
    detail,
    rule,
    watch,
    label,
    current,
    reset,
    list,
    load,
    go,
    choose,
    open,
    star,
    start,
    follow,
    notify,
    boot,
    fail,
  }
})
