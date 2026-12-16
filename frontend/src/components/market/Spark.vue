<script setup lang="ts">
import { computed, useId } from 'vue'
const props = defineProps<{ values: number[]; bars?: boolean; mini?: boolean }>()
const id = 'g' + useId().replaceAll(':', '')
const pts = computed(() => {
  const a = props.values
  const lo = Math.min(...a),
    span = Math.max(...a) - lo
  return a.map((n, i) => [2 + (i * 116) / (a.length - 1), span ? 35 - (30 * (n - lo)) / span : 20])
})
const path = computed(() => pts.value.map((p, i) => (i ? 'L' : 'M') + p.join(',')).join(' '))
</script>
<template>
  <svg
    v-if="values.length >= 2 && values.every(Number.isFinite)"
    viewBox="0 0 120 42"
    class="spark"
    preserveAspectRatio="none"
    aria-hidden="true"
  >
    <defs>
      <linearGradient :id="id" x1="0" y1="0" x2="0" y2="1">
        <stop stop-color="currentColor" :stop-opacity="mini ? 0.18 : 0.32" />
        <stop offset="1" stop-color="currentColor" stop-opacity="0" />
      </linearGradient>
    </defs>
    <template v-if="bars">
      <rect
        v-for="(p, i) in pts"
        :key="i"
        :x="4 + (i * 114) / values.length"
        :y="p[1] - 1"
        :width="80 / values.length"
        :height="41 - p[1]"
        rx="2"
        fill="currentColor"
        :opacity="0.4 + (i / values.length) * 0.6"
      />
    </template>
    <template v-else>
      <path :d="path + 'L118,42L2,42Z'" :fill="'url(#' + id + ')'" />
      <path
        :d="path"
        fill="none"
        stroke="currentColor"
        :stroke-width="mini ? 1.45 : 1.85"
        stroke-linecap="round"
        stroke-linejoin="round"
        vector-effect="non-scaling-stroke"
      />
    </template>
  </svg>
  <span v-else class="muted">—</span>
</template>
