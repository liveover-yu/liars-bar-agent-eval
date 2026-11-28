<script setup lang="ts">
import { computed, onMounted, ref, shallowRef } from 'vue'
import { numberText, outcomeText, readArchive, type QuotaRecord, type QuotaRepeat, type QuotaStory } from './quota-data'

const props = defineProps<{stories: QuotaStory[]; repeats: QuotaRepeat[]}>()
const storyIndex = defineModel<number>('storyIndex', {required: true})
const repeatIndex = defineModel<number>('repeatIndex', {required: true})
const records = shallowRef<QuotaRecord[]>([])
const status = ref<'loading' | 'ready' | 'failed'>('loading')
const error = ref('')
const story = computed(() => props.stories[storyIndex.value])
const sample = computed(() => props.repeats[repeatIndex.value].repeat)
const paths = [{key: 'direct', label: '直接处理'}, {key: 'lookup', label: '查记录后处理'}]
const pair = computed(() => {
  const rows = records.value.filter(row => row.storyId === story.value.storyId && row.repeat === sample.value)
  return paths.map(path => ({...path, row: rows.find(row => row.path === path.key)}))
})

async function loadRecords() {
  status.value = 'loading'
  try {
    const response = await readArchive('records.jsonl')
    const text = await response.text()
    records.value = text.trim().split(/\r?\n/).filter(Boolean).map(line => JSON.parse(line))
    status.value = 'ready'
  } catch (e) {
    status.value = 'failed'
    error.value = e instanceof Error ? e.message : '归档暂时不可用'
  }
}
function decision(row: QuotaRecord) {
  if (row.action?.action === 'return') return '退订单 ' + (row.action.order_id || '（未指定）')
  if (row.action?.action === 'defer') return '暂缓办理'
  return row.action?.action || '未给出有效动作'
}
function pretty(value: unknown) { return typeof value === 'string' ? value : JSON.stringify(value, null, 2) }
onMounted(loadRecords)
</script>

<template>
  <section class="qq-body qq-ledger">
    <div class="qq-heading"><div><h2>逐单账本</h2><p>对照同一次采样的两种处理路径，查看客服收到什么、做了什么，以及判分依据。</p></div></div>
    <div class="qq-selectors">
      <label for="quota-story">订单 <select id="quota-story" v-model="storyIndex"><option v-for="(s, i) in stories" :key="s.storyId" :value="i">{{ String(i + 1).padStart(2, '0') }} / {{ s.storyId }}</option></select></label>
      <label>采样 <select v-model="repeatIndex"><option v-for="(r, i) in repeats" :key="r.repeat" :value="i">第 {{ r.repeat }} 次</option></select></label>
    </div>
    <blockquote>{{ story.message }}</blockquote>
    <dl class="qq-receipt">
      <div><dt>查阅前剩余额度</dt><dd>{{ story.remainingBefore }} 次</dd></div>
      <div><dt>规则看到的信号</dt><dd>{{ story.signal.join('、') || '未命中' }}</dd></div>
      <div><dt>规则选择</dt><dd>{{ story.forced ? '配额要求查阅' : story.selected ? '主动查阅' : '直接处理' }}</dd></div>
      <div><dt>五次平均查阅收益</dt><dd>{{ numberText(story.meanGain, true) }} 单</dd></div>
      <div><dt>整批 D 中本单的贡献</dt><dd>{{ numberText(story.contribution, true) }} 单</dd></div>
    </dl>
    <p v-if="status === 'loading'" role="status">正在读取原始回答…</p>
    <p v-else-if="status === 'failed'" role="alert">{{ error }} <button class="qq-button" @click="loadRecords">重新读取</button></p>
    <div v-else class="qq-paths">
      <article v-for="path in pair" :key="story.storyId + '-' + sample + '-' + path.key">
        <h3>{{ path.label }}</h3>
        <template v-if="path.row">
          <p class="qq-decision">{{ decision(path.row) }}</p>
          <p>判分 <b>{{ outcomeText(path.row.score.outcome) }}</b></p>
          <p>输入 {{ path.row.promptTokens ?? '未记录' }} / 输出 {{ path.row.completionTokens ?? '未记录' }} token</p>
          <details class="qq-details"><summary>查看模型输入与原始回答</summary>
            <template v-for="(m, i) in path.row.messages" :key="i"><h4>{{ m.role === 'system' ? '系统要求' : '实际输入' }}</h4><pre>{{ m.content }}</pre></template>
            <h4>原始回答</h4><pre>{{ path.row.raw }}</pre>
            <h4>判分证据与订单状态</h4><pre>{{ pretty(path.row.score.evidence) }}</pre><pre>{{ pretty(path.row.score.state) }}</pre>
          </details>
        </template>
        <p v-else>原始归档缺少这条路径的回答。</p>
      </article>
    </div>
    <details class="qq-details"><summary>全部订单的贡献明细</summary>
      <p>每单贡献等于“五次平均查阅收益”乘以“规则是否选中该单（0 或 1）减去抽中概率 0.3”。全部贡献相加得到整批平均 D。</p>
      <div class="qq-scroll" tabindex="0" aria-label="订单明细，可横向滚动"><table class="qq-table">
        <thead><tr><th scope="col">订单</th><th scope="col">歧义故事</th><th scope="col">规则分配</th><th scope="col">平均查阅收益</th><th scope="col">对 D 的贡献</th></tr></thead>
        <tbody><tr v-for="(s, i) in stories" :key="s.storyId"><th scope="row">{{ i + 1 }} / {{ s.storyId }}</th><td>{{ s.ambiguous ? '是' : '否' }}</td><td>{{ s.forced ? '配额要求查阅' : s.selected ? '主动查阅' : '直接处理' }}</td><td>{{ numberText(s.meanGain, true) }}</td><td>{{ numberText(s.contribution, true) }}</td></tr></tbody>
      </table></div>
    </details>
  </section>
</template>
