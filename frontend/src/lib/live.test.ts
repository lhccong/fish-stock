import { describe, it, expect } from 'vitest'
import { dailyBars, keepLatestMinutes, type LiveSnapshot } from './live'

describe('盘中日 K', () => {
  const yesterday = {
    date: '2026-12-14',
    preclose: 10,
    open: 10,
    close: 10,
    low: 9,
    high: 11,
    volume: 200,
    trading: 1,
  }
  const quote = {
    ...yesterday,
    date: '2026-12-15',
    time: '2026-12-15T09:35:00+08:00',
    close: 10.2,
    pct: 0.02,
    delayed: false,
  }
  it('只临时附加一根当日蜡烛，不修改收盘结果', () => {
    const history = [yesterday]
    expect(dailyBars(history, false, quote, yesterday.date)).toEqual([yesterday, quote])
    expect(dailyBars(history, false, { ...quote, close: 10.4 }, yesterday.date)[1].close).toBe(10.4)
    expect(history).toEqual([yesterday])
  })
  it('连续价、缺日及日期不明时独立显示', () => {
    expect(dailyBars([yesterday], true, quote, yesterday.date)).toEqual([quote])
    expect(dailyBars([yesterday], false, quote, '2026-12-11')).toEqual([quote])
    expect(dailyBars([yesterday], false, quote, null)).toEqual([quote])
  })
  it('分钟数据倒退时保留较新的图，继续使用新报价，且不跨日或无限续期', () => {
    const code = '600000.SH'
    const first: LiveSnapshot = {
      run_id: 'test',
      trade_date: quote.date,
      previous_date: yesterday.date,
      status: 'open',
      as_of: quote.time,
      coverage: { valid: 1, expected: 1 },
      quotes: { [code]: quote },
      missing: {},
      warnings: [],
      timeline: [],
      source: '样例',
      retry_after: 5,
      minutes: [{ ...quote, date: '2026-12-15T09:36:00+08:00' }],
    }
    const second = {
      ...first,
      as_of: '2026-12-15T09:35:06+08:00',
      quotes: { [code]: { ...quote, close: 10.3 } },
      minutes: [{ ...quote, date: quote.time }],
    }
    const shown = keepLatestMinutes(first, second, code)
    expect(shown.minutes).toBe(first.minutes)
    expect(shown.warnings.join()).toContain('09:35:00')
    expect(shown.quotes[code].close).toBe(10.3)
    expect(keepLatestMinutes(shown, { ...second, as_of: '2026-12-15T09:36:32+08:00' }, code).minutes).toBe(
      second.minutes,
    )
    expect(keepLatestMinutes(first, { ...second, trade_date: '2026-12-16' }, code).minutes).toBe(
      second.minutes,
    )
    expect(keepLatestMinutes(first, second, '000001.SZ')).toBe(second)
    const olderQuote = {
      ...second,
      quotes: { [code]: { ...quote, time: '2026-12-15T09:34:59+08:00' } },
    }
    expect(keepLatestMinutes(first, olderQuote, code, 'timeline').quotes[code].time).toBe(quote.time)
  })
})
