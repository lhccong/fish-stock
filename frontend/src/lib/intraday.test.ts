import { describe, expect, it } from 'vitest'
import { sessionSlot, tradingLabels, trendData } from './intraday'

const date = (clock: string) => '2026-12-15T' + clock + ':00+08:00'
const point = (clock: string, price: number) => ({ date: date(clock), price, volume: 100, average: price })

describe('分时走势', () => {
  it('固定全天横轴，午休不占时间，未交易的时段留空', () => {
    expect(tradingLabels).toHaveLength(241)
    expect([tradingLabels[0], tradingLabels[120], tradingLabels[240]]).toEqual([
      '09:30',
      '11:30/13:00',
      '15:00',
    ])
    expect(
      ['09:30', '10:30', '11:30', '12:00', '13:00', '13:01', '15:00'].map((t) => sessionSlot(date(t))),
    ).toEqual([0, 60, 120, -1, 120, 121, 240])
    const { slots } = trendData([point('09:30', 10), point('10:30', 10.2)], 10)
    expect(slots[60]?.price).toBe(10.2)
    expect(slots.slice(61).every((v) => v === null)).toBe(true)
    expect(slots[1]).toBeNull()
  })
  it('用昨收作中轴，两侧价格和百分比对称，平盘也可读', () => {
    const scale = trendData([point('09:30', 38.86), point('09:39', 34.97)], 38.35)
    expect(scale.price(-3)).toBeCloseTo(34.97)
    expect(scale.price(3)).toBeCloseTo(41.73)
    expect(scale.level(38.35)).toBe(0)
    expect((scale.radius / 38.35) * 100).toBeCloseTo(8.81)
    expect(trendData([point('09:30', 10)], 10).level(10)).toBe(0)
  })
  it('午间交界同时有两条时合计成交量，价格使用后者', () => {
    const { slots } = trendData([point('11:30', 10), point('13:00', 11), point('13:01', 10.6)], 10)
    expect(slots[120]).toEqual({ ...point('13:00', 11), volume: 200 })
    expect(slots[121]?.volume).toBe(100)
  })
})
