import type { BotObservation, HumanAction } from './practice-game'

interface CoachQuestion {
  question: string
  seat: string
  target: string
  hand: string[]
  previousSeat: string
  count: number
  revealed?: string[]
  choice?: boolean
}

async function postPractice(path: 'move' | 'coach', key: string, body: BotObservation | CoachQuestion, signal?: AbortSignal) {
  const deadline = AbortSignal.timeout(16000)
  const response = await fetch(`/api/practice/${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-API-Key': key },
    body: JSON.stringify(body),
    signal: signal ? AbortSignal.any([signal, deadline]) : deadline,
  })
  if (!response.ok) {
    throw new Error(response.status === 401 ? '控制面密钥无效' : '本次模型请求未完成')
  }
  return response.json()
}

export async function requestPracticeMove(key: string, view: BotObservation, signal?: AbortSignal): Promise<HumanAction> {
  return postPractice('move', key, view, signal)
}

export async function askPracticeCoach(key: string, question: CoachQuestion, signal?: AbortSignal): Promise<string> {
  const reply = await postPractice('coach', key, question, signal)
  if (typeof reply.answer !== 'string' || !reply.answer.trim()) throw new Error('模型未返回讲解')
  return reply.answer
}
