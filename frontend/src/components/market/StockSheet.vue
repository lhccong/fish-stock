<script setup lang="ts">
import { computed, defineAsyncComponent } from 'vue'
import { Star, Check, LoaderCircle } from '@lucide/vue'
import { Sheet, SheetContent, SheetTitle, SheetDescription } from '@/components/ui/sheet'
import { Button } from '@/components/ui/button'
import { color, money, pct, price } from '@/lib/market'
import { useDesk } from '@/lib/store'
import { useLive } from '@/lib/live'
import LiveToggle from './LiveToggle.vue'
const Candles = defineAsyncComponent(() => import('./Candles.vue'))
const LiveChart = defineAsyncComponent(() => import('./LiveChart.vue'))
const live = useLive()
const d = useDesk()
const r = computed(() => d.detail?.stock),
  m = computed(() => d.market),
  favorited = computed(() => d.codes.includes(d.selected))
const reasons = computed<Record<string, string>>(() => {
  const s = r.value,
    f = s?.details
  if (!s || !f) return {} as Record<string, string>
  return {
    breakout: '前 10 日高点 ' + price(f.hh10) + ' · 量比 ' + price(s.q) + ' · MA20 ' + price(f.ma20),
    pullback:
      '最低 ' +
      price(f.low) +
      ' · MA20 ' +
      price(f.ma20) +
      ' · 5 日前 ' +
      price(f.prev_ma) +
      ' · MA60 ' +
      price(f.ma60),
    rebound:
      '前期收益 ' +
      pct(f.prior_ret) +
      ' · 昨收 ' +
      price(f.previous) +
      ' / 昨 MA5 ' +
      price(f.prev5) +
      ' · MA5 ' +
      price(f.ma5),
    momentum:
      '20 日 ' +
      pct(f['20 日收益']) +
      ' · 分位 ' +
      pct(f.rank, 1, false) +
      ' · 基准 ' +
      pct(m.value?.benchmark20) +
      ' · MA20 ' +
      price(f.ma20),
    platform: '前 20 日振幅 ' + pct(f.width, 2, false) + ' · 前高 ' + price(f.hh20) + ' · 量比 ' + price(s.q),
    steady:
      '波动分位 ' +
      pct(f.risk, 1, false) +
      ' · MA20 ' +
      price(f.ma20) +
      ' · MA60 ' +
      price(f.ma60) +
      ' · 20 日 ' +
      pct(f['20 日收益']),
    accumulate:
      '5 日中上涨 ' +
      f.updays +
      ' 日 · 上涨量 ' +
      money(f.upvol) +
      ' 股 · 下跌量 ' +
      money(f.downvol) +
      ' 股 · MA20 ' +
      price(f.ma20),
  }
})
function simulate(code: string) {
  d.selected = ''
  d.paperCode = code
  d.go('paper')
}
</script>
<template>
  <Sheet
    :open="!!d.selected"
    @update:open="
      (open) => {
        if (!open) d.selected = ''
      }
    "
  >
    <SheetContent class="stock-detail sm:max-w-[600px] w-full">
      <section v-if="r && d.detail && live.selected" class="trend-board">
        <div class="trend-top">
          <SheetTitle
            >{{ r.name }} <small>{{ d.selected }}</small></SheetTitle
          >
          <button
            class="trend-star"
            :aria-pressed="favorited"
            :aria-label="favorited ? '移出自选' : '加入自选'"
            @click="d.star(r.code)"
          >
            <Star :size="14" :fill="favorited ? 'currentColor' : 'none'" />
            <span>{{ favorited ? '已在自选' : '加入自选' }}</span>
          </button>
          <div class="detail-price">
            <small>最新价</small>
            <strong :class="color(live.selected.pct)">{{ price(live.selected.close) }}</strong>
            <b :class="color(live.selected.pct)">{{ pct(live.selected.pct) }}</b>
          </div>
        </div>
        <SheetDescription>
          <span>沪深 A 股 · {{ live.selected.time.slice(0, 10) }}</span>
          <span>报价 {{ live.selected.time.slice(11, 19) }}</span>
        </SheetDescription>
        <LiveChart :detail="d.detail" />
      </section>
      <template v-else>
        <SheetTitle
          >{{ r?.name || '个股详情' }} <small>{{ d.selected }}</small></SheetTitle
        >
        <SheetDescription>{{ m?.date }} 收盘 · {{ m?.source }} · 沪深 A 股</SheetDescription>
      </template>
      <template v-if="r && m && d.detail">
        <div class="flex items-center gap-3 mt-3">
          <LiveToggle />
          <button v-if="d.view !== 'paper'" class="ghost-action" @click="simulate(r.code)">模拟委托 →</button>
        </div>
        <div v-if="live.enabled" class="live-note">
          {{ live.status }}<span v-if="!live.selected"> · 下方为 {{ m.date }} 收盘数据</span>
        </div>
        <div class="detail-price" v-if="!live.selected">
          <strong>{{ price(r.close) }}</strong><b :class="color(r.pct)">{{
            r.trading ? pct(r.pct) : '停牌'
          }}</b>
          <Button variant="outline" class="ml-auto" @click="d.star(r.code)"
            ><Star :class="{ starred: favorited }" />{{ favorited ? '已自选' : '加入自选' }}</Button
          >
        </div>
        <template v-if="live.selected">
          <h3>
            {{ m.date }} 收盘研究
            <small>{{ m.source }} · {{ price(r.close) }} {{ r.trading ? pct(r.pct) : '停牌' }}</small>
          </h3>
        </template>
        <div class="quote">
          <div
            v-for="[key, val] in [
              ['成交额', money(r.amount)],
              ['换手率', pct(r.turn, 2, false)],
              ['量比', price(r.q)],
              ['综合评分', price(r.score, 1)],
            ]"
            :key="key"
          >
            <small>{{ key }}</small><strong>{{ val }}</strong>
          </div>
        </div>
        <template v-if="!live.selected">
          <div class="chart-title" v-if="d.detail.continuous">
            日 K · 连续价（{{ d.detail.bars.length }} 日）
            <span v-if="d.detail.bars.length >= 5">MA5</span>
            <span v-if="d.detail.bars.length >= 10" style="color: #74b5ff">MA10</span>
            <span v-if="d.detail.bars.length >= 20">MA20</span>
            <span v-if="d.detail.bars.length >= 75" style="color: #53d2c9">MA75</span>
          </div>
          <div class="chart-title" v-else>日 K · 不复权 <span>MA5</span><span>MA20</span></div>
          <Candles :bars="d.detail.bars" :continuous="d.detail.continuous" />
        </template>
        <h3>
          策略依据 <small>{{ r.hits.length }} 项命中</small>
        </h3>
        <div class="rule-list" v-if="r.eligible">
          <details
            v-for="s in [...m.strategies].sort(
              (a, b) => Number(r!.hits.includes(b.id)) - Number(r!.hits.includes(a.id)),
            )"
            :key="s.id"
            :open="r.hits.includes(s.id)"
          >
            <summary>
              <span class="badge" :class="s.id">{{ s.title }}</span>
              <span v-if="r.hits.includes(s.id)" class="positive"><Check :size="14" />命中</span
              ><small v-else>{{ s.enabled ? '未命中' : '未启用' }}</small>
            </summary>
            <p>{{ s.desc }}</p>
            <div>{{ reasons[s.id] }}</div>
          </details>
        </div>
        <p v-else>
          {{
            r.st ? '当日为 ST 股票' : !r.trading ? '当日停牌' : '连续有效交易数据不足 61 日'
          }}，未纳入当日研究池。
        </p>
        <template v-if="r.details && r.score != null">
          <h3>评分明细 <small>等权 · 每项 12.5 分</small></h3>
          <div class="factor-line" v-for="k in m.factors" :key="k">
            <span>{{ k }}</span>
            <div><i :style="{ width: 100 * r.details['rank_' + k] + '%' }" /></div>
            <b>{{ price(12.5 * r.details['rank_' + k]) }} 分</b>
          </div>
        </template>
        <p class="fine">
          日 K
          展示原始行情，策略使用截至当日的连续价格。量比为当日成交量与此前五日均量的比值。研究结果不代表未来表现。
        </p>
      </template>
      <LoaderCircle v-else class="animate-spin m-auto" />
    </SheetContent>
  </Sheet>
</template>
<style scoped>
.trend-board {
  margin: -26px -26px 0;
  padding: 12px 14px 10px;
}
.trend-top,
.trend-star,
.trend-board [data-slot='sheet-description'] {
  display: flex;
  align-items: center;
  gap: 8px;
}
.trend-top {
  padding-right: 32px;
}
.trend-board [data-slot='sheet-title'] {
  font-size: 18px;
  line-height: 1.35;
  overflow-wrap: anywhere;
}
.trend-board [data-slot='sheet-title'] small {
  white-space: nowrap;
}
.trend-board [data-slot='sheet-description'] {
  font-size: 12px;
  justify-content: space-between;
  margin: 5px 0 7px;
}
.trend-star {
  color: var(--accent);
  background: color-mix(in srgb, currentColor 7%, transparent);
  font-size: 12px;
  gap: 4px;
  border-radius: 6px;
  padding: 4px 7px;
  white-space: nowrap;
}
.trend-board .detail-price {
  margin: 0 0 0 auto;
  gap: 6px;
  white-space: nowrap;
}
.trend-board .detail-price strong {
  font-size: 22px;
  font-weight: 700;
  line-height: 1.2;
}
.trend-board .detail-price b {
  background: color-mix(in srgb, currentColor 9%, transparent);
  border-radius: 5px;
  padding: 2px 6px;
  font-size: 12px;
}
@media (max-width: 520px) {
  .trend-board {
    margin: -17px -17px 0;
    padding: 12px 10px 8px;
  }
  .trend-top {
    gap: 4px;
  }
  .trend-board [data-slot='sheet-title'] {
    font-size: 16px;
  }
  .trend-board [data-slot='sheet-title'] small {
    font-size: 11px;
  }
  .trend-board .detail-price small,
  .trend-star span {
    display: none;
  }
  .trend-board .detail-price strong {
    font-size: 18px;
  }
  .trend-board .detail-price b {
    padding: 2px 4px;
  }
}
.live-note {
  color: var(--accent);
  font-size: 12px;
  line-height: 1.7;
  margin-top: 12px;
}
.live-note + .detail-price {
  margin-top: 6px;
}
</style>
