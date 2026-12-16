import { describe, expect, it } from 'vitest'
import { evaluate, type Group, type Member, type Review } from './screen'

const quote = {
  preclose: 10,
  price: 10.2,
  volume: 5e6,
  amount: 5e7,
  imbalance: 0.61,
  ratio: 3.01,
  time: '09:25:00',
}
const stock: Member = {
  code: '600000.SH',
  name: '示例',
  close: 10,
  volume: 1e8,
  turn: 0.03,
  height: 2,
  hits: 2,
  history: true,
  ma5: 9.8,
  ma10: 9.6,
  ma20: 9.4,
  prior20: 9.3,
  decline: false,
  high_close: true,
  quote,
  order: { rank: 3, buy: 1e6, samples: 3, stable: true },
}
const group: Group = {
  id: '101',
  height: 2,
  first: 2,
  ladder: true,
  observed: 1,
  total: 1,
  priced: 1,
  items: [stock],
}
const review: Review = { flow: 'yes', support: 'yes' }
const check = (s: Partial<Member> = {}, note: Review = review) =>
  evaluate({ ...stock, ...s }, group, '政策利好', note)

describe('盘前选股', () => {
  it('晋级只允许昨日 1 或 2 连板并包含涨幅及换手端点', () => {
    expect(check().stage).toBe('已通过')
    expect(check({ height: 1, turn: 0.08, quote: { ...quote, price: 10.5 } }).stage).toBe('已通过')
    for (const s of [
      { turn: 0.0299 },
      { turn: 0.0801 },
      { height: 3 },
      { history: false },
      { ma20: 10 },
      { prior20: 9.4 },
      { ma5: 9.6 },
      { decline: true },
    ])
      expect(check(s).stage).toBe('未通过')
    for (const q of [
      { price: 10.19 },
      { price: 10.51 },
      { ratio: 3 },
      { volume: 4999999 },
      { amount: 49999999 },
      { imbalance: 0.6 },
    ])
      expect(check({ quote: { ...quote, ...q } }).stage).toBe('未通过')
  })
  it('首板使用独立阈值', () => {
    for (const price of [10.15, 10.4])
      for (const turn of [0.02, 0.06])
        expect(check({ height: 0, turn, quote: { ...quote, price, ratio: 2.01 } }).stage).toBe('已通过')
    for (const q of [{ price: 10.14 }, { price: 10.41 }, { ratio: 2 }])
      expect(check({ height: 0, quote: { ...quote, ...q } }).stage).toBe('未通过')
  })
  it('缺信息时不能默认成功，手填不得覆盖可核实的失败', () => {
    expect(evaluate(stock, group, '', review).stage).toBe('待核对')
    expect(evaluate(stock, { ...group, ladder: false }, '政策利好', review).stage).toBe('未通过')
    expect(check({ quote: null }).stage).toBe('待竞价')
    expect(check({}, {}).stage).toBe('待核对')
    const missing = { ...quote, ratio: null, imbalance: null }
    expect(check({ quote: missing }).stage).toBe('待核对')
    expect(check({ quote: missing }, { ...review, ratio: 3.1, imbalance: 61 }).stage).toBe('已通过')
    expect(check({ quote: { ...quote, ratio: 2 } }, { ...review, ratio: 4 }).stage).toBe('未通过')
    expect(check({ order: { ...stock.order!, stable: false } }, { ...review, orders: 'yes' }).stage).toBe(
      '未通过',
    )
    expect(check({ order: { ...stock.order!, rank: 4 } }).stage).toBe('未通过')
    expect(evaluate(stock, { ...group, observed: 0 }, '行业利好', review).stage).toBe('待核对')
    expect(check({ order: null }, { ...review, orders: 'yes', front: 'yes' }).stage).toBe('已通过')
  })
  it('四项加分独立，不能抵消未通过项', () => {
    expect(check({}, { ...review, revenue: 30 }).score).toBe(2)
    const x = check({ turn: 0.16 }, { ...review, revenue: 30.1, tail: 'yes' })
    expect(x.score).toBe(4)
    expect(x.stage).toBe('未通过')
  })
})
