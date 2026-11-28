<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Download } from '@lucide/vue'
import { download, type Report, type Trial } from './context-data'

const props = defineProps<{ report: Report; records?: Trial[]; recordsUrl?: string; origin: string }>()
const percent = (n: number) => (n*100).toFixed(1)+'%'
const num = (n: number | null) => n === null ? '—' : n.toLocaleString('zh-CN',{maximumFractionDigits:1})
const signed = (n: number | null, suffix: string) => n === null ? '不可比较' : (n>0?'+':'')+num(n)+suffix
const names = computed(() => Object.fromEntries(props.report.variants.map(v=>[v.id,v.title])))
const selectedPair = ref(0)
const pair = computed(() => props.report.comparisons[selectedPair.value])
const selectedChange = ref(0)
const change = computed(() => pair.value?.changes[selectedChange.value])
const fetched = ref<Trial[]>([])
const loading = ref(false), loadError = ref('')
let revision = 0
watch(() => props.report, () => { revision++; selectedPair.value=0; selectedChange.value=0; fetched.value=[]; loading.value=false; loadError.value='' })
watch(selectedPair, () => { selectedChange.value=0 })
const rows = computed(() => props.records ?? fetched.value)
const selectedCase = ref(''), selectedRepeat = ref(0)
const caseIds = computed(() => [...new Set(rows.value.map(r=>r.caseId))])
const repeats = computed(() => [...new Set(rows.value.filter(r=>r.caseId===selectedCase.value).map(r=>r.repeat))].sort((a,b)=>a-b))
watch(caseIds, ids => { selectedCase.value=ids[0] ?? '' }, {immediate:true})
watch(repeats, ids => { if(!ids.includes(selectedRepeat.value)) selectedRepeat.value=ids[0] ?? 0 }, {immediate:true})
const trials = computed(() => rows.value.filter(r => r.caseId===selectedCase.value && r.repeat===selectedRepeat.value))
const maxTokens = computed(() => Math.max(1,...props.report.variants.map(v => v.usage.total.meanPerPlanned ?? 0)))
async function getRecords() {
  if (!props.recordsUrl || loading.value) return
  const version=revision
  loading.value=true; loadError.value=''
  try {
    const res=await fetch(props.recordsUrl)
    if(!res.ok) throw new Error('读取逐题记录失败，请重试。')
    const txt=await res.text()
    const parsed=txt.trim().split(/\r?\n/).filter(Boolean).map(line=>JSON.parse(line))
    if (revision===version) fetched.value=parsed
  } catch(e) { if(revision===version) loadError.value=e instanceof Error ? e.message : '读取失败' }
  finally { if(revision===version) loading.value=false }
}
async function inspectChange() {
  const c=change.value, version=revision
  if (!c) return
  if (!rows.value.length) await getRecords()
  if (revision!==version || !caseIds.value.includes(c.caseId)) return
  selectedCase.value=c.caseId
  selectedRepeat.value=c.repeat
  document.getElementById('context-records')?.scrollIntoView({block:'start'})
}
function exportReport() {
  download('report.json',JSON.stringify(props.report,null,2),'application/json')
}
</script>

<template>
  <section class="cx-results" aria-labelledby="context-result-title">
    <header class="cx-section-heading">
      <div><p class="cx-meta">{{ origin }} · {{ report.mode === 'mock' ? '离线模拟' : '真实模型' }} · {{ report.model }}</p>
        <h2 id="context-result-title">{{ report.title }}</h2></div>
      <button type="button" class="cx-link" @click="exportReport"><Download :size="15"/> 下载报告</button>
    </header>
    <p v-if="report.mode==='mock'" class="cx-note">这组数据来自离线模拟，用于验证执行和判分流程。模拟准确率不代表真实模型表现。</p>
    <div class="cx-twinchart" aria-label="准确率与每次计划答题的 Token 用量">
      <div><h3>准确率 <small>答对数 / 计划数</small></h3>
        <div v-for="v in report.variants" :key="v.id" class="cx-bar"><span>{{ v.title }}</span><i><b :style="{width:Math.min(100,v.accuracy*100)+'%'}"></b></i><strong>{{ percent(v.accuracy) }}</strong></div>
      </div>
      <div><h3>平均总 token <small>每次计划答题</small></h3>
        <div v-for="v in report.variants" :key="v.id" class="cx-bar cx-tokens"><span>{{ v.title }}</span><i><b v-if="v.usage.total.meanPerPlanned!==null" :style="{width:(v.usage.total.meanPerPlanned/maxTokens*100)+'%'}"></b></i><strong>{{ num(v.usage.total.meanPerPlanned) }}</strong></div>
      </div>
    </div>
    <div class="cx-scroll" tabindex="0" aria-label="版本对比明细">
      <table class="cx-table"><thead><tr><th>资料版本</th><th>答对 / 计划</th><th>无效回答</th><th>执行错误</th><th>缺失记录</th><th>平均输入 token</th><th>用量未知</th></tr></thead>
        <tbody><tr v-for="v in report.variants" :key="v.id"><th>{{ v.title }}</th><td>{{ v.correct }} / {{ v.planned }}</td><td>{{ v.invalid }}</td><td>{{ v.errors }}</td><td>{{ v.missing }}</td><td>{{ num(v.usage.input.meanPerPlanned) }}</td><td>{{ v.usage.total.unknownRecords }}</td></tr></tbody></table>
    </div>
    <p class="cx-meta">每个版本重复 {{ report.repeats }} 轮。用量不完整时，均值显示为「—」。</p>

    <div v-if="pair" class="cx-comparison">
      <div class="cx-section-heading"><h3>哪些答案变了？</h3>
        <label>比较版本 <select v-model.number="selectedPair"><option v-for="(p,i) in report.comparisons" :key="p.from+p.to" :value="i">{{ names[p.from] }} → {{ names[p.to] }}</option></select></label>
      </div>
      <p class="cx-summary"><b>{{ pair.wrongToRight }}</b> 次错变对，<b>{{ pair.rightToWrong }}</b> 次对变错；{{ pair.unscored }} 对无法比较合法答案。</p>
      <p class="cx-meta">准确率变化 {{ signed(pair.accuracyDeltaPp,' 个百分点') }} · 平均总 token 相对变化 {{ signed(pair.totalTokensChangePct,'%') }}</p>
      <div v-if="change" class="cx-change"><label>逐题变化 <select v-model.number="selectedChange"><option v-for="(c,i) in pair.changes" :key="c.caseId+'/'+c.repeat" :value="i">{{ c.caseId }} · 第 {{ c.repeat+1 }} 轮</option></select></label>
        <p>{{ change.fromAnswer ?? '无有效答案' }} → <strong>{{ change.toAnswer ?? '无有效答案' }}</strong></p>
        <button v-if="rows.length || recordsUrl" class="cx-link" type="button" @click="inspectChange">查看该题原文</button>
      </div>
    </div>
    <div id="context-records" class="cx-records">
      <h3>逐题核对</h3>
      <button v-if="!rows.length && recordsUrl" type="button" class="cx-secondary" :disabled="loading" @click="getRecords">{{ loading ? '正在读取…' : '读取原始输入与回答' }}</button>
      <p v-if="loadError" role="alert" class="cx-error">{{ loadError }}</p>
      <template v-if="rows.length">
        <div class="cx-controls"><label>案例 <select v-model="selectedCase"><option v-for="id in caseIds" :key="id">{{ id }}</option></select></label>
          <label>重复轮次 <select v-model.number="selectedRepeat"><option v-for="r in repeats" :key="r" :value="r">{{ r+1 }}</option></select></label></div>
        <details v-for="t in trials" :key="t.variantId" class="cx-trial"><summary>{{ names[t.variantId] }} · {{ t.status==='valid' ? (t.correct ? '答对' : '答错') : (t.status==='error' ? '执行错误' : '无效回答') }} · {{ t.answer ?? '—' }}</summary>
          <dl><dt>模型实际输入</dt><dd><pre>{{ t.prompt }}</pre></dd><dt>原始回答</dt><dd><pre>{{ t.raw ?? '没有返回' }}</pre></dd><dt>评分参考</dt><dd>{{ (t.accepted??[t.expected]).join(' / ') }}</dd><dt>输入 / 总 token</dt><dd>{{ num(t.promptTokens) }} / {{ num(t.totalTokens) }}</dd></dl>
        </details>
      </template>
      <p v-if="!rows.length && !recordsUrl" class="cx-meta">当前报告只包含汇总数据。</p>
    </div>
  </section>
</template>
