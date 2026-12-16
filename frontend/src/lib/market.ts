export type Strategy = { id: string; title: string; desc: string; enabled: boolean; count: number }
export type Snapshot = {
  date: string
  run_id: string
  above: number
  eligible: number
  expected: number
  active: number
  coverage: { valid: number }
  rising: number
  falling: number
  flat: number
  st: number
  halt: number
  state: string
  median: number
  amount: number
  mean5: number
  consensus: number
  counts: Record<string, number>
  index_trend: number[]
  index_close: number
  benchmark20: number | null
  source: string
  as_of: string
  version: string
  window_start: string
  disabled: string[]
  warnings: string[]
  adjustments: number
}
export type Market = Snapshot & { history: Snapshot[]; strategies: Strategy[]; factors: string[] }
export type Stock = {
  code: string
  name: string
  close: number
  pct: number | null
  q: number | null
  score: number | null
  turn: number | null
  hits: string[]
  trend: number[]
  amount: number | null
  volume: number | null
  st: number
  trading: number
  eligible: boolean
  n: number
}
export type Bar = {
  date: string
  open: number
  close: number
  low: number
  high: number
  preclose: number
  volume: number | null
  trading: number
}
export type Detail = { stock: Stock & { details: Record<string, number> }; bars: Bar[]; continuous: boolean }
export type Match = Pick<Stock, 'code' | 'close' | 'name' | 'pct'> & { spell: string }
export const titles = {
  overview: '市场总览',
  center: '多策略中心',
  preopen: '盘前选股',
  tail: '尾盘选股',
  mentor: '名人分析',
  backtest: '策略回测',
  paper: '模拟持仓',
  limits: '涨跌停榜',
  dragon: '龙虎榜',
  themes: '题材热点',
  review: '每日复盘',
  watch: '我的自选',
}
export type Page = keyof typeof titles
export const pct = (v: number | null | undefined, digits = 2, sign = true) =>
  v == null ? '—' : (v > 0 && sign ? '+' : '') + (v * 100).toFixed(digits) + '%'
export const num = (n: number) => n.toLocaleString('zh-CN')
export const price = (v: number | null | undefined, d = 2) => (v == null ? '—' : v.toFixed(d))
export const color = (v: number | null) => (!v ? 'flat' : v > 0 ? 'rise' : 'fall')
export const money = (n: number | null) =>
  n == null
    ? '—'
    : Math.abs(n) >= 1e12
      ? (n / 1e12).toFixed(2) + ' 万亿'
      : Math.abs(n) >= 1e8
        ? (n / 1e8).toFixed(2) + ' 亿'
        : (n / 1e4).toFixed(1) + ' 万'
export const ratio = (a: number, b: number) => (b ? a / b : 0)
export const short = (s: string) => s.slice(5).replace('-', '/')
export async function api<T>(path: string, method = 'GET', body?: unknown, signal?: AbortSignal): Promise<T> {
  const response = await fetch('/api/v1' + path, {
    method,
    signal,
    headers: { 'X-Xingpan': 'local', 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!response.ok) {
    const detail = await response.json().catch(() => null)
    throw new Error(typeof detail?.detail === 'string' ? detail.detail : '暂时无法读取本地数据')
  }
  return await response.json()
}
