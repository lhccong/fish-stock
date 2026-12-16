export type Trade = { name: string; mode: string; result: number | null; outside: boolean; error: string }
export type RecordDay = { theme: string; role: string; position: string; plan: string; trades: Trade[] }
export const recordKey = (day: string) => 'xingpan:yeren:v1:' + day
export const empty = (): RecordDay => ({ theme: '', role: '', position: '', plan: '', trades: [] })
export function readDay(day: string): RecordDay {
  const text = localStorage.getItem(recordKey(day))
  if (!text) return empty()
  const saved = JSON.parse(text)
  if (!Array.isArray(saved?.trades)) throw new Error('日志格式异常')
  return saved
}
export function readTrades(day: string, from = '', draft?: RecordDay) {
  const list: Trade[] = []
  try {
    const prefix = recordKey('')
    const dates = Object.keys(localStorage)
      .filter((k) => k.startsWith(prefix))
      .map((k) => k.slice(prefix.length))
      .filter((d) => d >= from && d < day)
      .sort()
    for (const d of dates) list.push(...readDay(d).trades)
    list.push(...(draft || readDay(day)).trades)
  } catch {
    return []
  }
  return list.filter((t) => t.name.trim() && typeof t.result === 'number' && Number.isFinite(t.result))
}
export function statistics(all: Trade[]) {
  const trades = all.filter((t) => !t.outside)
  const wins = trades.filter((t) => Number(t.result) > 0),
    losses = trades.filter((t) => Number(t.result) < 0)
  const sum = (rows: Trade[]) => rows.reduce((s, t) => s + Number(t.result), 0)
  const rr = wins.length && losses.length ? sum(wins) / wins.length / (-sum(losses) / losses.length) : null
  let streak = 0,
    max = 0
  for (const t of all) {
    streak = Number(t.result) < 0 ? streak + 1 : 0
    max = Math.max(max, streak)
  }
  const total = trades.length
  return {
    count: all.length,
    total,
    streak,
    max,
    rate: total ? wins.length / total : null,
    rr,
    mean: total ? sum(trades) / total : null,
    outside: sum(all.filter((t) => t.outside && Number(t.result) < 0)),
  }
}
export function monday(day: string) {
  const d = new Date(day + 'T00:00:00Z')
  d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7))
  return d.toISOString().slice(0, 10)
}

export function reviewMode(rows: Trade[], mode: string) {
  const stats = statistics(rows.filter((t) => t.mode === mode && !t.outside).slice(-20))
  const pause =
    stats.total >= 10 && ((stats.mean ?? 0) < 0 || ((stats.rate ?? 0) < 0.3 && (stats.rr ?? 0) < 2))
  return { ...stats, pause }
}
