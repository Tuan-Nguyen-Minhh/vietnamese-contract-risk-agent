// @vitest-environment node
// Node env: FormData/File/Blob native + fetch undici; jsdom File gây RequestContentLengthMismatch với MSW khi upload file.
import { describe, expect, it } from 'vitest'
import type { AgentEvent, SessionSummary } from '../lib/events'
import { initialRunState, reduceRun, type RunState } from '../features/chat/run-reducer'
import { readSSE } from '../lib/sse'
import { server } from './node'

void server

const BASE = 'http://localhost'
const CLIENT = 'test-client-id'
const CLIENT_HEADERS = { 'X-Client-Id': CLIENT }

/** Đọc stream SSE bằng `readSSE` và gộp bằng `reduceRun` (Task 2 + Task 3). */
async function reduceStream(res: Response): Promise<RunState | null> {
  expect(res.body).not.toBeNull()
  let state: RunState | null = initialRunState()
  for await (const ev of readSSE(res.body as ReadableStream<Uint8Array>)) {
    state = reduceRun(state, ev)
  }
  return state
}

async function createSampleSession(sampleId = 'sales'): Promise<string> {
  const form = new FormData()
  form.set('sample_id', sampleId)
  form.set('role', 'auto')
  const res = await fetch(`${BASE}/api/sessions`, {
    method: 'POST',
    body: form,
    headers: CLIENT_HEADERS,
  })
  expect(res.ok).toBe(true)
  const body = (await res.json()) as { session_id: string }
  expect(typeof body.session_id).toBe('string')
  return body.session_id
}

async function startInitialRun(sessionId: string): Promise<Response> {
  return fetch(`${BASE}/api/sessions/${sessionId}/runs`, {
    method: 'POST',
    headers: { ...CLIENT_HEADERS, 'Content-Type': 'application/json' },
    body: JSON.stringify({ kind: 'initial' }),
  })
}

describe('mock API', () => {
  it('POST /api/sessions với sample_id sales + kind initial: done, 2 illegal, 3 unfavorable, version 1', async () => {
    const sessionId = await createSampleSession('sales')

    const runRes = await startInitialRun(sessionId)
    expect(runRes.ok).toBe(true)
    expect(runRes.headers.get('content-type') ?? '').toContain('text/event-stream')

    const state = await reduceStream(runRes)
    expect(state?.status).toBe('done')
    expect(state?.findings.filter((f) => f.category === 'illegal')).toHaveLength(2)
    expect(state?.findings.filter((f) => f.category === 'unfavorable')).toHaveLength(3)
    expect(state?.version).toBe(1)

    // Một lỗi thứ 6 bị finding_retracted ở B5 không còn trong kết quả.
    const retracted = state?.findings.find((f) => f.id === 'f6')
    expect(retracted).toBeUndefined()
  })

  it('sau khi chạy, GET /api/sessions có session mới với counts {illegal:2, unfavorable:3} và title từ metadata.title', async () => {
    const sessionId = await createSampleSession('sales')
    const runRes = await startInitialRun(sessionId)
    await reduceStream(runRes)

    const listRes = await fetch(`${BASE}/api/sessions`, { headers: CLIENT_HEADERS })
    expect(listRes.ok).toBe(true)
    const list = (await listRes.json()) as SessionSummary[]
    const created = list.find((s) => s.id === sessionId)
    expect(created).toBeDefined()
    expect(created?.counts).toEqual({ illegal: 2, unfavorable: 3 })
    expect(created?.title).toBe('Hợp đồng mua bán thiết bị số 12/2026/HĐMB')
    expect(created?.status).toBe('done')
  })

  it('dòng SSE đúng dạng event/id/data, data là đúng một object AgentEvent', async () => {
    const sessionId = await createSampleSession('sales')
    const runRes = await startInitialRun(sessionId)
    const raw = await runRes.text()

    const blocks = raw.split('\n\n').filter((b) => b.trim() !== '')
    expect(blocks.length).toBeGreaterThan(0)
    for (const block of blocks) {
      const lines = block.split('\n')
      const eventLine = lines.find((l) => l.startsWith('event: '))
      const idLine = lines.find((l) => l.startsWith('id: '))
      const dataLine = lines.find((l) => l.startsWith('data: '))
      expect(eventLine).toBeDefined()
      expect(idLine).toBeDefined()
      expect(dataLine).toBeDefined()
      const ev = JSON.parse((dataLine as string).slice('data: '.length)) as AgentEvent
      expect(ev.event).toBe((eventLine as string).slice('event: '.length))
      expect(String(ev.seq)).toBe((idLine as string).slice('id: '.length))
      expect(typeof ev.run_id).toBe('string')
      expect(typeof ev.seq).toBe('number')
      expect(ev.data).toBeDefined()
    }
  })

  it('thiếu header X-Client-Id trả 400 invalid_client_id (trừ /api/health)', async () => {
    const res = await fetch(`${BASE}/api/sessions`)
    expect(res.status).toBe(400)
    const body = (await res.json()) as { error: { code: string; message: string } }
    expect(body.error.code).toBe('invalid_client_id')

    const form = new FormData()
    form.set('sample_id', 'sales')
    const postRes = await fetch(`${BASE}/api/sessions`, { method: 'POST', body: form })
    expect(postRes.status).toBe(400)

    const health = await fetch(`${BASE}/api/health`)
    expect(health.ok).toBe(true)
  })

  it('POST /api/sessions với file tên het-luot.pdf trả 429 quota_exhausted', async () => {
    const form = new FormData()
    form.set('file', new File(['x'], 'het-luot.pdf'))
    const res = await fetch(`${BASE}/api/sessions`, {
      method: 'POST',
      body: form,
      headers: CLIENT_HEADERS,
    })
    expect(res.status).toBe(429)
    const body = (await res.json()) as { error: { code: string; message: string; resets_at?: string } }
    expect(body.error.code).toBe('quota_exhausted')
    expect(body.error.message).toBe('Demo đã hết lượt hôm nay')
    expect(typeof body.error.resets_at).toBe('string')
  })

  it('POST /api/sessions không nhận trường text hay consent (chỉ nhận file hoặc sample_id)', async () => {
    const form = new FormData()
    form.set('text', 'nội dung hợp đồng dán trực tiếp')
    form.set('consent', 'true')
    const res = await fetch(`${BASE}/api/sessions`, {
      method: 'POST',
      body: form,
      headers: CLIENT_HEADERS,
    })
    expect(res.status).toBe(400)
    const body = (await res.json()) as { error: { code: string } }
    expect(body.error.code).toBe('invalid_source')
  })

  it('DELETE xong thì GET /api/sessions/:id trả 404', async () => {
    const sessionId = await createSampleSession('sales')
    const runRes = await startInitialRun(sessionId)
    await reduceStream(runRes)

    const delRes = await fetch(`${BASE}/api/sessions/${sessionId}`, {
      method: 'DELETE',
      headers: CLIENT_HEADERS,
    })
    expect(delRes.ok).toBe(true)

    const getRes = await fetch(`${BASE}/api/sessions/${sessionId}`, { headers: CLIENT_HEADERS })
    expect(getRes.status).toBe(404)
  })

  it('GET /api/sessions/:id/runs/:runId/events?after_seq=N phát lại sự kiện seq > N', async () => {
    const sessionId = await createSampleSession('sales')
    const runRes = await startInitialRun(sessionId)
    await reduceStream(runRes)

    const detailRes = await fetch(`${BASE}/api/sessions/${sessionId}`, { headers: CLIENT_HEADERS })
    expect(detailRes.ok).toBe(true)
    const detail = (await detailRes.json()) as {
      runs: { run_id: string; events: AgentEvent[] }[]
    }
    const run = detail.runs.at(-1)
    expect(run).toBeDefined()
    const runId = run?.run_id as string
    const total = run?.events.length ?? 0

    const afterSeq = 3
    const replayRes = await fetch(
      `${BASE}/api/sessions/${sessionId}/runs/${runId}/events?after_seq=${afterSeq}`,
      { headers: CLIENT_HEADERS },
    )
    expect(replayRes.ok).toBe(true)
    const events: AgentEvent[] = []
    for await (const ev of readSSE(replayRes.body as ReadableStream<Uint8Array>)) events.push(ev)
    expect(events.length).toBe(total - afterSeq)
    expect(events.every((ev) => ev.seq > afterSeq)).toBe(true)
    expect(events[0]?.seq).toBe(afterSeq + 1)
  })

  it('GET /api/health trả { status: "ok", laws: "fixture" }; GET /api/config trả AppConfig mặc định mock', async () => {
    const health = await fetch(`${BASE}/api/health`)
    expect(await health.json()).toEqual({ status: 'ok', laws: 'fixture' })

    const configRes = await fetch(`${BASE}/api/config`, { headers: CLIENT_HEADERS })
    expect(configRes.ok).toBe(true)
    const config = (await configRes.json()) as Record<string, unknown>
    expect(config.upload_enabled).toBe(true)
    expect(config.upload_trains_on_data).toBe(true)
    expect(config.upload_max_bytes).toBe(2097152)
    expect(config.paste_max_chars).toBeUndefined()
  })

  it('GET /api/laws/article không cần X-Client-Id (luật là dữ liệu công khai); điều không có trả 404', async () => {
    const okRes = await fetch(
      `${BASE}/api/laws/article?law=36/2005/QH11&article=301&date=2026-03-15`,
    )
    expect(okRes.status).toBe(200)
    const article = (await okRes.json()) as { law_label: string; article: string }
    expect(article.law_label).toBe('Đ.301 Luật Thương mại 2005')
    expect(article.article).toBe('301')

    const missingRes = await fetch(`${BASE}/api/laws/article?law=36/2005/QH11&article=9999`)
    expect(missingRes.status).toBe(404)
    const err = (await missingRes.json()) as { error: { code: string; message: string } }
    expect(err.error.code).toBe('article_not_found')
  })

  it('GET /api/samples trả 3 mẫu sales/labor/lease', async () => {
    const res = await fetch(`${BASE}/api/samples`, { headers: CLIENT_HEADERS })
    expect(res.ok).toBe(true)
    const samples = (await res.json()) as { id: string; label: string }[]
    expect(samples.map((s) => s.id).sort()).toEqual(['labor', 'lease', 'sales'])
  })
})
