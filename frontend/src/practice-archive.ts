import type { CardFace, Seat } from './practice-game'

export interface Observation {
  seat: Seat
  phase: 'play' | 'challenge'
  target_card: CardFace
  hand: CardFace[]
  last_play: { player: Seat; count: number } | null
  forced_challenge: boolean
  seats: { id: Seat; alive: boolean; card_count: number }[]
}

type ArchiveEvent =
  | { type: 'challenge'; seat: Seat; decision: boolean }
  | { type: 'reveal'; cards: CardFace[]; valid: boolean }
  | { type: 'round' | 'play' }

interface ArchivedRun {
  config: { seat: Seat; strategy: string }
  steps: { step: number; prompt: string; events?: ArchiveEvent[] }[]
}

const seedFiles = import.meta.glob<{ runs: ArchivedRun[] }>(
  '../../analysis/experiments/shortgame-history-paired-20261121/seed-120[123].json',
  { import: 'default' },
)

export async function readPracticeStep(exercise: { seed: number; seat: Seat; step: number; strategy: string }) {
  const load = seedFiles[`../../analysis/experiments/shortgame-history-paired-20261121/seed-${exercise.seed}.json`]
  if (!load) throw new Error('找不到练习牌谱')
  const { runs } = await load()
  const run = runs.find(({ config }) => config.seat === exercise.seat && config.strategy === exercise.strategy)
  const row = run?.steps.find(item => item.step === exercise.step)
  if (!row) throw new Error('找不到练习步骤')
  const view: Observation = JSON.parse(row.prompt.slice(row.prompt.lastIndexOf('\n') + 1))
  return { view, events: row.events }
}
