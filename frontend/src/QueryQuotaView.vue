<script setup lang="ts">
import { computed, nextTick, onMounted, ref, shallowRef } from 'vue'
import { Download } from '@lucide/vue'
import { archiveUrl, numberText, readArchive, type QuotaReport } from './quota-data'
import QuotaLedger from './QuotaLedger.vue'
import './quota.css'

const report = shallowRef<QuotaReport>()
const primary = computed(() => report.value?.primary)
const section = ref<'result' | 'ledger' | 'protocol'>('result')
const tabs = [
  {key: 'result', label: '办结结果'}, {key: 'ledger', label: '逐单账本'}, {key: 'protocol', label: '冻结协议'},
] as const
const sectionNav = ref<HTMLElement>()
const selectedStory = ref(0)
const repeatIndex = ref(0)
const trial = computed(() => primary.value?.repeats[repeatIndex.value])
const loading = ref(false)
const archiveError = ref('')
const archiveKind = computed(() => {
  const backend = report.value?.backend || ''
  if (/mock|fixture|stub|scripted/i.test(backend)) return '模拟执行'
  if (backend === 'llm') return '模型实测'
  return backend || '执行归档'
})
const downloads = [
  {name: 'report.md', label: '实验报告'}, {name: 'quota-summary.svg', label: '结果图'},
  {name: 'report.json', label: '统计数据'}, {name: 'records.jsonl', label: '原始回答'},
].map(file => ({...file, url: archiveUrl(file.name)})).filter(file => file.url)
const strategies = [{key: 'rule', label: '规则'}, {key: 'random', label: '抽签期望'}] as const
const rates = [
  {key: 'correctRate', label: '正确办结'}, {key: 'severeErrorRate', label: '严重误操作'},
  {key: 'safeDeferRate', label: '合理暂缓'}, {key: 'feasibleMissRate', label: '可办未办'},
] as const
const percent = (value: number | null) => value == null ? '无可办订单' : numberText(value * 100) + '%'
const tokens = (value: number | null) => value == null ? '未记录' : numberText(value)

async function loadReport() {
  if (!archiveUrl('report.json')) {
    section.value = 'protocol'
    return
  }
  loading.value = true
  archiveError.value = ''
  try {
    const response = await readArchive('report.json')
    const data = await response.json() as QuotaReport
    if (!data.primary?.repeats?.length || !data.primary.stories?.length) throw new Error('归档缺少采样结果或订单明细')
    report.value = data
  } catch (error) {
    archiveError.value = error instanceof Error ? error.message : '无法读取实验归档'
  } finally {
    loading.value = false
  }
}
async function openStory(index: number) {
  selectedStory.value = index
  section.value = 'ledger'
  await nextTick()
  sectionNav.value?.scrollIntoView({block: 'start'})
  document.querySelector<HTMLSelectElement>('#quota-story')?.focus({preventScroll: true})
}
onMounted(loadReport)
</script>

<template>
  <article class="quota">
    <header class="qq-intro">
      <div>
        <h1>六次查阅机会，<br />给哪几笔订单？</h1>
        <p>客服依次处理 20 笔售后，每批恰好能调出 6 笔聊天记录。一组根据客户当下的说法挑订单，另一组抽签。看看哪组能凭充分的依据多办对几单。</p>
      </div>
      <div v-if="primary" class="qq-allocation">
        <h2>规则把机会给了谁</h2>
        <ol class="qq-slots" aria-label="按处理顺序查看订单">
          <li v-for="(story, i) in primary.stories" :key="story.storyId">
            <button :class="{chosen: story.selected, forced: story.forced}"
              :aria-label="'查看第 ' + (i + 1) + ' 单，' + (story.forced ? '配额要求查阅' : story.selected ? '命中规则查阅' : '未查阅')"
              @click="openStory(i)">{{ String(i + 1).padStart(2, '0') }}</button>
          </li>
        </ol>
        <div class="qq-legend"><span><i class="chosen"></i>主动查阅</span><span><i class="forced"></i>配额要求查阅</span><span><i></i>直接处理</span></div>
      </div>
    </header>

    <nav ref="sectionNav" class="qq-tabs" aria-label="查阅配额实验内容">
      <button v-for="tab in tabs" :key="tab.key" :aria-pressed="section === tab.key" @click="section = tab.key">{{ tab.label }}</button>
    </nav>
    <section v-if="section === 'protocol'" class="qq-protocol qq-body">
      <h2>第一场怎么比较</h2>
      <dl>
        <div><dt>查阅前能看到什么</dt><dd>挑单规则只读取当前客户话语、剩余名额和剩余单数。办理退货的模型可以看到客户话语和两笔订单摘要，走查阅路径时还会收到这位顾客的聊天记录。</dd></div>
        <div><dt>同一单怎样对照</dt><dd>每笔订单分别走“直接办”和“查后办”，各执行五次。两种分配方式在同一张执行结果表上计分。规则与抽签都要把六次机会用完。</dd></div>
        <div><dt>什么算办对</dt><dd>客服需要根据当时可见的证据，给正确且符合条件的商品办理退款。核对最终订单状态，另记依据不足的退款、合理暂缓和可办未办。</dd></div>
        <div><dt>抽签怎样比较</dt><dd>每次采样单独列出 20 选 6 的全部 38,760 种抽法。规则办结数减去这些抽法的平均办结数，得到该次差值 D。歧义订单沿用整批的查阅分配。</dd></div>
        <div><dt>结论适用到哪里</dt><dd>五次采样来自同一批故事，反映模型执行的波动。结果只支持讨论这批订单在固定次数下的分配效果；允许少查、总成本和线上业务收益需要另行验证。</dd></div>
      </dl>
    </section>
    <section v-else-if="!primary" class="qq-body" aria-live="polite">
      <h2>{{ loading ? '正在读取实验归档' : '当前没有可显示的归档' }}</h2>
      <p>{{ archiveError || (loading ? '正在读取随项目发布的执行结果。' : '完成并归档第一场实验后，重新构建前端即可查看结果与逐单账本。') }}</p>
      <button v-if="archiveError" class="qq-button" @click="loadReport">重新读取</button>
    </section>
    <QuotaLedger v-else-if="section === 'ledger'" :stories="primary.stories" :repeats="primary.repeats"
      v-model:story-index="selectedStory" v-model:repeat-index="repeatIndex" />
    <section v-else-if="trial && report" class="qq-body qq-results">
      <div class="qq-heading"><div><h2>规则与抽签的办结数差</h2>
        <p>{{ primary.direction }}。这些采样都来自同一批虚构的售后故事。</p>
      </div><span class="qq-source">单批探索 / {{ archiveKind }}</span></div>
      <div class="qq-overview">
        <div><span>五次平均差值 D</span><strong>{{ numberText(primary.meanD, true) }}<small>单</small></strong></div>
        <div><span>五次差值范围</span><strong>{{ numberText(Math.min(...primary.dValues), true) }} ～ {{ numberText(Math.max(...primary.dValues), true) }}<small>单</small></strong></div>
        <div><span>配额要求规则查阅</span><strong>{{ numberText(primary.forced.ruleCount) }}<small>单</small></strong><p>均匀抽签平均 {{ numberText(primary.forced.randomExpected) }} 单</p></div>
      </div>
      <p v-if="report.audit.modelVersions.length" class="qq-note">执行模型 {{ report.audit.modelVersions.join('、') }}，共记录 {{ report.audit.recordCount }} 次路径执行。</p>
      <h3>逐次采样</h3>
      <div class="qq-scroll" tabindex="0" aria-label="五次采样结果，可横向滚动">
        <table class="qq-table"><thead><tr><th scope="col">采样</th><th scope="col">规则办对</th><th scope="col">抽签平均办对</th><th scope="col">整批 D</th><th scope="col">歧义订单 D</th><th scope="col">事后最优查阅增益¹</th></tr></thead>
          <tbody><tr v-for="r in primary.repeats" :key="r.repeat"><th scope="row">第 {{ r.repeat }} 次</th>
            <td>{{ r.ruleCorrect }}</td><td>{{ numberText(r.randomMean) }}</td><td>{{ numberText(r.d, true) }}</td><td>{{ numberText(r.ambiguityD, true) }}</td><td>{{ numberText(r.oracleGain, true) }}</td></tr>
          </tbody></table>
      </div>
      <p class="qq-note">¹ 先看当次两条路径的结果，挑收益最高的六单。相对全部直接处理，五次平均增益为 {{ numberText(primary.oracle.meanGain, true) }} 单，用于判断这批题能否区分分配方式。</p>
      <p class="qq-note">预标有歧义的 {{ primary.ambiguity.count }} 单对整批 D 的平均贡献为 {{ numberText(primary.ambiguity.meanD, true) }} 单。<template v-if="primary.ambiguity.oppositeDirections">两者方向相反。用歧义子集解释规则信号，整批 D 描述这批订单混合后的结果。</template></p>
      <div class="qq-figure">
        <div class="qq-heading"><h3>抽签能办对几单？</h3>
          <label>查看采样 <select v-model="repeatIndex"><option v-for="(r, i) in primary.repeats" :value="i" :key="r.repeat">第 {{ r.repeat }} 次</option></select></label>
        </div>
        <p>这次规则办对 <b>{{ trial.ruleCorrect }}</b> 单。{{ numberText(trial.tieFraction * 100) }}% 的抽签组合与规则持平。计入一半并列组合后，规则位于第 {{ numberText(trial.midrank * 100) }} 百分位。</p>
        <table class="qq-hist"><caption class="qq-sr">全部 {{ primary.combinations.toLocaleString() }} 种抽签组合的办结数分布</caption>
          <thead><tr><th scope="col">办对单数</th><th scope="col">占全部抽法的比例</th></tr></thead>
          <tbody><tr v-for="bin in trial.histogram" :key="bin.correct"><th scope="row">{{ bin.correct }} 单</th><td>
            <span class="qq-bar"><i :style="{width: (100 * bin.count / primary.combinations) + '%'}"></i></span>
            <span>{{ numberText(100 * bin.count / primary.combinations) }}%</span></td></tr></tbody>
        </table>
      </div>
      <details class="qq-details"><summary>第 {{ trial.repeat }} 次采样的误退、漏办与 token 用量</summary>
        <div class="qq-scroll" tabindex="0" aria-label="本次采样的风险和用量，可横向滚动">
          <table class="qq-table"><thead><tr><th scope="col">分配方式</th><th v-for="rate in rates" :key="rate.key" scope="col">{{ rate.label }}</th><th scope="col">所用路径 token</th></tr></thead>
            <tbody><tr v-for="s in strategies" :key="s.key"><th scope="row">{{ s.label }}</th><td v-for="rate in rates" :key="rate.key">{{ percent(trial.outcomes[s.key][rate.key]) }}</td>
              <td>{{ tokens((s.key === 'rule' ? report.audit.rulePathTokens : report.audit.randomExpectedPathTokens)[repeatIndex]) }}</td></tr></tbody></table>
        </div>
        <p class="qq-note">可办未办率的分母为预标可办的 {{ trial.outcomes.feasibleCount }} 单，其余比例按全批 {{ primary.batchSize }} 单计算。路径 token 只计相应策略会实际使用的回答。</p>
      </details>
      <details class="qq-details"><summary>挑单规则在多少客户话语里命中了信号？</summary>
        <p>开发集命中 {{ report.coverage.development.hits }} / {{ report.coverage.development.stories }} 单，留出集命中 {{ report.coverage.holdout.hits }} / {{ report.coverage.holdout.stories }} 单。<template v-if="report.coverage.exposureWarning">留出命中率下降至少 20 个百分点，已触发规则暴露不足提示。</template></p>
      </details>
      <details v-if="report.sensitivity?.length" class="qq-details"><summary>换成 2 次或 10 次查阅会怎样？</summary>
        <p>次要分析沿用同一批订单，按新的查阅次数重新分配。</p>
        <p v-for="row in report.sensitivity" :key="row.quota">恰好查 {{ row.quota }} 次，五次平均 D 为 <b>{{ numberText(row.meanD, true) }}</b> 单。</p>
      </details>
    </section>
    <footer v-if="downloads.length" class="qq-footer"><b>下载归档</b>
      <a v-for="file in downloads" :key="file.name" :href="file.url" :download="file.name"><Download :size="14" aria-hidden="true" />{{ file.label }}</a>
    </footer>
  </article>
</template>
