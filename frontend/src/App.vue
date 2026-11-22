<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { ArrowUpRight, Download, X } from '@lucide/vue'
import HomeView from './HomeView.vue'
import AtlasView from './AtlasView.vue'
import ReplayView from './ReplayView.vue'
import TasksView from './TasksView.vue'
import { loadTraces, pairs } from './replay-data'
import report from '../../analysis/experiments/shortgame-history-paired-20261121/paired-summary.json'
import reportUrl from '../../analysis/experiments/shortgame-history-paired-20261121/paired-summary.json?url'
import reportTextUrl from '../../analysis/experiments/shortgame-history-paired-20261121/paired-report.md?url'

type Route = { page: 'home'; chapter: 'table' | 'decisions' | 'matrix' } | { page: 'atlas' | 'tasks' | 'missing' } | { page: 'replay'; seed: number; seat: string; step?: number }
const feature = '#/replay/1201/P3/3'
function readRoute(): Route {
  const path = location.hash.replace(/^#\/?|\/$/g, '')
  if (!path || path === 'table') return { page: 'home', chapter: 'table' }
  if (path === 'decisions' || path === 'matrix') return { page: 'home', chapter: path }
  if (path === 'atlas' || path === 'tasks') return { page: path }
  if (path === 'replay') return { page: 'replay', seed: 1201, seat: 'P3', step: 3 }
  const match = /^replay\/(\d+)\/(P[1-4])(?:\/([1-9]\d*))?$/.exec(path)
  if (match && pairs.some(p => p.seed === Number(match[1]) && p.seat === match[2])) {
    return { page: 'replay', seed: Number(match[1]), seat: match[2], step: match[3] ? Number(match[3]) : undefined }
  }
  return { page: 'missing' }
}

const route = ref<Route>(readRoute())
const lastReplay = ref(route.value.page === 'replay' ? location.hash : feature)
const dialog = ref<HTMLDialogElement | null>(null)
const main = ref<HTMLElement | null>(null)
const titles = { home: '决策展览', atlas: '实验全景', replay: '逐步回放', tasks: '任务工作台', missing: '页面未找到' }
const title = () => { document.title = titles[route.value.page] + ' · 牌局实验室' }
const counts = report.pairCounts
const calls = report.strategies.state.reservedCalls + report.strategies.history.reservedCalls
const distribution = Object.entries(counts.firstDifferenceSteps)
const maxCount = Math.max(...distribution.map(([, n]) => n))
const replayHref = computed(() => lastReplay.value || feature)
let navigation = 0
let transition: ViewTransition | undefined

async function followLocation() {
  const visit = ++navigation
  const next = readRoute()
  const differentPage = next.page !== route.value.page
  transition?.skipTransition()
  if (next.page === 'replay') {
    lastReplay.value = location.hash
    // Wait for the shared hand to be present in both transition snapshots.
    const pair = pairs.find(p => p.seed === next.seed && p.seat === next.seat)
    if (differentPage && pair) {
      try { await loadTraces(pair) } catch { /* The replay view handles offline errors and retry. */ }
    }
  }
  if (visit !== navigation) return
  const commit = async () => {
    if (visit !== navigation) return
    route.value = next
    title()
    await nextTick()
    if (differentPage) {
      main.value?.focus({preventScroll: true})
      if (next.page !== 'home') window.scrollTo({top: 0, behavior: 'instant'})
    }
  }
  // The home exhibit plays its own entrance as soon as it mounts.
  if (next.page === 'home' || !differentPage || !document.startViewTransition || matchMedia('(prefers-reduced-motion: reduce)').matches) {
    await commit()
    return
  }
  const sharesHand = route.value.page === 'home' && next.page === 'replay' &&
    next.seed === 1201 && next.seat === 'P3' && (next.step ?? 3) === 3
  document.documentElement.toggleAttribute('data-feature-transition', sharesHand)
  const current = document.startViewTransition(commit)
  transition = current
  // Skipping a superseded animation legitimately rejects ready.
  current.ready.catch(() => {})
  current.finished.finally(() => {
    if (transition === current) {
      transition = undefined
      document.documentElement.removeAttribute('data-feature-transition')
    }
  })
}

function rememberStep(seed: number, seat: string, step: number) {
  if (route.value.page !== 'replay' || readRoute().page !== 'replay') return
  const hash = '#/replay/' + seed + '/' + seat + '/' + step
  lastReplay.value = hash
  if (location.hash !== hash) history.replaceState(history.state, '', hash)
  route.value = { page: 'replay', seed, seat, step }
}
function closeBackdrop(event: MouseEvent) {
  if (!dialog.value || event.target !== dialog.value) return
  const r = dialog.value.getBoundingClientRect()
  if (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom) dialog.value.close()
}
onMounted(() => {
  title()
  window.addEventListener('hashchange', followLocation)
})
onUnmounted(() => {
  ++navigation
  transition?.skipTransition()
  window.removeEventListener('hashchange', followLocation)
})
</script>

<template>
  <a class="skip-link" href="#main-content" @click.prevent="main?.focus()">跳到主要内容</a>
  <header class="gallery-top">
    <a href="#/" class="gallery-brand" aria-label="牌局实验室首页" :aria-current="route.page === 'home' ? 'page' : undefined">
      <img :src="'/mark.svg'" alt="" width="28" height="28" /><strong>牌局实验室</strong>
    </a>
    <span class="gallery-wordmark" lang="en">Decision Gallery</span>
    <nav aria-label="主导航" class="gallery-nav">
      <a href="#/atlas" :aria-current="route.page === 'atlas' ? 'page' : undefined">实验全景</a>
      <a :href="replayHref" :aria-current="route.page === 'replay' ? 'page' : undefined">逐步回放</a>
      <a href="#/tasks" :aria-current="route.page === 'tasks' ? 'page' : undefined">任务工作台</a>
    </nav>
    <button class="archive-trigger" @click="dialog?.showModal()">实验档案 <ArrowUpRight :size="16" aria-hidden="true" /></button>
  </header>
  <main id="main-content" ref="main" tabindex="-1" class="gallery-main">
    <HomeView v-if="route.page === 'home'" :chapter="route.chapter" />
    <AtlasView v-else-if="route.page === 'atlas'" />
    <ReplayView v-else-if="route.page === 'replay'" :initial-seed="route.seed" :initial-seat="route.seat" :initial-step="route.step" @navigate="rememberStep" />
    <section v-else-if="route.page === 'missing'" class="unlisted"><h1>找不到这个实验页面。</h1><a href="#/atlas">从实验全景选择一对记录 <span aria-hidden="true">↗</span></a></section>
    <KeepAlive><TasksView v-if="route.page === 'tasks'" /></KeepAlive>
  </main>
  <dialog ref="dialog" class="study-dossier" aria-labelledby="report-title" @click="closeBackdrop">
    <div class="dossier-bar"><span>实验档案</span><button aria-label="关闭档案" @click="dialog?.close()"><X :size="18"/></button></div>
    <h2 id="report-title">公开历史对决策的影响</h2>
    <p>{{ report.config.model }} 在 {{ report.sources.length }} 个种子上轮换四个座位，比较两种输入下的首次动作分歧。</p>
    <dl class="dossier-facts"><div><dt>配对数</dt><dd>{{ counts.total }}</dd></div><div><dt>出现分歧</dt><dd>{{ counts.different }}</dd></div><div><dt>实际调用</dt><dd>{{ calls }}</dd></div></dl>
    <h3>首次分歧出现在哪一步</h3>
    <div v-for="[step,n] in distribution" :key="step" class="dossier-row"><span>第 {{ step }} 步</span><i><b :style="{width: n / maxCount * 100 + '%'}"></b></i><span>{{ n }} 对</span></div>
    <p>每局最多五步。达到上限时仍然存活的牌局尚未分出胜负。</p>
    <footer><a :href="reportTextUrl" download="paired-report.md"><Download :size="14"/>完整报告</a><a :href="reportUrl" download="paired-summary.json"><Download :size="14"/>配对数据 JSON</a></footer>
  </dialog>
</template>
