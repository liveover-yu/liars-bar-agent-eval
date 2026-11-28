<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import StoryBoard from './StoryBoard.vue'
import ScrambleLabel from './ScrambleLabel.vue'
import StoryLead from './StoryLead.vue'
import { loadTraces, type RecordedStep } from './replay-data'
import summary from '../../analysis/experiments/shortgame-history-paired-20261121/paired-summary.json'
import './home.css'
import { javaPage } from './legacy-links'

const chapters = [
  { id: 'table', label: '共同局面', stop: 0 },
  { id: 'decisions', label: '决策分歧', stop: .49 },
  { id: 'matrix', label: '实验全景', stop: 1 },
] as const
type Scene = typeof chapters[number]['id']
const props = defineProps<{ chapter: Scene }>()
const seats = ['P1', 'P2', 'P3', 'P4']
const rows = summary.sources.map(({ seed }) => ({
  seed, pairs: summary.pairs.filter(pair => pair.seed === seed).sort((a, b) => a.seat.localeCompare(b.seat)),
}))
const featured = summary.pairs.find(pair => pair.seed === 1201 && pair.seat === 'P3')!
const replayLink = (pair: typeof featured) => `#/replay/${pair.seed}/${pair.seat}/${pair.firstDifference?.step ?? 1}`
const records = shallowRef<{state: RecordedStep; history: RecordedStep}>()
const leads = computed(() => [
  '上家声称打出了两张 K。\n如果你手里只有 Q、Q、A、A，你会质疑吗？',
  `两次用的是同一个模型。右侧这次还读到了此前的 ${records.value?.history.view.public_history?.length ?? 16} 条公开事件。`,
  '每格是一对实验。刚才那手牌在第一行的 P3。换一格，就能回看另一局的决策。',
])
const recentEvents = computed(() => (records.value?.history.view.public_history ?? []).slice(-3).map(event => {
  if (event.type === 'play') return `${event.seat} 出 ${event.count} 张`
  if (event.type === 'challenge') return `${event.seat} ${event.decision ? '质疑' : '放过'}`
  return event.type === 'round' ? `第 ${event.round} 轮` : `翻开 ${event.cards.join('、')}`
}))

const story = ref<HTMLElement>()
const stage = ref<HTMLElement>()
const exhibit = ref<HTMLElement>()
const footer = ref<HTMLElement>()
const raw = ref(0)
const opening = ref(props.chapter === 'table')
const motion = matchMedia('(prefers-reduced-motion: reduce)')
const reduced = ref(motion.matches)
const active = computed(() => raw.value < .31 ? 0 : raw.value < .72 ? 1 : 2)
const progress = computed(() => reduced.value ? chapters[active.value].stop : raw.value)
const target = shallowRef({ x: 0, y: 0, scale: 1 })
let start = 0, distance = 1, frame = 0
let observer: ResizeObserver | undefined
let header: HTMLElement | null
let replayOpening = false
let scrollingTo: number | null = null
let transitionFrame = 0
let previousWheelAt = -Infinity
let previousDirection = 0
let gestureConsumed = false
const wheelIdleMs = 180

function ease(from: number, to: number, value = progress.value) {
  const t = Math.max(0, Math.min(1, (value - from) / (to - from)))
  return t * t * (3 - 2 * t)
}
const landing = computed(() => ease(.90, .97))
const boardStyle = computed(() => {
  const pull = ease(.60, .88)
  return {
    '--board-x': target.value.x * pull + 'px', '--board-y': target.value.y * pull + 'px',
    '--board-scale': 1 + (target.value.scale - 1) * pull, '--board-opacity': 1 - ease(.86, .98),
    '--divide': ease(.21, .40), '--claim-shift': 1 - ease(0, .17), '--strip': ease(.30, .43),
    '--gather': ease(.31, .46) * (1 - ease(.52, .72)),
  }
})
const copyStyles = computed(() => {
  const opacity = [1 - ease(.23, .31), ease(.31, .39) * (1 - ease(.64, .72)), ease(.72, .80)]
  return opacity.map((alpha, index) => ({
    '--glyphs': leads.value[index].length,
    opacity: alpha,
    transform: `translateY(${(1 - alpha) * (index < active.value || (index === 0 && raw.value > .23) || (index === 1 && raw.value > .64) ? -10 : 10)}px)`,
  }))
})

function readScroll() {
  frame = 0
  raw.value = Math.max(0, Math.min(1, (window.scrollY - start) / distance))
  if (active.value !== 0) opening.value = false
  if (replayOpening && raw.value < .005) {
    opening.value = true
    replayOpening = false
  }
}
function scheduleRead() {
  if (!frame && scrollingTo === null) frame = requestAnimationFrame(readScroll)
}
function measure() {
  if (!story.value || !stage.value || !exhibit.value) return
  const headerHeight = header?.getBoundingClientRect().height ?? 0
  // Set the inset before reading the stage height on the same resize frame.
  story.value.style.setProperty('--story-header-height', headerHeight + 'px')
  const box = exhibit.value.getBoundingClientRect()
  const cell = exhibit.value.querySelector<HTMLElement>('.featured')!.getBoundingClientRect()
  const scale = Math.min(cell.width / box.width, cell.height / box.height)
  target.value = { scale, x: cell.left - box.left + (cell.width - box.width * scale) / 2,
    y: cell.top - box.top + (cell.height - box.height * scale) / 2 }
  start = story.value.getBoundingClientRect().top + window.scrollY - headerHeight
  distance = Math.max(1, story.value.offsetHeight - stage.value.offsetHeight)
  readScroll()
}

function chapterTop(index: number) {
  return start + distance * chapters[index].stop
}
function stopTransition() {
  cancelAnimationFrame(transitionFrame)
  scrollingTo = null
}
function go(scene: Scene, smooth: boolean) {
  const index = chapters.findIndex(chapter => chapter.id === scene)
  stopTransition()
  if (scene === 'table') replayOpening = active.value !== 0 || !opening.value
  else replayOpening = false
  const from = window.scrollY
  const travel = Math.abs(chapterTop(index) - from)
  if (!smooth || reduced.value || travel <= 1) {
    window.scrollTo({ top: chapterTop(index), behavior: 'instant' })
    readScroll()
    return
  }

  scrollingTo = index
  const started = performance.now()
  const duration = Math.min(620, Math.max(180, 620 * travel / (distance / 2)))
  function tick(now: number) {
    const t = Math.min(1, (now - started) / duration)
    const eased = (1 - Math.cos(Math.PI * t)) / 2
    window.scrollTo({ top: from + (chapterTop(index) - from) * eased, behavior: 'instant' })
    readScroll()
    if (t < 1) transitionFrame = requestAnimationFrame(tick)
    else scrollingTo = null
  }
  transitionFrame = requestAnimationFrame(tick)
}

function onWheel(event: WheelEvent) {
  if (event.defaultPrevented || !event.cancelable || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey ||
      Math.abs(event.deltaY) <= Math.abs(event.deltaX)) return
  if (event.target instanceof Element && event.target.closest('dialog, input, textarea, select, [contenteditable="true"]')) return

  const direction = Math.sign(event.deltaY)
  const now = performance.now()
  const sameGesture = direction === previousDirection && now - previousWheelAt < wheelIdleMs
  previousDirection = direction
  previousWheelAt = now
  if (!sameGesture) gestureConsumed = false

  // Consume inertia even after reaching the final chapter, so its tail cannot scroll into the footer.
  // Scroll positions can round to whole pixels before the animation's last frame.
  const alreadyMovingThatWay = scrollingTo !== null && direction * (chapterTop(scrollingTo) - window.scrollY) > 2
  if (gestureConsumed || alreadyMovingThatWay) {
    event.preventDefault()
    gestureConsumed = true
    return
  }
  const last = chapters.length - 1
  const fromFooter = window.scrollY > chapterTop(last) + 2
  const current = scrollingTo ?? active.value
  let next = current + direction
  if (fromFooter && direction < 0) next = last
  if (!fromFooter && next > last) {
    event.preventDefault()
    gestureConsumed = true
    footer.value?.scrollIntoView({ block: 'nearest', behavior: reduced.value ? 'instant' : 'smooth' })
    return
  }
  if (next < 0 || next > last) return

  event.preventDefault()
  gestureConsumed = true
  const scene = chapters[next].id
  // Use the same chapter route as the links, including browser Back from a replay.
  if (scene === props.chapter) go(scene, true)
  else window.location.hash = scene
}
// If the hash already names this chapter, a second click should still scroll back to it.
function followSameChapter(event: MouseEvent, scene: Scene) {
  if (scene === props.chapter && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) go(scene, true)
}
function onScrollKey(event: KeyboardEvent) {
  if (['ArrowUp', 'ArrowDown', 'PageUp', 'PageDown', 'Home', 'End', ' '].includes(event.key)) stopTransition()
}
function updateMotion() {
  reduced.value = motion.matches
  if (reduced.value && scrollingTo !== null) go(chapters[scrollingTo].id, false)
}
watch(() => props.chapter, chapter => go(chapter, true))
onMounted(() => {
  header = document.querySelector('.gallery-top')
  measure()
  go(props.chapter, false)
  observer = new ResizeObserver(measure)
  for (const node of [stage.value, exhibit.value, header]) if (node) observer.observe(node)
  window.addEventListener('scroll', scheduleRead, { passive: true })
  window.addEventListener('wheel', onWheel, { passive: false })
  window.addEventListener('pointerdown', stopTransition, { passive: true })
  window.addEventListener('keydown', onScrollKey)
  motion.addEventListener('change', updateMotion)
  loadTraces(featured).then(traces => {
    const step = featured.firstDifference!.step
    const state = traces.state.find(row => row.step === step)
    const history = traces.history.find(row => row.step === step)
    if (state && history) records.value = { state, history }
  }).catch(() => { /* The replay page has a retry action for unavailable archived traces. */ })
})
onBeforeUnmount(() => {
  cancelAnimationFrame(frame)
  stopTransition()
  observer?.disconnect()
  window.removeEventListener('scroll', scheduleRead)
  window.removeEventListener('wheel', onWheel)
  window.removeEventListener('pointerdown', stopTransition)
  window.removeEventListener('keydown', onScrollKey)
  motion.removeEventListener('change', updateMotion)
})
</script>

<template>
  <div class="ex-home">
    <section ref="story" class="story" aria-label="同一手牌的配对实验">
      <div ref="stage" class="stage" :class="{ 'story-opening': opening }" :data-chapter="active">
        <div class="wrap stage-inner">
          <div class="spread">
            <div class="copy-space">
              <section class="copy" data-copy="0" :class="{active: active === 0}" :inert="active !== 0"
                :style="copyStyles[0]" aria-labelledby="title-table">
                <p class="eyebrow"><i></i>配对实验<span></span><b>1201 / P3</b></p>
                <h1 id="title-table">同一手牌，<br>两个决定。</h1>
                <StoryLead :text="leads[0]" />
                <a class="action" href="#decisions" aria-label="看看模型怎么选" @click="followSameChapter($event, 'decisions')"><ScrambleLabel text="看看模型怎么选" /><span aria-hidden="true">↓</span></a>
              </section>
              <section class="copy" data-copy="1" :class="{active: active === 1}" :inert="active !== 1" :style="copyStyles[1]" aria-labelledby="title-decisions">
                <p class="eyebrow"><i></i>首次分歧<span></span><b>第 {{ featured.firstDifference!.step }} 步</b></p>
                <h2 id="title-decisions">多看一段历史，<br>选择分开了。</h2>
                <StoryLead :text="leads[1]" />
                <div v-if="recentEvents.length" class="history-trail">
                  <small>最近三条公开事件</small>
                  <p><span v-for="(event, i) in recentEvents" :key="i" :style="{ '--i': i }">{{ event }}</span></p>
                </div>
                <a class="text-link" :href="replayLink(featured)">核对这一步的原始回答 <span aria-hidden="true">↗</span></a>
              </section>
              <section class="copy" data-copy="2" :class="{active: active === 2}" :inert="active !== 2" :style="copyStyles[2]" aria-labelledby="title-atlas">
                <p class="eyebrow"><i></i>实验全景<span></span><b>{{ rows.length }} 个种子 × {{ seats.length }} 个座位</b></p>
                <h2 id="title-atlas" class="result"><strong>{{ summary.pairCounts.different }}</strong><small> / {{ summary.pairCounts.total }}</small><span>对实验出现分歧。</span></h2>
                <StoryLead :text="leads[2]" />
                <a class="text-link" href="#/atlas">打开完整实验全景 <span aria-hidden="true">↗</span></a>
              </section>
            </div>
            <div ref="exhibit" class="exhibit">
              <section class="matrix" aria-label="配对矩阵" :inert="progress < .94" :style="{opacity: ease(.65, .88)}">
                <div class="panel-head"><strong>首次决策分歧</strong><span>种子 × 座位</span></div>
                <div class="grid">
                  <span class="axis">种子</span><span v-for="seat in seats" :key="seat" class="axis">{{ seat }}</span>
                  <template v-for="row in rows" :key="row.seed">
                    <span class="seed">{{ row.seed }}</span>
                    <a v-for="pair in row.pairs" :key="pair.seat" class="cell" :class="{featured: pair === featured, same: !pair.firstDifference}"
                      :href="replayLink(pair)" :style="pair === featured ? {opacity: landing} : undefined"
                      :aria-label="`${pair.seed}，${pair.seat}，${pair.firstDifference ? '第' + pair.firstDifference.step + '步首次分歧' : '观察期内一致'}，查看回放`">
                      <span>{{ pair.firstDifference ? '第 ' + pair.firstDifference.step + ' 步' : '一致' }}</span><b v-if="pair === featured" aria-hidden="true">↗</b>
                    </a>
                  </template>
                </div>
                <div class="key"><span><i></i>发生分歧</span><span><i></i>观察期内一致</span></div>
              </section>
              <StoryBoard :chapter="active" :records="records" :style="boardStyle" />
            </div>
          </div>
          <nav class="story-nav" aria-label="滚动章节">
            <div class="chapters">
              <a v-for="(section,i) in chapters" :key="section.id" :href="'#' + section.id" :aria-current="i === active ? 'step' : undefined"
                @click="followSameChapter($event, section.id)">{{ section.label }}</a>
              <div class="track" aria-hidden="true"><i :style="{transform: `translateX(${active * 100}%)`}" /></div>
            </div>
          </nav>
        </div>
      </div>
    </section>
    <footer ref="footer" class="story-footer"><span>想看看自己的实验？</span><a :href="javaPage('#/tasks')">运行一局免费模拟 ↗</a></footer>
  </div>
</template>
