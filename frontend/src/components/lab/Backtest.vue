<script setup lang="ts">
import { ref, computed, onMounted, shallowRef } from 'vue'
import { api, pct, color, price, type Market } from '@/lib/market'
import { useDesk } from '@/lib/store'
import { Button } from '@/components/ui/button'
import { Play, SlidersHorizontal, LoaderCircle } from '@lucide/vue'
import { defaults, feeFields, type Result } from './lab'
import Ledger from './Ledger.vue'
const { market } = defineProps<{ market: Market }>()
const desk = useDesk(),
  results = shallowRef<Result[]>([]),
  index = ref(0),
  active = computed(() => results.value[index.value])
const days = computed(() => desk.dates.slice(Math.max(0, desk.current - 249), desk.current))
const params = ref({
  ...defaults(),
  start: days.value[0] || '',
  hold: 3,
  slots: 5,
  weight: 20,
  stop: 0,
  take: 0,
  strategies: ['consensus', 'breakout'],
})
const choices = ref<Record<string, string>>({}),
  mentors = ref<string[]>([]),
  error = ref(''),
  busy = ref(false),
  published = ref('')
const input = () => JSON.stringify(params.value)
const changed = computed(() => published.value && published.value !== input())
function choose(k: string) {
  const a = params.value.strategies
  if (a.includes(k)) a.splice(a.indexOf(k), 1)
  else if (a.length < 8) a.push(k)
  else desk.notify('最多同时比较 8 项')
}
async function run() {
  error.value = ''
  busy.value = true
  const copy = input()
  try {
    const response = await api<{ results: Result[] }>('/lab/backtest', 'POST', {
      ...params.value,
      run_id: market.run_id,
    })
    results.value = response.results
    published.value = copy
    index.value = 0
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
onMounted(async () => {
  try {
    const r = await api<{ strategies: Record<string, string>; mentor: string[] }>('/lab/strategies')
    choices.value = r.strategies
    mentors.value = r.mentor
    if (days.value.length) await run()
  } catch (e) {
    error.value = (e as Error).message
  }
})
</script>
<template>
  <form class="panel lab-box" @submit.prevent="run">
    <div class="lab-head">
      <div>
        <h2 class="lab-line">
          <SlidersHorizontal :size="18" class="chosen" />回测设置 <small>沪深 A 股 · 收盘选股</small>
        </h2>
        <p>截止日由顶部日历控制。信号次日开盘模拟撮合，卖出优先。</p>
      </div>
      <Button type="submit" :disabled="busy || !params.strategies.length || !days.length"
        ><LoaderCircle v-if="busy" class="animate-spin" /><Play v-else />{{
          busy ? '计算中' : '运行回测'
        }}</Button
      >
    </div>
    <fieldset :disabled="busy" class="min-w-0">
      <div class="lab-fields">
        <label
          >起始交易日<select required v-model="params.start">
            <option v-for="d in days" :key="d">{{ d }}</option>
          </select></label
        >
        <label
          >初始资金（元）<input
            required
            type="number"
            v-model.number="params.capital"
            min="1000"
            max="1000000000"
        /></label>
        <label
          >持有交易日<input required type="number" v-model.number="params.hold" min="1" max="120"
        /></label>
        <label
          >最多持股数<input required type="number" v-model.number="params.slots" min="1" max="20"
        /></label>
        <label
          >单股目标仓位（%）<input
            required
            type="number"
            v-model.number="params.weight"
            min=".01"
            max="100"
            step=".01"
        /></label>
      </div>
      <div class="lab-line lab-pills">
        <button
          type="button"
          v-for="(name, k) in choices"
          v-show="!mentors.includes(String(k))"
          :key="k"
          :aria-pressed="params.strategies.includes(String(k))"
          @click="choose(String(k))"
        >
          {{ name }}
        </button>
      </div>
      <details>
        <summary>
          野人哥战法 · 11 类形态
          <small>已选 {{ params.strategies.filter((k) => mentors.includes(k)).length }}</small>
        </summary>
        <div class="lab-line lab-pills">
          <button
            type="button"
            v-for="k in mentors"
            :key="k"
            :aria-pressed="params.strategies.includes(k)"
            @click="choose(k)"
          >
            {{ choices[k] }}
          </button>
        </div>
        <p>
          仅测试战法形态信号，按连板、成交额顺序选股。未模拟主观确认、盘中承接、情绪过滤和日志风控。5V10 及
          520 再拐头只用于已有仓位，无法单独开仓。
        </p>
      </details>
      <details>
        <summary>止盈止损、费用与成交口径</summary>
        <div class="lab-fields">
          <label
            >止损幅度 %<input required type="number" min="0" max="50" step=".1" v-model.number="params.stop"
          /></label>
          <label
            >止盈幅度 %<input required type="number" min="0" max="300" step=".1" v-model.number="params.take"
          /></label>
          <label v-for="[k, title] in feeFields" :key="k"
            >{{ title }}<input type="number" required min="0" max="100" step=".01" v-model.number="params[k]"
          /></label>
        </div>
        <p>
          止盈止损填 0 关闭。收盘触发后次日开盘尝试退出，未成交则下个收盘再判断。1 基点 =
          0.01%。费用为模拟参数，滑点作为金额扣减。按信号日收盘和账户权益估算买入股数，次日跳空会改变实际权重。涨停不买、跌停不卖，ST、停牌及上市初期跳过。普通股以百股为单位，科创板至少
          200 股。除权差额按原股数计入不可用权益。
        </p>
      </details>
    </fieldset>
    <p v-if="!days.length" class="lab-warn">至少需要两个已发布交易日。请在顶部选择更晚的日期。</p>
    <p v-if="busy" role="status">正在按日期回放，首次计算野人哥战法需要逐日核对形态…</p>
    <p v-if="error" class="lab-warn" role="alert">{{ error }}</p>
    <p v-if="changed" class="lab-warn">设置已变化，以下仍为上次运行的结果。</p>
  </form>
  <template v-if="active">
    <section class="panel lab-box">
      <div class="lab-head">
        <h3>策略对比 <small>选择一行查看明细</small></h3>
        <small>{{ active.curve[0].day }} — {{ active.day }} · {{ active.curve.length }} 个交易日</small>
      </div>
      <div class="lab-table">
        <table>
          <thead>
            <tr>
              <th>策略</th>
              <th>净收益率</th>
              <th>最大回撤</th>
              <th>胜率</th>
              <th>信号</th>
              <th>买入 / 平仓</th>
              <th>交易股票</th>
              <th>未成交</th>
              <th>沪深 300</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="(r, i) in results"
              :key="r.strategy"
              :class="{ picked: i === index }"
              @click="index = i"
            >
              <td>
                <button @click="index = i">{{ r.title }} {{ i === index ? '›' : '' }}</button>
                <small v-if="r.skipped" class="lab-warn"> 跳过 {{ r.skipped }} 日</small>
              </td>
              <td :class="color(r.stats.return_rate)">{{ pct(r.stats.return_rate) }}</td>
              <td class="fall">{{ pct(r.stats.drawdown) }}</td>
              <td>{{ pct(r.stats.win_rate, 1, false) }}</td>
              <td>{{ r.skipped === r.curve.length ? '—' : r.signals }}</td>
              <td>{{ r.stats.buys }} / {{ r.stats.closed }}</td>
              <td>{{ r.stats.unique }}</td>
              <td>{{ r.stats.unfilled }}</td>
              <td>{{ pct(r.stats.benchmark) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p>
        {{ active.title }} · 期末总资产 {{ price(active.equity) }} 元，期末持仓
        {{ Object.keys(active.positions).length }}
        只。净值按收盘估值，胜率只含平仓。样本内历史重建，短区间无法说明未来表现。
      </p>
      <p v-if="active.skipped" class="lab-warn">
        其中 {{ active.skipped }} 天缺少信号依据或策略暂停，详见下方提示。
      </p>
    </section>
    <Ledger :state="active" />
  </template>
</template>
