import { money, num, pct, price } from '@/lib/market'

export type Board = {
  id: string
  name: string
  change: number
  flow: number
  change_rank: number
  flow_rank: number
  both: boolean
}

export type Member = {
  code: string
  name: string
  close: number
  volume: number
  turn: number | null
  height: number
  hits: number
  history: boolean
  ma5: number | null
  ma10: number | null
  ma20: number | null
  prior20: number | null
  decline: boolean
  high_close: boolean
  quote: {
    price: number
    preclose: number
    volume: number
    amount: number
    imbalance: number | null
    ratio: number | null
    derived?: boolean
    time: string
  } | null
  order: { buy: number; rank: number; stable: boolean | null; samples: number } | null
}

export type Group = {
  id: string
  height: number
  first: number
  ladder: boolean
  observed: number
  total: number
  priced: number
  items: Member[]
}

export type Morning = {
  trade_date: string
  previous_date: string | null
  run_id: string
  as_of: string
  status: 'ready' | 'holiday' | 'unknown' | 'missing' | 'stale'
  phase: 'before' | 'indicative' | 'final' | 'review'
  ranks: null | {
    total: number
    valid: number
    source: string
    as_of: string
    boards: Board[]
    days: string[]
  }
  auction_at: string | null
  last_observed: string | null
  groups: Group[]
  coverage: { expected: number; valid: number }
  warnings: string[]
}

export type Review = {
  flow?: string
  support?: string
  orders?: string
  front?: string
  revenue?: number | ''
  tail?: string
  ratio?: number | ''
  imbalance?: number | ''
}

export type Check = [string, string, boolean | null, string]
const answer = (value?: string) => (value === 'yes' ? true : value === 'no' ? false : null)
const verdict = (v: boolean | null) => (v == null ? '待核对' : v ? '通过' : '未通过')
const manual = (value?: string) => '人工 · ' + verdict(answer(value))
const entered = (n: number | '' | undefined, min: number, max: number) =>
  typeof n === 'number' && n >= min && n <= max ? n : null

export function evaluate(s: Member, g: Group, catalyst: string, note: Review = {}) {
  const leader = s.height > 0
  const [low, high, turnMin, turnMax, minRatio] = leader ? [2, 5, 3, 8, 3] : [1.5, 4, 2, 6, 2]
  const q = s.quote
  const gap = q && (Math.round(q.price * 100) - Math.round(q.preclose * 100)) / Math.round(q.preclose * 100)
  const share = q && q.volume / s.volume
  const ratio = q && (q.ratio ?? entered(note.ratio, 0, 1e6))
  const imbalance =
    q && (q.imbalance ?? (entered(note.imbalance, -100, 100) == null ? null : Number(note.imbalance) / 100))
  const daily: Check[] = [
    ['昨日连板', s.height ? s.height + ' 连板' : '未封板', s.height <= 2, '未封板看首板，1 或 2 板看晋级'],
    ['日线窗口', s.history ? '完整' : '数据不足', s.history, '近 21 日连续有效'],
    [
      '昨收站上 MA20',
      price(s.close) + ' / ' + price(s.ma20),
      s.ma20 != null && s.close > s.ma20 + 1e-10,
      '昨收 > MA20',
    ],
    [
      'MA20 向上',
      price(s.prior20) + ' → ' + price(s.ma20),
      s.ma20 != null && s.prior20 != null && s.ma20 > s.prior20 + 1e-10,
      '较前一交易日上升',
    ],
    [
      '短均线多头',
      price(s.ma5) + ' / ' + price(s.ma10),
      s.ma5 != null && s.ma10 != null && s.ma5 > s.ma10 + 1e-10,
      'MA5 > MA10',
    ],
    ['连续大跌', s.decline ? '连续大跌' : '未触发', !s.decline, '排除连续 3 日各跌 ≥3%'],
    [
      '昨日换手率',
      pct(s.turn, 2, false),
      s.turn == null ? null : s.turn >= turnMin / 100 && s.turn <= turnMax / 100,
      turnMin + '% – ' + turnMax + '%',
    ],
  ]
  const orders = s.order
  const stable = orders?.stable ?? answer(note.orders)
  const complete = g.observed === g.items.length && !!orders
  const front = complete ? orders.buy > 0 && orders.rank <= 3 : answer(note.front)
  const auction: Check[] = [
    [
      '竞价涨幅',
      pct(gap),
      gap != null ? gap >= low / 100 && gap <= high / 100 : null,
      low + '% – ' + high + '%',
    ],
    [
      '竞价量比',
      price(ratio),
      ratio != null ? ratio > minRatio : null,
      '> ' + minRatio + (q?.derived ? ' · 近五日竞价均量口径' : q?.ratio ? ' · 腾讯证券' : ' · 人工核对'),
    ],
    [
      '竞价量 / 昨量',
      pct(share, 2, false),
      share != null ? share >= 0.05 : null,
      '≥5% · 昨量 ' + num(s.volume) + ' 股',
    ],
    ['竞价成交额', money(q?.amount ?? null), q && q.amount >= 5e7, '≥5000 万元'],
    ['五档委比', pct(imbalance), imbalance != null ? imbalance > 0.6 : null, '>60%'],
    [
      '未匹配买量递增',
      orders?.stable != null ? orders.samples + ' 次采样' : manual(note.orders),
      stable,
      '09:20–09:25 无回落且末值更大',
    ],
    [
      '板块未匹配买额',
      complete ? money(orders.buy) + ' · 第 ' + orders.rank : manual(note.front),
      front,
      '买额为正且板块前 3',
    ],
    ['大单承接', manual(note.support), answer(note.support), '大单托底，无明显砸盘'],
    ['个股主力净额', manual(note.flow), answer(note.flow), '近 3 日逐日净流入，无大额流出'],
  ]
  const main: Check[] = [
    ['板块梯队', g.height + ' 板 · 首板 ' + g.first, g.ladder, '高度 ≥2 板且首板 ≥2 只'],
    ['隔夜催化', catalyst || '待核对', catalyst ? catalyst !== '无催化' : null, '政策、行业、订单或涨价'],
  ]
  const revenue = entered(note.revenue, 0, 100)
  const bonuses: Check[] = [
    ['空间高度', s.height + ' 板', s.height > 0 && s.height === g.height, '板块并列最高也计入'],
    [
      '题材营收',
      revenue == null ? '待核对' : revenue + '%',
      revenue == null ? null : revenue > 30,
      '占比 >30%',
    ],
    ['历史涨停', s.hits + ' 次', s.hits >= 2, '近 20 日 ≥2 次'],
    [
      '尾盘抗压',
      s.high_close ? manual(note.tail) : '收盘偏低',
      s.high_close ? answer(note.tail) : false,
      '昨收在日内上方 20% 且尾盘无跳水',
    ],
  ]
  const checks = [...main, ...daily, ...auction]
  const failed = checks.filter((x) => x[2] === false)
  const missing = checks.filter((x) => x[2] == null)
  const stage = failed.length ? '未通过' : !q ? '待竞价' : missing.length ? '待核对' : '已通过'
  const score = bonuses.filter((x) => x[2] === true).length
  return {
    s,
    leader,
    gap,
    ratio,
    share,
    imbalance,
    daily,
    auction,
    main,
    bonuses,
    failed,
    missing,
    stage,
    score,
    dailyPass: daily.every((x) => x[2] === true),
  }
}
export type Result = ReturnType<typeof evaluate>
