import { describe, it, expect } from 'vitest'
import { initial, decide, defense } from './decision'
import { statistics, monday, reviewMode } from './records'
import type { Pick } from './notebook'
const p = {
  close: 10,
  valid: true,
  trading: 1,
  risks: [],
  modes: ['520'],
  above: true,
  ma20: 9.8,
  ma5: 9.9,
} as unknown as Pick
const plan = { ...initial(), anchor: 9.5, target: 11.5, checks: Array(5).fill(true), mode: '520' }
describe('按笔记拦截开仓与检查退出', () => {
  it('按战法独立暂停，模式外记录不进入期望', () => {
    const ledger = Array.from({ length: 10 }, () => ({
      name: '样本',
      mode: '520',
      result: -100,
      outside: false,
      error: '',
    }))
    const review = reviewMode(ledger, '520')
    expect(review.pause).toBe(true)
    expect(reviewMode(ledger, 'wave').pause).toBe(false)
    expect(
      reviewMode(
        ledger.map((t) => ({ ...t, outside: true })),
        '520',
      ).total,
    ).toBe(0)
    expect(decide(p, '主升', { ...plan, modePause: review.pause }).action).toBe('暂停买入')
  })
  it('开仓五问、赔率与情绪必须同时通过', () => {
    expect(decide(p, '主升', plan).action).toBe('模拟买入候选')
    expect(decide(p, '启动', { ...plan, target: 10.99 }).action).toBe('放弃买入')
    expect(decide(p, '主升', { ...plan, checks: [] }).action).toBe('等待确认')
    expect(decide(p, '高潮', plan).action).toBe('等待')
    expect(decide(p, '退潮', plan).action).toBe('等待')
    expect(decide(p, '启动', { ...plan, losses: 2 }).action).toBe('暂停买入')
    expect(decide(p, '主升', { ...plan, drawdown: 10 }).action).toBe('暂停买入')
    expect(decide(p, '主升', { ...plan, anchor: 9 }).action).toBe('放弃买入')
    expect(defense(p, '520')).toBe(9.8)
  })
  it('持仓止损高于仓位管理，520 核验时间和涨幅', () => {
    const held = { ...plan, held: true, cost: 10 }
    expect(decide(p, '高潮', { ...held, anchor: 10, losses: 3 }).action).toBe('卖出复核')
    expect(decide(p, '主升', { ...held, cost: 11 }).action).toBe('卖出复核')
    expect(decide(p, '主升', { ...held, cost: 9.8 }).action).toBe('减仓止盈')
    expect(decide(p, '主升', { ...held, days: 5 }).action).toBe('卖出复核')
    expect(decide(p, '主升', held).action).toBe('持有观察')
    expect(decide({ ...p, trading: 0 }, '主升', held).action).toBe('暂停判断')
  })
  it('拒绝把 5V10 和回踩加仓当作新开仓', () => {
    for (const mode of ['stairs', 'bounce'])
      expect(decide({ ...p, modes: [mode] }, '主升', { ...plan, mode }).action).toBe('不买入')
  })
  it('周界、模式外损失与连亏独立计算', () => {
    expect(monday('2026-12-13')).toBe('2026-12-07')
    expect(monday('2026-12-14')).toBe('2026-12-14')
    expect(
      statistics(
        [300, -100, -50].map((result, i) => ({
          result,
          name: 'a',
          mode: '520',
          outside: i === 2,
          error: '',
        })),
      ),
    ).toMatchObject({ count: 3, total: 2, streak: 2, max: 2, rr: 3, rate: 0.5, mean: 100, outside: -50 })
  })
})
