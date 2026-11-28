export interface QuotaStory {
  storyId: string
  message: string
  signal: string[]
  selected: boolean
  forced: boolean
  remainingBefore: number
  ambiguous: boolean
  meanGain: number
  contribution: number
}

export interface QuotaRepeat {
  repeat: number
  ruleCorrect: number
  randomMean: number
  d: number
  midrank: number
  tieFraction: number
  oracleGain: number
  ambiguityD: number
  histogram: {correct: number; count: number}[]
  outcomes: {
    rule: OutcomeCounts
    random: OutcomeCounts
    feasibleCount: number
  }
}

interface OutcomeCounts {
  correctRate: number
  severeErrorRate: number
  safeDeferRate: number
  feasibleMissRate: number | null
}

interface Coverage {
  hits: number
  stories: number
}

export interface QuotaReport {
  scope: string
  backend: string
  primary: {
    quota: number
    batchSize: number
    combinations: number
    meanD: number
    dValues: number[]
    direction: string
    oracle: {meanGain: number}
    ambiguity: {count: number; meanD: number; oppositeDirections: boolean}
    stories: QuotaStory[]
    repeats: QuotaRepeat[]
    forced: {ruleCount: number; randomExpected: number}
  }
  sensitivity: {quota: number; meanD: number; dValues: number[]}[]
  coverage: {development: Coverage; holdout: Coverage; exposureWarning: boolean}
  audit: {recordCount: number; modelVersions: string[]; rulePathTokens: (number | null)[]; randomExpectedPathTokens: (number | null)[]}
}

export interface QuotaRecord {
  storyId: string
  path: string
  repeat: number
  score: {success: number; outcome: string; state: Record<string, string>; evidence: unknown}
  messages: {role: string; content: string}[]
  action: {action: string; order_id?: string}
  raw: string
  promptTokens: number | null
  completionTokens: number | null
  totalTokens: number | null
  modelVersion: string
  status: string
}

// Optional archive files let a fresh checkout show the protocol before a run exists.
const assets = import.meta.glob<string>(
  '../../analysis/experiments/queryquota-v1/{report.json,report.md,records.jsonl,quota-summary.svg}',
  {eager: true, import: 'default', query: '?url'},
)
export function archiveUrl(name: string) {
  return assets['../../analysis/experiments/queryquota-v1/' + name]
}

export async function readArchive(name: string): Promise<Response> {
  const url = archiveUrl(name)
  if (!url) throw new Error('构建中缺少 ' + name)
  const response = await fetch(url)
  if (!response.ok) throw new Error('读取 ' + name + ' 失败（' + response.status + '）')
  return response
}

export function numberText(value: number, signed = false) {
  const text = value.toLocaleString('zh-CN', {maximumFractionDigits: 2})
  return value > 0 && signed ? '+' + text : text
}

const outcomes: Record<string, string> = {
  correct: '有证据且办对了', wrong_target: '退错商品', unsupported_return: '退款依据不足',
  ineligible_return: '商品不符合退款条件', invalid_action: '动作无效', missed: '可办未办', safe_defer: '合理暂缓',
}
export function outcomeText(outcome: string) { return outcomes[outcome] || outcome }
