<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import { Button } from '@/components/ui/button'
import { Plus, Trash2 } from '@lucide/vue'
import { pct, price } from '@/lib/market'
import { recordKey, empty, readDay, readTrades, statistics, monday, reviewMode } from './records'
import type { Notes } from './notebook'
const { data } = defineProps<{ data: Notes }>()
const day = data.day,
  note = ref(empty()),
  status = ref('自动保存到当前浏览器'),
  blocked = ref(false),
  confirm = ref(false)
try {
  note.value = readDay(day)
} catch {
  status.value = '无法读取原日志。保护原数据，暂不覆盖。'
  blocked.value = true
}
const fields = [
  ['theme', '热点与催化', '事件级别、板块扩散、首封与梯队'],
  ['role', '角色和资金', '谁是核心、中军、补涨？有何证据？'],
  ['position', '持仓与偏差', '原防守位、执行偏差、纠错动作'],
  ['plan', '下一交易日计划', '开盘预期、买点、仓位、退出与失效条件'],
] as const
const fixes: Record<string, string> = {
  计划内: '按计划复盘',
  买错: '核实模式外交易，及时纠错',
  卖错: '记录卖出依据，等买点再现',
  节奏错: '暂停新开仓，重新核对情绪节点',
  系统错: '冻结该模式并复查近 10～20 笔',
}
function add() {
  note.value.trades.push({ name: '', mode: '', result: null, outside: false, error: '计划内' })
}
function clear() {
  note.value = empty()
  confirm.value = false
}
watch(
  note,
  () => {
    if (blocked.value) return
    try {
      const content = JSON.stringify(note.value)
      if (content === JSON.stringify(empty())) localStorage.removeItem(recordKey(day))
      else localStorage.setItem(recordKey(day), content)
      status.value = '已保存到当前浏览器'
    } catch {
      status.value = '保存失败，请检查浏览器存储空间'
    }
  },
  { deep: true, flush: 'sync' },
)
const weekly = computed(() => statistics(readTrades(day, monday(day), note.value)))
const monthly = computed(() => statistics(readTrades(day, day.slice(0, 7) + '-01', note.value)))
const all = computed(() => readTrades(day, '', note.value))
const last = computed(() => statistics(all.value.filter((t) => !t.outside).slice(-20)))
const streak = computed(() => statistics(all.value).streak)
const reviews = computed(() =>
  data.modes.map((m) => ({ ...m, ...reviewMode(all.value, m.id) })).filter((m) => m.total),
)
</script>
<template>
  <div class="mn-stack">
    <section class="panel mn-box">
      <div class="spread">
        <h3>{{ day }} · 收盘复盘</h3>
        <small aria-live="polite">{{ status }}</small>
      </div>
      <p>
        {{ data.stats.phase }} · {{ data.stats.up }} 涨停 / {{ data.stats.down }} 跌停 ·
        {{
          data.groups
            .slice(0, 3)
            .map((g) => g.name)
            .join('、') || '热点待核实'
        }}
      </p>
      <div class="mn-fields">
        <label v-for="[id, title, hint] in fields" :key="id"
          >{{ title }}<textarea v-model="note[id]" :placeholder="hint" :disabled="blocked" rows="3" />
        </label>
      </div>
    </section>
    <section class="panel mn-box">
      <div class="spread">
        <h3>已结束的交易</h3>
        <Button size="sm" @click="add" :disabled="blocked"><Plus />记录一笔</Button>
      </div>
      <p>按平仓先后填写，净盈亏使用扣除费用后的金额（元）。缺少名称或金额的记录不参与统计。</p>
      <div v-for="(row, i) in note.trades" :key="i" class="mn-entry">
        <div class="mn-trade">
          <label>股票<input type="text" v-model="row.name" placeholder="名称或代码" /></label>
          <label
            >战法<select v-model="row.mode">
              <option value="">其他</option>
              <option v-for="m in data.modes" :key="m.id" :value="m.id">{{ m.title }}</option>
            </select></label
          >
          <label
            >净盈亏（元）<input
              type="number"
              step="0.01"
              v-model.number="row.result"
              placeholder="亏损填负数"
          /></label>
          <label
            >执行复查<select v-model="row.error">
              <option v-for="(_, key) in fixes" :key="key">{{ key }}</option>
            </select></label
          >
          <label class="mn-check"><input type="checkbox" v-model="row.outside" />模式外</label>
          <button aria-label="删除本笔" class="ghost-action" @click="note.trades.splice(i, 1)">
            <Trash2 />
          </button>
        </div>
        <p v-if="row.error !== '计划内'" class="mn-alert">{{ fixes[row.error] }}</p>
      </div>
      <div class="mn-pair">
        <div class="mn-call" v-for="(item, i) in [weekly, monthly]" :key="i">
          <h3>
            {{ i ? '本月' : '本周' }}至今 <small>共 {{ item.count }} 笔 · 模式内 {{ item.total }} 笔</small>
          </h3>
          <p>
            模式内胜率 {{ pct(item.rate, 1, false) }} · 平均盈利 / 平均亏损 {{ price(item.rr) }}<br />单笔期望
            {{ price(item.mean) }} 元 · 模式外损失 {{ price(item.outside) }} 元 · 最大连亏 {{ item.max }} 笔
          </p>
        </div>
      </div>
      <template v-if="reviews.length">
        <h3>分战法复查 <small>各取最近 20 笔模式内交易</small></h3>
        <div v-for="r in reviews" :key="r.id" class="mn-spread">
          <span>{{ r.title }} · {{ r.total }} 笔</span>
          <b :class="{ 'mn-alert': r.pause }"
            >胜率 {{ pct(r.rate, 1, false) }} · 盈亏比 {{ price(r.rr) }} · 期望 {{ price(r.mean) }} 元
            {{ r.pause ? ' · 暂停复查' : r.total < 10 ? ' · 样本不足' : '' }}</b
          >
        </div>
      </template>
      <p v-if="streak >= 2" class="mn-alert">已连亏 {{ streak }} 笔，按笔记降低风险，暂停并复盘 3～5 天。</p>
      <p
        v-if="last.total >= 10 && ((last.mean ?? 0) < 0 || ((last.rate ?? 0) < 0.3 && (last.rr ?? 0) < 2))"
        class="mn-alert"
      >
        近 {{ last.total }} 笔模式内交易期望为负，或胜率及盈亏比较低。暂停并复查策略。
      </p>
      <p>
        仅汇总截至所选日期的本机记录。胜率分母包含保本，期望为模式内平均净盈亏。缺少盈利或亏损时不计算盈亏比。连亏含模式外交易。
      </p>
      <div class="row-end" v-if="confirm">
        <button class="ghost-action" @click="confirm = false">取消</button
        ><button class="ghost-action rise" @click="clear">确认清空当日</button>
      </div>
      <button v-else class="ghost-action" :disabled="blocked" @click="confirm = true">清空当日日志</button>
    </section>
  </div>
</template>
