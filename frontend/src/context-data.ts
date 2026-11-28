export interface Variant { id: string; title: string; materials: string[] }
export interface Case { id: string; question: string; expected: string; accepted?: string[]; materials: Record<string,string> }
export interface Suite {
  schemaVersion: number; id: string; title: string; instructions: string; choices: string[]
  grading?: 'exact' | 'oneOf'; variants: Variant[]; cases: Case[]
}
export interface UsageMetric { knownRecords: number; unknownRecords: number; meanPerPlanned: number | null }
export interface VariantResult {
  id: string; title: string; planned: number; recorded: number; valid: number; invalid: number
  errors: number; missing: number; correct: number; accuracy: number
  usage: { input: UsageMetric; output: UsageMetric; total: UsageMetric }
}
export interface Change { caseId: string; repeat: number; fromAnswer: string | null; toAnswer: string | null; direction: string }
export interface Comparison {
  from: string; to: string; wrongToRight: number; rightToWrong: number; unscored: number
  accuracyDeltaPp: number; totalTokensChangePct: number | null; changes: Change[]
}
export interface Report {
  schemaVersion: number; title: string; suiteId: string; mode: string; model: string; repeats: number
  variants: VariantResult[]; comparisons: Comparison[]
}
export interface Trial {
  caseId: string; variantId: string; repeat: number; prompt: string; raw: string | null; status: string
  expected: string; accepted?: string[]; answer: string | null; correct: boolean; promptTokens: number | null; totalTokens: number | null
}

const isMap = (v: unknown): v is Record<string,unknown> => v !== null && typeof v === 'object' && !Array.isArray(v)
const nonempty = (v: unknown): v is string => typeof v === 'string' && !!v.trim()
const validId = (v: unknown): v is string => typeof v === 'string' && /^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$/.test(v)
const strings = (v: unknown): v is string[] => Array.isArray(v) && v.every(nonempty)
const unique = (v: string[]) => new Set(v).size === v.length

export function readSuite(value: unknown): Suite {
  if (!isMap(value) || value.schemaVersion !== 1 || !validId(value.id) || !nonempty(value.title) ||
      !nonempty(value.instructions) || !strings(value.choices) || !value.choices.length || !unique(value.choices))
    throw new Error('请使用题库 JSON 模板，填写题库名称、说明和不同的答案选项。')
  if (!Array.isArray(value.variants) || !value.variants.length) throw new Error('至少需要一个资料版本。')
  if (value.grading !== undefined && value.grading !== 'exact' && value.grading !== 'oneOf')
    throw new Error('不支持这个判分规则。')
  const versions = value.variants.map((v: unknown) => {
    if (!isMap(v) || !validId(v.id) || !nonempty(v.title) || !strings(v.materials) || !unique(v.materials) ||
        v.materials.some(k=>!validId(k) || ['id','question','expected','accepted'].includes(k)))
      throw new Error('每个资料版本都需要唯一编号、名称和资料键列表。')
    return {id:v.id,title:v.title,materials:v.materials}
  })
  if (!unique(versions.map(v => v.id))) throw new Error('资料版本编号重复。')
  if (!Array.isArray(value.cases) || !value.cases.length) throw new Error('题库至少需要一道题。')
  const choices = value.choices
  const cases = value.cases.map((c:unknown) => {
    if (!isMap(c) || !validId(c.id) || !nonempty(c.question) || !choices.includes(String(c.expected)) ||
        typeof c.expected !== 'string' || !isMap(c.materials)) throw new Error('案例需要题号、题面、资料和选项中的标准答案。')
    const materials = c.materials
    if (!Object.keys(materials).every(validId) || !Object.values(materials).every(nonempty) || versions.some(v => v.materials.some(key => !Object.hasOwn(materials,key))))
      throw new Error('案例 '+c.id+' 缺少某个版本引用的资料，或资料不是文本。')
    if (value.grading === 'oneOf' && (!strings(c.accepted) || !unique(c.accepted) || !c.accepted.includes(c.expected) || !c.accepted.every(v=>choices.includes(v))))
      throw new Error('多答案题 '+c.id+' 的 accepted 列必须包含标准答案，且各项属于选项列表。')
    if (value.grading !== 'oneOf' && c.accepted !== undefined) throw new Error('多答案题库请设置 grading 为 oneOf。')
    return {...c, id:c.id, question:c.question, expected:c.expected, materials:materials as Record<string,string>} as Case
  })
  if (!unique(cases.map(c => c.id))) throw new Error('案例题号重复。')
  return {...value, variants:versions, cases} as Suite
}

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch('/context-api/'+path, init)
  if (!response.headers.get('content-type')?.includes('application/json'))
    throw new Error('未连接本地评测服务。请从仓库根目录运行 python scripts/context_workbench.py，然后打开 http://127.0.0.1:8091/。')
  const data = await response.json()
  if (!response.ok) throw new Error(typeof data.error === 'string' ? data.error : '评测服务返回 HTTP '+response.status)
  return data as T
}
export const options = () => api<{llm: boolean; model?: string; maxCalls?:number}>('options')
export const createRun = (suite: Suite, variants: string[], repeats: number, mode: string) =>
  api<{id:string}>('runs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({suite,variants,repeats,mode})})
export const runStatus = (id: string) => api<{state:string; completed:number; planned:number; error?:string}>('runs/'+encodeURIComponent(id))
export const runResults = (id: string) => api<{report:Report; records: Trial[]; suite:Suite}>('runs/'+encodeURIComponent(id)+'/results')

export function csvTemplate(suite: Suite) {
  const keys = [...new Set(suite.variants.flatMap(v => v.materials))]
  const multi = suite.grading === 'oneOf'
  const data = [['id','question','expected',...keys,...(multi?['accepted']:[])], ...suite.cases.map(c => [c.id,c.question,c.expected,...keys.map(k => c.materials[k]),...(multi?[JSON.stringify(c.accepted)]:[])])]
  return '\uFEFF'+data.map(row => row.map(v => '"'+v.replaceAll('"','""')+'"').join(',')).join('\r\n')
}
export function download(filename: string, data: string, type: string) {
  const url = URL.createObjectURL(new Blob([data],{type}))
  const a = document.createElement('a')
  a.href=url
  a.download=filename
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 1500)
}
export function importCsv(suite: Suite, text: string): Suite {
  // Quoted cells may contain commas, CRLF and doubled quote marks.
  const input = text.replace(/^\uFEFF/, '')
  const rows: string[][] = []
  let row: string[] = [], cell = '', quoted = false, closed = false
  for (let i = 0; i < input.length; i++) {
    const ch = input[i]
    if (quoted) {
      if (ch !== '"') cell += ch
      else if (input[i+1] === '"') { cell += '"'; i++ }
      else { quoted=false; closed=true }
    } else if (ch === ',' || ch === '\n' || ch === '\r') {
      row.push(cell); cell=''; closed=false
      if (ch !== ',') {
        if (ch === '\r' && input[i+1] === '\n') i++
        rows.push(row); row=[]
      }
    } else if (ch === '"' && !cell && !closed) quoted=true
    else if (closed || ch === '"') throw new Error('CSV 引号格式有误，请使用 UTF-8 CSV 模板。')
    else cell += ch
  }
  if (quoted) throw new Error('CSV 中有未闭合的引号。')
  if (row.length || cell || closed) rows.push([...row,cell])
  const columns = rows.shift() ?? []
  const keys = [...new Set(suite.variants.flatMap(v => v.materials))]
  const required = ['id','question','expected',...keys,...(suite.grading==='oneOf'?['accepted']:[])]
  if (!unique(columns) || !required.every(k => columns.includes(k)) || columns.some(k => !required.includes(k)))
    throw new Error('CSV 列应与当前题库模板一致：'+required.join(', '))
  const cases = rows.filter(r => r.length>1 || r[0].trim()).map(r => {
    if (r.length !== columns.length) throw new Error('CSV 某一行的列数不匹配，请检查引号和逗号。')
    const values = Object.fromEntries(columns.map((k,i) => [k,r[i]]))
    return {id:values.id,question:values.question,expected:values.expected,materials:Object.fromEntries(keys.map(k => [k,values[k]])),
      ...(suite.grading==='oneOf'?{accepted:JSON.parse(values.accepted)}:{})}
  })
  return readSuite({...suite,cases})
}
