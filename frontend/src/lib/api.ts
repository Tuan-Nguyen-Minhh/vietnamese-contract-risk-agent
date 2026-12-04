/**
 * API client — mọi gọi server `/api/*` đi qua đây (CLAUDE.md mục 9).
 *
 * - Không dùng cookie; gửi `X-Client-Id` (UUIDv4 sinh một lần, lưu
 *   `localStorage["client_id"]`) ở mọi request trừ `/api/health`
 *   và `/api/laws/article` (luật là dữ liệu công khai, spec backend mục 7/13).
 * - Gốc API `import.meta.env.VITE_API_BASE`, mặc định chuỗi rỗng (cùng origin).
 * - Mọi lỗi HTTP ném `ApiError`, đọc từ body `{ error: { code, message, resets_at? } }`.
 * - Không ghi log nội dung hợp đồng (CLAUDE.md mục 7).
 */
import type {
  AppConfig,
  LawArticle,
  RoleCode,
  RunRequest,
  SessionDetail,
  SessionSummary,
} from './events'

const API_BASE = ((import.meta.env.VITE_API_BASE as string | undefined) ?? '').replace(/\/$/, '')

const CLIENT_ID_KEY = 'client_id'

/** Lỗi HTTP/API; `resetsAt` cho `429 quota_exhausted`. */
export class ApiError extends Error {
  status: number
  code: string
  resetsAt?: string

  constructor(status: number, code: string, message: string, resetsAt?: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    if (resetsAt !== undefined) this.resetsAt = resetsAt
  }
}

// ---------------------------------------------------------------------------
// Danh tính ẩn danh
// ---------------------------------------------------------------------------

/** Fallback khi `localStorage` không dùng được. */
let memoryClientId: string | null = null

function randomUUID(): string {
  const c = globalThis.crypto as Crypto | undefined
  if (c && typeof c.randomUUID === 'function') return c.randomUUID()
  // client_id là thứ duy nhất ngăn người khác xem session, nên phải lấy từ CSPRNG.
  // `getRandomValues` có cả khi trang không chạy trên HTTPS (randomUUID thì không).
  if (!c || typeof c.getRandomValues !== 'function') {
    throw new Error('Trình duyệt không hỗ trợ sinh số ngẫu nhiên an toàn.')
  }
  const b = c.getRandomValues(new Uint8Array(16))
  b[6] = (b[6] & 0x0f) | 0x40
  b[8] = (b[8] & 0x3f) | 0x80
  const h = Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('')
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`
}

/** id ẩn danh: sinh `crypto.randomUUID()` lần đầu, lưu `localStorage["client_id"]`. */
export function getClientId(): string {
  try {
    const existing = localStorage.getItem(CLIENT_ID_KEY)
    if (existing) return existing
    const id = randomUUID()
    localStorage.setItem(CLIENT_ID_KEY, id)
    return id
  } catch {
    if (memoryClientId === null) memoryClientId = randomUUID()
    return memoryClientId
  }
}

// ---------------------------------------------------------------------------
// fetch core
// ---------------------------------------------------------------------------

type RequestOptions = {
  /** body JSON; `Content-Type: application/json`. */
  json?: unknown
  /** body sẵn (FormData...). */
  body?: BodyInit
  signal?: AbortSignal
  headers?: Record<string, string>
  /** gửi `X-Client-Id`; mặc định true; `/api/health`, `/api/laws/article` = false. */
  client?: boolean
}

function isAbortError(err: unknown): boolean {
  return err instanceof Error && err.name === 'AbortError'
}

async function apiFetch(method: string, path: string, opts: RequestOptions = {}): Promise<Response> {
  const headers: Record<string, string> = { ...opts.headers }
  if (opts.client !== false) headers['X-Client-Id'] = getClientId()

  let body: BodyInit | undefined
  if (opts.body !== undefined) {
    body = opts.body
  } else if (opts.json !== undefined) {
    body = JSON.stringify(opts.json)
    headers['Content-Type'] = 'application/json'
  }

  try {
    return await fetch(`${API_BASE}${path}`, {
      method,
      headers,
      body,
      signal: opts.signal,
    })
  } catch (err) {
    // Abort: ném nguyên; lỗi mạng khác bọc thành ApiError.
    if (isAbortError(err) || opts.signal?.aborted) throw err
    throw new ApiError(0, 'network_error', 'Không kết nối được máy chủ.')
  }
}

async function toApiError(res: Response): Promise<ApiError> {
  let code = `http_${res.status}`
  let message = `Lỗi máy chủ (${res.status}).`
  let resetsAt: string | undefined
  try {
    const body: unknown = await res.json()
    if (body !== null && typeof body === 'object' && 'error' in body) {
      const err = (body as { error?: unknown }).error
      if (err !== null && typeof err === 'object') {
        const rec = err as Record<string, unknown>
        if (typeof rec.code === 'string') code = rec.code
        if (typeof rec.message === 'string') message = rec.message
        if (typeof rec.resets_at === 'string') resetsAt = rec.resets_at
      }
    }
  } catch {
    // body không phải JSON.
  }
  return new ApiError(res.status, code, message, resetsAt)
}

async function requestJson<T>(method: string, path: string, opts: RequestOptions = {}): Promise<T> {
  const res = await apiFetch(method, path, opts)
  if (!res.ok) throw await toApiError(res)
  if (res.status === 204) return undefined as T
  const text = await res.text()
  if (text === '') return undefined as T
  return JSON.parse(text) as T
}

function sessionPath(id: string): string {
  return `/api/sessions/${encodeURIComponent(id)}`
}

// ---------------------------------------------------------------------------
// API
// ---------------------------------------------------------------------------

export type CreateSessionInput = {
  file?: File
  text?: string
  sampleId?: string
  role: RoleCode
  /** đồng ý gửi nội dung tới LLM bên thứ ba (spec backend mục 13); gửi `consent: "true"`. */
  consent?: boolean
}

export type Sample = { id: string; label: string }

export const api = {
  /** GET /api/sessions */
  listSessions(): Promise<SessionSummary[]> {
    return requestJson<SessionSummary[]>('GET', '/api/sessions')
  },

  /** POST /api/sessions (multipart `file` | `text` | `sample_id`, `role`, `consent`). */
  createSession(input: CreateSessionInput): Promise<{ session_id: string }> {
    const form = new FormData()
    if (input.file !== undefined) form.append('file', input.file)
    if (input.text !== undefined) form.append('text', input.text.normalize('NFC'))
    if (input.sampleId !== undefined) form.append('sample_id', input.sampleId)
    form.append('role', input.role)
    if (input.consent !== undefined) form.append('consent', input.consent ? 'true' : 'false')
    return requestJson<{ session_id: string }>('POST', '/api/sessions', { body: form })
  },

  /** GET /api/sessions/:id */
  getSession(id: string): Promise<SessionDetail> {
    return requestJson<SessionDetail>('GET', sessionPath(id))
  },

  /** PATCH /api/sessions/:id { title } */
  renameSession(id: string, title: string): Promise<void> {
    return requestJson<void>('PATCH', sessionPath(id), { json: { title } })
  },

  /** DELETE /api/sessions/:id */
  deleteSession(id: string): Promise<void> {
    return requestJson<void>('DELETE', sessionPath(id))
  },

  /** POST /api/sessions/:id/runs → text/event-stream. */
  async startRun(
    id: string,
    req: RunRequest,
    signal?: AbortSignal,
  ): Promise<ReadableStream<Uint8Array>> {
    const res = await apiFetch('POST', `${sessionPath(id)}/runs`, { json: req, signal })
    if (!res.ok) throw await toApiError(res)
    if (res.body === null) throw new ApiError(res.status, 'empty_stream', 'Luồng sự kiện rỗng.')
    return res.body
  },

  /** GET /api/sessions/:id/runs/:runId/events?after_seq=N → phát lại sự kiện `seq > N`. */
  async resumeRun(
    id: string,
    runId: string,
    afterSeq: number,
    signal?: AbortSignal,
  ): Promise<ReadableStream<Uint8Array>> {
    const path = `${sessionPath(id)}/runs/${encodeURIComponent(runId)}/events?after_seq=${encodeURIComponent(String(afterSeq))}`
    const res = await apiFetch('GET', path, { signal })
    if (!res.ok) throw await toApiError(res)
    if (res.body === null) throw new ApiError(res.status, 'empty_stream', 'Luồng sự kiện rỗng.')
    return res.body
  },

  /** GET /api/laws/article?law=&article=&date= — không cần X-Client-Id. */
  getArticle(law: string, article: string, date?: string): Promise<LawArticle> {
    const params = new URLSearchParams({ law, article })
    if (date !== undefined && date !== '') params.set('date', date)
    return requestJson<LawArticle>('GET', `/api/laws/article?${params.toString()}`, { client: false })
  },

  /** GET /api/samples */
  listSamples(): Promise<Sample[]> {
    return requestJson<Sample[]>('GET', '/api/samples')
  },

  /** GET /api/health — không cần X-Client-Id. */
  async health(signal?: AbortSignal): Promise<void> {
    const res = await apiFetch('GET', '/api/health', { signal, client: false })
    if (!res.ok) throw await toApiError(res)
  },

  /** GET /api/config */
  getConfig(): Promise<AppConfig> {
    return requestJson<AppConfig>('GET', '/api/config')
  },
}
