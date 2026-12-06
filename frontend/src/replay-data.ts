import summary from '../../analysis/experiments/shortgame-history-paired-20261121/paired-summary.json'

export type Strategy = 'state' | 'history'
type Move = { challenge: boolean } | { play: string[] }
type TableEvent =
  | { type: 'round'; round: number; target: string }
  | { type: 'play'; seat: string; count: number }
  | { type: 'challenge'; seat: string; decision: boolean }
  | { type: 'reveal'; cards: string[]; valid: boolean; penalty_player: string; shot: string }

export interface Observation {
  seat: string
  phase: 'play' | 'challenge'
  round: number
  target_card: string
  hand: string[]
  last_play: { player: string; count: number } | null
  forced_challenge: boolean
  seats: { id: string; alive: boolean; card_count: number }[]
  public_history?: TableEvent[]
}

interface RawStep {
  step: number
  prompt: string
  action: Move | null
  content: string
  outcome: string
  errorMessage: string | null
  errorType: string | null
  modelVersion: string
  promptTokens: number
  completionTokens: number
  latencyMs: number
  events?: TableEvent[]
}

export interface RecordedStep extends RawStep { view: Observation }
interface Run {
  runId: string
  steps: RawStep[]
  caseResults?: RawStep[]
}

export const pairs = summary.pairs
export const seeds = summary.sources.map(source => source.seed)
export const requestModel = summary.config.model
export const strategies: Strategy[] = ['state', 'history']
export const strategyNames = { state: '仅当前局面', history: '加入公开历史' }
export const outcomeNames: Record<string, string> = {
  step_limit: '存活至步数上限', eliminated: '已淘汰', winner: '获胜', execution_failure: '执行失败',
}

const seedFiles = import.meta.glob<{ runs: Run[] }>(
  '../../analysis/experiments/shortgame-history-paired-20261121/seed-*.json',
  { import: 'default' },
)

type Traces = Record<Strategy, RecordedStep[]>
const cachedTraces = new Map<string, Traces>()
export function readCachedTraces(pair: typeof pairs[number]) {
  return cachedTraces.get(pair.runIds.state)
}

export async function loadTraces(pair: typeof pairs[number]): Promise<Traces> {
  const cached = readCachedTraces(pair)
  if (cached) return cached
  const load = seedFiles[`../../analysis/experiments/shortgame-history-paired-20261121/seed-${pair.seed}.json`]
  if (!load) throw new Error('找不到该种子的轨迹文件')
  const { runs } = await load()
  function read(strategy: Strategy) {
    const run = runs.find(item => item.runId === pair.runIds[strategy])
    if (!run) throw new Error('缺少一侧的配对轨迹')
    const failed = run.caseResults?.filter(row => row.outcome === 'ERROR') ?? []
    return [...run.steps, ...failed].sort((a, b) => a.step - b.step).map(row => {
      const jsonStart = row.prompt.lastIndexOf('\n') + 1
      return { ...row, view: JSON.parse(row.prompt.slice(jsonStart)) as Observation }
    })
  }
  const result = { state: read('state'), history: read('history') }
  cachedTraces.set(pair.runIds.state, result)
  return result
}

export function moveLabel(row: RecordedStep) {
  if (row.outcome === 'ERROR') return '动作被拒绝'
  if (!row.action) return '无已提交动作'
  if ('challenge' in row.action) return row.action.challenge ? '质疑' : '不质疑'
  return '出 ' + row.action.play.join('、')
}

export function eventText(event: TableEvent) {
  switch (event.type) {
    case 'round': return `第 ${event.round} 轮开始，目标牌 ${event.target}`
    case 'play': return `${event.seat} 声称打出 ${event.count} 张目标牌`
    case 'challenge': return `${event.seat} ${event.decision ? '质疑上一手' : '放过上一手'}`
    case 'reveal': return `翻开 ${event.cards.join('、')}，${event.valid ? '均为真牌' : '含假牌'}；${event.penalty_player} ${event.shot === 'blank' ? '受罚后存活' : '出局'}`
  }
}
