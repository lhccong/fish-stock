<script setup lang="ts">
import { ref, onMounted, shallowRef } from 'vue'
import { BookOpen, Activity, NotebookPen, ListChecks, ScanSearch, LoaderCircle } from '@lucide/vue'
import { api, type Market } from '@/lib/market'
import { chapters, stages, playbook, rules, type Notes } from './notebook'
import Outlook from './Outlook.vue'
import RadarView from './RadarView.vue'
import Plan from './Plan.vue'
import Journal from './Journal.vue'
import './mentor.css'

const props = defineProps<{ market: Market }>()
const tabs = [
  ['今日研判', Activity],
  ['战法筛查', ScanSearch],
  ['买卖检查', ListChecks],
  ['复盘日志', NotebookPen],
  ['笔记索引', BookOpen],
] as const
const tab = ref(0),
  mode = ref('first'),
  code = ref(''),
  error = ref('')
const data = shallowRef<Notes>()
const preferred = ref('')
async function load() {
  error.value = ''
  try {
    data.value = await api<Notes>('/mentors/yeren?run_id=' + props.market.run_id)
  } catch (e) {
    error.value = (e as Error).message
  }
}
function go(i: number) {
  tab.value = i
  window.scrollTo(0, 0)
}
function inspect(c: string, strategy = '') {
  preferred.value = strategy
  code.value = c
  go(2)
}
function screen(id: string) {
  mode.value = id
  go(1)
}
onMounted(load)
</script>

<template>
  <section class="mentor">
    <div class="mn-head spread">
      <div class="mn-line">
        <span class="mn-seal">野</span>
        <div>
          <h2>野人哥 · 交易实战笔记</h2>
          <small>粉丝整理版 · 盘后研究 · {{ market.date }}</small>
        </div>
      </div>
      <nav aria-label="笔记功能" class="mn-tabs">
        <button v-for="([title, icon], i) in tabs" :key="title" :aria-pressed="tab === i" @click="go(i)">
          <component :is="icon" :size="16" />{{ title }}
        </button>
      </nav>
    </div>
    <div v-if="error" role="alert" class="panel mn-box">
      {{ error }} <button class="chosen" @click="load">重新加载</button>
    </div>
    <div v-else-if="!data" class="panel mn-box mn-line" role="status">
      <LoaderCircle class="animate-spin" :size="18" />正在计算当日梯队、情绪与量价形态…
    </div>
    <template v-else>
      <div v-show="tab === 0" class="mn-stack">
        <Outlook :data="data" :market="market" @inspect="inspect" @screen="screen" />
      </div>
      <KeepAlive
        ><RadarView v-if="tab === 1" v-model:mode="mode" :data="data" @inspect="inspect"
      /></KeepAlive>
      <KeepAlive
        ><Plan v-if="tab === 2" v-model:code="code" :preferred="preferred" :data="data" @screen="screen"
      /></KeepAlive>
      <Journal v-if="tab === 3" :data="data" />
      <div v-if="tab === 4" class="mn-stack">
        <section class="panel mn-box">
          <h3>按原笔记查阅 · 共 44 页</h3>
          <p>
            页码含封面，按 PDF
            实际顺序。以下是整理版的规则摘要。程序补充的量化阈值用于复盘，未经收益验证。盘口、催化和个人执行需要自己核实。
          </p>
          <div class="mn-pair">
            <details v-for="[title, page, body] in chapters" :key="title" class="mn-entry">
              <summary>
                {{ title }} <small>第 {{ page }} 页</small>
              </summary>
              <p>{{ body }}</p>
            </details>
          </div>
        </section>
        <section class="panel mn-box">
          <h3>周期与仓位 · 第 13–15、22–23、33 页</h3>
          <details v-for="s in stages" :key="s" class="mn-entry">
            <summary>
              {{ s }} · {{ playbook[s].cash }} <small>{{ playbook[s].size }}</small>
            </summary>
            <p>{{ playbook[s].watch }} {{ playbook[s].hold }}。程序判据为{{ playbook[s].condition }}</p>
          </details>
        </section>
        <section class="panel mn-box">
          <h3>13 类战法与卖点</h3>
          <details
            class="mn-entry"
            v-for="m in [...data.modes, { id: 'risk', title: '卖点预警' }]"
            :key="m.id"
          >
            <summary>
              {{ m.title }} <small>第 {{ rules[m.id][0] }} 页</small>
            </summary>
            <p>日线筛查 · {{ rules[m.id][1] }}</p>
            <p>人工确认 · {{ rules[m.id][2] }}</p>
            <button class="chosen" @click="screen(m.id)">查看当日筛查 →</button>
          </details>
        </section>
      </div>
      <small
        >仅用于模拟复盘，非作者本人观点。收盘信号最早供下一交易日核验，未考虑成交限制、滑点与费用。</small
      >
    </template>
  </section>
</template>
