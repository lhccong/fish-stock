import type { TrendPoint } from './live'

// Keep both sessions the same width. The end of the morning and afternoon open share one tick.
export const tradingLabels = Array.from({ length: 241 }, (_, slot) => {
  if (slot === 120) return '11:30/13:00'
  const minutes = 570 + slot + (slot > 120 ? 90 : 0)
  return String(Math.floor(minutes / 60)).padStart(2, '0') + ':' + String(minutes % 60).padStart(2, '0')
})

export function sessionSlot(iso: string) {
  const minutes = Number(iso.slice(11, 13)) * 60 + Number(iso.slice(14, 16))
  if (minutes >= 570 && minutes <= 690) return minutes - 570
  if (minutes >= 780 && minutes <= 900) return minutes - 660
  return -1
}

export function trendData(points: TrendPoint[], preclose: number) {
  const slots = Array<TrendPoint | null>(tradingLabels.length).fill(null)
  let radius = 0
  for (const point of points) {
    const slot = sessionSlot(point.date)
    if (slot < 0) continue
    const prior = slots[slot]
    slots[slot] = prior ? { ...point, volume: prior.volume + point.volume } : point
    radius = Math.max(
      radius,
      Math.abs(point.price - preclose),
      Math.abs((point.average ?? preclose) - preclose),
    )
  }
  // Quote prices have cent precision. Leave room for six distinct ticks on flat sessions.
  radius = Math.max(0.03, Math.ceil(radius * 100 - 1e-7) / 100)
  const step = radius / 3
  const level = (value: number) => (value - preclose) / step
  const price = (tick: number) => preclose + step * tick
  return { slots, level, price, radius }
}
