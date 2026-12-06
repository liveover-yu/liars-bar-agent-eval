export type CardFace = 'Q' | 'K' | 'A' | 'Joker'
export type Seat = 'P1' | 'P2' | 'P3' | 'P4'
export type Phase = 'play' | 'challenge' | 'result' | 'over'
type ActionSource = 'human' | 'model' | 'fallback' | 'local'

export interface PracticeSeat {
  id: Seat
  hand: CardFace[]
  alive: boolean
  shotAt: number
  shotPosition: number
}

interface PlayedHand {
  seat: Seat
  count: number
  cards: CardFace[]
}

export interface GameEvent {
  id: number
  kind: 'round' | 'play' | 'challenge' | 'reveal' | 'penalty' | 'terminal'
  seat?: Seat
  text: string
  cards?: CardFace[]
  count?: number
  decision?: boolean
  target?: CardFace
  outcome?: string
  source?: ActionSource
}

interface GameState {
  id: string
  rng: number
  round: number
  phase: Phase
  target: CardFace
  seats: PracticeSeat[]
  currentActor: Seat | null
  challenger: Seat | null
  forcedChallenge: boolean
  lastPlay: PlayedHand | null
  winner: Seat | null
  nextEventId: number
  moveCount: number
  notice: string
}

export interface PracticeGame extends GameState {
  events: GameEvent[]
  // The public event stream contains no private hands. Checkpoints stay in this local game.
  checkpoints?: Record<number, GameState>
}

export type HumanAction =
  | { kind: 'play'; cards: CardFace[] }
  | { kind: 'challenge'; decision: boolean }

export interface BotObservation {
  seat: Exclude<Seat, 'P1'>
  phase: 'play' | 'challenge'
  target: CardFace
  hand: CardFace[]
  previousSeat?: Seat
  count?: number
  forced: boolean
  history: string[]
}

export type BotStrategy = (view: BotObservation, signal?: AbortSignal) => Promise<HumanAction>

const seatOrder: Seat[] = ['P1', 'P2', 'P3', 'P4']
const deck: CardFace[] = ['Q', 'Q', 'Q', 'Q', 'Q', 'Q', 'K', 'K', 'K', 'K', 'K', 'K', 'A', 'A', 'A', 'A', 'A', 'A', 'Joker', 'Joker']
const targets: CardFace[] = ['Q', 'K', 'A']

const agentProfiles: Record<Seat, string> = {
  P1: '你',
  P2: '谨慎型',
  P3: '诈唬型',
  P4: '观察型',
}

function random(game: PracticeGame) {
  game.rng = (game.rng + 0x6D2B79F5) | 0
  let value = game.rng
  value = Math.imul(value ^ value >>> 15, value | 1)
  value ^= value + Math.imul(value ^ value >>> 7, value | 61)
  return ((value ^ value >>> 14) >>> 0) / 4294967296
}

function sample<T>(game: PracticeGame, values: readonly T[]): T {
  return values[Math.floor(random(game) * values.length)]
}

function event(game: PracticeGame, value: Omit<GameEvent, 'id'>) {
  game.events.push({ ...value, id: game.nextEventId++ })
}

function seat(game: PracticeGame, id: Seat) {
  return game.seats.find(player => player.id === id)!
}

function nextAlive(game: PracticeGame, from: Seat) {
  const start = seatOrder.indexOf(from)
  for (let offset = 1; offset < seatOrder.length; offset++) {
    const id = seatOrder[(start + offset) % seatOrder.length]
    const player = seat(game, id)
    if (player.alive && player.hand.length) return id
  }
  return null
}

function startRound(game: PracticeGame) {
  const available = game.seats.filter(player => player.alive)
  const cards = deck.slice()
  for (let index = cards.length - 1; index > 0; index--) {
    const swap = Math.floor(random(game) * (index + 1))
    ;[cards[index], cards[swap]] = [cards[swap], cards[index]]
  }
  for (const player of game.seats) player.hand = []
  for (let card = 0; card < 5; card++) {
    for (const player of available) player.hand.push(cards.pop()!)
  }
  game.round++
  game.target = sample(game, targets)
  game.phase = 'play'
  game.currentActor = available[0].id
  game.challenger = null
  game.forcedChallenge = false
  game.lastPlay = null
  game.notice = `第 ${game.round} 轮开始，目标牌是 ${game.target}`
  event(game, { kind: 'round', text: game.notice, target: game.target })
}

export function newPracticeGame() {
  const seed = new Uint32Array(1)
  crypto.getRandomValues(seed)
  const game: PracticeGame = {
    id: newGameId(),
    rng: seed[0] | 0,
    round: 0,
    phase: 'play',
    target: 'Q',
    seats: seatOrder.map(id => ({
      id,
      hand: [],
      alive: true,
      shotAt: 0,
      shotPosition: 0,
    })),
    currentActor: null,
    challenger: null,
    forcedChallenge: false,
    lastPlay: null,
    winner: null,
    events: [],
    nextEventId: 1,
    moveCount: 0,
    notice: '',
  }
  for (const player of game.seats) player.shotAt = Math.floor(random(game) * 6)
  startRound(game)
  return game
}

function newGameId() {
  const words = crypto.getRandomValues(new Uint32Array(4))
  return Array.from(words, word => word.toString(16).padStart(8, '0')).join('')
}

function applyPlay(game: PracticeGame, actor: Seat, cards: CardFace[], source: ActionSource) {
  const player = seat(game, actor)
  if (game.phase !== 'play' || game.currentActor !== actor) throw new Error('现在还不能出牌。')
  if (!Array.isArray(cards) || !cards.length || cards.length > 3) {
    throw new Error('请选择手牌中的一到三张牌。')
  }
  const remaining = player.hand.slice()
  for (const card of cards) {
    const index = remaining.indexOf(card)
    if (index < 0) throw new Error('所选牌面或张数超过了你的手牌。')
    remaining.splice(index, 1)
  }
  const challenger = nextAlive(game, actor)
  if (!challenger) throw new Error('当前没有可以行动的玩家。')

  player.hand = remaining
  game.moveCount++
  game.lastPlay = { seat: actor, count: cards.length, cards: cards.slice() }
  game.challenger = challenger
  game.forcedChallenge = game.seats.filter(item => item.alive && item.hand.length).length === 1
  game.currentActor = game.challenger
  game.phase = 'challenge'
  game.notice = `${actor}（${agentProfiles[actor]}）暗出 ${cards.length} 张牌`
  event(game, { kind: 'play', seat: actor, count: cards.length, text: game.notice, source })
}

function applyChallenge(game: PracticeGame, actor: Seat, decision: boolean, source: ActionSource) {
  if (game.phase !== 'challenge' || game.challenger !== actor || !game.lastPlay) {
    throw new Error('现在还不是你的质疑回合。')
  }
  if (typeof decision !== 'boolean') throw new Error('请选择质疑或放过。')
  if (game.forcedChallenge && !decision) throw new Error('你是唯一还拿着牌的玩家，必须质疑。')

  game.moveCount++
  event(game, {
    kind: 'challenge',
    seat: actor,
    decision,
    source,
    text: `${actor}（${agentProfiles[actor]}）${decision ? '质疑' : '放过'}上一手`,
  })

  if (!decision) {
    game.phase = 'play'
    game.currentActor = actor
    game.challenger = null
    game.forcedChallenge = false
    game.lastPlay = null
    game.notice = `${actor} 选择放过，接着出牌`
    return
  }

  const play = game.lastPlay
  const honest = play.cards.every(card => card === game.target || card === 'Joker')
  const penaltySeat = honest ? actor : play.seat
  const penalty = seat(game, penaltySeat)
  const hit = penalty.shotPosition === penalty.shotAt
  penalty.shotPosition = (penalty.shotPosition + 1) % 6
  if (hit) penalty.alive = false

  game.lastPlay = null
  game.challenger = null
  game.forcedChallenge = false
  game.currentActor = null
  event(game, {
    kind: 'reveal',
    seat: play.seat,
    cards: play.cards.slice(),
    text: `揭开 ${play.seat} 的 ${play.cards.join('、')}。这手${honest ? '符合' : '不符合'}目标牌 ${game.target}`,
    outcome: honest ? '诚实' : '虚报',
  })
  game.notice = `${penaltySeat} 受罚，${hit ? '中枪出局' : '空枪幸存'}`
  event(game, { kind: 'penalty', seat: penaltySeat, text: game.notice, outcome: hit ? 'dead' : 'blank' })
  const living = game.seats.filter(player => player.alive)
  if (living.length === 1) {
    game.phase = 'over'
    game.winner = living[0].id
    game.notice = `${living[0].id} 获胜`
    event(game, { kind: 'terminal', seat: living[0].id, text: game.notice, outcome: 'winner' })
  } else {
    game.phase = 'result'
  }
}

export function nextRound(game: PracticeGame) {
  if (game.phase !== 'result') return false
  startRound(game)
  return true
}

function chooseBotPlay(actor: Seat, hand: CardFace[], target: CardFace, roll: () => number) {
  const honest = hand.filter(card => card === target || card === 'Joker')
  const bluffs = hand.filter(card => card !== target && card !== 'Joker')
  let pool = honest.length ? honest : bluffs
  if (actor === 'P2') return pool.slice(0, 1)
  const bluffChance = actor === 'P3' ? 0.62 : 0.23
  if (bluffs.length && roll() < bluffChance) pool = bluffs
  return pool.slice(0, roll() < 0.73 ? 1 : 2)
}

function chooseBotChallenge(actor: Seat, matchingCards: number, previousSeat: Seat, count: number,
                            history: GameEvent[], roll: () => number) {
  if (actor === 'P2') return count >= 2 && matchingCards >= 3
  if (actor === 'P3') return count >= 2 && roll() < 0.54
  const recentReveals = history.filter(item => item.kind === 'reveal' && item.seat === previousSeat).slice(-3)
  const previousBluffs = recentReveals.filter(item => item.outcome === '虚报').length
  return count >= 3 || (count >= 2 && matchingCards >= 2) || previousBluffs >= 2
}

function runAgentTurn(game: PracticeGame, actor: Exclude<Seat, 'P1'>, source: 'local' | 'fallback') {
  const hand = seat(game, actor).hand
  const roll = () => random(game)
  if (game.phase === 'play') {
    applyPlay(game, actor, chooseBotPlay(actor, hand, game.target, roll), source)
  } else if (game.phase === 'challenge' && game.lastPlay) {
    const matchingCards = hand.filter(card => card === game.target || card === 'Joker').length
    const { seat: previousSeat, count } = game.lastPlay
    const decision = game.forcedChallenge || chooseBotChallenge(actor, matchingCards, previousSeat, count, game.events, roll)
    applyChallenge(game, actor, decision, source)
  } else {
    throw new Error('存档中的电脑回合不完整。')
  }
}

export function advanceComputerTurns(game: PracticeGame) {
  // A pass is followed by a play, which consumes at least one of this round's 20 cards.
  // The last card holder must challenge, even when the human is out or has run out of cards.
  while (game.currentActor && game.currentActor !== 'P1' &&
    game.phase !== 'result' && game.phase !== 'over') {
    runAgentTurn(game, game.currentActor, 'local')
  }
}

function applyAction(game: PracticeGame, actor: Seat, action: HumanAction, source: ActionSource) {
  if (action.kind === 'play') applyPlay(game, actor, action.cards, source)
  else if (action.kind === 'challenge') applyChallenge(game, actor, action.decision, source)
  else throw new Error('这个回合还不能进行该操作。')
}

function applyHumanAction(game: PracticeGame, action: HumanAction) {
  const { events: _events, checkpoints: _checkpoints, ...before } = game
  // State is also persisted as JSON. This detaches nested Vue proxies and preserves the RNG cursor.
  const checkpoint: GameState = JSON.parse(JSON.stringify(before))
  applyAction(game, 'P1', action, 'human')
  game.checkpoints ??= {}
  game.checkpoints[checkpoint.nextEventId] = checkpoint
}

export function submitPlayerAction(game: PracticeGame, action: HumanAction) {
  applyHumanAction(game, action)
  advanceComputerTurns(game)
  return game
}

const turnDeadlineMs = 2000

function thinkingPause(signal?: AbortSignal) {
  return new Promise<void>(resolve => {
    const timer = setTimeout(finish, 1000 + Math.random() * 1000)
    function finish() {
      clearTimeout(timer)
      signal?.removeEventListener('abort', finish)
      resolve()
    }
    if (signal?.aborted) finish()
    else signal?.addEventListener('abort', finish, { once: true })
  })
}

async function requestTurn(view: BotObservation, strategy: BotStrategy, signal?: AbortSignal) {
  const request = new AbortController()
  const cancel = () => request.abort()
  signal?.addEventListener('abort', cancel, { once: true })
  const deadline = setTimeout(cancel, turnDeadlineMs)
  const expired = new Promise<null>(resolve => {
    request.signal.addEventListener('abort', () => resolve(null), { once: true })
  })
  try {
    return await Promise.race([strategy(view, request.signal), expired])
  } catch {
    return null
  } finally {
    clearTimeout(deadline)
    signal?.removeEventListener('abort', cancel)
  }
}

async function runComputerTurns(game: PracticeGame, strategy?: BotStrategy, signal?: AbortSignal) {
  while (game.currentActor && game.currentActor !== 'P1' &&
    (game.phase === 'play' || game.phase === 'challenge') && !signal?.aborted) {
    const actor = game.currentActor
    const turn = game.nextEventId
    const pause = thinkingPause(signal)
    const action = strategy ? await requestTurn({
      seat: actor, phase: game.phase, target: game.target, hand: seat(game, actor).hand.slice(),
      previousSeat: game.lastPlay?.seat, count: game.lastPlay?.count, forced: game.forcedChallenge,
      history: game.events.slice(-12).map(item => item.text),
    }, strategy, signal) : null
    await pause
    if (game.nextEventId !== turn || signal?.aborted) return
    if (action) {
      try {
        applyAction(game, actor, action, 'model')
        continue
      } catch {
        // An illegal model action gets the same local replacement as a timeout.
      }
    }
    runAgentTurn(game, actor, strategy ? 'fallback' : 'local')
  }
}

const pendingTurns = new WeakMap<PracticeGame, { task: Promise<void>; signal?: AbortSignal }>()

export function advanceComputerTurnsAsync(game: PracticeGame, strategy?: BotStrategy, signal?: AbortSignal): Promise<void> {
  if (signal?.aborted) return Promise.resolve()
  const active = pendingTurns.get(game)
  if (active && !active.signal?.aborted) return active.task
  const task = Promise.resolve().then(() => runComputerTurns(game, strategy, signal)).finally(() => {
    if (pendingTurns.get(game)?.task === task) pendingTurns.delete(game)
  })
  pendingTurns.set(game, { task, signal })
  return task
}

export async function submitPlayerActionAsync(game: PracticeGame, action: HumanAction, strategy?: BotStrategy, signal?: AbortSignal) {
  if (signal?.aborted) return
  applyHumanAction(game, action)
  await advanceComputerTurnsAsync(game, strategy, signal)
}

export function forkPracticeDecision(game: PracticeGame, actionEventId: number): PracticeGame | null {
  const checkpoint = game.checkpoints?.[actionEventId]
  if (!checkpoint) return null
  const prefix = game.events.filter(item => item.id < actionEventId)
  return JSON.parse(JSON.stringify({ ...checkpoint, id: newGameId(), events: prefix }))
}

export function displayHand(game: PracticeGame) {
  const player = seat(game, 'P1')
  return player.alive ? player.hand : []
}

export function visibleSeats(game: PracticeGame) {
  return game.seats.map(player => ({
    id: player.id,
    handCount: player.hand.length,
    alive: player.alive,
  }))
}

export function personaLabel(id: Seat) {
  return agentProfiles[id]
}
