<script setup lang="ts">
import { computed, ref } from 'vue'
import { ChartNoAxesColumn, Flame, ShieldAlert, ArrowUpRight, Waypoints } from '@lucide/vue'
import { pct, color, money, type Market } from '@/lib/market'
import { playbook, stages, type Notes } from './notebook'
const { data, market } = defineProps<{ data: Notes; market: Market }>()
const emit = defineEmits<{ inspect: [code: string]; screen: [mode: string] }>()
const s = data.stats,
  guide = playbook[s.phase],
  selected = ref(0)
const group = computed(() => data.groups[selected.value])
const top = data.groups[0]
const leading =
  top && top.up >= 3
    ? top.name +
      '涨停 ' +
      top.up +
      ' 只，' +
      (top.up === top.prev
        ? '与前日持平'
        : (top.up > top.prev ? '较前日增加 ' : '较前日减少 ') + Math.abs(top.up - top.prev) + ' 只') +
      '。'
    : s.classified
      ? '当日没有行业达到 3 只涨停。'
      : '缺少行业分类。'
const peak = Math.max(...data.timeline.map((t) => Math.max(t.up, t.down)), 1)
const time = (t: string | null) => (t ? t.slice(0, 2) + ':' + t.slice(2, 4) : '—')
const lists = [
  ['连板梯队', data.leaders],
  ['高标断板风险', s.broken_names],
  ['跌停及昨日涨停后大跌', data.negative],
] as const
const temp = ['高潮', '主升', '启动'].includes(s.phase)
  ? 'rise'
  : ['差', '偏弱'].includes(s.tone)
    ? 'fall'
    : ''
</script>

<template>
  <section class="panel mn-hero">
    <div class="mn-verdict">
      <div>
        <div class="mn-line">
          <small>短线情绪</small><strong :class="temp">{{ s.tone }}</strong
          ><span class="mn-badge">{{ s.phase }}</span>
        </div>
        <div class="mn-phases">
          <span v-for="item in stages" :key="item" :class="{ here: s.phase === item }">{{ item }}</span>
        </div>
        <p>{{ leading }}</p>
      </div>
      <div class="mn-stance">
        <small>空仓 · 买入判断</small>
        <h3>{{ guide.cash }}</h3>
        <p>{{ guide.watch }}</p>
      </div>
      <div class="mn-stance">
        <small>持仓 · 卖出判断</small>
        <h3>{{ guide.hold }}</h3>
        <p>笔记仓位示例 · {{ guide.size }}</p>
        <button class="mn-link" @click="emit('screen', 'risk')">
          查看 {{ data.risk_count }} 只风险预警 <ArrowUpRight :size="15" />
        </button>
      </div>
    </div>
    <div class="mn-metrics">
      <div>
        <small>涨停 / 跌停</small
        ><b
          ><span class="rise">{{ s.up }}</span> / <span class="fall">{{ s.down }}</span></b
        ><small>前日 {{ s.all_previous_up }} / {{ s.previous_down }}</small>
      </div>
      <div>
        <small>最高连板</small><b>{{ s.height }} 板</b
        ><small>前日 {{ s.prev_height }} 板 · 首板 {{ s.first }} 只</small>
      </div>
      <div>
        <small>昨涨停今开溢价</small><b :class="color(s.premium)">{{ pct(s.premium) }}</b
        ><small>晋级 {{ s.continued }} / {{ s.previous_up }}</small>
      </div>
      <div>
        <small>昨日涨停负反馈</small
        ><b :class="{ fall: s.losses }">{{ s.previous_up ? pct(s.loss, 1, false) : '—' }}</b
        ><small>跌幅 ≥5% 共 {{ s.losses }} 只</small>
      </div>
    </div>
    <div
      v-if="s.phase === '分歧待定' && (s.down >= 20 || (s.down >= 10 && s.loss >= 0.15))"
      class="mn-evidence mn-alert"
    >
      强弱信号冲突 · 跌停 {{ s.down }} 只，昨涨今跌停 {{ s.nuclear }} 只。即使有局部热点，仍暂停新开仓。
    </div>
    <details class="mn-evidence">
      <summary>
        研判依据 · {{ s.hot ? '同业最多 ' + s.hot + ' 只涨停，' : '' }}一字 {{ s.one }} 只，缩量连板
        {{ s.accelerating }} 只，高标断板风险 {{ s.broken }} 只
      </summary>
      <p>
        {{ guide.condition }} 昨涨今跌停 {{ s.nuclear }} 只，中位跌停 {{ s.middle_down }} 只。{{
          s.ladder ? '已形成' : '未见'
        }}高标、首板与中位梯队，{{ s.capacity ? '有' : '未见' }}同梯队容量候选。{{
          s.new ? '有' : '未见'
        }}首板集中的新方向。
      </p>
      <p>
        沪深个股广度为{{ market.state }}，上涨 {{ market.rising }} /
        {{
          market.active
        }}。短线周期单看涨跌停梯队，按退潮、冰点、高潮、主升、启动依次匹配，未匹配保留判断。阈值为程序近似，详见笔记索引。
      </p>
      <p>
        按未复权昨收和 10% / 20% 价幅取整到分估算，剔除 ST、无交易及不足 6
        个市场日的股票。特殊无价幅限制日可能有偏差。昨日涨停分母仅含今日仍有效的标的。高标风险指昨日最高且至少
        4 板，今日断板且量比 ≥1.5 或跌幅 ≥5%。缩量连板的量比 &lt;0.8。未达退潮或冰点时，跌停至少 20
        只，或跌停至少 10 只且负反馈率达 15%，优先保留判断。
      </p>
      <p>
        日线窗口 {{ s.cover }} 日 · 行业覆盖 {{ s.classified }} / {{ s.sample }}（{{
          s.asof || '缺少时点分类'
        }}） · 东方财富封板匹配 {{ s.seals }} / {{ s.up }}，昨日 {{ s.prior_seals }} /
        {{ s.all_previous_up }}。缺失时不推测封板及炸板时间。
      </p>
    </details>
  </section>
  <div class="mn-pair mn-outlook">
    <section class="panel mn-box">
      <div class="spread">
        <h3 class="mn-line"><Flame :size="18" class="rise" />热点行业</h3>
        <small>证监会分类 · 按涨停数</small>
      </div>
      <template v-if="group">
        <div class="mn-rank mn-label">
          <span>行业</span><span>涨停</span><span>最高</span><span>平均涨幅</span>
        </div>
        <div class="mn-ranks">
          <button
            v-for="(g, i) in data.groups"
            :key="g.name"
            class="mn-rank"
            :aria-pressed="i === selected"
            @click="selected = i"
          >
            <span
              ><em>{{ String(i + 1).padStart(2, '0') }}</em
              >{{ g.name }}</span
            ><b>{{ g.up }}</b
            ><span>{{ g.height }}板</span><span :class="color(g.avg)">{{ pct(g.avg) }}</span>
          </button>
        </div>
        <div class="mn-focus">
          <b>{{ group.name }}</b> <small> · 成交 {{ money(group.amount) }}元</small>
          <div class="mn-line mt-2">
            <small>近 5 日涨停数</small><span class="chosen">{{ group.recent.join(' → ') }}</span>
          </div>
          <p>
            首板 {{ group.first }} · 中位 {{ group.mid }} · 一字 {{ group.one }} · 老龙异动 {{ group.old
            }}<br />昨日涨停 {{ group.prev }}，今日晋级 {{ group.carry }}，开盘溢价 {{ pct(group.gap) }}。
          </p>
          <div class="mn-role">
            <span
              >高度候选<button @click="emit('inspect', group.leader.code)">
                {{ group.leader.name }}
              </button></span
            >
            <span
              >最早封板<button v-if="group.pioneer" @click="emit('inspect', group.pioneer.code)">
                {{ group.pioneer.name }} {{ time(group.pioneer.time) }}</button
              ><b v-else>—</b></span
            >
            <span
              >容量候选<button v-if="group.core" @click="emit('inspect', group.core.code)">
                {{ group.core.name }}</button
              ><b v-else>—</b></span
            >
          </div>
          <div class="mn-tags">
            <button v-for="m in group.members" :key="m.code" @click="emit('inspect', m.code)">
              {{ m.name }} · {{ m.height }}板
            </button>
          </div>
          <p>
            10:30 前首封 {{ group.early }} 只，其中首板 {{ group.early_first }} 只。已知首封
            {{ group.timed }} / {{ group.up }}。{{
              group.ladder
                ? '已有梯队，明日看中位晋级与核心溢价。'
                : group.up >= 3
                  ? '已有聚集，待验证助攻、晋级和持续性。'
                  : '响应有限，等待同业扩散。'
            }}
          </p>
          <details class="mn-entry">
            <summary>主线验证 · 昨日高标与补涨线索</summary>
            <p>按当日有效行业成员回看，不套用未来成分。昨日同业最高连板（至少两板）今日表现如下。</p>
            <div class="mn-tags">
              <button v-for="m in group.previous_leaders" :key="m.code" @click="emit('inspect', m.code)">
                {{ m.name }} · 昨 {{ m.previous }} 板 · 开 {{ pct(m.gap) }} · 收 {{ pct(m.pct) }}</button
              ><small v-if="!group.previous_leaders.length">昨日无连板</small>
            </div>
            <p>补涨观察 · 同业最高至少 3 板，身位不超过其 70%。须确认启动先后和跟随关系，避免缩量接力。</p>
            <div class="mn-tags">
              <button v-for="m in group.followers" :key="m.code" @click="emit('inspect', m.code)">
                {{ m.name }} · {{ m.height }}板</button
              ><small v-if="!group.followers.length">暂无候选</small>
            </div>
            <div v-if="group.old_names.length" class="mn-tags">
              <small>老龙异动</small
              ><button v-for="m in group.old_names" :key="m.code" @click="emit('inspect', m.code)">
                {{ m.name }} {{ pct(m.pct) }}
              </button>
            </div>
          </details>
        </div>
      </template>
      <p v-else>{{ s.classified ? '当日未发现有涨停的行业。' : '缺少当日行业快照，无法判断热点。' }}</p>
      <small
        >容量候选取放量上涨、站上 20 日线且成交额至少 10
        亿元者中的成交额第一。百亿市值、事件催化与带动性需人工核实。</small
      >
    </section>
    <div class="mn-stack">
      <section class="panel mn-box">
        <div class="spread">
          <h3 class="mn-line"><ChartNoAxesColumn :size="18" class="chosen" />近十日情绪</h3>
          <small><span class="rise">● 涨停</span>　<span class="fall">● 跌停</span></small>
        </div>
        <div class="mn-history">
          <div v-for="t in data.timeline" :key="t.day" :title="t.day + ' · 最高 ' + t.height + ' 板'">
            <b class="rise">{{ t.up }}</b><i :style="{ height: (80 * t.up) / peak + 'px' }"></i
            ><i :style="{ height: (80 * t.down) / peak + 'px' }"></i><b class="fall">{{ t.down }}</b
            ><small>{{ t.day.slice(5).replace('-', '/') }}</small>
          </div>
        </div>
      </section>
      <section class="panel mn-box">
        <div class="spread">
          <h3 class="mn-line"><Waypoints :size="18" class="chosen" />细分热点</h3>
          <small>东方财富 · 匹配 {{ s.seals }} / {{ s.up }}</small>
        </div>
        <p>按涨停池的细分行业聚合，至少 2 只。行业口径独立，事件题材需另核对。</p>
        <div v-if="data.segments.length" class="mn-scroll">
          <details class="mn-entry" v-for="item in data.segments" :key="item.name">
            <summary>
              {{ item.name }}　<b class="rise">{{ item.count }}</b>
              <small>{{ item.codes[0].name }} · {{ time(item.codes[0].time) }} 首封</small>
            </summary>
            <div class="mn-tags">
              <button v-for="m in item.codes" :key="m.code" @click="emit('inspect', m.code)">
                {{ m.name }} {{ time(m.time) }}
              </button>
            </div>
          </details>
        </div>
        <small v-else>{{
          s.seals ? '未发现可聚合的细分行业。' : '暂无免费封板明细，细分排行不可用。'
        }}</small>
      </section>
      <section class="panel mn-box">
        <h3 class="mn-line"><ShieldAlert :size="18" class="chosen" />强弱名单</h3>
        <details class="mn-entry" v-for="[title, items] in lists" :key="title" :open="title === '连板梯队'">
          <summary>
            {{ title }} <small>{{ items.length }} 只</small>
          </summary>
          <div class="mn-tags mn-scroll">
            <button v-for="m in items" :key="m.code" @click="emit('inspect', m.code)">
              {{ m.name }}
              <span :class="color(m.pct)">{{ m.height ? m.height + '板' : pct(m.pct) }}</span></button
            ><small v-if="!items.length">当日无命中</small>
          </div>
        </details>
      </section>
    </div>
  </div>
</template>
