<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef } from 'vue'
import { ArrowUpRight, ChevronDown, MessageSquareText } from '@lucide/vue'
import { eventText, type Observation } from './replay-data'
import { javaPage, standalone } from './legacy-links'

const props = defineProps<{seed: number; seat: string; step: number}>()
type Source = {ref: typeof props; text: string}
type Evidence = { sources: Source[] } & (
  { tool: 'get_public_history'; data: NonNullable<Observation['public_history']> | Record<string, never> } |
  { tool: 'get_step' | 'search_archive' }
)
type WireEvent = {type:'evidence'; value:Evidence} | {type:'status'|'delta'|'failure'; value:string} | {type:'done'; value:boolean}
const open = ref(false), mode = ref<'local'|'model'>('local'), hybrid = ref(false)
const options = ref({model:false, hybrid:false}), secret = ref('')
const example = '这一步两组分别怎么选？'
const question = ref(example), status = ref(''), answer = ref(''), error = ref('')
const results = ref<Evidence[]>([])
const current = shallowRef<{ id: string; controller: AbortController }>()
const busy = computed(() => Boolean(current.value))
const sources = computed(() => {
  const items = new Map<string, Source>()
  for (const r of results.value) for (const s of r.sources) {
    if (!items.has(link(s)) || r.tool!=='get_public_history') items.set(link(s),s)
  }
  return [...items.values()]
})
const history = computed(() => {
  const data = results.value.find(r=>r.tool==='get_public_history')?.data
  return Array.isArray(data) ? data : []
})
const names: Record<string,string> = {get_step:'查询决策',get_public_history:'读取公开历史',search_archive:'检索配对归档'}
function link(s: Source) { return '#/replay/' + s.ref.seed + '/' + s.ref.seat + '/' + s.ref.step }
async function toggle() {
  open.value=!open.value
  if (!open.value) { cancel(); return }
  try {
    const r=await fetch('/replay-assistant/options')
    if (r.ok) options.value=await r.json()
  } catch { /* A failed request will provide retry feedback when submitted. */ }
}
function cancel() {
  const request = current.value
  if (!request) return
  request.controller.abort()
  void fetch('/replay-assistant/requests/' + request.id,{method:'DELETE',keepalive:true}).catch(()=>{})
  current.value = undefined
  status.value = '已取消'
}
async function ask() {
  const request = { id:crypto.randomUUID(), controller:new AbortController() }
  const signal = AbortSignal.any([request.controller.signal, AbortSignal.timeout(68000)])
  current.value = request
  results.value=[]; answer.value=''; error.value=''; status.value='正在查回放…'
  try {
    const online=mode.value==='model'
    const res=await fetch(online ? '/api/replay-assistant/ask' : '/replay-assistant/ask',{
      method:'POST',signal,headers:{'Content-Type':'application/json',...(online?{'X-API-Key':secret.value}:{})},
      body:JSON.stringify({id:request.id,question:question.value.trim(),...props,hybrid:online && hybrid.value}),
    })
    if (!res.ok) {
      const detail=await res.json().catch(()=>({}))
      throw new Error(detail.message || '服务暂时不可用，可稍后重试。')
    }
    if (!res.body || !res.headers.get('content-type')?.includes('text/event-stream')) throw new Error('回放助手服务未连接。')
    const reader=res.body.pipeThrough(new TextDecoderStream()).getReader()
    let buffer=''
    while (true) {
      const chunk=await reader.read()
      signal.throwIfAborted()
      if(chunk.done) throw new Error('连接中断，可重试。')
      const lines=(buffer+chunk.value).split('\n')
      buffer=lines.pop()!
      for (const line of lines) {
        if(!line.startsWith('data:')) continue
        const event=JSON.parse(line.slice(5)) as WireEvent
        if(event.type==='status') status.value=event.value
        if(event.type==='delta') answer.value+=event.value
        if(event.type==='evidence') results.value.push(event.value)
        if(event.type==='failure') throw new Error(event.value)
        if(event.type==='done') {
          status.value=online?'模型回答完毕':'归档查询完毕'
          return
        }
      }
    }
  } catch(e) {
    if(current.value===request) {
      error.value=signal.aborted?'请求超时，可重试。':e instanceof Error?e.message:'查询失败，请重试。'
      status.value=''
    }
  } finally {
    if(current.value===request) current.value=undefined
  }
}
onBeforeUnmount(cancel)
</script>

<template>
  <section v-if="standalone" class="replay-assistant"><a class="assistant-toggle" :href="javaPage('#/replay/'+seed+'/'+seat+'/'+step)">在牌局服务中打开回放助手 <ArrowUpRight :size="15"/></a></section>
  <section v-else class="replay-assistant">
    <button class="assistant-toggle" type="button" :aria-expanded="open" aria-controls="replay-question" @click="toggle">
      <MessageSquareText :size="17"/> 问这一步 <ChevronDown :size="15" :class="{turned:open}"/>
    </button>
    <div v-if="open" id="replay-question" class="assistant-body">
      <form @submit.prevent="ask">
        <label for="archive-question">你想从回放里查什么？</label>
        <textarea id="archive-question" v-model="question" :disabled="busy" maxlength="500" rows="2" required />
        <div class="prompts">
          <button v-for="q in [example,'这一步看到了哪些公开事件？','找出从放过改为质疑的牌局']" :key="q" type="button" :disabled="busy" @click="question=q">{{ q }}</button>
        </div>
        <div class="assistant-controls">
          <select v-model="mode" aria-label="回答方式" :disabled="busy"><option value="local">归档直查 · 免费</option><option value="model" :disabled="!options.model">模型解读{{ options.model?'':' · 未配置' }}</option></select>
          <template v-if="mode==='model'">
            <input v-model="secret" type="password" aria-label="控制面访问密钥" placeholder="控制面访问密钥" required :disabled="busy" autocomplete="off"/>
            <label v-if="options.hybrid"><input v-model="hybrid" type="checkbox" :disabled="busy"/> 混合检索</label>
          </template>
          <button v-if="busy" type="button" class="submit" @click="cancel">停止</button>
          <button v-else class="submit" :disabled="!question.trim()">{{ error?'重试':mode==='model'?'调用模型':'查询归档' }}</button>
        </div>
        <small v-if="mode==='model'">使用服务端配置的模型，每次提问最多两次对话请求，按供应商用量计费。</small>
      </form>
      <div v-if="status || error || sources.length" class="answer">
        <small role="status">{{ status }}</small>
        <p v-if="answer && !error">{{ answer }}</p>
        <p v-if="error" role="alert">{{ error }}</p>
        <div v-if="sources.length" class="sources">
          <strong>回放证据</strong>
          <a v-for="s in sources" :key="link(s)" :href="link(s)">
            <b>{{ s.ref.seed }} / {{ s.ref.seat }} · 第 {{ s.ref.step }} 步 <ArrowUpRight :size="13"/></b>
            <span>{{ s.text }}</span>
          </a>
        </div>
        <details v-if="history.length"><summary>{{ history.length }} 条公开事件</summary><ol><li v-for="(e,i) in history" :key="i">{{ eventText(e) }}</li></ol></details>
        <small v-if="results.length">已执行：{{ [...new Set(results.map(r=>names[r.tool]))].join('、') }}</small>
      </div>
    </div>
  </section>
</template>

<style scoped>
.replay-assistant {margin:0 0 18px;color:var(--rv-ink)}
.assistant-toggle,.submit {display:inline-flex;align-items:center;gap:8px;border:1px solid var(--rv-blue);color:var(--rv-blue);background:transparent;padding:8px 14px;cursor:pointer}
.turned {transform:rotate(180deg)}
.assistant-body {max-width:850px;margin-top:10px;border-top:2px solid var(--rv-blue);padding:16px clamp(12px,2vw,24px);background:#f4f5fe}
form>label,.sources>strong {display:block;font-weight:650;margin-bottom:8px}
textarea {width:100%;resize:vertical;font:inherit;padding:10px 12px;border:1px solid var(--rv-line);background:white}
.prompts,.assistant-controls {display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:10px}
.prompts button {border:0;border-bottom:1px solid var(--rv-line);background:transparent;color:#454e77;padding:5px 0;margin-right:5px;font-size:12px}
.assistant-controls select,.assistant-controls input[type=password] {max-width:100%;min-height:34px;border:1px solid var(--rv-line);background:white;padding:5px}
.submit {margin-left:auto;background:var(--rv-blue);color:white}.submit:disabled{opacity:.55}
.answer {border-top:1px solid var(--rv-line);margin-top:16px;padding-top:12px}
.answer p {white-space:pre-wrap;line-height:1.7}.answer small {color:var(--rv-muted)}
.sources {margin:12px 0}.sources a {display:block;padding:7px 0;text-decoration:none;color:var(--rv-blue)}
.sources b {display:flex;align-items:center;gap:4px}.sources span {display:block;color:var(--rv-muted);line-height:1.6;font-size:13px}
details {margin:10px 0}
</style>
