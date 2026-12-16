export type Phase = '冰点' | '启动' | '主升' | '高潮' | '退潮' | '分歧待定'
export type Brief = {
  code: string
  name: string
  height: number
  pct: number
  time: string | null
  opened: number | null
}
export type Sector = {
  name: string
  up: number
  first: number
  mid: number
  one: number
  prev: number
  carry: number
  old: number
  gap: number | null
  avg: number
  amount: number
  size: number
  early: number
  early_first: number
  recent: number[]
  previous_leaders: (Brief & { gap: number; previous: number })[]
  followers: Brief[]
  old_names: Brief[]
  timed: number
  pioneer: Brief | null
  leader: Brief
  core: Brief | null
  ladder: boolean
  members: Brief[]
  height: number
}
export type Stats = {
  phase: Phase
  tone: string
  up: number
  down: number
  first: number
  height: number
  prev_height: number
  previous_down: number
  previous_up: number
  all_previous_up: number
  prior_seals: number
  nuclear: number
  middle_down: number
  broken: number
  broken_names: Brief[]
  one: number
  accelerating: number
  loss: number
  losses: number
  premium: number | null
  continued: number
  hot: number
  ladder: boolean
  capacity: boolean
  new: boolean
  seals: number
  classified: number
  sample: number
  asof: string | null
  cover: number
}
export type Notes = {
  day: string
  run_id: string
  stats: Stats
  groups: Sector[]
  segments: { name: string; count: number; codes: Brief[] }[]
  timeline: { day: string; up: number; down: number; height: number }[]
  leaders: Brief[]
  negative: Brief[]
  modes: { id: string; title: string; count: number }[]
  risk_count: number
}
export type Pick = {
  code: string
  name: string
  close: number
  pct: number | null
  industry: string
  height: number
  above: boolean
  ma5: number
  ma10: number
  ma20: number
  ma75: number | null
  gap: number
  high20: number
  low: number
  position: number
  half: number | null
  arc: string
  arcStop: number | null
  firstTime: string | null
  opened: number | null
  pivotStop: number
  stopLow: number
  divLow: number
  launchHalf: number
  prevHeight: number
  valid: boolean
  board: boolean
  amount: number
  ret5: number
  trading: number
  st: number
  todayCross: boolean
  top: boolean
  weakTrend: boolean
  drawdown: number
  volumePrice: string
  stage: string
  modes: string[]
  risks: string[]
  q: number | null
  cap: number | null
  sector: string | null
}
export const stages: Phase[] = ['冰点', '启动', '主升', '高潮', '退潮']
export const playbook: Record<
  Phase,
  { cash: string; hold: string; watch: string; size: string; condition: string }
> = {
  冰点: {
    cash: '空仓等待',
    hold: '优先防守，检查止损',
    watch: '等跌停收敛、高度不再下降，再看新方向的首板。',
    size: '0 或不超过 5%',
    condition: '最高不超过 3 板，跌停至少 10 家，且出现昨涨今跌停、跌停达 20 家或负反馈率达 10% 之一。',
  },
  启动: {
    cash: '观察轻仓试错点',
    hold: '留强去弱，等次日验证',
    watch: '核对新题材的催化、率先封板者及老龙是否止跌，次日再看溢价。',
    size: '5%～10%',
    condition: '行业昨日涨停不足 3 家、今日首板至少 3 家，同时全市场跌停减少且高标未出现断板风险。',
  },
  主升: {
    cash: '等分歧后确认买点',
    hold: '强势持有，破锚退出',
    watch: '优先核对主线核心的首分歧承接或次日弱转强，不追连续缩量加速。',
    size: '20%～40%，单票上限 50%',
    condition: '最高至少 4 板，所在行业有首板、中位和放量容量候选，全市场跌停少于 5 家且无高标断板风险。',
  },
  高潮: {
    cash: '不追高，暂缓买入',
    hold: '去弱留强，分批止盈',
    watch: '留意一字板、后排集中补涨和高标断板。持有者优先检查弱票，空仓者等分歧。',
    size: '逐步降至 20%～30%',
    condition: '单一行业至少 5 股涨停，全市场至少 3 只一字板或至少 2 只缩量连板。需人工排查鱼尾。',
  },
  退潮: {
    cash: '停止新开仓',
    hold: '优先卖出，检查退出条件',
    watch: '不抄底、不接力、不摊低成本。等高标止跌、中位负反馈消退后重评。',
    size: '0，空仓',
    condition:
      '高标放量或大跌断板，同时中位跌停至少 2 只、昨涨今跌停至少 1 只或负反馈率超 30% 之一。负反馈率超 30% 且跌停至少 10 只也触发。',
  },
  分歧待定: {
    cash: '等待确认',
    hold: '按原防守位检查持仓',
    watch: '证据尚不齐全。等板块晋级和主线承接，不把单日上涨当成开仓条件。',
    size: '不新增风险',
    condition: '未满足五阶段的组合条件，或行业数据不足以定性。此项为程序的保留判断。',
  },
}
// Page references are physical pages in the provided PDF, including its cover.
export const rules: Record<string, [string, string, string]> = {
  first: [
    '14、22、29',
    '同业至少 3 股涨停，标的连板 ≥4，量比 ≥1.5，发生开板后仍收板。',
    '核实是否首次良性分歧、真龙带动与尾盘承接。分歧日低点是防守位，隔日不及预期则撤销。',
  ],
  weak: [
    '9–10、16、29–30',
    '昨板曾打开或量比 ≥1.5，今日高开 2%～5%、量比 >1 且收阳，同业至少 3 股涨停。',
    '复核 9:20—9:25 吃单、开盘带量翻红或回封。强板次日平低开且无承接，优先退出。',
  ],
  wave: [
    '11、29、31',
    'MA20 转升且此前三日涨幅 ≤1%，MA5 金叉或距 MA10 不足 1%，出现放量突破或震仓候选。',
    '周月线低位、基本面、首根大阳和 60 分钟量价须另核对。MA20 下行不做波段。',
  ],
  pull: [
    '11、27、29',
    'MA20 不下行、MA5 ≥ MA10，低点落在 MA10/20 的 −2% 至 +1%，收回均线，量比 <0.8，收阳或小实体。',
    '核对前一波启动和筹码。优先趋势中军，破 20 日线退出。',
  ],
  pivot: [
    '16、30',
    '低点较此前 60 日高点回撤 15%～30%。近地量阳线下影超过实体 1.5 倍且至少为昨收的 1%，或昨日近地量小实体（≤1%）缩量后今日放量反包。',
    '地量取近 10 日最小量的 1.15 倍以内。复核支撑及分时收回均价。笔记两处防守口径分别是当日最低、低点下方 0.5%。',
  ],
  retest: [
    '30–31',
    '同业至少 3 股涨停。涨停阳线后 1～3 日缩量守住实体中点，昨日小实体或收阳，今日放量越过 MA5 或平台。',
    '排除烂板、尾盘偷袭及跟风。退潮弃用。失守半分位退出，笔记另给止跌低点下方 5% 作参考。',
  ],
  old: [
    '14、26',
    '窗口内曾至少 5 连板，排除近 5 日，现处首板或未封板，量比 ≥1.2、上涨并站上 MA5，同业涨停 ≥3。',
    '复核底部支撑、二次催化与两只以上助攻。放量过前高才看二波，高位爆量未封不追。',
  ],
  through: [
    '14、27',
    '近 20 日内较早出现过 3 连板，今日位居最高连板且有同业响应。',
    '这只是线索。需核实跨越旧周期、扛过冰点，在新题材启动时领涨，掉队即失效。',
  ],
  break: [
    '24–25、39',
    '量比 1.5～2.5，收阳突破此前 20 日最高，上影不超过实体一半，同业至少 3 只涨停。',
    '核对底部或充分换手。后续缩量回踩守住阳线实体中点再确认。高位长上影、孤立无量突破应排除。',
  ],
  '520': [
    '41',
    '昨日 MA5 从下向上穿 MA20，MA20 不下降，昨日量比 >1，今日收阳且高于昨收和 MA20。',
    '当天金叉不确认。死叉为卖出信号，失守 MA5 减半、破 MA20 退出。笔记示例为 5 日内、2%～5% 止盈。',
  ],
  bounce: [
    '41',
    '昨日 MA5 回落至 MA20 上方 1.5% 内且缩量，今日 MA5 再上拐，MA20 不下降。',
    '限原有盈利仓复核，不能当作亏损补仓依据。',
  ],
  stairs: [
    '41–42',
    '连续 5 日下跌，或近 5 日跌幅超过 10%。原文未指定第二项区间，此处取 5 日。',
    '仅作被套底仓风险提示。原文第 1～3 日先卖后观察 −3%～−5% 回接，第 4～5 日按转强或成本位减半。正 T 顺序相反。需核实可卖量、流动性、费用与基本面，单边下行可能扩大亏损。',
  ],
  arc: [
    '43–44',
    '此前 75 日分三段，左降右升，中段均价及均量最低、振幅 ≤20%。分右侧爬升、量比 ≥1.5 突破右段高点及 MA75、缩量回踩两日守颈线。',
    '形态是近似筛查。复核至少三个月弧形与量能，原文亦提周线版本。跌破弧底或 MA75 失效。颈线与底部之差仅作量度参考。',
  ],
  risk: [
    '18、32、39、41–44',
    '按死叉、破均线、跌破涨停阳中点、昨强今弱、上影、缩量加速和高位滞涨等条件筛选。',
    '分清预警和退出。破锚、买入逻辑失效与个人止损优先，只有已持仓才涉及卖出。',
  ],
  gainers: ['28、35', '当日满足有效窗口的涨幅前 50 只。', '按题材逐一核实角色，区别真龙、中军和跟风。'],
  watch: [
    '19、35、40',
    '仅展示本人自选且在当日名单内的股票。',
    '自选不等同于持仓。输入交易计划，按锚定点检查。',
  ],
}
export const checklist = [
  '属于事先写下的交易模式，买点已核实',
  '周期、板块梯队和个股角色允许本次操作',
  '防守位清楚，能接受并执行止损',
  '已排除鱼尾、消息追高和盘中承接不足',
  '仓位按试错、确认递进，未满仓或逆势补仓',
]
export const chapters = [
  [
    '体系与纪律',
    '7–10、20–21、34–35',
    '先看情绪与流动性，再看资金是否形成合力。事件级别、容量、梯队和所处周期共同决定题材质量。盘前写清选股、买点、仓位、止盈止损，避开贪婪、恐惧、侥幸和成本锚定。空仓、错过与计划内亏损都允许。',
  ],
  [
    '主线五步与四项共振',
    '13–15、23、26',
    '核实政策或事件级别 → 早盘 30～60 分钟首板群和板块突破 → 百亿中军量价配合 → 老龙异动 → 次日溢价与晋级。再核对板块效应、龙头表现、指数环境、机构资金。行业聚集只提供线索。',
  ],
  [
    '角色辨识',
    '14、26–28',
    '空间龙要有高度、带动性、辨识度。最早封板只算先锋。中军要有容量和稳定趋势。补涨起步更晚，高度常受龙头约束，笔记提及 50%～70% 作观察尺度。穿越须跨周期验证。主线退潮时不接缩量补涨。',
  ],
  [
    '四阶段与洗盘识别',
    '11、24–25、39',
    '低位横盘且低点抬高观察建仓，成本区震荡 3～5 日或振幅达 8% 留下影观察洗盘，沿 5/10 日线创高观察拉升，高位巨量滞涨观察派发。按位置、分时、K 线、量能、板块、锚点六项区分，不能凭日线判定主力意图。',
  ],
  [
    '六类量价组合',
    '11–12、25、39',
    '放量涨看启动或赶顶，缩量涨看锁筹或高位背离。放量跌看低位恐慌或高位派发，缩量跌须守住支撑。放量平看低位吸筹或高位滞涨，缩量平等待选择方向。结合位置复核地量之后的倍量阳线。',
  ],
  [
    '盘前预期与盘口',
    '9–10、16、25、29–30',
    '强板次日高开 1%～3% 可符合预期，分歧后高开走强可能超预期。强板低开、同业涨而独弱或竞价萎缩属警报。回落低点抬高、两次回踩守住、缩量后放量收回为承接线索。持续扫单下破、挂单不补或反弹无量需警惕。',
  ],
  [
    '鱼尾与量化轮动',
    '16–17、23、38',
    '一字潮、后排补涨、缩量加速、舆论过热及高标爆量断板并存时，防范一致后分歧。避开秒拉脉冲、末端轮动和退潮热门首板，复查支撑、次日溢价及封板质量。',
  ],
  [
    '卖点及仓位',
    '9、18、22–23、32–33、39',
    '单笔止损区间 5%～7%，破锚或逻辑失效优先。浮盈后上移防守，偏离、放量长上影先减，破 10 日线反抽无力、破 20 日线或启动阳半分位检查退出。试错 5%～10%，确认 20%～30%，单票不超过 50%，同时关注 2～3 只。',
  ],
  [
    '账户与纠错',
    '18–19、33、35–38',
    '连亏 2～3 笔降仓或暂停 3～5 天，阶段回撤 10%～15% 暂停。模式外买错及时退出，卖飞只等模式再现，节奏错暂停新开，系统错冻结复查。10～20 笔期望为负或胜率低于 30% 且盈亏比差时复盘样本。',
  ],
  [
    '复盘流程',
    '18–19、28、35–40',
    '每日用 30～60 分钟归类涨跌停与梯队、核验持仓、扫描自选和涨幅前 50、记录偏差并写次日计划。周月复盘看模式内胜率、盈亏比、连亏和模式外损失。先做开仓三问，再补鱼尾和仓位两问。',
  ],
]
