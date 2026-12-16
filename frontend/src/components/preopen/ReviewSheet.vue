<script setup lang="ts">
import { computed } from 'vue'
import { Check, Minus, X } from '@lucide/vue'
import { Sheet, SheetContent, SheetTitle, SheetDescription } from '@/components/ui/sheet'
import { money, num, price } from '@/lib/market'
import type { Board, Group, Morning, Result, Review } from './screen'
const {
  result: r,
  note,
  group,
  board,
  data,
} = defineProps<{ result: Result; note: Review; group: Group; board: Board; data: Morning }>()
const emit = defineEmits<{ close: [] }>()
const manual = computed(() => {
  const fields: [keyof Pick<Review, 'support' | 'orders' | 'front' | 'flow' | 'tail'>, string][] = [
    ['flow', '近 3 日主力逐日净流入且无大额流出'],
    ['support', '竞价有大单承接，无明显砸盘'],
  ]
  if (r.s.order?.stable == null) fields.push(['orders', '09:20–09:25 未匹配买量稳步增加'])
  if (!r.s.order || group.observed !== group.items.length) fields.push(['front', '未匹配买额为正且板块前 3'])
  if (r.s.high_close) fields.push(['tail', '昨日尾盘无跳水'])
  return fields
})
const sections = computed(() => [
  { name: '主线与催化', checks: r.main },
  { name: '趋势与筹码', checks: r.daily },
  { name: '竞价与资金', checks: r.auction },
  { name: '辨识度加分 · ' + r.score + ' / 4', checks: r.bonuses },
])
</script>
<template>
  <Sheet
    :open="true"
    @update:open="
      (v) => {
        if (!v) emit('close')
      }
    "
  >
    <SheetContent class="morning-drawer w-full sm:max-w-xl overflow-auto p-5">
      <SheetTitle>{{ r.s.name }} · {{ r.stage }}</SheetTitle>
      <SheetDescription
        >{{ r.s.code }} · {{ board.name }} · {{ data.trade_date }} ·
        {{ r.leader ? '连板晋级' : '首板启动' }}</SheetDescription
      >
      <div class="morning-quote panel">
        <div>
          竞价价格 <b>{{ price(r.s.quote?.price) }}</b>
        </div>
        <div>
          竞价量 <b>{{ r.s.quote ? num(r.s.quote.volume) + ' 股' : '—' }}</b>
        </div>
        <div>
          未匹配买额 <b>{{ money(r.s.order?.buy ?? null) }}</b>
        </div>
        <div>
          样本排名 <b>{{ r.s.order ? '第 ' + r.s.order.rank + ' / ' + group.observed : '—' }}</b>
        </div>
      </div>
      <small v-if="r.s.quote"
        >腾讯证券 · 报价 {{ r.s.quote.time.slice(11, 19) }} · 参考昨收
        {{ price(r.s.quote.preclose) }} 元</small
      >
      <small v-if="!r.s.quote">{{
        data.auction_at ? '未取得本股有效竞价，暂不能通过。' : '未采集最终竞价量价，暂不能通过。'
      }}</small>
      <div class="morning-review panel">
        <h3>人工核对</h3>
        <small>只填写当时已确认的信息。核对记录按日期、版本、板块和个股保存在本浏览器。</small>
        <label v-for="[field, title] in manual" :key="field"
          >{{ title }}
          <select v-model="note[field]">
            <option :value="undefined">待核对</option>
            <option value="yes">是</option>
            <option value="no">否</option>
          </select>
        </label>
        <label v-if="r.s.quote && r.s.quote.ratio == null"
          >09:25 量比<input v-model.number="note.ratio" type="number" min="0" step="0.01" placeholder="倍"
        /></label>
        <label v-if="r.s.quote && r.s.quote.imbalance == null"
          >09:25 委比（%）<input
            v-model.number="note.imbalance"
            type="number"
            min="-100"
            max="100"
            step="0.01"
            placeholder="-100 至 100"
        /></label>
        <label
          >题材业务营收占比（%）<input
            v-model.number="note.revenue"
            type="number"
            min="0"
            max="100"
            step="0.01"
            placeholder="0 至 100"
        /></label>
      </div>
      <section v-for="section in sections" :key="section.name">
        <h3>{{ section.name }}</h3>
        <div v-for="[label, actual, pass, rule] in section.checks" :key="label" class="morning-rule">
          <component
            :is="pass == null ? Minus : pass ? Check : X"
            :class="pass == null ? 'muted' : pass ? 'positive' : 'rise'"
            :aria-label="pass == null ? '未核对' : pass ? '满足' : '不满足'"
            :size="16"
          />
          <div>
            {{ label }}<small>{{ rule }}</small>
          </div>
          <b>{{ actual }}</b>
        </div>
      </section>
      <small>昨日行情取自 {{ data.previous_date }} BaoStock 收盘版本。加分项不代替必选项，缺失不加分。</small>
    </SheetContent>
  </Sheet>
</template>
