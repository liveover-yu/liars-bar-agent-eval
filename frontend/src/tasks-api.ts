export type RunStatus = 'QUEUED' | 'RUNNING' | 'SUCCEEDED' | 'FAILED' | 'CANCELLED'
export type Strategy = 'state' | 'history'
export type RunMode = 'mock' | 'llm'

export interface ShortGameConfig {
  suiteVersion: 'shortgame-v1'
  mode: RunMode
  strategy: Strategy
  seed: number
  seat: string
  stepLimit: number
  maxCalls: number
  maxAttempts: 1
  temperature: 0
}

export interface Run {
  runId: string
  suiteVersion: string
  status: RunStatus
  config: {
    seed: number
    seat?: string
    mode: RunMode
    model: string
    strategy?: Strategy
    stepLimit?: number
    maxCalls: number
  }
  callCount: number
  createdAt: string
  updatedAt: string
  lastError: string | null
}

export interface Report {
  runId: string
  status: RunStatus
  totalCases: number
  completedCases: number
  committedSteps?: number
  callCount: number
  totalTokens: number
  p95LatencyMs: number | null
  unfinishedAttempts: number
  lastError: string | null
}

export interface Submission {
  id: string
  config: ShortGameConfig
}

export class ApiError extends Error {
  constructor(public readonly status: number, message: string) {
    super(message)
  }
}

let sessionKey = ''

export function setSessionKey(value: string) {
  sessionKey = value.trim()
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers)
  headers.set('Accept', 'application/json')
  if (sessionKey) headers.set('X-API-Key', sessionKey)
  let response: Response
  try {
    response = await fetch('/api/runs' + path, {
      ...options, headers, cache: 'no-store', redirect: 'error', signal: AbortSignal.timeout(10000),
    })
  } catch {
    throw new ApiError(0, '控制面暂时无法连接。请确认服务已启动，再重试。')
  }
  if (response.status === 401 || response.status === 403) {
    throw new ApiError(response.status, '请输入有效的控制面访问密钥。')
  }
  if (response.status >= 500) {
    throw new ApiError(response.status, '控制面暂时不可用。请检查服务或代理后重试。')
  }
  let body
  try {
    body = await response.json()
  } catch {
    throw new ApiError(response.status, '未收到控制面的 JSON 响应。请检查 /api 的代理配置。')
  }
  if (!response.ok) throw new ApiError(response.status, body?.message || `请求失败（HTTP ${response.status}）`)
  return body as T
}

export const listRuns = () => request<Run[]>('?limit=20')
export const getReport = (id: string) => request<Report>(`/${encodeURIComponent(id)}/report`)
export const createRun = (submission: Submission) => request<Run>('', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json', 'Idempotency-Key': submission.id },
  body: JSON.stringify(submission.config),
})

const pendingKey = 'shortgame.pending-submission.v1'
let pending: Submission | null = null

export function pendingSubmission(): Submission | null {
  try {
    const saved = JSON.parse(sessionStorage.getItem(pendingKey) || 'null')
    if (typeof saved?.id === 'string' && saved.config?.suiteVersion === 'shortgame-v1') return saved
  } catch { /* Private browsing may disable session storage. */ }
  return pending
}

export function saveSubmission(value: Submission | null) {
  pending = value
  try {
    if (value) sessionStorage.setItem(pendingKey, JSON.stringify(value))
    else sessionStorage.removeItem(pendingKey)
  } catch { /* The in-memory copy still supports retries in this tab. */ }
}
