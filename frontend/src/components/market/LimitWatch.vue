<script setup lang="ts">
import { computed } from 'vue'
import { Check, Plus } from '@lucide/vue'
import { useDesk } from '@/lib/store'
import type { LimitStock } from './limits'

const { stock } = defineProps<{ stock: Pick<LimitStock, 'code' | 'name'> }>()
const desk = useDesk()
const added = computed(() => desk.codes.includes(stock.code))
</script>

<template>
  <button
    class="limit-watch"
    :aria-label="(added ? '移出自选 ' : '加入自选 ') + stock.name"
    :title="added ? '移出自选' : '加入自选'"
    :aria-pressed="added"
    @click.stop="desk.star(stock.code)"
  >
    <component :is="added ? Check : Plus" :size="16" />
  </button>
</template>

<style scoped>
.limit-watch {
  display: inline-grid;
  place-items: center;
  width: 30px;
  height: 30px;
  border-radius: 50%;
  color: var(--muted-foreground);
  position: relative;
}
.limit-watch::before {
  content: '';
  position: absolute;
  inset: 3px;
  border: 1px solid color-mix(in srgb, currentColor 34%, transparent);
  border-radius: inherit;
}
.limit-watch:hover,
.limit-watch[aria-pressed='true'] {
  color: var(--accent);
}
.limit-watch[aria-pressed='true']::before {
  background: color-mix(in srgb, currentColor 12%, transparent);
}
</style>
