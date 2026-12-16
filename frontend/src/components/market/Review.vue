<script setup lang="ts">
import { computed } from 'vue'
import { ArrowRight, ChevronRight } from '@lucide/vue'
import { useDesk } from '@/lib/store'
import { type Market, num, pct, money, color } from '@/lib/market'
const props = defineProps<{ m: Market }>()
const desk = useDesk()
const ordered = computed(() => [...props.m.strategies].sort((a, b) => b.count - a.count))
const top = computed(() => Math.max(1, ...ordered.value.map((s) => s.count)))
</script>
<template>
  <div v-if="desk.view === 'overview'" class="review-grid">
    <section class="panel">
      <h2>涨跌分布</h2>
      <div class="distribution">
        <i :style="{ flex: m.rising }" /><i :style="{ flex: m.flat }" /><i :style="{ flex: m.falling }" />
      </div>
      <div class="spread">
        <span class="rise">上涨 {{ num(m.rising) }}</span
        ><span>平盘 {{ num(m.flat) }}</span
        ><span class="fall">下跌 {{ num(m.falling) }}</span>
      </div>
      <div class="facts">
        <div>
          <span>沪深 A 股成交额</span><b>{{ money(m.amount) }}</b>
        </div>
        <div>
          <span>可交易样本</span><b>{{ num(m.active) }} 只</b>
        </div>
        <div>
          <span>日线研究池</span><b>{{ num(m.eligible) }} 只</b>
        </div>
        <div>
          <span>5 日平均收益</span><b :class="color(m.mean5)">{{ pct(m.mean5) }}</b>
        </div>
      </div>
    </section>
    <section class="panel">
      <h2>策略命中分布</h2>
      <button
        class="rank-line"
        v-for="s in ordered"
        :key="s.id"
        :disabled="!s.enabled"
        @click="desk.go('center', s.id)"
      >
        {{ s.title }}
        <div><i :style="{ width: (s.count / top) * 100 + '%' }" /></div>
        <b>{{ s.enabled ? s.count : '暂停' }}</b
        ><ChevronRight :size="14" />
      </button>
    </section>
  </div>
  <section v-else class="panel review-list">
    <div class="spread">
      <h2>每日收盘记录</h2>
      <button class="ghost-action" @click="desk.go('center')">查看选股 <ArrowRight /></button>
    </div>
    <p>
      {{ m.date }} · {{ m.state }}，{{ num(m.rising) }} 只上涨，{{ num(m.falling) }} 只下跌。{{
        m.consensus
      }}
      只股票命中至少两套策略。
    </p>
    <div class="review-item muted">
      <span>交易日</span><span>环境</span><span>上涨占比</span><span>站上 20 日线</span><span>中位数</span
      ><span>共振池</span>
    </div>
    <button
      class="review-item"
      :class="{ chosen: h.date === m.date }"
      v-for="h in [...m.history].reverse()"
      :key="h.date"
      @click="desk.load(h.date)"
    >
      <b>{{ h.date }}</b><span>{{ h.state }}</span
      ><span>{{ pct(h.rising / h.active, 1, false) }}</span
      ><span>{{ pct(h.above / h.eligible, 1, false) }}</span
      ><span :class="color(h.median)">{{ pct(h.median) }}</span
      ><span>{{ h.consensus }} 只</span>
    </button>
  </section>
</template>
