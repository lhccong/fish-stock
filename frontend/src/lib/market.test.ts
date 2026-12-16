import { test, expect } from 'vitest'
import { color, pct, price, money } from './market'
test('零涨幅和缺失值分开处理', () => {
  expect(pct(0)).toBe('0.00%')
  expect(pct(null)).toBe('—')
  expect(price(null)).toBe('—')
  expect(pct(-0.06)).toBe('-6.00%')
  expect(pct(0.123)).toBe('+12.30%')
})
test('A 股颜色与金额单位', () => {
  expect([color(0.01), color(0), color(-0.01)]).toEqual(['rise', 'flat', 'fall'])
  expect(money(150000000)).toBe('1.50 亿')
})
