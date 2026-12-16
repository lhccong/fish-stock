import { describe, expect, it } from 'vitest'
import { outcome, tailClock } from './tail'

describe('尾盘筛选', () => {
  it.each([
    ['06:29:59', 'before'],
    ['06:30:00', 'open'],
    ['06:59:59', 'open'],
    ['07:00:00', 'closed'],
  ])('按上海时间处理 UTC %s', (time, phase) => {
    expect(tailClock(Date.parse('2026-12-16T' + time + 'Z')).phase).toBe(phase)
  })
  it('区分无初筛对象、有效零命中和数据缺失', () => {
    const result = { items: [], coverage: { expected: 0, valid: 0 }, missing_count: 0 }
    expect(outcome(result)).toContain('日线初筛')
    result.coverage.expected = 1
    expect(outcome(result)).toContain('全部条件')
    result.missing_count = 1
    expect(outcome(result)).toContain('缺失')
  })
})
