<script setup lang="ts">
import { useDesk } from '@/lib/store'
import type { Market } from '@/lib/market'
import Backtest from './Backtest.vue'
import Paper from './Paper.vue'
import IntelBoard from './IntelBoard.vue'
import './lab.css'
const desk = useDesk()
defineProps<{ market: Market }>()
</script>
<template>
  <section class="lab">
    <Backtest v-if="desk.view === 'backtest'" :key="market.run_id" :market="market" />
    <Paper v-else-if="desk.view === 'paper'" :market="market" />
    <IntelBoard v-else :market="market" :key="market.run_id + desk.intelEpoch" />
  </section>
</template>
