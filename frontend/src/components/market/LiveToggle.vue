<script setup lang="ts">
import { Radio } from '@lucide/vue'
import { useLive } from '@/lib/live'
const live = useLive()
</script>
<template>
  <button
    type="button"
    class="ghost-action live-toggle"
    :aria-pressed="live.enabled"
    :title="live.enabled ? '关闭盘中行情' : '仅在交易时段获取腾讯证券快照，行情可能延迟'"
    @click="live.toggle"
  >
    <Radio />盘中行情
  </button>
</template>
<style scoped>
.live-toggle[aria-pressed='true'] {
  color: var(--accent);
  background: var(--hover);
  border-color: var(--accent);
}
@media (max-width: 520px) {
  .live-toggle {
    padding-inline: 6px;
  }
}
</style>
