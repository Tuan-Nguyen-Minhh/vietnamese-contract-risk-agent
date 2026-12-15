import { http, HttpResponse } from 'msw'
import type { AgentEvent, RoleCode, RunRequest } from '../lib/events'
import { ROLE_LABELS } from '../lib/events'
import {
  appendRunEvent,
  createSession,
  deleteSession,
  getConfig,
  getResetsAt,
  getRunEvents,
  getSession,
  listSessions,
  renameSession,
  SAMPLES,
  sampleLabel,
  startRun,
} from './db'
import { getArticle } from './laws'

/** 400ms trong trình duyệt, 0ms trong test (`MOCK_DELAY_MS`). */
export const MOCK_DELAY_MS = readBaseDelayMs()

function readBaseDelayMs(): number {
  const env = (import.meta.env ?? undefined) as
    | { VITE_MOCK_DELAY_MS?: string; MOCK_DELAY_MS?: string; MODE?: string }
    | undefined
  const raw = env?.MOCK_DELAY_MS ?? env?.VITE_MOCK_DELAY_MS
  if (raw !== undefined && raw !== '') {
    const n = Number(raw)
    if (Number.isFinite(n)) return n
  }
  return env?.MODE === 'test' ? 0 : 400
}

/** Cho phép test chỉnh `globalThis.MOCK_DELAY_MS` hoặc env `VITE_MOCK_DELAY_MS`. */
export function getMockDelayMs(): number {
  const override = (globalThis as { MOCK_DELAY_MS?: unknown }).MOCK_DELAY_MS
  if (typeof override === 'number' && Number.isFinite(override)) return override
  return MOCK_DELAY_MS
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

function jsonError(
  status: number,
  code: string,
  message: string,
  extra: Record<string, unknown> = {},
): Response {
  return HttpResponse.json({ error: { code, message, ...extra } }, { status })
}

function guardClient(request: Request): Response | null {
  if (!clientIdOf(request)) {
    return jsonError(400, 'invalid_client_id', 'Thiếu mã định danh ẩn danh.')
  }
  return null
}

function clientIdOf(request: Request): string | null {
  return request.headers.get('X-Client-Id')?.trim() || null
}

function isRoleCode(value: string): value is RoleCode {
  return Object.prototype.hasOwnProperty.call(ROLE_LABELS, value)
}

function isRunRequest(value: unknown): value is RunRequest {
  if (typeof value !== 'object' || value === null) return false
  const record = value as Record<string, unknown>

  if (record.kind === 'initial') return true
  if (record.kind === 'followup') {
    return typeof record.text === 'string' && record.text.trim() !== ''
  }
  if (record.kind === 'rerun') {
    if (record.role !== undefined) {
      if (typeof record.role !== 'string' || !isRoleCode(record.role)) return false
    }
    if (record.edits !== undefined) {
      if (!Array.isArray(record.edits)) return false
      for (const edit of record.edits) {
        if (typeof edit !== 'object' || edit === null) return false
        const item = edit as Record<string, unknown>
        if (typeof item.assumption_id !== 'string' || typeof item.value !== 'string') {
          return false
        }
      }
    }
    return true
  }
  return false
}

function formString(form: FormData, key: string): string | null {
  const value = form.get(key)
  return typeof value === 'string' ? value.normalize('NFC') : null
}

function formFile(form: FormData, key: string): { name: string; size: number } | null {
  const value = form.get(key)
  if (value === null || typeof value === 'string') return null
  return value
}

function formatEvent(event: AgentEvent): string {
  return `event: ${event.event}\nid: ${event.seq}\ndata: ${JSON.stringify(event)}\n\n`
}

function sseResponse(
  events: AgentEvent[],
  onEvent?: (event: AgentEvent) => void,
  delayMs = getMockDelayMs(),
): Response {
  const encoder = new TextEncoder()
  const body = new ReadableStream<Uint8Array>({
    async start(controller) {
      try {
        for (const event of events) {
          if (delayMs > 0) await sleep(delayMs)
          onEvent?.(event)
          controller.enqueue(encoder.encode(formatEvent(event)))
        }
        controller.close()
      } catch {
        // Client đóng kết nối giữa chừng: dừng stream, giữ sự kiện đã phát.
        try {
          controller.close()
        } catch {
          // Stream đã đóng.
        }
      }
    },
  })

  return new Response(body, {
    status: 200,
    headers: {
      'Content-Type': 'text/event-stream',
      'Cache-Control': 'no-cache',
      'X-Accel-Buffering': 'no',
    },
  })
}

export const handlers = [
  // Backend thật kèm trạng thái kho luật (plan kho luật Task 10); mock chạy kho giả.
  http.get('*/api/health', () => HttpResponse.json({ status: 'ok', laws: 'fixture' })),

  http.get('*/api/config', ({ request }) => {
    const denied = guardClient(request)
    if (denied) return denied
    return HttpResponse.json(getConfig())
  }),

  http.get('*/api/samples', ({ request }) => {
    const denied = guardClient(request)
    if (denied) return denied
    return HttpResponse.json(SAMPLES)
  }),

  http.get('*/api/laws/article', ({ request }) => {
    // Không cần X-Client-Id vì luật là dữ liệu công khai (spec backend mục 7).
    const url = new URL(request.url)
    const law = url.searchParams.get('law')?.trim()
    const article = url.searchParams.get('article')?.trim()
    if (!law || !article) {
      return jsonError(400, 'invalid_query', 'Thiếu số hiệu văn bản hoặc số điều.')
    }

    const found = getArticle(law, article)
    if (!found) {
      return jsonError(404, 'article_not_found', 'Không tìm thấy điều luật có hiệu lực.')
    }
    return HttpResponse.json(found)
  }),

  http.get('*/api/sessions', ({ request }) => {
    const denied = guardClient(request)
    if (denied) return denied
    return HttpResponse.json(listSessions(clientIdOf(request)))
  }),

  http.post('*/api/sessions', async ({ request }) => {
    const denied = guardClient(request)
    if (denied) return denied

    let form: FormData
    try {
      form = await request.formData()
    } catch {
      return jsonError(400, 'invalid_source', 'Cần gửi hợp đồng mẫu hoặc file.')
    }

    // Chỉ nhận `file` hoặc `sample_id`; không nhận `text` hay `consent` (spec backend mục 7.2, quyết định 2026-12-04).
    const sampleId = formString(form, 'sample_id')?.trim() || null
    const file = formFile(form, 'file')
    const sourceCount = (sampleId ? 1 : 0) + (file ? 1 : 0)
    if (sourceCount !== 1) {
      return jsonError(400, 'invalid_source', 'Chỉ được gửi một nguồn hợp đồng: hợp đồng mẫu hoặc file.')
    }

    const roleValue = formString(form, 'role')?.trim() || 'auto'
    if (!isRoleCode(roleValue)) {
      return jsonError(400, 'invalid_role', 'Vai trò không hợp lệ.')
    }

    let title: string
    let sourceName: string

    if (sampleId) {
      const label = sampleLabel(sampleId)
      if (!label) {
        return jsonError(404, 'sample_not_found', 'Không tìm thấy hợp đồng mẫu.')
      }
      title = label
      sourceName = label
    } else if (file) {
      title = file.name.replace(/\.[^.]+$/, '') || 'Hợp đồng tải lên'
      sourceName = file.name
    } else {
      // Đã kiểm `sourceCount === 1`, nhánh này không tới được.
      return jsonError(400, 'invalid_source', 'Chỉ được gửi một nguồn hợp đồng: hợp đồng mẫu hoặc file.')
    }

    // Kịch bản demo Task 11 (đổi ở Task 11, trước đó dựa vào văn bản dán):
    // tên file chứa `het-luot` → 429; tên file chứa `loi` → chạy `sales-error`.
    const isUpload = file !== null
    if (isUpload && file.name.normalize('NFC').toLowerCase().includes('het-luot')) {
      return jsonError(429, 'quota_exhausted', 'Demo đã hết lượt hôm nay', {
        resets_at: getResetsAt(),
      })
    }

    const config = getConfig()
    if (isUpload && !config.upload_enabled) {
      return jsonError(403, 'upload_disabled', 'Bản demo hiện chỉ chạy hợp đồng mẫu.')
    }
    if (isUpload && file.size > config.upload_max_bytes) {
      return jsonError(413, 'too_large', 'File lớn hơn giới hạn của bản demo.')
    }

    const { id } = createSession({
      role: roleValue,
      title,
      sourceName,
      sampleId: sampleId ?? undefined,
      clientId: clientIdOf(request),
    })
    return HttpResponse.json({ session_id: id }, { status: 201 })
  }),

  http.get('*/api/sessions/:id', ({ request, params }) => {
    const denied = guardClient(request)
    if (denied) return denied
    const detail = getSession(String(params.id), clientIdOf(request))
    if (!detail) return jsonError(404, 'not_found', 'Không tìm thấy phiên rà soát.')
    return HttpResponse.json(detail)
  }),

  http.patch('*/api/sessions/:id', async ({ request, params }) => {
    const denied = guardClient(request)
    if (denied) return denied

    const body: unknown = await request.json().catch(() => null)
    if (typeof body !== 'object' || body === null) {
      return jsonError(400, 'invalid_title', 'Tên phiên rà soát không hợp lệ.')
    }
    const title = (body as Record<string, unknown>).title
    if (typeof title !== 'string' || title.trim().length < 1 || title.trim().length > 120) {
      return jsonError(400, 'invalid_title', 'Tên phiên rà soát phải dài 1–120 ký tự.')
    }
    if (!renameSession(String(params.id), title.trim(), clientIdOf(request))) {
      return jsonError(404, 'not_found', 'Không tìm thấy phiên rà soát.')
    }
    return new HttpResponse(null, { status: 204 })
  }),

  http.delete('*/api/sessions/:id', ({ request, params }) => {
    const denied = guardClient(request)
    if (denied) return denied
    if (!deleteSession(String(params.id), clientIdOf(request))) {
      return jsonError(404, 'not_found', 'Không tìm thấy phiên rà soát.')
    }
    return new HttpResponse(null, { status: 204 })
  }),

  http.post('*/api/sessions/:id/runs', async ({ request, params }) => {
    const denied = guardClient(request)
    if (denied) return denied

    const sessionId = String(params.id)
    const clientId = clientIdOf(request)
    if (!getSession(sessionId, clientId)) {
      return jsonError(404, 'not_found', 'Không tìm thấy phiên rà soát.')
    }

    const body: unknown = await request.json().catch(() => null)
    if (!isRunRequest(body)) {
      return jsonError(400, 'invalid_run_request', 'Yêu cầu chạy không hợp lệ.')
    }

    // Mock trả hết lượt khi văn bản gửi kèm chứa "hết lượt" (để demo).
    if (body.kind === 'followup' && body.text.normalize('NFC').toLowerCase().includes('hết lượt')) {
      return jsonError(429, 'quota_exhausted', 'Demo đã hết lượt hôm nay', {
        resets_at: getResetsAt(),
      })
    }

    const started = startRun(sessionId, body, clientId)
    if (!started) {
      return jsonError(404, 'not_found', 'Không tìm thấy phiên rà soát.')
    }

    return sseResponse(started.events, (event) => {
      appendRunEvent(sessionId, started.runId, event)
    })
  }),

  http.get('*/api/sessions/:id/runs/:runId/events', ({ request, params }) => {
    const denied = guardClient(request)
    if (denied) return denied

    const url = new URL(request.url)
    const rawAfterSeq = url.searchParams.get('after_seq') ?? '0'
    const afterSeq = Number(rawAfterSeq)
    if (!Number.isInteger(afterSeq) || afterSeq < 0) {
      return jsonError(400, 'invalid_after_seq', 'after_seq phải là số nguyên không âm.')
    }

    const events = getRunEvents(String(params.id), String(params.runId), afterSeq, clientIdOf(request))
    if (!events) {
      return jsonError(404, 'not_found', 'Không tìm thấy lượt chạy.')
    }
    return sseResponse(events, undefined, 0)
  }),
]


