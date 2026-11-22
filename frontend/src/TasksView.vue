<script setup lang="ts">
import { computed, onActivated, onDeactivated, onMounted, onUnmounted, ref, watch } from 'vue'
import {
  AlertCircle, Check, ChevronDown, ChevronRight, CircleDot, ClipboardList, Cpu,
  KeyRound, Layers3, ListChecks, LoaderCircle, Play, RefreshCw, SlidersHorizontal, Timer,
} from '@lucide/vue'
import {
  ApiError, createRun, getReport, listRuns, pendingSubmission, saveSubmission, setSessionKey,
  type Report, type Run, type RunMode, type RunStatus, type ShortGameConfig, type Strategy,
} from './tasks-api'
import './tasks.css'

const labels: Record<RunStatus, string> = {
  QUEUED: '待领取', RUNNING: '运行中', SUCCEEDED: '已完成', FAILED: '失败', CANCELLED: '已取消',
}
const strategyNames: Record<Strategy, string> = { state: '当前局面', history: '局面及历史' }
const modes: { value: RunMode; label: string }[] = [
  { value: 'mock', label: '本地模拟' }, { value: 'llm', label: '真实模型' },
]
const strategies: Strategy[] = ['state', 'history']
const stored = pendingSubmission()
const seed = ref<number | string>(stored?.config.seed ?? 1201)
const seat = ref(stored?.config.seat ?? 'P3')
const strategy = ref<Strategy>(stored?.config.strategy ?? 'state')
const steps = ref<number | string>(stored?.config.stepLimit ?? 5)
const mode = ref<RunMode>(stored?.config.mode ?? 'mock')
const submission = ref(stored)
const submitting = ref(false)
const submitted = ref('')
const submitError = ref(stored ? '上次创建尚未确认，可用原请求重新获取结果。' : '')
const rows = ref<Run[]>([])
const hasLoaded = ref(false)
const loading = ref(false)
const listError = ref('')
const connection = ref<'connecting' | 'online' | 'auth' | 'unavailable'>('connecting')
const showAuth = ref(false)
const draftKey = ref('')
const selectedId = ref('')
const selected = computed(() => rows.value.find(row => row.runId === selectedId.value))
const report = ref<Report | null>(null)
const reportError = ref('')
const loadingReport = ref(false)
const formValid = computed(() => typeof seed.value === 'number' && Number.isInteger(seed.value)
  && seed.value >= 0 && seed.value <= 2147483647 && typeof steps.value === 'number'
  && Number.isInteger(steps.value) && steps.value >= 1 && steps.value <= 32)
const budget = computed(() => typeof steps.value === 'number' && Number.isInteger(steps.value)
  && steps.value >= 1 && steps.value <= 32 ? steps.value : null)
const connectionLabel = computed(() => ({
  connecting: '连接中', online: '控制面已连接', auth: '等待鉴权', unavailable: '连接中断',
})[connection.value])
const isActive = (s: RunStatus) => s === 'QUEUED' || s === 'RUNNING'
const dateFormat = new Intl.DateTimeFormat('zh-CN', {
  month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false,
})
let pollTimer: number | undefined
let listGeneration = 0
let reportGeneration = 0
let mounted = true
let suspended = false

function explain(e: unknown) {
  return e instanceof Error ? e.message : '请求未完成，请重试。'
}

function handleConnectionError(e: unknown) {
  if (e instanceof ApiError && (e.status === 401 || e.status === 403)) {
    connection.value = 'auth'
    showAuth.value = true
    rows.value = []
    selectedId.value = ''
    hasLoaded.value = false
  } else {
    connection.value = 'unavailable'
  }
}

async function refresh() {
  if (suspended) return
  const generation = ++listGeneration
  window.clearTimeout(pollTimer)
  loading.value = true
  try {
    const result = await listRuns()
    if (generation !== listGeneration || !mounted) return
    if (!Array.isArray(result)) throw new Error('控制面任务列表格式异常，请检查接口版本。')
    rows.value = result
    hasLoaded.value = true
    listError.value = ''
    connection.value = 'online'
    if (result.some(row => isActive(row.status))) {
      pollTimer = window.setTimeout(refresh, 2500)
    }
  } catch (e) {
    if (generation !== listGeneration || !mounted) return
    listError.value = explain(e)
    handleConnectionError(e)
  } finally {
    if (generation === listGeneration) loading.value = false
  }
}

async function loadReport() {
  const generation = ++reportGeneration
  const current = selected.value
  reportError.value = ''
  if (!current) {
    report.value = null
    loadingReport.value = false
    return
  }
  if (report.value?.runId !== current.runId) report.value = null
  loadingReport.value = true
  try {
    const result = await getReport(current.runId)
    if (generation === reportGeneration && mounted) report.value = result
  } catch (e) {
    if (generation === reportGeneration && mounted) reportError.value = explain(e)
  } finally {
    if (generation === reportGeneration) loadingReport.value = false
  }
}

watch([() => selected.value?.runId, () => selected.value?.updatedAt, () => selected.value?.status],
  loadReport, { flush: 'post' })

async function applyKey() {
  setSessionKey(draftKey.value)
  draftKey.value = ''
  showAuth.value = false
  await refresh()
}

function requestId() {
  return 'workbench-' + Array.from(crypto.getRandomValues(new Uint8Array(16)),
    byte => byte.toString(16).padStart(2, '0')).join('')
}

async function submit() {
  if (submitting.value || !formValid.value || connection.value !== 'online') return
  const config: ShortGameConfig = {
    suiteVersion: 'shortgame-v1', mode: mode.value, seed: Number(seed.value), seat: seat.value,
    strategy: strategy.value, stepLimit: Number(steps.value), maxCalls: Number(steps.value),
    maxAttempts: 1, temperature: 0,
  }
  // Keep the same request after a timeout, including when the user reloads the tab.
  const request = submission.value ?? { id: requestId(), config }
  saveSubmission(request)
  submission.value = request
  submitting.value = true
  submitted.value = ''
  submitError.value = ''
  try {
    const run = await createRun(request)
    saveSubmission(null)
    submission.value = null
    if (!mounted) return
    rows.value = [run, ...rows.value.filter(row => row.runId !== run.runId)].slice(0, 20)
    submitted.value = `已创建任务 ${run.runId.slice(0, 8)}。`
    selectedId.value = run.runId
    await refresh()
  } catch (e) {
    if (!mounted) return
    if (e instanceof ApiError && (e.status === 401 || e.status === 403)) {
      // An earlier request may have succeeded before a retry lost authorization.
      handleConnectionError(e)
      submitError.value = '请连接控制面后重试原请求。'
    } else if (e instanceof ApiError && [400, 409].includes(e.status)) {
      submission.value = null
      saveSubmission(null)
      submitError.value = explain(e)
    } else {
      submitError.value = `${explain(e)} 提交结果尚未确认，可重试原请求。`
    }
  } finally {
    submitting.value = false
  }
}

onMounted(refresh)
onDeactivated(() => {
  suspended = true
  window.clearTimeout(pollTimer)
  ++listGeneration
})
onActivated(() => {
  if (!suspended) return
  suspended = false
  refresh()
})
onUnmounted(() => {
  mounted = false
  window.clearTimeout(pollTimer)
  ++listGeneration
  ++reportGeneration
})
</script>

<template>
  <section class="task-screen" aria-labelledby="tasks-heading">
    <header class="task-page-head">
      <div>
        <h1 id="tasks-heading">任务工作台</h1>
        <p>选择种子、模型座位和输入策略，运行一局短局评测，跟踪实际用量与结果。</p>
      </div>
      <button type="button" class="task-secondary" :aria-expanded="showAuth" @click="showAuth = !showAuth">
        <KeyRound :size="15" /> 访问设置
      </button>
    </header>

    <form v-if="showAuth" class="task-auth" @submit.prevent="applyKey">
      <label for="task-key"><strong>控制面访问密钥</strong><small>使用控制面配置的 X-API-Key，密钥仅在本页会话中使用。</small></label>
      <input id="task-key" v-model="draftKey" type="password" autocomplete="off" placeholder="输入访问密钥" required />
      <button class="task-secondary" type="submit" :disabled="!draftKey.trim() || loading">连接</button>
    </form>

    <section class="task-panel" aria-labelledby="create-heading">
      <div class="task-panel-heading">
        <div class="task-section-icon"><SlidersHorizontal :size="19" /></div>
        <h2 id="create-heading">创建短局任务</h2>
      </div>
      <form class="task-form" @submit.prevent="submit">
        <div class="task-config">
          <fieldset :disabled="submitting || !!submission">
            <legend>执行模式</legend>
            <div class="task-segment">
              <label v-for="item in modes" :key="item.value" :class="{ chosen: item.value === mode }">
                <input v-model="mode" type="radio" name="run-mode" :value="item.value" />
                <component :is="item.value === 'mock' ? Cpu : CircleDot" :size="15" />{{ item.label }}
              </label>
            </div>
          </fieldset>
          <fieldset :disabled="submitting || !!submission">
            <legend>策略输入</legend>
            <div class="task-segment">
              <label v-for="item in strategies" :key="item" :class="{ chosen: item === strategy }">
                <input v-model="strategy" type="radio" name="run-strategy" :value="item" />
                {{ strategyNames[item] }}
              </label>
            </div>
          </fieldset>
          <div class="task-numbers">
            <label>发牌种子<input v-model.number="seed" type="number" min="0" max="2147483647" step="1" required :disabled="!!submission" /></label>
            <label>模型座位<select v-model="seat" :disabled="!!submission">
              <option v-for="s in ['P1','P2','P3','P4']" :key="s" :value="s">{{ s }}</option>
            </select></label>
            <label>步数上限<input v-model.number="steps" type="number" min="1" max="32" step="1" required :disabled="!!submission" /></label>
          </div>
        </div>
        <aside class="task-budget" aria-label="预算预览">
          <div class="task-budget-title"><Layers3 :size="17" /> 调用预算</div>
          <div class="task-budget-number"><strong>{{ budget ?? '—' }}</strong><span>次预留上限</span></div>
          <p v-if="mode === 'mock'">每步最多一次预留，由本地策略执行。真实模型调用为 0 次。</p>
          <p v-else>每步最多一次预留，最多发起 {{ budget ?? '—' }} 次真实模型请求，按供应商用量计费。</p>
          <button class="task-primary" type="submit" :disabled="!formValid || submitting || connection !== 'online'">
            <component :is="submitting ? LoaderCircle : Play" :size="15" :class="{ 'task-spin': submitting }" />
            {{ submitting ? '正在提交' : submission ? '重试原请求' : mode === 'mock' ? '创建模拟任务' : '创建真实模型任务' }}
          </button>
        </aside>
      </form>
      <p v-if="submitError" class="task-feedback task-error" role="alert"><AlertCircle :size="16" />{{ submitError }}</p>
      <p v-else-if="submitted" class="task-feedback" role="status"><Check :size="16" />{{ submitted }}</p>
    </section>

    <section class="task-panel task-queue" aria-labelledby="queue-heading">
      <div class="task-panel-heading task-list-head">
        <div class="task-section-icon"><ClipboardList :size="19" /></div>
        <div><h2 id="queue-heading">最近任务</h2><p>控制面最近创建的 20 项任务</p></div>
        <span class="task-connection" :data-state="connection"><i />{{ connectionLabel }}</span>
        <button type="button" class="task-secondary task-refresh" :disabled="loading" @click="refresh">
          <RefreshCw :size="14" :class="{ 'task-spin': loading }" /> 刷新
        </button>
      </div>
      <div v-if="listError" class="task-list-error" role="alert"><AlertCircle :size="16" />
        <span>{{ listError }}{{ rows.length ? ' 当前显示上次取得的记录。' : '' }}</span>
      </div>
      <div v-if="rows.length" class="task-table-container">
        <table class="task-table">
          <thead><tr><th>任务 / 种子</th><th>策略输入</th><th>状态</th><th>已预留 / 上限</th><th>创建时间</th></tr></thead>
          <tbody v-for="row in rows" :key="row.runId">
            <tr :class="{ 'task-row-open': selectedId === row.runId }">
              <td><button class="task-open-row" type="button" :aria-expanded="selectedId === row.runId"
                :aria-label="`查看任务 ${row.runId} 的报告`" @click="selectedId = selectedId === row.runId ? '' : row.runId">
                <component :is="selectedId === row.runId ? ChevronDown : ChevronRight" :size="15" />
                <span><b>{{ row.config.seat ? '种子 ' + row.config.seed + ' / ' + row.config.seat : row.suiteVersion }}</b><small>{{ row.runId.slice(0,8) }}</small></span>
              </button></td>
              <td><strong>{{ row.config.strategy ? strategyNames[row.config.strategy] : '单步探针' }}</strong><small>{{ row.config.mode === 'mock' ? '本地模拟' : '真实模型' }}</small></td>
              <td><span class="task-status" :data-status="row.status"><i />{{ labels[row.status] || row.status }}</span></td>
              <td class="task-count">{{ row.callCount }} <span>/ {{ row.config.maxCalls }}</span></td>
              <td class="task-date"><time :datetime="row.createdAt">{{ dateFormat.format(new Date(row.createdAt)) }}</time></td>
            </tr>
            <tr v-if="selectedId === row.runId" class="task-detail"><td colspan="5">
              <p class="task-detail-id">任务编号 <code>{{ row.runId }}</code></p>
              <p v-if="reportError" class="task-error" role="alert">{{ reportError }} <button class="task-link" type="button" @click="loadReport">重试报告</button></p>
              <div v-if="report?.runId === row.runId" class="task-metrics">
                <span><ListChecks :size="14" />{{ report.committedSteps !== undefined ? '已提交动作' : '已完成样本' }} <b>{{ report.committedSteps ?? report.completedCases }}</b></span>
                <span>已回传 token <b>{{ report.totalTokens.toLocaleString() }}</b></span>
                <span><Timer :size="14" />P95 延迟 <b>{{ report.p95LatencyMs === null ? '—' : report.p95LatencyMs + ' ms' }}</b></span>
                <span>待确认预留 <b>{{ report.unfinishedAttempts }}</b></span>
              </div>
              <p v-else-if="loadingReport">正在读取报告…</p>
              <p v-if="row.lastError" class="task-error">{{ row.lastError }}</p>
            </td></tr>
          </tbody>
        </table>
      </div>
      <p v-else-if="loading && !hasLoaded" class="task-empty" role="status">正在读取任务…</p>
      <p v-else-if="hasLoaded && !listError" class="task-empty"><ClipboardList :size="23" /><strong>暂无评测任务</strong>在上方创建第一局模拟评测。</p>
    </section>
  </section>
</template>
