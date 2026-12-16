<script setup lang="ts">
import { ref, watch, computed } from 'vue'
import { Dialog, DialogContent, DialogTitle, DialogDescription } from '@/components/ui/dialog'
import { Command, CommandInput, CommandList, CommandItem, CommandGroup } from '@/components/ui/command'
import { Button } from '@/components/ui/button'
import { api, type Match, color, pct, num, price } from '@/lib/market'
import { useDesk } from '@/lib/store'
const d = useDesk(),
  m = computed(() => d.market)
const labels = { basis: '市场环境依据', source: '数据中心', settings: '策略设置', search: '搜索股票' }
const disabled = ref<string[]>([])
const results = ref<Match[]>([])
let ticket = 0
async function search(q = '') {
  const t = ++ticket
  try {
    const res = await api<{ items: Match[] }>(
      '/stocks/search?run_id=' + m.value?.run_id + '&q=' + encodeURIComponent(q),
    )
    if (ticket === t) results.value = res.items
  } catch (e) {
    d.fail(e)
  }
}
watch(
  () => d.dialog,
  (value) => {
    if (value === 'settings') disabled.value = [...(m.value?.disabled || [])]
    if (value === 'search') void search()
  },
)
function toggle(key: string) {
  disabled.value = disabled.value.includes(key)
    ? disabled.value.filter((x) => x !== key)
    : [...disabled.value, key]
}
</script>
<template>
  <Dialog
    :open="!!d.dialog"
    @update:open="
      (v) => {
        if (!v) d.dialog = ''
      }
    "
  >
    <DialogContent class="modal">
      <DialogTitle>{{ labels[d.dialog || 'source'] }}</DialogTitle>
      <DialogDescription>{{ m?.date || '本地工作台' }} · 沪深 A 股 · 收盘研究</DialogDescription>
      <Command v-if="d.dialog === 'search'" class="lookup">
        <CommandInput
          remote
          placeholder="输入名称、代码或拼音首字母"
          @input="search(($event.target as HTMLInputElement).value)"
        />
        <CommandList class="max-h-[52vh]">
          <CommandGroup>
            <CommandItem v-for="r in results" :key="r.code" :value="r.code" @select="d.open(r.code)">
              <b>{{ r.name }}</b><small>{{ r.code }}</small
              ><span class="sr-only">{{ r.spell }}</span
              ><span class="ml-auto">{{ price(r.close) }}</span
              ><span class="w-20 text-right" :class="color(r.pct)">{{ pct(r.pct) }}</span>
            </CommandItem>
          </CommandGroup>
          <p v-if="!results.length" class="empty">当日没有匹配的股票</p>
        </CommandList>
      </Command>
      <template v-if="d.dialog === 'basis' && m">
        <div class="facts">
          <div>
            <span>市场环境</span><b>{{ m.state }}</b>
          </div>
          <div>
            <span>上涨股票 / 当日可交易</span
            ><b>{{ num(m.rising) }} / {{ num(m.active) }} · {{ pct(m.rising / m.active, 1, false) }}</b>
          </div>
          <div>
            <span>站上 20 日线 / 研究池</span
            ><b>{{ num(m.above) }} / {{ num(m.eligible) }} · {{ pct(m.above / m.eligible, 1, false) }}</b>
          </div>
          <div>
            <span>日涨跌幅中位数</span><b :class="color(m.median)">{{ pct(m.median) }}</b>
          </div>
          <div>
            <span>研究池 5 日平均收益</span><b :class="color(m.mean5)">{{ pct(m.mean5) }}</b>
          </div>
        </div>
        <p>
          两项占比均达到 60% 判为强势，均低于 40% 判为偏弱，其他情况为中性。仪表指针表示两项占比的平均值。
        </p>
        <p>
          上涨占比包含平盘，剔除 ST、停牌、无成交或价格无效的股票。研究池还要求最近 61
          个交易日有连续有效成交。
        </p>
      </template>
      <template v-if="d.dialog === 'source'">
        <div v-if="m" class="facts">
          <div>
            <span>数据源</span><b>{{ m.source }} · 免费</b>
          </div>
          <div>
            <span>当日完整日线</span><b>{{ num(m.coverage.valid) }} / {{ num(m.expected) }}</b>
          </div>
          <div>
            <span>停牌 / ST（可能重叠）</span><b>{{ m.halt }} / {{ m.st }}</b>
          </div>
          <div>
            <span>有效成交不足 61 日</span><b>{{ num(m.active - m.eligible) }} 只</b>
          </div>
          <div>
            <span>计算区间</span><b>{{ m.window_start }} 至 {{ m.date }}</b>
          </div>
          <div v-if="m.adjustments != null">
            <span>区间内已核验除权记录</span><b>{{ num(m.adjustments) }} 条</b>
          </div>
          <div>
            <span>已发布</span><b>{{ d.dates.length }} 个交易日</b>
          </div>
          <div>
            <span>本地采集</span><b>{{ m.as_of.slice(0, 19).replace('T', ' ') }}</b>
          </div>
          <div>
            <span>结果版本</span><b>{{ m.version }} · {{ m.run_id.slice(0, 8) }}</b>
          </div>
        </div>
        <p>
          收盘行情按交易日串行下载并本地缓存。首次补齐 90 个交易日，前 80
          日用于指标计算。收盘结果均为历史重建，不含北交所。列表和个股详情可另开“盘中行情”，
          由腾讯证券提供免费快照，可能延迟，仅供本地研究，不参与策略计算。
        </p>
        <p>“重新获取”会复查最近收盘日的名单、基准和日线。若校验失败，保留上一份完整结果。</p>
        <label
          v-for="[key, text] in [
            ['dragon', '补充东方财富龙虎榜和买卖席位'],
            ['themes', '补充自在量化的涨停题材归因'],
            ['history', '扩展回测历史（同步 110 日，发布最近 30 日）'],
          ]"
          :key="key"
          class="flex items-center gap-2 text-sm"
        >
          <input
            type="checkbox"
            :checked="key === 'history' ? d.extended : d.extra.includes(key)"
            @change="d.toggleSource(key)"
          />{{ text }}
        </label>
        <label class="flex items-start gap-2 text-sm">
          <input
            class="mt-1"
            type="checkbox"
            :checked="d.seals"
            @change="d.setSeals(($event.target as HTMLInputElement).checked)"
          />
          更新时补充免费封板明细（AKShare · 东方财富，仅供学术研究）。首次由 uv
          安装隔离依赖，关闭后仍可查看已有快照。
        </label>
        <div class="row-end">
          <Button
            :disabled="d.busy || (!!d.pendingDay && d.todayStatus === 'before_close')"
            @click="d.start(undefined, true)"
            >重新获取最新收盘数据</Button
          >
        </div>
      </template>
      <template v-if="d.dialog === 'settings' && m">
        <div class="setting-list">
          <button
            v-for="r in m.strategies"
            :key="r.id"
            role="switch"
            :aria-checked="!disabled.includes(r.id)"
            :disabled="r.id === 'momentum' && m.benchmark20 == null"
            @click="toggle(r.id)"
          >
            <span
              ><b>{{ r.title }}</b
              ><small>{{ r.desc }}</small></span
            ><i />
          </button>
        </div>
        <p>
          评分使用{{ m.factors.join('、') }}，按当日研究池百分位等权计算，每项最高 12.5
          分。策略开关只改变当日命中与共振结果。
        </p>
        <div class="row-end">
          <Button variant="ghost" @click="disabled = m.benchmark20 == null ? ['momentum'] : []"
            >恢复默认</Button
          ><Button :disabled="d.busy || disabled.length >= 7" @click="d.start(disabled)">应用并重算</Button>
        </div>
      </template>
    </DialogContent>
  </Dialog>
</template>
