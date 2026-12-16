<script setup lang="ts">
import { ref, computed, onMounted, watch, shallowRef, nextTick } from 'vue'
import { useDesk } from '@/lib/store'
import { api, color, pct, money, price, type Market } from '@/lib/market'
import { Button } from '@/components/ui/button'
import { RefreshCw, Flame, Landmark, ArrowUpRight, Search, Star } from '@lucide/vue'
import { seal, type Intel, type Rank } from './lab'
const { market } = defineProps<{ market: Market }>()
const desk = useDesk(),
  data = shallowRef<Intel>(),
  error = ref(''),
  query = ref(''),
  filter = ref('net'),
  selected = ref(0),
  side = ref<'buyers' | 'sellers'>('buyers')
const themed = computed(() => desk.view === 'themes')
const source = computed(() => (themed.value ? data.value?.themes : data.value?.dragon))
const match = (v: string) => v.toLowerCase().includes(query.value.trim().toLowerCase())
const groups = computed(
  () =>
    data.value?.groups.filter((g) => match(g.label) || g.members.some((m) => match(m.name + m.code))) || [],
)
const group = computed(() => groups.value[selected.value])
const rows = computed(() => {
  const all = data.value?.rows.filter((t) => match(t.name + t.code + t.reason + t.tags.join(','))) || []
  if (filter.value === 'inst')
    return all
      .filter((t) => [...t.buyers, ...t.sellers].some((s) => s.name?.includes('机构专用')))
      .sort((a, b) => b.net - a.net)
  if (filter.value === 'listed') return all.filter((t) => t.tags.length).sort((a, b) => b.net - a.net)
  return all.sort((a, b) =>
    filter.value === 'sell'
      ? a.net - b.net
      : filter.value === 'ratio'
        ? (b.ratio ?? -Infinity) - (a.ratio ?? -Infinity)
        : b.net - a.net,
  )
})
const row = computed(() => rows.value[selected.value])
const pos = computed(() => data.value?.rows.filter((t) => t.net > 0).length || 0)
const rankList = ref<HTMLElement>()
const detailPanel = ref<HTMLElement>()
function reset() {
  selected.value = 0
  side.value = 'buyers'
  rankList.value?.scrollTo(0, 0)
}
watch([query, filter], reset)
watch(themed, () => {
  query.value = ''
  filter.value = 'net'
  reset()
})
async function load() {
  error.value = ''
  try {
    data.value = await api<Intel>('/intel?run_id=' + market.run_id)
  } catch (e) {
    error.value = (e as Error).message
  }
}
async function fetchSource() {
  try {
    const job = await api<{ id: string }>('/jobs/intel', 'POST', {
      run_id: market.run_id,
      kinds: [themed.value ? 'themes' : 'dragon'],
    })
    await desk.follow(job.id)
  } catch (e) {
    desk.fail(e)
  }
}
async function showDragon(code: string) {
  desk.go('dragon')
  await nextTick()
  query.value = code
}
async function pick(i: number) {
  selected.value = i
  side.value = 'buyers'
  await nextTick()
  if (window.matchMedia('(max-width: 960px)').matches) {
    detailPanel.value?.scrollIntoView({ block: 'start' })
  }
}
const rankKey = (r: Rank) => r.code + r.id
onMounted(load)
</script>
<template>
  <section class="panel lab-box">
    <div class="lab-head">
      <div>
        <h2 class="lab-line">
          <Flame v-if="themed" class="rise" :size="19" /><Landmark v-else :size="19" class="chosen" />{{
            themed ? '涨停题材分布' : '每日交易公开信息'
          }}
          <small>{{ market.date }}</small>
        </h2>
        <p>
          {{
            themed
              ? '自在量化 · 按涨停复盘标签聚合，一股可属于多个题材。'
              : '东方财富 · 按证券和上榜原因逐条展示，单日榜和多日榜分开核对。'
          }}
        </p>
      </div>
      <Button variant="secondary" :disabled="desk.busy || !data" @click="fetchSource"
        ><RefreshCw :size="15" />{{ source ? '重新获取' : '获取当日数据' }}</Button
      >
    </div>
    <div v-if="data && source" class="lab-metrics">
      <template v-if="themed"
        ><div>
          热点题材<b>{{ data.groups.length }}</b>
        </div>
        <div>
          匹配涨停股<b>{{ data.matched }} / {{ data.up }}</b>
        </div>
        <div>
          至少 3 只涨停<b>{{ data.groups.filter((g) => g.count >= 3).length }} 个</b>
        </div>
        <div>
          最集中题材<b class="chosen">{{ data.groups[0]?.label || '—' }}</b>
        </div></template
      >
      <template v-else
        ><div>
          上榜股票<b>{{ data.distinct }} 只</b>
        </div>
        <div>
          披露记录<b>{{ data.rows.length }} 条</b>
        </div>
        <div>
          净买入记录<b class="rise">{{ pos }}</b>
        </div>
        <div>
          净卖出记录<b class="fall">{{ data.rows.filter((t) => t.net < 0).length }}</b>
        </div></template
      >
    </div>
    <small v-if="source"
      >快照 {{ source.time.slice(0, 19).replace('T', ' ') }} · 来源 {{ source.size }} 条 ·
      {{ source.id.slice(0, 8) }} · 仅展示当日沪深匹配项</small
    >
    <p class="lab-warn" v-else-if="data">
      当日缺少{{ themed ? '题材归因' : '龙虎榜' }}快照。可单独获取，或在数据中心勾选随行情同步。
    </p>
  </section>
  <div v-if="error" role="alert" class="panel lab-box">
    {{ error }} <button class="chosen" @click="load">重试</button>
  </div>
  <div v-else-if="!data" role="status" class="panel lab-box">正在核对当日收盘行情…</div>
  <template v-else-if="source">
    <div class="lab-split">
      <section class="panel lab-box">
        <div class="lab-head">
          <div class="lab-search">
            <Search :size="16" /><input
              v-model="query"
              type="search"
              :placeholder="themed ? '搜题材、股票或代码' : '搜股票、代码或上榜原因'"
            />
          </div>
          <select v-if="!themed" aria-label="榜单筛选" v-model="filter">
            <option value="net">净买额优先</option>
            <option value="sell">净卖额优先</option>
            <option value="ratio">净买占比</option>
            <option value="inst">机构专用席位</option>
            <option value="listed">有涨停题材</option>
          </select>
        </div>
        <div v-if="themed" class="lab-rank lab-label">
          <span>题材</span><span>涨停</span><span>最高板</span><span>最早首封</span>
        </div>
        <div v-else class="lab-rank lab-label">
          <span>证券</span><span>涨跌幅</span><span>净买额</span><span>占比</span>
        </div>
        <div class="lab-scroll" ref="rankList">
          <template v-if="themed">
            <button
              v-for="(g, i) in groups"
              :key="g.label"
              class="lab-rank"
              :aria-pressed="selected === i"
              @click="pick(i)"
            >
              <span
                ><b>{{ g.label }}</b
                ><i class="lab-heat" :style="{ width: (100 * g.count) / (data.groups[0]?.count || 1) + '%' }"
              /></span>
              <strong class="rise">{{ g.count }}</strong><span>{{ g.height }}板</span
              ><span>{{ seal(g.earliest) }}</span>
            </button>
          </template>
          <template v-else>
            <button
              v-for="(r, i) in rows"
              :key="rankKey(r)"
              class="lab-rank"
              :aria-pressed="selected === i"
              @click="pick(i)"
            >
              <span
                ><b>{{ r.name }}</b
                ><small>{{ r.code }}</small></span
              ><span :class="color(r.pct)">{{ pct(r.pct) }}</span>
              <span :class="color(r.net)">{{ money(r.net) }}</span><span>{{ pct(r.ratio, 1) }}</span>
            </button>
          </template>
          <p v-if="themed ? !groups.length : !rows.length" class="lab-empty">没有匹配记录</p>
        </div>
      </section>
      <section v-if="themed && group" ref="detailPanel" class="panel lab-box">
        <button class="lab-back" @click="rankList?.scrollIntoView({ block: 'center' })">
          ↑ 返回题材列表
        </button>
        <div class="lab-head">
          <h2>{{ group.label }}</h2>
          <span class="lab-chip">{{ group.count }} 只涨停</span>
        </div>
        <p>
          首板 {{ group.first }} 只 · 连板 {{ group.count - group.first }} 只 · 合计成交
          {{ money(group.amount) }}元
        </p>
        <div class="lab-trend">
          <div
            v-for="d in data.history"
            :key="d.day"
            :title="d.day + ' · 全部题材已匹配 ' + d.matched + '/' + d.up"
          >
            <small>{{ d.day.slice(5) }}</small>
            <b>{{ d.counts ? d.counts[group.label] || 0 : '—' }}</b>
            <i
              :style="{
                width:
                  (100 * (d.counts?.[group.label] || 0)) /
                    Math.max(1, ...data.history.map((x) => x.counts?.[group.label] || 0)) +
                  '%',
              }"
            />
          </div>
        </div>
        <small>近 5 日该题材匹配的涨停家数，缺少快照显示 —。</small>
        <p>按连板高度、首封时间排序。展开查看归因摘录，点击股票查看行情。</p>
        <article v-for="m in group.members" :key="m.code" class="lab-member">
          <div class="lab-head">
            <button class="lab-link" @click="desk.open(m.code)">
              {{ m.name }} <small>{{ m.code }}</small><ArrowUpRight :size="15" />
            </button>
            <div class="lab-line">
              <b class="rise">{{ m.height }} 板</b
              ><button v-if="m.listed" class="lab-chip" @click="showDragon(m.code)">龙虎榜 ↗</button
              ><button :aria-label="'自选 ' + m.name" @click="desk.star(m.code)">
                <Star :size="16" :fill="desk.codes.includes(m.code) ? 'currentColor' : 'none'" />
              </button>
            </div>
          </div>
          <p>
            {{ m.tags.join(' · ') }}　<span :class="color(m.pct)">{{ pct(m.pct) }}</span>
          </p>
          <small
            >首封 {{ seal(m.firstTime) }} · 炸板 {{ m.opened ?? '—' }} 次 · 成交
            {{ money(m.amount) }}元</small
          >
          <details v-if="m.detail">
            <summary>归因摘录</summary>
            <p>{{ m.detail }}{{ m.detail.length === 260 ? '…' : '' }}</p>
          </details>
        </article>
      </section>
      <section v-else-if="!themed && row" ref="detailPanel" class="panel lab-box">
        <button class="lab-back" @click="rankList?.scrollIntoView({ block: 'center' })">↑ 返回榜单</button>
        <div class="lab-head">
          <button class="lab-link" @click="desk.open(row.code)">
            <h2>{{ row.name }}</h2>
            {{ row.code }}<ArrowUpRight :size="16" />
          </button>
          <button class="ghost-action" @click="desk.star(row.code)">
            <Star />{{ desk.codes.includes(row.code) ? '已自选' : '加入自选' }}
          </button>
        </div>
        <p>{{ row.reason }}</p>
        <p v-if="Math.abs(row.buy - row.sell - row.net) > 0.01" class="lab-warn">
          上游披露净额与买卖差额相差 {{ price(Math.abs(row.buy - row.sell - row.net)) }} 元，保留原始披露值。
        </p>
        <div class="lab-metrics three">
          <div>
            买入额<b class="rise">{{ money(row.buy) }}</b>
          </div>
          <div>
            卖出额<b class="fall">{{ money(row.sell) }}</b>
          </div>
          <div>
            净买额<b :class="color(row.net)">{{ money(row.net) }}</b>
          </div>
        </div>
        <small
          >收盘 {{ price(row.close) }} · 净买额占成交比 {{ pct(row.ratio) }} · 披露编号 {{ row.id }}</small
        >
        <p v-if="row.tags.length">涨停题材 · {{ row.tags.join(' / ') }}</p>
        <div class="lab-tabs">
          <button :aria-pressed="side === 'buyers'" @click="side = 'buyers'">买入席位</button
          ><button :aria-pressed="side === 'sellers'" @click="side = 'sellers'">卖出席位</button>
        </div>
        <div v-for="(seat, i) in row[side]" :key="i" class="lab-member">
          <b>{{ i + 1 }}　{{ seat.name }}</b>
          <p>
            买 {{ money(seat.buy) }}　卖 {{ money(seat.sell) }}　<span :class="color(seat.net)"
              >净 {{ money(seat.net) }}</span
            >
          </p>
        </div>
        <p v-if="!row[side].length">本条披露无对应席位明细。</p>
        <small>营业部名称按来源展示，不能据此推断实际交易者。买卖榜可能出现同一席位。</small>
      </section>
      <div v-else class="panel lab-box lab-empty">从列表选择{{ themed ? '题材' : '上榜记录' }}查看详情</div>
    </div>
    <small
      >{{
        themed
          ? '仅核对当日估算涨停的非 ST 股票。标签以加号拆分、括号前的名称合并。归因属于第三方复盘观点，未核实因果，可能事后修订。首封与炸板需封板快照。'
          : '多原因可能涉及同一段交易，不跨记录累计金额。席位数据只供收盘复盘。'
      }}
      这些快照不参与回测选股。</small
    >
  </template>
</template>
