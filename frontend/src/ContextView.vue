<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, shallowRef } from 'vue'
import { ChevronDown, Download, Play, Upload } from '@lucide/vue'
import ContextResults from './ContextResults.vue'
import { createRun, csvTemplate, download, importCsv, options, readSuite, runResults, runStatus, type Report, type Suite, type Trial } from './context-data'
import './context.css'

const banks = import.meta.glob('../../contracts/context-eval/*.json',{eager:true,import:'default'})
const suites = Object.values(banks).map(readSuite).sort((a,b) => Number(b.id==='support-bundles-v1')-Number(a.id==='support-bundles-v1'))
const archived = import.meta.glob<Report>('../../analysis/experiments/context-v1-*/report.json',{eager:true,import:'default'})
const rawUrls = import.meta.glob<string>('../../analysis/experiments/context-v1-*/records.jsonl',{eager:true,import:'default',query:'?url'})
const archives=Object.entries(archived).map(([path,report]) => ({report,recordsUrl:rawUrls[path.replace('report.json','records.jsonl')]}))
  .sort((a,b)=>Number(b.report.suiteId==='support-bundles-v1')-Number(a.report.suiteId==='support-bundles-v1'))
const suite=shallowRef<Suite|undefined>(suites[0]), imported=shallowRef<Suite>()
const bankChoice=ref('0'), importInput=ref<HTMLInputElement>(), importError=ref('')
const selected=ref<string[]>(suite.value?.variants.map(v=>v.id)??[])
const orderedIds=computed(()=>suite.value?.variants.filter(v=>selected.value.includes(v.id)).map(v=>v.id)??[])
const repeats=ref(3), mode=ref('mock'), previewCase=ref(0), openPreview=ref(false)
const currentCase=computed(()=>suite.value?.cases[previewCase.value])
const service=ref<'loading'|'online'|'offline'>('loading'), live=ref(false), model=ref(''), limit=ref(1536)
const planned=computed(()=>(suite.value?.cases.length??0)*orderedIds.value.length*(Number(repeats.value)||0))
const busy=ref(false), submitting=ref(false), done=ref(0), runTotal=ref(0), runError=ref(''), runId=ref('')
const sessionKey='context-workbench-run-v1'
let stopped=false
let timer=0
const canRun=computed(()=>suite.value && orderedIds.value.length>=1 && Number.isInteger(repeats.value) && repeats.value>=1 && repeats.value<=20 &&
  planned.value>0 && planned.value<=limit.value && service.value==='online' && !busy.value && !submitting.value)
const result=shallowRef<Report|undefined>(archives[0]?.report), records=shallowRef<Trial[]>(), recordsUrl=ref(archives[0]?.recordsUrl)
const resultSource=ref('已归档实验'), archiveChoice=ref(archives.length?'0':'')
let liveResult: {report:Report;records:Trial[]} | undefined
const errorMessage=(e:unknown)=>e instanceof Error ? e.message : '操作失败，请重试。'

function chooseBank() {
  const next=bankChoice.value==='file' ? imported.value : suites[Number(bankChoice.value)]
  if (!next) return
  suite.value=next; selected.value=next.variants.map(v=>v.id); previewCase.value=0; importError.value=''
}
async function selectFile(event:Event) {
  const input=event.target as HTMLInputElement, file=input.files?.[0]
  if (!file) return
  importError.value=''
  try {
    if (file.size>2*1024*1024) throw new Error('请选择 2 MB 以内的题库。')
    const content=await file.text()
    const isCsv=file.name.toLowerCase().endsWith('.csv')
    if (isCsv && !suite.value) throw new Error('请先选择题库模板，再导入 CSV 案例。')
    const next=isCsv ? importCsv(suite.value!,content) : readSuite(JSON.parse(content.replace(/^\uFEFF/,'')))
    imported.value=next; bankChoice.value='file'; chooseBank(); openPreview.value=true
  } catch(e) { importError.value=errorMessage(e) }
  finally {input.value=''}
}
async function connect() {
  service.value='loading'
  try {
    const config=await options()
    service.value='online'; live.value=config.llm; model.value=config.model??''; limit.value=config.maxCalls??1536
  } catch {service.value='offline'; live.value=false}
  if(!live.value) mode.value='mock'
}
function savedRun(id: string) {
  try {if(id) sessionStorage.setItem(sessionKey,id); else sessionStorage.removeItem(sessionKey)} catch { /* Storage may be disabled. */ }
}
function showArchive() {
  if(archiveChoice.value==='current' && liveResult) {
    result.value=liveResult.report; records.value=liveResult.records; recordsUrl.value=''; resultSource.value='本次工作台实验'; return
  }
  const a=archives[Number(archiveChoice.value)]
  if(!a)return
  result.value=a.report; records.value=undefined; recordsUrl.value=a.recordsUrl; resultSource.value='已归档实验'
}
async function poll() {
  const id=runId.value
  if (!id || stopped) return
  window.clearTimeout(timer)
  runError.value=''; busy.value=true
  try {
    const status=await runStatus(id)
    if (stopped || id!==runId.value) return
    done.value=status.completed; runTotal.value=status.planned
    if (status.state==='running') {
      timer=window.setTimeout(poll,1200)
      return
    }
    if (status.state!=='done') {
      savedRun(''); runId.value=''
      throw new Error(status.error??'运行终止，请检查本地实验目录。')
    }
    const data=await runResults(id)
    if (stopped || id!==runId.value) return
    liveResult=data; archiveChoice.value='current'; showArchive(); busy.value=false
  } catch(e) {if(!stopped){busy.value=false; runError.value=errorMessage(e)}}
}
async function run() {
  if(!canRun.value || !suite.value)return
  submitting.value=true; runError.value=''
  try {
    const data=await createRun(suite.value,orderedIds.value,repeats.value,mode.value)
    if(stopped)return
    runId.value=data.id; savedRun(data.id); done.value=0; runTotal.value=planned.value
    await poll()
  } catch(e) {runError.value=errorMessage(e)}
  finally {submitting.value=false}
}
onMounted(async()=>{
  await connect()
  if(stopped || service.value!=='online')return
  try {runId.value=sessionStorage.getItem(sessionKey)??''}catch{/* optional */}
  if(runId.value)await poll()
})
onUnmounted(()=>{stopped=true;window.clearTimeout(timer)})
</script>

<template>
  <div class="cx-page">
    <header class="cx-intro"><h1>上下文对照实验</h1><p>给同一批题换一份资料，比较 AI 答对了几题、多用了多少 token。</p></header>
    <div class="cx-layout">
      <section class="cx-setup" aria-labelledby="cx-new-title">
        <div class="cx-section-heading"><h2 id="cx-new-title">配置实验</h2><button class="cx-link" type="button" :disabled="busy || submitting" @click="importInput?.click()"><Upload :size="15"/> 导入题库</button></div>
        <input ref="importInput" class="cx-hidden" type="file" accept=".json,.csv" aria-label="导入 JSON 题库或 CSV 案例" @change="selectFile">
        <p v-if="importError" role="alert" class="cx-error">{{ importError }}</p>
        <form @submit.prevent="run">
          <fieldset :disabled="busy || submitting" class="cx-fields">
            <label class="cx-stack">题库<select v-model="bankChoice" @change="chooseBank"><option v-for="(b,i) in suites" :key="b.id" :value="String(i)">{{ b.title }}（{{ b.cases.length }} 题）</option><option v-if="imported" value="file">已导入 · {{ imported.title }}（{{ imported.cases.length }} 题）</option></select></label>
            <div v-if="suite" class="cx-template"><span>用当前题库作模板</span><button type="button" class="cx-link" @click="download('cases.csv',csvTemplate(suite),'text/csv;charset=utf-8')">下载 CSV</button><button type="button" class="cx-link" @click="download(suite.id+'.json',JSON.stringify(suite,null,2),'application/json')">下载 JSON</button></div>
            <fieldset class="cx-variants"><legend>比较哪些资料版本？</legend>
              <label v-for="v in suite?.variants" :key="v.id"><input v-model="selected" type="checkbox" :value="v.id"/><span>{{ v.title }}</span><small>{{ v.materials.length }} 段额外资料</small></label>
            </fieldset>
            <div class="cx-controls">
              <label>每个版本重复几轮<input type="number" min="1" max="20" step="1" required v-model.number="repeats"></label>
              <label>执行方式<select v-model="mode"><option value="mock">离线模拟</option><option value="llm" :disabled="!live">{{ live ? '真实模型 · '+model : '真实模型（服务未启用）' }}</option></select></label>
            </div>
          </fieldset>
          <template v-if="suite">
            <div class="cx-plan"><span>计划答题</span><strong>{{ planned.toLocaleString() }} <small>次</small></strong></div>
            <p v-if="planned>limit" class="cx-error">每次实验上限 {{ limit }} 次。请减少版本、案例或重复轮次。</p>
            <p v-else class="cx-meta">{{ suite.cases.length }} 道题 × {{ selected.length }} 个版本 × {{ repeats || 0 }} 轮。{{ mode==='mock' ? '不调用模型，模拟器每次选择第一个选项。' : '按模型供应商用量计费。' }}</p>
          </template>
          <button type="submit" class="cx-primary" :disabled="!canRun"><Play :size="15"/>{{ submitting ? '正在提交…' : busy ? '实验进行中…' : mode==='mock' ? '运行离线模拟' : '运行真实模型实验' }}</button>
          <p role="status" v-if="busy">已记录 {{ done }} / {{ runTotal }} 次答题。</p>
          <p role="status" v-if="service==='offline'" class="cx-note">启动本地服务后可运行实验：<code>python scripts/context_workbench.py</code>。打开 <a href="http://127.0.0.1:8091/">本地工作台</a> 或 <button type="button" class="cx-link" @click="connect">重新连接</button>。</p>
          <p v-if="runError" class="cx-error" role="alert">{{ runError }} <button v-if="runId" type="button" class="cx-link" @click="poll">重新查询</button></p>
        </form>
        <div v-if="suite && currentCase" class="cx-preview">
          <button class="cx-disclose" :aria-expanded="openPreview" type="button" @click="openPreview=!openPreview">预览题目与资料 <ChevronDown :size="16"/></button>
          <template v-if="openPreview"><label class="cx-stack">案例<select v-model.number="previewCase"><option v-for="(c,i) in suite.cases" :key="c.id" :value="i">{{ c.id }}</option></select></label>
            <p>{{ suite.instructions }}</p><p>{{ currentCase.question }}</p>
            <dl v-for="v in suite.variants.filter(item=>selected.includes(item.id))" :key="v.id"><dt>{{ v.title }}</dt><dd v-if="!v.materials.length">仅使用题面。</dd><dd v-for="k in v.materials" :key="k">{{ currentCase.materials[k] }}</dd></dl>
            <p class="cx-meta">评分参考：{{ (currentCase.accepted??[currentCase.expected]).join(' / ') }}。只在判分时使用。</p>
          </template>
        </div>
      </section>
      <div class="cx-reports">
        <div v-if="archives.length || liveResult" class="cx-reports-picker"><label>查看结果 <select v-model="archiveChoice" @change="showArchive"><option v-if="liveResult" value="current">本次工作台实验</option><option v-for="(a,i) in archives" :key="a.report.suiteId" :value="String(i)">归档 · {{ a.report.title }}</option></select></label></div>
        <ContextResults v-if="result" :report="result" :origin="resultSource" :records="records" :records-url="recordsUrl"/>
        <section v-else class="cx-empty"><h2>实验结果</h2><p>完成一次实验后，在这里查看同一批题的准确率、token 用量及答案变化。</p></section>
      </div>
    </div>
  </div>
</template>
