<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { ArrowLeft, ArrowRight, Check, ChevronRight, CircleHelp, History, RotateCcw, Sparkles } from '@lucide/vue'
import { askPracticeCoach, requestPracticeMove } from './practice-api'
import { readPracticeStep, type Observation } from './practice-archive'
import {
  advanceComputerTurnsAsync, displayHand, forkPracticeDecision, newPracticeGame,
  nextRound, personaLabel, submitPlayerActionAsync, visibleSeats,
  type BotStrategy, type CardFace, type HumanAction, type PracticeGame, type Seat,
} from './practice-game'

type Scene = 'home' | 'game' | 'training' | 'replay'
type Note = { role: 'user' | 'coach'; text: string }
type Exercise = { seed: number; seat: Seat; step: number; strategy: 'state' | 'history' }
type Branch = { choice: boolean; note: string }
type PracticeCase = Exercise & { view: Observation; revealed: CardFace[]; honest: boolean }

const exerciseSet: Exercise[] = [
  { seed: 1201, seat: 'P3', step: 3, strategy: 'history' },
  { seed: 1202, seat: 'P3', step: 4, strategy: 'history' },
  { seed: 1203, seat: 'P2', step: 1, strategy: 'state' },
  { seed: 1201, seat: 'P1', step: 3, strategy: 'state' },
  { seed: 1202, seat: 'P3', step: 3, strategy: 'history' },
  { seed: 1201, seat: 'P4', step: 4, strategy: 'state' },
  { seed: 1203, seat: 'P3', step: 3, strategy: 'state' },
  { seed: 1201, seat: 'P2', step: 4, strategy: 'history' },
  { seed: 1201, seat: 'P4', step: 3, strategy: 'state' },
  { seed: 1202, seat: 'P2', step: 5, strategy: 'state' },
]
const numberWords: Record<string, number> = { 一: 1, 二: 2, 两: 2, 三: 3, 四: 4, 五: 5, 六: 6, 七: 7, 八: 8, 九: 9, 十: 10 }
const sceneNames = { home: '陪练大厅', game: 'AI 对局', training: '定向训练', replay: '本局回放' }

const scene = ref<Scene>('home')
const original = ref<PracticeGame | null>(null)
const practiceFork = ref<PracticeGame | null>(null)
const game = computed(() => practiceFork.value ?? original.value)
const selected = ref<number[]>([])
const gameError = ref('')
const question = ref('')
const composer = ref('')
const notes = ref<Note[]>([])
const cases = ref<PracticeCase[]>([])
const caseIndex = ref(0)
const branch = ref<Branch | null>(null)
const rehearsal = ref(false)
const isLoading = ref(false)
const coachBusy = ref(false)
const coachedBy = ref('牌谱讲解')
const modelAvailable = ref(false)
const enableModel = ref(false)
const accessKey = ref('')
const usingModel = computed(() => enableModel.value && modelAvailable.value && !!accessKey.value.trim())
const gameBusy = ref(false)
let opponentRequest: AbortController | null = null
let forkPosition = 0
const messagesElement = ref<HTMLElement | null>(null)
let previousGoal: { count?: number } | null = null
const seenCases = new Set<string>()
const canRepeat = ref(false)
let coachRequest = 0
let coachController: AbortController | null = null
const completedHands = ref<number[]>([])
const timelinePosition = ref(0)
const eventList = ref<HTMLElement | null>(null)
const hand = computed(() => game.value ? displayHand(game.value) : [])
const orderedEvents = computed(() => game.value?.events ?? [])
const seats = computed(() => game.value ? visibleSeats(game.value) : [])
const thinkingSeat = computed(() => gameBusy.value ? game.value?.currentActor : null)
const currentCase = computed(() => cases.value[caseIndex.value] ?? null)
const trainingSeats = computed(() => {
  const view = currentCase.value?.view
  if (!view) return []
  const others = view.seats.filter(player => player.id !== view.seat)
  const left = others.find(player => player.id !== view.last_play?.player)?.id
  return others.map(player => ({
    ...player, position: player.id === view.last_play?.player ? 'top' : player.id === left ? 'left' : 'right',
  }))
})
const liveChallenge = computed(() => game.value?.phase === 'challenge' && game.value.challenger === 'P1')
const livePlay = computed(() => game.value?.phase === 'play' && game.value.currentActor === 'P1')
const lastReveal = computed(() => ['result', 'over'].includes(game.value?.phase ?? '') ? orderedEvents.value.filter(item => item.kind === 'reveal').at(-1) : null)
const replayEvent = computed(() => orderedEvents.value[timelinePosition.value])
const replayDecision = computed(() => {
  if (!original.value || !replayEvent.value || scene.value !== 'replay') return null
  return forkPracticeDecision(original.value, replayEvent.value.id)
})
const visibleEvents = computed(() => orderedEvents.value.slice(0, timelinePosition.value + 1).slice(-7))
const trainingDone = computed(() => scene.value === 'training' && cases.value.length > 0 && caseIndex.value >= cases.value.length)

watch(scene, value => {
  document.title = sceneNames[value] + ' · 酒馆陪练桌'
  if (value !== 'game') pauseTurns()
  else if (game.value?.currentActor && game.value.currentActor !== 'P1') void runTurns()
})
watch(() => game.value?.events.length, length => {
  if (scene.value !== 'game' || !length) return
  timelinePosition.value = length - 1
  persistGame()
  nextTick(() => eventList.value?.scrollTo({ top: eventList.value.scrollHeight }))
})
watch(() => notes.value.length, async () => {
  await nextTick()
  messagesElement.value?.scrollTo({ top: messagesElement.value.scrollHeight })
})

function openHome() {
  scene.value = 'home'
}

function pauseTurns() {
  opponentRequest?.abort()
  opponentRequest = null
  gameBusy.value = false
}

function newGame() {
  pauseTurns()
  practiceFork.value = null
  original.value = newPracticeGame()
  selected.value = []
  gameError.value = ''
  timelinePosition.value = 0
  scene.value = 'game'
  persistGame()
}

function startFork() {
  if (!replayDecision.value) return
  forkPosition = timelinePosition.value
  practiceFork.value = replayDecision.value
  selected.value = []
  gameError.value = ''
  timelinePosition.value = practiceFork.value.events.length - 1
  scene.value = 'game'
}

function openReplay() {
  if (practiceFork.value) timelinePosition.value = forkPosition
  practiceFork.value = null
  selected.value = []
  gameError.value = ''
  timelinePosition.value = Math.max(0, Math.min(timelinePosition.value, orderedEvents.value.length - 1))
  scene.value = 'replay'
}

function persistGame() {
  if (!original.value || practiceFork.value) return
  try {
    localStorage.setItem('liars-bar-practice-game-v1', JSON.stringify(original.value))
  } catch {
    gameError.value = '浏览器未能保存本局进度。继续之前请避免刷新页面。'
  }
}

function restoreGame() {
  try {
    const saved = localStorage.getItem('liars-bar-practice-game-v1')
    if (!saved) return
    const restored = JSON.parse(saved) as PracticeGame
    if (!restored.id || !Array.isArray(restored.seats) || !Array.isArray(restored.events)) return
    original.value = restored
    timelinePosition.value = restored.events.length - 1
  } catch {
    // Private browsing can disable access to local storage.
  }
}

function toggleCard(index: number) {
  if (!livePlay.value || !game.value) return
  selected.value = selected.value.includes(index)
    ? selected.value.filter(item => item !== index)
    : selected.value.length < 3 ? [...selected.value, index].sort((a, b) => a - b) : selected.value
  gameError.value = ''
}

async function runTurns(action?: HumanAction) {
  const table = game.value
  if (!table || gameBusy.value) return
  const controller = new AbortController()
  opponentRequest = controller
  gameBusy.value = true
  gameError.value = ''
  try {
    const key = accessKey.value
    const strategy: BotStrategy | undefined = usingModel.value
      ? (view, signal) => requestPracticeMove(key, view, signal)
      : undefined
    selected.value = []
    persistGame()
    if (action) await submitPlayerActionAsync(table, action, strategy, controller.signal)
    else await advanceComputerTurnsAsync(table, strategy, controller.signal)
  } catch (error) {
    if (!controller.signal.aborted) gameError.value = error instanceof Error ? error.message : '这步没有生效。请再试一次。'
  } finally {
    if (opponentRequest === controller && !controller.signal.aborted) {
      gameBusy.value = false
      opponentRequest = null
    }
  }
}

function playSelected() {
  if (!game.value) return
  const cards = selected.value.map(index => hand.value[index])
  if (!cards.length) {
    gameError.value = '先选一到三张手牌。'
    return
  }
  void runTurns({ kind: 'play', cards })
}

function continueRound() {
  if (gameBusy.value || !game.value || !nextRound(game.value)) return
  void runTurns()
}

function invalidateCoachReply() {
  coachRequest++
  coachController?.abort()
  coachBusy.value = false
}

function returnToDecision() {
  if (!branch.value) {
    notes.value.push({ role: 'coach', text: '牌桌已经停在决定前。你可以选择质疑或放过。' })
    return
  }
  invalidateCoachReply()
  branch.value = null
  rehearsal.value = true
  notes.value.push({ role: 'coach', text: '已回到决定前，上一手重新扣好。你可以试试另一个选择。' })
}

function publicClue(item: PracticeCase) {
  const previous = item.view.last_play!
  const matching = item.view.hand.filter(face => face === item.view.target_card || face === 'Joker').length
  return `上家 ${previous.player} 暗出了 ${previous.count} 张。目标是 ${item.view.target_card}，你手中有 ${matching} 张目标牌或 Joker。仅凭出牌张数还不能确定真假。`
}

function caseKey(item: Exercise) {
  return [item.seed, item.seat, item.strategy, item.step].join('/')
}

function chooseTraining(choice: boolean) {
  const item = currentCase.value
  if (!item || branch.value || isLoading.value) return
  invalidateCoachReply()
  const result = choice
    ? (item.honest ? '质疑失败，你承担本轮惩罚。' : '质疑成功，上家承担本轮惩罚。')
    : '放过后轮到你出牌，这一手不会触发惩罚。'
  branch.value = { choice, note: result }
  if (!completedHands.value.includes(caseIndex.value)) completedHands.value.push(caseIndex.value)
  seenCases.add(caseKey(item))
  try { sessionStorage.setItem('practice-seen-cases', JSON.stringify([...seenCases])) } catch { /* Storage is optional. */ }
  notes.value.push({ role: 'user', text: `第 ${caseIndex.value + 1} 手${rehearsal.value ? '重练' : ''}，我选择${choice ? '质疑' : '放过'}。` })
  notes.value.push({ role: 'coach', text: publicClue(item) })
  notes.value.push({ role: 'coach', text: `${choice ? '揭牌后' : '对照原牌谱的揭牌记录'}，${item.revealed.join('、')}${item.honest ? ' 都符合' : ' 中有牌不符合'}目标 ${item.view.target_card}。${result}` })
  rehearsal.value = false
}

async function loadExercise(exercise: Exercise): Promise<PracticeCase> {
  const row = await readPracticeStep(exercise)
  if (row.view.phase !== 'challenge' || row.view.forced_challenge || !row.view.last_play) throw new Error('该局面无法自主决定是否质疑')
  const events = row.events ?? []
  const decision = events.findIndex(event => event.type === 'challenge' && event.seat === exercise.seat && event.decision)
  const reveal = events[decision + 1]
  if (decision < 0 || reveal?.type !== 'reveal') throw new Error('该步缺少揭牌记录')
  return { ...exercise, view: row.view, revealed: reveal.cards as CardFace[], honest: reveal.valid }
}

function requestedCount(text: string) {
  const match = text.match(/(\d+|[一二两三四五六七八九十])\s*(?:手|题|局)/)
  if (!match) return 3
  return Math.min(exerciseSet.length, Math.max(1, numberWords[match[1]] ?? Number(match[1])))
}

function practiceGoal(text: string) {
  const match = text.match(/(?:出|打|报|声称|暗牌)\s*(?:了\s*)?(\d+|[一二两三四五六七八九十])\s*张/)
  const count = match ? numberWords[match[1]] ?? Number(match[1]) : undefined
  if (count !== undefined || /质疑|真假|放过|虚报|诈唬|骗人/.test(text)) return { count }
  if (/^(?:我想|给我|请)?(?:再来|再练|继续|来|练|换一组|新开)(?:[\d一二两三四五六七八九十几]+[手题局组])?[。！!]?\s*$/.test(text)) return previousGoal ?? {}
  return null
}

async function startTraining(text = question.value, repeat = false, featured?: Exercise) {
  const request = text.trim()
  if (!request || isLoading.value) return
  invalidateCoachReply()
  question.value = request
  composer.value = ''
  notes.value = [{ role: 'user', text: request }]
  cases.value = []
  completedHands.value = []
  caseIndex.value = 0
  branch.value = null
  rehearsal.value = false
  canRepeat.value = false
  coachedBy.value = '牌谱讲解'
  scene.value = 'training'
  const goal = practiceGoal(request)
  if (!goal) {
    notes.value.push({ role: 'coach', text: '这里可以练质疑、放过和判断真假。也可以指定上家的出牌张数，例如「练两手上家暗出两张的牌」。' })
    return
  }
  previousGoal = goal
  isLoading.value = true
  try {
    const wanted = requestedCount(request)
    const pool = await Promise.all((featured ? [featured] : exerciseSet).map(loadExercise))
    const matching = pool.filter(item => goal.count === undefined || item.view.last_play!.count === goal.count)
    const available = matching.filter(item => repeat || !seenCases.has(caseKey(item)))
    cases.value = available.slice(0, wanted)
    if (!cases.value.length) {
      canRepeat.value = matching.length > 0
      notes.value.push({ role: 'coach', text: canRepeat.value
        ? '符合条件的局面都练过了。可以重练已见牌谱，或换个条件。'
        : '这批牌谱里没有符合该出牌张数的局面。试试「练两手质疑」或「练上家暗出两张的牌」。' })
      return
    }
    const scope = goal.count === undefined ? '自由选择质疑或放过' : `上家暗出 ${goal.count} 张`
    notes.value.push({ role: 'coach', text: `从真实牌谱中挑出 ${cases.value.length} 手「${scope}」的局面。${cases.value.length < wanted ? '符合本次条件的牌谱只有这些。' : ''}第一手已摆好，先看看你的手牌和上家的出牌张数。` })
  } catch {
    notes.value.push({ role: 'coach', text: '这组牌谱读取失败。请检查连接，再点「开始质疑练习」重试。' })
  } finally {
    isLoading.value = false
  }
}

function nextExercise() {
  if (isLoading.value || !currentCase.value) return
  invalidateCoachReply()
  branch.value = null
  rehearsal.value = false
  caseIndex.value++
  const item = currentCase.value
  notes.value.push({ role: 'coach', text: item
    ? `第 ${caseIndex.value + 1} 手已摆好。上家 ${item.view.last_play!.player} 暗出了 ${item.view.last_play!.count} 张。`
    : `这组训练结束了。你完成了 ${completedHands.value.length} / ${cases.value.length} 手。可以告诉我下一组想练几手。` })
}

async function sendCoachMessage() {
  const text = composer.value.trim()
  if (!text || isLoading.value || coachBusy.value) return
  composer.value = ''
  if (trainingDone.value || /(?:再练|新开|换一组|再来|(?:来|练)[一二两三四五\d]+手)/.test(text)) {
    await startTraining(text)
    return
  }
  notes.value.push({ role: 'user', text })
  if (/下一手|换一手|继续/.test(text)) return nextExercise()
  if (/重练|从这里/.test(text)) return returnToDecision()
  const item = currentCase.value
  if (!item) return
  const fallback = publicClue(item) + (branch.value ? ' ' + branch.value.note : ' 可以先选质疑或放过，再看原牌谱。')
  if (!usingModel.value) {
    coachedBy.value = '牌谱讲解'
    notes.value.push({ role: 'coach', text: fallback })
    return
  }
  const visit = ++coachRequest
  coachController = new AbortController()
  coachBusy.value = true
  try {
    const answer = await askPracticeCoach(accessKey.value, {
      question: text, seat: item.seat, target: item.view.target_card, hand: item.view.hand,
      previousSeat: item.view.last_play!.player, count: item.view.last_play!.count,
      ...(branch.value ? { revealed: item.revealed, choice: branch.value.choice } : {}),
    }, coachController.signal)
    if (visit === coachRequest) {
      coachedBy.value = '模型讲解'
      notes.value.push({ role: 'coach', text: answer })
    }
  } catch {
    if (visit === coachRequest) {
      coachedBy.value = '牌谱讲解'
      notes.value.push({ role: 'coach', text: '模型暂未回应，按当前牌谱看：' + fallback })
    }
  } finally {
    if (visit === coachRequest) coachBusy.value = false
  }
}

onMounted(async () => {
  restoreGame()
  try {
    const stored: unknown = JSON.parse(sessionStorage.getItem('practice-seen-cases') ?? '[]')
    if (Array.isArray(stored)) stored.filter(key => typeof key === 'string').forEach(key => seenCases.add(key))
  } catch { /* Storage is optional. */ }
  try {
    const response = await fetch('/replay-assistant/options')
    if (response.ok) modelAvailable.value = (await response.json()).model === true
  } catch { /* The standalone build runs entirely locally. */ }
})
onUnmounted(() => { pauseTurns(); invalidateCoachReply() })
</script>

<template>
  <section class="practice-app">
    <header class="practice-masthead">
      <a href="#/practice" class="practice-brand" @click.prevent="openHome">
        <span class="brand-mark" aria-hidden="true">✦</span>
        <strong>酒馆陪练桌</strong>
        <span class="brand-divider"></span>
        <span class="brand-en">LIAR’S BAR</span>
      </a>
      <nav class="practice-nav" aria-label="陪练功能">
        <button :aria-current="scene === 'home' ? 'page' : undefined" type="button" @click="openHome">陪练大厅</button>
        <button :aria-current="scene === 'game' ? 'page' : undefined" type="button" @click="game ? (scene = 'game') : newGame()">AI 对局</button>
        <button :aria-current="scene === 'training' ? 'page' : undefined" type="button" @click="scene = 'training'">定向训练</button>
      </nav>
      <span class="prototype-pill" v-if="!modelAvailable"><i></i>本地策略</span>
      <details v-else class="model-settings">
        <summary>{{ usingModel ? '模型已启用' : '模型设置' }}</summary>
        <div>
          <label><input type="checkbox" v-model="enableModel" :disabled="gameBusy || coachBusy" />使用服务端模型</label>
          <label v-if="enableModel">控制面访问密钥<input v-model.trim="accessKey" :disabled="gameBusy || coachBusy" type="password" autocomplete="off" placeholder="X-API-Key" /></label>
          <small>启用后，牌手和教练会调用模型。牌手在两秒内未收到有效决定时，由本地策略接手。</small>
        </div>
      </details>
    </header>

    <div v-if="scene === 'home'" class="practice-home handbook-home">
      <section class="home-hero handbook-cover" aria-labelledby="handbook-title">
        <div class="handbook-intro">
          <h1 id="handbook-title">骗子酒馆<br>陪练桌</h1>
          <p>和三位 AI 牌手同桌。出牌、质疑，<br class="wide-break">再回到犹豫的那一手。</p>
          <div class="hero-actions">
            <button type="button" class="handbook-primary" @click="newGame">开始陪玩 <ArrowRight :size="19"/></button>
            <button v-if="game" type="button" class="handbook-resume" @click="scene = 'game'">回到本局 <ChevronRight :size="16"/></button>
          </div>
        </div>
        <div class="handbook-plate" aria-hidden="true">
          <div class="plate-orbit orbit-a"></div>
          <div class="plate-orbit orbit-b"></div>
          <div class="plate-deck">
            <div class="plate-card plate-king">
              <span class="plate-index">K<small>♣</small></span>
              <span class="plate-mini-suit">♣</span>
            </div>
            <div class="plate-card plate-queen">
              <span class="plate-index">Q<small>♦</small></span>
              <span class="plate-mini-suit">♦</span>
            </div>
            <div class="plate-card plate-ace">
              <span class="plate-index">A<small>♠</small></span>
              <strong class="plate-spade">♠</strong>
              <span class="plate-index lower-index">A<small>♠</small></span>
            </div>
          </div>
        </div>
      </section>
      <section class="handbook-tools" aria-label="牌谱训练">
        <div class="handbook-coach">
          <div class="handbook-tool-copy">
            <h2><label for="home-coach-prompt">找教练练一手</label></h2>
            <p>从真实牌谱里挑题，专练什么时候该质疑。</p>
          </div>
          <div class="handbook-tool-input">
            <form class="coach-launch" @submit.prevent="startTraining()">
              <input id="home-coach-prompt" v-model="question" aria-label="描述训练目标" placeholder="我想练什么时候该质疑，来三手" />
              <button type="submit" aria-label="开始训练" :disabled="isLoading || !question.trim()"><ArrowRight :size="20"/></button>
            </form>
            <button class="suggestion" type="button" @click="question = '我想练什么时候该质疑，来三手'; startTraining()">试试质疑训练 <ChevronRight :size="14"/></button>
          </div>
        </div>
        <button type="button" class="handbook-archive" :disabled="isLoading" @click="startTraining('练一手质疑', true, exerciseSet[0])">
          <span>
            <strong>练这手真实牌谱</strong>
            <small>第 1201 局 · P3 · 第 3 步</small>
          </span>
          <ArrowRight :size="22" aria-hidden="true" />
        </button>
      </section>
    </div>

    <div v-else-if="scene === 'game' && game" class="practice-page">
      <header class="practice-page-heading">
        <div><button class="back-link" type="button" @click="openHome"><ArrowLeft :size="16" />陪练大厅</button><h1>{{ practiceFork ? '本局重练' : 'AI 对局' }}</h1></div>
        <div class="game-meta"><span>第 {{ game.round }} 轮</span><span>目标牌 <b>{{ game.target }}</b></span><button v-if="!practiceFork" type="button" @click="newGame"><RotateCcw :size="15" />再开一局</button></div>
      </header>

      <div class="table-layout">
        <section class="felt-board" aria-label="当前牌局">
          <header class="felt-heading"><strong>一人对三席</strong><span>对局 {{ game.id.slice(0, 8) }}</span></header>
          <div class="felt-ring"></div>
          <div v-for="item in seats.filter(player => player.id !== 'P1')" :key="item.id" :class="['player-seat', 'seat-'+item.id, { 'seat-active': game.currentActor === item.id || game.challenger === item.id, 'seat-out': !item.alive }]">
            <strong>{{ item.id }}</strong><span>{{ personaLabel(item.id) }}</span><small>{{ item.alive ? `余 ${item.handCount} 张` : '已淘汰' }}</small>
            <span v-if="thinkingSeat === item.id" :key="game.nextEventId" class="thinking-bubble" :data-turn="game.nextEventId" role="status" :aria-label="`${personaLabel(item.id)}正在思考`"><i></i><i></i><i></i></span>
          </div>
          <div class="table-center">
            <p class="center-label">{{ game.phase === 'challenge' ? '上一手暗牌' : lastReveal ? '本轮揭牌' : '当前目标' }}</p>
            <div class="target-card">{{ game.target }}</div>
            <div v-if="game.lastPlay" class="played-cards">
              <span v-for="index in game.lastPlay.count" :key="index" class="card card-down">✦</span>
            </div>
            <p v-if="game.lastPlay" class="center-note">{{ game.lastPlay.seat }} 暗出 {{ game.lastPlay.count }} 张</p>
            <div v-else-if="lastReveal" class="played-cards revealed-cards">
              <span v-for="(face, index) in lastReveal.cards" :key="index" class="card" :class="'face-'+face">{{ face }}</span>
            </div>
            <p v-else class="center-note">{{ game.notice }}</p>
            <span v-if="game.phase === 'challenge' && game.forcedChallenge" class="forced-call">唯一持牌者，必须质疑</span>
          </div>
          <section class="player-hand" aria-label="你的手牌">
            <div class="hand-caption"><strong>你的手牌</strong><span>P1 · {{ hand.length }} 张</span></div>
            <div class="hand-cards">
              <button v-for="(face, index) in hand" :key="index" type="button" class="card-button" :class="{ 'card-picked': selected.includes(index), 'card-unavailable': !livePlay }" :aria-pressed="selected.includes(index)" :disabled="!livePlay" @click="toggleCard(index)">
                <span class="card" :class="'face-'+face">{{ face === 'Joker' ? 'J' : face }}<i>{{ face === 'Joker' ? '✦' : face === 'Q' ? '♦' : '✦' }}</i></span>
              </button>
              <span v-if="!hand.length" class="hand-empty">已没有手牌</span>
            </div>
          </section>
          <footer class="table-controls">
            <p v-if="livePlay">选一到三张牌，再点击出牌。</p>
            <p v-else-if="liveChallenge">{{ game.forcedChallenge ? '必须对上一手牌作出质疑。' : '轮到你选择要不要质疑。' }}</p>
            <p v-else-if="game.phase === 'result'">{{ game.notice }}</p>
            <p v-else-if="game.phase === 'over'">{{ game.winner }} 获胜。</p>
            <p v-else>{{ usingModel ? "模型对手正在决策…" : "电脑对手正在行动。" }}</p>
            <div v-if="livePlay" class="action-buttons"><button class="button button-sand" type="button" @click="selected=[]">清除</button><button class="button button-gold" type="button" :disabled="selected.length===0" @click="playSelected">出牌 {{ selected.length ? '· '+selected.length+' 张' : '' }}</button></div>
            <div v-else-if="liveChallenge" class="action-buttons"><button class="button button-sand" type="button" :disabled="game.forcedChallenge" @click="runTurns({kind:'challenge',decision:false})">放过</button><button class="button button-gold" type="button" @click="runTurns({kind:'challenge',decision:true})">质疑</button></div>
            <button v-else-if="game.phase==='result'" :disabled="gameBusy" class="button button-gold" type="button" @click="continueRound">继续下一轮 <ArrowRight :size="17" /></button>
            <button v-else-if="game.phase==='over' && !practiceFork" class="button button-gold" type="button" @click="newGame">再开一局 <ArrowRight :size="17" /></button>
          </footer>
          <p v-if="gameError" class="table-error" role="alert">{{ gameError }}</p>
        </section>
        <aside class="side-panel">
          <div class="side-title"><span class="coach-seal">✦</span><h2>对手席</h2></div>
          <p class="side-intro">{{ usingModel ? "模型依照三种风格选择行动。模型暂不可用时，由本地策略接手该步。" : "谨慎型少冒险，诈唬型偶尔虚报，观察型会参考公开记录。" }}</p>
          <div class="agent-list">
            <div v-for="agent in (['P2','P3','P4'] as Seat[])" :key="agent" :class="['agent-row', { 'agent-speaking': game.currentActor === agent || game.challenger === agent }]">
              <span class="agent-avatar">{{ agent.slice(1) }}</span><div><strong>{{ personaLabel(agent) }}</strong><small>{{ game.currentActor === agent || game.challenger === agent ? '正在行动' : game.seats.find(item=>item.id===agent)?.alive ? '等待轮次' : '本局已淘汰' }}</small></div><i></i>
            </div>
          </div>
          <div class="history-title"><h3>已发生的动作</h3><button v-if="orderedEvents.length" type="button" @click="timelinePosition=orderedEvents.length-1">跳到最新 <ArrowRight :size="14"/></button></div>
          <ol ref="eventList" class="event-feed" aria-label="公开牌局事件">
            <li v-for="item in visibleEvents" :key="item.id" :class="{ 'event-reveal': item.kind==='reveal' }">
              <span class="event-dot" :class="'dot-'+item.kind"></span>
              <span>{{ item.text }}<small v-if="item.source === 'model' || item.source === 'fallback'">{{ item.source === 'model' ? ' · 模型' : ' · 策略接手' }}</small></span>
            </li>
          </ol>
          <div v-if="orderedEvents.length > 1" class="event-scrubber">
            <div class="scrubber-label"><span>动作回看</span><span>{{ timelinePosition+1 }} / {{ orderedEvents.length }}</span></div>
            <input v-model.number="timelinePosition" type="range" min="0" :max="orderedEvents.length-1" aria-label="回看动作时间线" />
          </div>
          <button class="side-link" type="button" :disabled="gameBusy" @click="openReplay"><History :size="16"/>{{ practiceFork ? '返回原局复盘' : '本局可视化复盘' }} <ChevronRight :size="16"/></button>
        </aside>
      </div>
    </div>

    <div v-else-if="scene === 'training'" class="practice-page">
      <header class="practice-page-heading">
        <div><button class="back-link" type="button" @click="openHome"><ArrowLeft :size="16" />陪练大厅</button><h1>定向训练</h1></div>
        <div v-if="currentCase" class="exercise-progress" aria-label="训练进度">
          <span v-for="(_,index) in cases" :key="index" :class="{ complete: index < caseIndex, current: index===caseIndex }"></span>
        </div>
      </header>
      <div class="table-layout coaching-layout">
        <section class="felt-board exercise-board" aria-label="质疑练习牌局">
          <header class="felt-heading"><div><strong>{{ trainingDone ? '本组练习已完成' : rehearsal ? '从这里重练' : currentCase ? `第 ${caseIndex+1} / ${cases.length} 手` : '质疑练习' }}</strong><span v-if="currentCase">真实牌谱 {{ currentCase.seed }} / {{ currentCase.seat }} / 第 {{ currentCase.step }} 步</span></div></header>
          <div v-if="!currentCase && !trainingDone" class="exercise-empty">
            <span class="empty-seal"><Sparkles :size="23" /></span>
            <h2>{{ isLoading ? '教练正在挑牌局' : '告诉教练你想练什么' }}</h2>
            <p>{{ isLoading ? '从真实牌谱里找出可以自主判断的局面。' : '从「我想练什么时候该质疑，来三手」开始。' }}</p>
            <button v-if="canRepeat" class="button button-gold" type="button" @click="startTraining(question, true)">重练已见牌谱 <RotateCcw :size="16" /></button>
            <button v-else-if="!isLoading" class="button button-gold" type="button" @click="startTraining('我想练什么时候该质疑，来三手')">开始质疑练习 <ArrowRight :size="17" /></button>
          </div>
          <div v-else-if="trainingDone" class="exercise-finished">
            <span class="finished-symbol"><Check :size="25" /></span><h2>本组已结束</h2>
            <p>已完成 {{ completedHands.length }} / {{ cases.length }} 手。可以在右侧对话回看每次选择。</p>
            <button class="button button-gold" type="button" @click="startTraining(question)">再练一组 <RotateCcw :size="16" /></button>
          </div>
          <template v-else-if="currentCase">
            <div class="felt-ring"></div>
            <div v-for="item in trainingSeats" :key="item.id" :class="['player-seat', 'seat-'+item.position, { 'seat-active': item.position==='top', 'seat-out': !item.alive }]">
              <strong>{{ item.id }}</strong><span>{{ item.position==='top' ? '上家' : '对手' }}</span><small>{{ item.alive ? `余 ${item.card_count} 张` : '已淘汰' }}</small>
            </div>
            <div class="table-center training-center">
              <p class="center-label">{{ branch ? (branch.choice ? '质疑后揭牌' : '原牌谱揭牌对照') : '上一手暗牌' }}</p>
              <div class="training-target"><span>目标牌</span><b>{{ currentCase.view.target_card }}</b></div>
              <div class="played-cards">
                <span v-for="(face,index) in (branch ? currentCase.revealed : Array.from({length:currentCase.view.last_play?.count ?? 1},()=>''))" :key="index" class="card" :class="branch ? 'face-'+face : 'card-down'">{{ branch ? face : '✦' }}</span>
              </div>
              <p class="center-note">{{ currentCase.view.last_play?.player }} 暗出 {{ currentCase.view.last_play?.count }} 张</p>
              <span v-if="branch" class="result-ribbon" :class="{ 'ribbon-positive': branch.choice !== currentCase.honest }">{{ branch.choice ? (currentCase.honest ? '质疑失败' : '质疑成功') : '你选择放过' }} · {{ currentCase.honest ? '这手是真牌' : '这手含假牌' }}</span>
            </div>
            <section class="player-hand exercise-hand">
              <div class="hand-caption"><strong>你的手牌</strong><span>{{ currentCase.view.seat }} · {{ currentCase.view.hand.length }} 张</span></div>
              <div class="hand-cards">
                <span v-for="(face,index) in currentCase.view.hand" :key="index" class="card" :class="'face-'+face">{{ face==='Joker'?'J':face }}<i>{{ face==='Joker'?'✦':face==='Q'?'♦':'✦' }}</i></span>
              </div>
            </section>
            <footer class="table-controls exercise-controls">
              <p v-if="!branch">Joker 也视作目标牌。</p>
              <p v-else>{{ branch.note }}</p>
              <div v-if="!branch" class="action-buttons"><button class="button button-sand" type="button" @click="chooseTraining(false)">放过</button><button class="button button-gold" type="button" @click="chooseTraining(true)">质疑</button></div>
              <div v-else class="action-buttons">
                <button class="button button-sand" type="button" @click="returnToDecision"><RotateCcw :size="15" />从这里重练</button>
                <button v-if="caseIndex+1<cases.length" class="button button-gold" type="button" @click="nextExercise">下一手 <ArrowRight :size="16"/></button>
                <button v-else class="button button-gold" type="button" @click="nextExercise">完成训练 <Check :size="16"/></button>
              </div>
            </footer>
          </template>
        </section>

        <aside class="side-panel coach-panel">
          <div class="side-title"><span class="coach-seal">✦</span><h2>陪练教练</h2><span class="coach-state">{{ coachedBy }}</span></div>
          <div ref="messagesElement" class="coach-messages" aria-live="polite">
            <div v-if="!notes.length && !isLoading" class="coach-welcome">
              <strong>你想练什么？</strong><p>告诉我，我来从牌谱里挑练习。</p>
              <button type="button" @click="startTraining('我想练什么时候该质疑，来三手')">我想练什么时候该质疑，来三手 <ArrowRight :size="14"/></button>
            </div>
            <div v-for="(note,index) in notes" :key="index" :class="['chat-row', note.role==='user'?'from-user':'from-coach']">
              <span v-if="note.role==='coach'" class="message-seal">✦</span>
              <p>{{ note.text }}</p>
            </div>
            <div v-if="isLoading || coachBusy" class="loading-note"><i></i><i></i><i></i><span>{{ isLoading ? '正在从牌谱挑练习' : '正在读取局面' }}</span></div>
          </div>
          <form v-if="cases.length" class="coach-composer" @submit.prevent="sendCoachMessage">
            <textarea v-model="composer" maxlength="500" rows="2" aria-label="给教练发消息" placeholder="告诉教练下一步做什么…" @keydown.enter.exact.prevent="sendCoachMessage"></textarea>
            <button type="submit" aria-label="发送消息" :disabled="!composer.trim() || isLoading || coachBusy"><ArrowRight :size="19"/></button>
          </form>
          <div v-else class="coach-composer">
            <textarea v-model="question" rows="2" aria-label="描述训练目标" placeholder="我想练什么时候该质疑，来三手…" @keydown.enter.exact.prevent="startTraining()"></textarea>
            <button type="button" aria-label="开始训练" :disabled="!question.trim() || isLoading" @click="startTraining()"><ArrowRight :size="19"/></button>
          </div>
          <details v-if="currentCase && branch" :key="caseKey(currentCase)" class="source-card">
            <summary>查看原始牌谱</summary>
            <p>第 {{ currentCase.seed }} 局 · {{ currentCase.seat }} · 第 {{ currentCase.step }} 步</p>
            <p>{{ currentCase.view.last_play?.player }} 暗出 {{ currentCase.view.last_play?.count }} 张。{{ currentCase.seat }} 质疑后揭开 {{ currentCase.revealed.join('、') }}，目标牌是 {{ currentCase.view.target_card }}。</p>
          </details>
          <p v-else class="coach-disclaimer">暗牌只在你作出选择后翻开。教练会把后来揭晓的牌与当时的线索分开讲。</p>
        </aside>
      </div>
    </div>

    <div v-else-if="scene === 'replay' && game" class="practice-page replay-practice">
      <header class="practice-page-heading"><div><button class="back-link" type="button" @click="scene='game'"><ArrowLeft :size="16"/>回到牌桌</button><h1>本局复盘</h1></div><span class="replay-caption">用时间线回到这局发生过的动作</span></header>
      <section class="replay-layout">
        <div class="replay-table-card">
          <header class="felt-heading"><strong>公开牌局时间线</strong><span>对局 {{ game.id.slice(0, 8) }}</span></header>
          <ol class="replay-events">
            <li v-for="(item,index) in orderedEvents" :key="item.id" :class="{ selected:index===timelinePosition, later:index>timelinePosition }">
              <button type="button" :aria-current="index===timelinePosition?'step':undefined" @click="timelinePosition=index">
                <span class="replay-node"></span><span><small>动作 {{ index+1 }}{{ game.checkpoints?.[item.id] ? ' · 你的决定 · 可重练' : '' }}</small><strong>{{ index > timelinePosition && item.kind === 'reveal' ? '揭牌记录（点选查看）' : item.text }}</strong></span><ChevronRight :size="17"/>
              </button>
            </li>
          </ol>
        </div>
        <aside class="replay-lesson">
          <span class="replay-lesson-icon"><CircleHelp :size="21"/></span><h2>{{ orderedEvents[timelinePosition]?.kind==='reveal'?'揭牌之后':'当时能看到什么' }}</h2>
          <p>{{ orderedEvents[timelinePosition]?.kind==='reveal' ? orderedEvents[timelinePosition]?.text : '做决定之前，只能看到当时公开的出牌动作。隐藏牌面的真相要等有人质疑后才揭晓。' }}</p>
          <template v-if="replayDecision">
            <p>目标 {{ replayDecision.target }} · 你的手牌 {{ displayHand(replayDecision).join('、') || '已出完' }}</p>
            <p v-if="replayDecision.lastPlay">上家 {{ replayDecision.lastPlay.seat }} 暗出 {{ replayDecision.lastPlay.count }} 张。{{ replayDecision.forcedChallenge ? '当时场上只剩你持牌，必须质疑。' : '你可以自由选择质疑或放过。' }}</p>
            <button class="button button-gold" type="button" @click="startFork"><RotateCcw :size="16"/>从这里重练</button>
          </template>
          <p v-if="orderedEvents[timelinePosition]?.cards" class="revealed-summary">翻开的牌 {{ orderedEvents[timelinePosition]?.cards?.join('、') }}</p>
          <button class="button button-sand" type="button" @click="scene='game'">回到牌桌 <ArrowRight :size="16"/></button>
        </aside>
      </section>
    </div>
  </section>
</template>

<style scoped src="./practice.css"></style>
<style scoped src="./practice-home.css"></style>
<style scoped src="./practice-thinking.css"></style>
