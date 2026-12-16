import { playbook, checklist, type Pick, type Phase } from './notebook'
export type Inputs = {
  held: boolean
  mode: string
  cost: number
  anchor: number
  target: number
  limit: number
  days: number
  losses: number
  drawdown: number
  weight: number
  checks: boolean[]
  invalidated: boolean
  weakRebound: boolean
  modePause?: boolean
}
export const initial = (): Inputs => ({
  held: false,
  mode: '',
  cost: 0,
  anchor: 0,
  target: 0,
  limit: 5,
  days: 0,
  losses: 0,
  drawdown: 0,
  weight: 5,
  checks: checklist.map(() => false),
  invalidated: false,
  weakRebound: false,
})
export function defense(p: Pick, mode: string) {
  switch (mode) {
    case 'first':
      return p.low
    case 'weak':
      return p.divLow
    case 'retest':
      return p.half
    case 'pivot':
      return p.pivotStop
    case 'arc':
      return p.arcStop
    case 'break':
      return p.launchHalf
    case 'pull':
    case '520':
    case 'wave':
      return p.ma20
    default:
      return null
  }
}
export function decide(p: Pick, phase: Phase, f: Inputs) {
  const { mode, held } = f
  const swing = ['520', 'bounce', 'wave', 'pull', 'arc'].includes(mode)
  const rate = f.cost > 0 ? p.close / f.cost - 1 : null
  const rr =
    f.anchor > 0 && f.anchor < p.close && f.target > p.close
      ? (f.target - p.close) / (p.close - f.anchor)
      : null
  const freeze = f.losses >= 2 || f.drawdown >= 10
  const hit = p.risks
  const stop = f.limit >= 5 && f.limit <= 7 ? f.limit : 5
  const answer = (action: string, reason: string) => ({ action, reason, rate, rr, freeze })
  if (!p.trading || !(p.close > 0)) return answer('暂停判断', '未正常成交，不推断买卖或可成交价格。')
  if (held) {
    if (f.invalidated) return answer('卖出复核', '原买入逻辑已失效。按纠错纪律退出，避免补仓摊平。')
    if (f.anchor > 0 && p.close <= f.anchor) return answer('卖出复核', '已触及或跌破你设定的防守位。')
    if (rate !== null && rate <= -stop / 100 + 1e-9)
      return answer('卖出复核', '成本亏损已达到设定的 ' + stop + '% 止损线。')
    if (!p.valid) return answer('暂停判断', 'ST 或连续有效行情不足。仅能检查手填止损。')
    if (phase === '退潮') return answer('卖出复核', '进入退潮，按笔记清仓纪律核实退出。')
    if (swing && p.close < p.ma20) return answer('卖出复核', '收盘已低于 MA20，检查趋势支撑是否有效跌破。')
    if (mode === 'arc' && p.ma75 != null && p.close < p.ma75)
      return answer('卖出复核', '75A 的均线支撑已失守。')
    if (
      (mode === '520' || mode === 'bounce') &&
      (hit.includes('520 死叉') || f.days >= 5 || (rate !== null && rate >= 0.05 - 1e-9))
    )
      return answer('卖出复核', '520 出现死叉、持有满 5 日或浮盈已达 5%，复核退出。')
    if (
      hit.includes('跌破涨停阳半分位') ||
      hit.includes('收盘跌破 MA20') ||
      (f.weakRebound && p.close < p.ma10)
    )
      return answer('卖出复核', '关键支撑失守。核实原启动阳线、20 日线或 10 日线反抽失败。')
    if (
      (f.target > 0 && p.close >= f.target) ||
      ((mode === '520' || mode === 'bounce') && rate !== null && rate >= 0.02 - 1e-9)
    )
      return answer('减仓止盈', '已到计划目标或 520 止盈区间，复核分批落袋。')
    if (freeze || phase === '冰点' || phase === '高潮' || f.weight > 50)
      return answer(
        '减仓复核',
        freeze
          ? '账户触发暂停线，先控制风险。'
          : f.weight > 50
            ? '单票仓位超过笔记上限。'
            : playbook[phase].hold + '。',
      )
    if (hit.length || (swing && p.close < p.ma5) || p.modes.includes('stairs'))
      return answer(
        '减仓复核',
        hit.join('、') || (p.close < p.ma5 ? '失守 MA5，520 示例减半。' : '连续下跌，5V10 只复核底仓风险。'),
      )
    if (!f.cost || !f.anchor) return answer('等待补全', '请补全成本与原防守位，核实账户止损。')
    return answer(
      '持有观察',
      rate !== null && rate > 0
        ? '尚未触发防守，按计划上移保本位，不逆势加仓。'
        : '暂未命中离场条件，继续核验原买入逻辑。',
    )
  }
  if (freeze) return answer('暂停买入', '连亏至少 2 笔或阶段回撤达到 10%。暂停并复查，笔记示例为 3～5 天。')
  if (f.modePause) return answer('暂停买入', '该战法近 10～20 笔模式内交易触发暂停线，先在复盘日志核查样本。')
  if (f.losses < 0 || f.drawdown < 0 || f.drawdown > 100 || f.weight < 0 || f.weight > 100)
    return answer('等待更正', '仓位及回撤请输入 0～100 的正向百分数，亏损笔数不能为负。')
  if (!p.valid) return answer('暂停判断', 'ST 或最近 21 个交易日缺乏有效连续成交。')
  if (phase !== '主升' && phase !== '启动')
    return answer('等待', playbook[phase].cash + '。' + playbook[phase].watch)
  if (!mode || !p.modes.includes(mode))
    return answer(
      '等待',
      p.todayCross ? '今日仅出现金叉，等待次日收阳且高于金叉日。' : '没有选中已命中的战法。',
    )
  if (mode === 'stairs' || mode === 'bounce')
    return answer('不买入', '仅供存量底仓复核，禁止凭此信号新开仓。')
  if (p.arc === '右侧爬升待突破' && mode === 'arc') return answer('等待', '保守口径等待放量过颈线及 MA75。')
  if (swing && !p.above) return answer('不买入', '20 日线下行，波段条件不足。')
  if (hit.length || p.modes.includes('stairs')) return answer('等待', '先排除风险信号。' + hit.join('、'))
  if (rr === null) return answer('等待补全', '请填写低于收盘的防守位与高于收盘的目标价。')
  if (rr < 2 - 1e-9) return answer('放弃买入', '计划收益不足风险的两倍。')
  if ((1 - f.anchor / p.close) * 100 > stop + 1e-8)
    return answer('放弃买入', '防守位距离收盘超过单笔止损阈值。')
  const cap = phase === '启动' || ['pivot', 'retest'].includes(mode) ? 10 : 40
  if (!(f.weight > 0 && f.weight <= cap))
    return answer('调整仓位', '当前阶段或战法的模拟上限为 ' + cap + '%。')
  if (f.checks.length !== checklist.length || !f.checks.every(Boolean))
    return answer('等待确认', '请完成开仓五问，尤其是盘中承接与催化。')
  return answer(
    '模拟买入候选',
    (rr >= 3 ? '计划盈亏比达 3 倍。' : '仅达到 2 倍门槛，未达优先档。') +
      '下一交易日需重新核实价格、承接与可成交性。',
  )
}
