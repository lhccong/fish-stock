export type Costs = { capital: number; commission: number; minimum: number; tax: number; slip: number }
export const defaults = (): Costs => ({ capital: 100000, commission: 2.5, minimum: 5, tax: 5, slip: 5 })
export const feeFields = [
  ['commission', '双边佣金（基点）'],
  ['minimum', '最低佣金（元）'],
  ['tax', '卖出税费（基点）'],
  ['slip', '单边滑点（基点）'],
] as const
export type Order = { code: string; name: string; side: 'buy' | 'sell'; qty: number; reason: string }
export type Fill = Order & {
  day: string
  signal: string
  fee: number
  price: number | null
  rejected?: string
  profit: number | null
  amount: number
}
export type Position = {
  code: string
  name: string
  date: string
  qty: number
  basis: number
  last: number
  value: number
  profit: number
  rate: number
  age: number
  stale: boolean
  adjustment: number
}
export type Point = {
  day: string
  value: number
  cash: number
  index: number | null
  weights: Record<string, number>
  signals?: number | null
  skipped?: string | null
  orders?: number
  run_id: string
}
export type Ledger = {
  day: string
  config: Costs
  cash: number
  equity: number
  reserve: number
  positions: Record<string, Position>
  curve: Point[]
  trades: Fill[]
  pending: Order[]
  warnings: string[]
  stats: {
    return_rate: number
    benchmark: number | null
    drawdown: number
    win_rate: number | null
    closed: number
    buys: number
    unfilled: number
    fees: number
    realized: number
    turnover: number
    unique: number
  }
}
export type Result = Ledger & { strategy: string; title: string; signals: number; skipped: number }
export type BookInfo = { id: string; name: string; day: string; revision: number }
export type Book = Ledger & BookInfo & { next: { day: string; id: string } | null; run_id: string }
type Seat = { name: string; buy: number | null; sell: number | null; net: number | null }
export type Rank = {
  code: string
  name: string
  id: string
  reason: string
  pct: number
  close: number
  buy: number
  sell: number
  net: number
  ratio: number | null
  buyers: Seat[]
  sellers: Seat[]
  tags: string[]
}
type Source = { time: string; size: number; id: string; source: string }
export type Member = {
  code: string
  name: string
  height: number
  pct: number
  amount: number
  firstTime: string | null
  opened: number | null
  tags: string[]
  detail: string
  listed: boolean
}
export type Theme = {
  label: string
  count: number
  members: Member[]
  height: number
  first: number
  earliest: string | null
  amount: number
}
export type Intel = {
  history: { day: string; matched: number; up: number; counts: Record<string, number> | null }[]
  dragon: Source | null
  themes: Source | null
  groups: Theme[]
  rows: Rank[]
  matched: number
  up: number
  distinct: number
}
export function cash(v: number | null) {
  return v == null ? '—' : v.toLocaleString('zh-CN', { maximumFractionDigits: 2, minimumFractionDigits: 2 })
}
export const seal = (v: string | null) => (v ? v.slice(0, 2) + ':' + v.slice(2, 4) : '—')
