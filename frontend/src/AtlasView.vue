<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ArrowUpRight, GitFork, CircleAlert } from '@lucide/vue'
import summary from '../../analysis/experiments/shortgame-history-paired-20261121/paired-summary.json'
import { loadTraces, type Strategy } from './replay-data'
import './atlas.css'

const { pairCounts: counts, strategies, pairs } = summary
type Pair = typeof pairs[number]
const seats = [...new Set(pairs.map(pair => pair.seat))].sort()
const matrix = summary.sources.map(({ seed }) => ({
  seed,
  cells: seats.map(seat => pairs.find(pair => pair.seed === seed && pair.seat === seat)),
}))
const distribution = Object.entries(counts.firstDifferenceSteps)
const peak = Math.max(...distribution.map(([, n]) => n))
const integer = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 0 })
const averageState = strategies.state.tokensPerScheduledGame
const averageHistory = strategies.history.tokensPerScheduledGame
const tokenIncrease = Math.round((averageHistory / averageState - 1) * 100)
const failures = summary.failures

function link(seed: number, seat: string, step = 1) {
  return `#/replay/${seed}/${seat}/${step}`
}

function hasError(pair: Pair) {
  return Object.values(pair.outcomes).includes('execution_failure')
}

function cellText(pair: Pair) {
  if (pair.firstDifference) return '第 ' + pair.firstDifference.step + ' 步'
  return pair.comparison === 'identical' ? '一致' : '未判定'
}

function accessibleCell(pair: Pair) {
  const verdict = pair.firstDifference ? cellText(pair) + '首次分歧' : cellText(pair)
  return `${pair.seed}，${pair.seat}，${verdict}${hasError(pair) ? '，轨迹中另有执行失败' : ''}，查看回放`
}

interface FailureScene { step: number; content: string }
const scenes = ref<Record<string, FailureScene>>({})
const failuresLoading = ref(false)
async function loadFailures() {
  failuresLoading.value = true
  await Promise.allSettled(failures.map(async failure => {
    if (scenes.value[failure.runId]) return
    const pair = pairs.find(p => p.seed === failure.seed && p.seat === failure.seat)
    if (!pair) return
    const records = await loadTraces(pair)
    const failed = records[failure.strategy as Strategy].find(row => row.outcome === 'ERROR')
    if (failed) scenes.value[failure.runId] = { step: failed.step, content: failed.content }
  }))
  failuresLoading.value = false
}
onMounted(loadFailures)
</script>

<template>
  <article class="atlas-page" aria-labelledby="atlas-title">
    <header class="atlas-intro">
      <h1 id="atlas-title">实验全景</h1>
      <p>每格代表同一种子、同一座位的一组对照。选择有分歧的格子，可直接回看两种决策第一次分开的那一步。</p>
    </header>

    <div class="atlas-spread">
      <section class="atlas-matrix-panel" aria-labelledby="matrix-title">
        <div class="atlas-section-head">
          <h2 id="matrix-title">配对矩阵</h2>
          <span>{{ matrix.length }} 个种子 × {{ seats.length }} 个座位</span>
        </div>
        <table class="atlas-matrix" aria-label="各发牌种子与受测座位的首次决策分歧">
          <thead><tr><th scope="col">发牌种子</th><th v-for="seat in seats" :key="seat" scope="col">{{ seat }}</th></tr></thead>
          <tbody>
            <tr v-for="row in matrix" :key="row.seed">
              <th scope="row">{{ row.seed }}</th>
              <td v-for="(pair, index) in row.cells" :key="seats[index]">
                <a v-if="pair" class="atlas-cell" :data-step="pair.firstDifference?.step ?? 'same'"
                   :href="link(pair.seed, pair.seat, pair.firstDifference?.step)" :aria-label="accessibleCell(pair)" :title="accessibleCell(pair)">
                  <span>{{ cellText(pair) }}</span>
                  <CircleAlert v-if="hasError(pair)" class="atlas-cell-alert" :size="13" aria-hidden="true" />
                </a>
                <span v-else class="atlas-absent">无记录</span>
              </td>
            </tr>
          </tbody>
        </table>
        <div class="atlas-legend">
          <span><i class="atlas-key-diff"></i>首次动作分歧</span>
          <span><i class="atlas-key-same"></i>观察窗内一致</span>
          <span><CircleAlert :size="13" aria-hidden="true" />轨迹中有执行失败</span>
        </div>
      </section>

      <aside class="atlas-reading" aria-labelledby="observation-title">
        <div class="atlas-section-head"><h2 id="observation-title">分歧发生在哪一步</h2></div>
        <div class="atlas-fraction"><strong>{{ counts.different }}</strong><span>/ {{ counts.total }} 对</span></div>
        <p class="atlas-reading-copy">在相同局面上选择了不同动作。其余 {{ counts.identical }} 对在观察窗口内动作一致。</p>
        <ol class="atlas-histogram" aria-label="按首次分歧步骤统计的配对数">
          <li v-for="([step, n]) in distribution" :key="step">
            <span>第 {{ step }} 步</span><div aria-hidden="true"><i :style="{ width: (n / peak * 100) + '%' }"></i></div><b>{{ n }} 对</b>
          </li>
        </ol>
        <div class="atlas-phase">
          <GitFork :size="15" aria-hidden="true" /><span>{{ counts.firstDifferencePhases.challenge }} 对分歧在是否质疑，{{ counts.firstDifferencePhases.play }} 对分歧在出牌。</span>
        </div>
      </aside>
    </div>

    <section class="atlas-evidence" aria-label="执行失败与调用开销">
      <div class="atlas-failures">
        <div class="atlas-section-head"><h2>失败现场</h2><span>{{ failures.length }} 条归档记录</span></div>
        <p>历史组两次尝试打出手中没有的 Q。规则引擎保留了原始回答，并拒绝推进这一步。</p>
        <ul>
          <li v-for="failure in failures" :key="failure.runId">
            <a v-if="scenes[failure.runId]" :href="link(failure.seed, failure.seat, scenes[failure.runId]!.step)"
               :aria-label="`查看种子 ${failure.seed} 座位 ${failure.seat} 的失败回放`">
              <span class="atlas-fail-id">{{ failure.seed }} / {{ failure.seat }}</span>
              <code>{{ scenes[failure.runId]!.content }}</code>
              <span class="atlas-fail-step">第 {{ scenes[failure.runId]!.step }} 步<ArrowUpRight :size="15" aria-hidden="true" /></span>
            </a>
            <span v-else class="atlas-loading-row"><span>{{ failure.seed }} / {{ failure.seat }}</span>
              <span v-if="failuresLoading" role="status">正在读取轨迹…</span>
              <button v-else type="button" @click="loadFailures">重新读取这组轨迹</button>
            </span>
          </li>
        </ul>
      </div>
      <div class="atlas-cost">
        <div class="atlas-section-head"><h2>加入历史的开销</h2><span>每局平均 token 用量</span></div>
        <p class="atlas-cost-main">+{{ tokenIncrease }}<small>%</small></p>
        <div class="atlas-cost-row"><span>仅当前局面</span><b>{{ integer.format(averageState) }}</b></div>
        <div class="atlas-cost-row"><span>加入公开历史</span><b>{{ integer.format(averageHistory) }}</b></div>
      </div>
    </section>

    <p class="atlas-method">
      <strong>读数边界</strong>每个配置采样一次，同一种子下四个座位共享发牌条件。每局最多 {{ summary.config.stepLimit }} 步，存活至上限的对局尚未分出胜负。
    </p>
  </article>
</template>
