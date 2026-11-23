<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'
import { ArrowLeft, ChevronDown, ChevronLeft, ChevronRight, FastForward, TriangleAlert } from '@lucide/vue'
import ReplayTable from './ReplayTable.vue'
import ReplayAssistant from './ReplayAssistant.vue'
import {
  eventText, loadTraces, moveLabel, outcomeNames, pairs, readCachedTraces, requestModel,
  seeds, strategies, strategyNames, type RecordedStep, type Strategy,
} from './replay-data'
import './replay.css'

const props = withDefaults(defineProps<{ initialSeed?: number; initialSeat?: string; initialStep?: number }>(), {
  initialSeed: 1201, initialSeat: 'P3',
})
const emit = defineEmits<{ navigate: [seed: number, seat: string, step: number] }>()
const seed = ref(props.initialSeed)
const seat = ref(props.initialSeat)
const selected = computed(() => pairs.find(pair => pair.seed === seed.value && pair.seat === seat.value))
const seats = computed(() => pairs.filter(pair => pair.seed === seed.value).map(pair => pair.seat))
const traces = shallowRef<Record<Strategy, RecordedStep[]> | null>(null)
const retry = ref(0)
const error = ref('')
const step = ref(1)
const boardStrategy = ref<Strategy>('state')
const firstDifference = computed(() => selected.value?.firstDifference?.step)
const split = computed(() => firstDifference.value !== undefined && step.value > firstDifference.value)
const rows = computed(() => ({
  state: traces.value?.state.find(row => row.step === step.value),
  history: traces.value?.history.find(row => row.step === step.value),
}))
const length = computed(() => Math.max(0, ...strategies.flatMap(s => traces.value?.[s].map(row => row.step) ?? [])))
const failedStep = computed(() => strategies.flatMap(s => traces.value?.[s] ?? []).find(row => row.outcome === 'ERROR')?.step)
const board = computed(() => rows.value[boardStrategy.value]?.view)
const boardLabel = computed(() => split.value ? strategyNames[boardStrategy.value] + '的局面' : '共同局面')
const title = computed(() => {
  if (!traces.value) return '配对回放'
  let phrase = '动作一致'
  if (step.value === failedStep.value) phrase = '动作被拒绝'
  else if (step.value === firstDifference.value) phrase = '首次分歧'
  else if (split.value) phrase = '分支回放'
  return `第 ${step.value} 步，${phrase}。`
})
const description = computed(() => {
  const view = board.value
  if (!view) return '正在读取该配对的决策记录。'
  if (split.value) return `两条轨迹已在第 ${firstDifference.value} 步分开。可切换输入策略，查看各自的手牌和局面。`
  const prefix = step.value === firstDifference.value && step.value > 1 ? `前 ${step.value - 1} 步的动作一致。` : ''
  if (view.phase === 'challenge' && view.last_play) return `${prefix}${view.last_play.player} 声称打出 ${view.last_play.count} 张 ${view.target_card}，轮到 ${view.seat} 判断是否质疑。`
  return `${prefix}本轮目标牌为 ${view.target_card}，轮到 ${view.seat} 选择要打出的牌。`
})

function chooseStep(next: number) {
  step.value = length.value ? Math.max(1, Math.min(length.value, next)) : next
  const failedStrategy = strategies.find(strategy => rows.value[strategy]?.outcome === 'ERROR')
  if (failedStrategy) boardStrategy.value = failedStrategy
  else if (!rows.value[boardStrategy.value]) boardStrategy.value = rows.value.state ? 'state' : 'history'
}
function go(next: number) {
  if (!Number.isInteger(next) || next < 1 || next > length.value) return
  chooseStep(next)
  emit('navigate', seed.value, seat.value, step.value)
}
function changePair(nextSeed: number, nextSeat: string) {
  seed.value = nextSeed
  seat.value = nextSeat
  step.value = selected.value?.firstDifference?.step ?? 1
  emit('navigate', nextSeed, nextSeat, step.value)
}
watch([() => props.initialSeed, () => props.initialSeat, () => props.initialStep], ([nextSeed, nextSeat, nextStep]) => {
  const pairChanged = nextSeed !== seed.value || nextSeat !== seat.value
  seed.value = nextSeed
  seat.value = nextSeat
  const requested = nextStep ?? firstDifference.value ?? 1
  if (pairChanged) step.value = requested
  else chooseStep(requested)
}, { immediate: true })
watch([selected, retry], async ([pair], _previous, onCleanup) => {
  let stale = false
  onCleanup(() => { stale = true })
  traces.value = pair ? readCachedTraces(pair) ?? null : null
  error.value = ''
  boardStrategy.value = 'state'
  if (!pair) { error.value = '这组种子和座位没有归档记录。'; return }
  try {
    if (!traces.value) {
      const result = await loadTraces(pair)
      if (stale) return
      traces.value = result
    }
    const requested = step.value
    chooseStep(requested)
    if (step.value !== requested) emit('navigate', seed.value, seat.value, step.value)
  } catch {
    if (!stale) error.value = '未能读取轨迹文件，请重试。'
  }
}, { immediate: true })

function timelineLabel(n: number) {
  if (n === failedStep.value) return '拒绝'
  if (n === firstDifference.value) return '分歧'
  if (firstDifference.value !== undefined && n > firstDifference.value) return '分支'
  return '一致'
}
const actionText = (row: RecordedStep) => row.action && 'challenge' in row.action && !row.action.challenge
  ? '放过' : moveLabel(row)
</script>

<template>
  <section class="rv-page" aria-labelledby="replay-title">
    <div class="rv-location">
      <div class="rv-filters">
        <span class="rv-dot" aria-hidden="true"></span>
        <label>种子 <select :value="seed" aria-label="发牌种子" @change="changePair(Number(($event.target as HTMLSelectElement).value), seat)"><option v-for="value in seeds" :key="value">{{ value }}</option></select><ChevronDown :size="12" /></label>
        <span aria-hidden="true">/</span>
        <label>座位 <select :value="seat" aria-label="模型座位" @change="changePair(seed, ($event.target as HTMLSelectElement).value)"><option v-for="value in seats" :key="value">{{ value }}</option></select><ChevronDown :size="12" /></label>
      </div>
      <a href="#/atlas" class="rv-return"><ArrowLeft :size="15" />实验全景</a>
    </div>
    <header class="rv-page-head">
      <h1 id="replay-title">{{ title }}</h1>
      <p v-if="!error">{{ description }}</p>
    </header>
    <ReplayAssistant v-if="traces && !error" :key="seed + seat + '/' + step" :seed="seed" :seat="seat" :step="step" />
    <div v-if="error" class="rv-status" role="alert">{{ error }} <button type="button" @click="retry++">重试</button></div>
    <div v-else-if="!traces" class="rv-status" role="status">正在打开归档轨迹…</div>
    <template v-else>
      <div class="rv-exhibit">
        <div class="rv-sample">
          <div v-if="split" class="rv-branch-switch" role="group" aria-label="切换牌桌轨迹">
            <button v-for="strategy in strategies" :key="strategy" :aria-pressed="boardStrategy === strategy" :disabled="!rows[strategy]" type="button" @click="boardStrategy = strategy">{{ strategyNames[strategy] }}</button>
          </div>
          <ReplayTable v-if="board" :view="board" :label="boardLabel" />
          <p v-else>这条轨迹已结束。</p>
        </div>
        <article v-for="strategy in strategies" :key="strategy" :class="['rv-arm', 'rv-' + strategy]">
          <header class="rv-arm-head"><h2>{{ strategyNames[strategy] }}</h2><span v-if="step === traces[strategy].at(-1)?.step">{{ outcomeNames[selected!.outcomes[strategy]] }}</span></header>
          <template v-if="rows[strategy]">
            <div class="rv-action-area">
              <strong :class="{ 'rv-long-action': actionText(rows[strategy]!).length > 4 }">{{ actionText(rows[strategy]!) }}</strong>
            </div>
            <div class="rv-output"><small>模型原始回答</small><pre>{{ rows[strategy]!.content }}</pre></div>
            <p v-if="rows[strategy]!.outcome === 'ERROR'" class="rv-error"><TriangleAlert :size="15" />{{ rows[strategy]!.errorMessage || rows[strategy]!.errorType }}</p>
            <div class="rv-usage"><span>输入 {{ rows[strategy]!.promptTokens }} tokens</span><span>输出 {{ rows[strategy]!.completionTokens }} tokens</span></div>
            <div :key="seed + seat + step" class="rv-details">
              <details v-if="rows[strategy]!.view.public_history"><summary>查看公开历史 <span>{{ rows[strategy]!.view.public_history!.length }} 条</span><ChevronDown :size="14" /></summary><ol><li v-for="(event, index) in rows[strategy]!.view.public_history" :key="index">{{ eventText(event) }}</li></ol></details>
              <details><summary>完整输入与调用信息<ChevronDown :size="14" /></summary><p>{{ rows[strategy]!.modelVersion || requestModel }} · {{ (rows[strategy]!.latencyMs / 1000).toFixed(2) }} s</p><pre>{{ rows[strategy]!.prompt }}</pre></details>
            </div>
          </template>
          <p v-else class="rv-ended">轨迹已结束，{{ outcomeNames[selected!.outcomes[strategy]] }}。</p>
        </article>
      </div>
      <nav class="rv-transport" aria-label="回放步骤">
        <strong>动作轨迹</strong>
        <div class="rv-timeline">
          <button v-for="n in length" :key="n" :class="['rv-step', { 'rv-current': n === step }]" type="button" :aria-current="n === step ? 'step' : undefined" :aria-label="'查看第 ' + n + ' 步，' + timelineLabel(n)" @click="go(n)">第 {{ n }} 步 <small>· {{ timelineLabel(n) }}</small></button>
        </div>
        <div class="rv-arrows"><button type="button" aria-label="上一步" :disabled="step === 1" @click="go(step - 1)"><ChevronLeft :size="17" /></button><button type="button" aria-label="下一步" :disabled="step === length" @click="go(step + 1)"><ChevronRight :size="17" /></button></div>
      </nav>
      <div class="rv-jumps">
        <button v-if="firstDifference !== undefined && firstDifference !== step" type="button" @click="go(firstDifference)"><FastForward :size="15" />跳至首次分歧</button>
        <button v-if="failedStep && failedStep !== step" type="button" @click="go(failedStep)"><TriangleAlert :size="15" />查看失败步骤</button>
      </div>
    </template>
  </section>
</template>
