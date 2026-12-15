/**
 * Task 5 — store lượt chạy (Zustand).
 * Test viết trước (TDD): dùng MSW node server (`src/mocks/node.ts`) + API thật.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { http } from 'msw'
import type {
  AgentEvent,
  Finding,
  RunRequest,
  RunStats,
  SessionDetail,
} from '../../lib/events'
import { server } from '../../mocks/node'
import { api } from '../../lib/api'
import { queryClient } from '../sessions/useSessions'
import { currentReport, useRunStore, type RunState } from './run-store'
import { reduceRun } from './run-reducer'

// ---------------------------------------------------------------------------
// Dựng sự kiện tổng hợp (không cần hợp đồng thật; CLAUDE.md mục 7).
// ---------------------------------------------------------------------------

const FINDING_1: Finding = {
  id: 'f1',
  category: 'illegal',
  group: 'L1',
  severity: 'critical',
  title: 'Phạt vượt mức',
  clause_id: 'c8',
  location: 'Điều 8',
  quote: null,
  legal_basis: [],
  disadvantaged_parties: [],
  explanation: 'Vượt mức phạt cho phép.',
  suggestion: 'Sửa lại mức phạt.',
  confidence: 'high',
  source: 'rule',
  rule_id: 'L1.penalty_max',
}

const FINDING_2: Finding = {
  ...FINDING_1,
  id: 'f2',
  category: 'unfavorable',
  group: 'B1',
  severity: 'medium',
  title: 'Không đối xứng',
  source: 'llm',
  rule_id: null,
}

const STATS: RunStats = {
  steps: 5,
  tool_calls: 4,
  duration_ms: 1000,
  llm_calls: 2,
  tokens_in: 100,
  tokens_out: 50,
  models: ['mock/test'],
  incomplete: false,
  trace_export_errors: 0,
}

function syntheticRun(runId: string, kind: RunRequest['kind'] = 'initial'): AgentEvent[] {
  return [
    { event: 'run_started', run_id: runId, seq: 1, data: { kind } },
    { event: 'step_started', run_id: runId, seq: 2, data: { step: 'B3', title: 'Tìm điều khoản sai luật' } },
    { event: 'finding', run_id: runId, seq: 3, data: FINDING_1 },
    { event: 'finding', run_id: runId, seq: 4, data: FINDING_2 },
    { event: 'report_ready', run_id: runId, seq: 5, data: { version: kind === 'rerun' ? 2 : 1 } },
    { event: 'run_finished', run_id: runId, seq: 6, data: { stats: STATS } },
  ]
}

function sseBody(events: AgentEvent[]): string {
  return events.map((ev) => `event: ${ev.event}\nid: ${ev.seq}\ndata: ${JSON.stringify(ev)}\n\n`).join('')
}

function sseResponse(events: AgentEvent[]): Response {
  return new Response(sseBody(events), {
    status: 200,
    headers: { 'Content-Type': 'text/event-stream' },
  })
}

function resetStore(): void {
  useRunStore.getState().abort()
  useRunStore.setState({ sessionId: null, runs: [] })
}

async function createSampleSession(): Promise<string> {
  const { session_id } = await api.createSession({ sampleId: 'sales', role: 'auto' })
  return session_id
}

// ---------------------------------------------------------------------------

beforeEach(() => {
  localStorage.clear()
  resetStore()
  vi.restoreAllMocks()
})

describe('useRunStore.startRun', () => {
  it('startRun với sample: lượt chạy kết thúc status done', async () => {
    const sessionId = await createSampleSession()
    await useRunStore.getState().startRun(sessionId, { kind: 'initial' })

    const { sessionId: current, runs } = useRunStore.getState()
    expect(current).toBe(sessionId)
    expect(runs.at(-1)?.status).toBe('done')
    expect(runs.at(-1)?.findings.length).toBeGreaterThan(0)
  })

  it('mỗi run giữ request đã gửi, cả khi chạy live lẫn khi nạp lại từ detail', async () => {
    const sessionId = await createSampleSession()
    await useRunStore.getState().startRun(sessionId, { kind: 'initial' })
    await useRunStore.getState().startRun(sessionId, { kind: 'followup', text: 'Viết lại Điều 8' })
    const live = useRunStore.getState().runs
    expect(live.map((r) => r.request)).toEqual([
      { kind: 'initial' },
      { kind: 'followup', text: 'Viết lại Điều 8' },
    ])

    const detail = await api.getSession(sessionId)
    resetStore()
    useRunStore.getState().loadFromDetail(detail)
    expect(useRunStore.getState().runs.map((r) => r.request)).toEqual(live.map((r) => r.request))
  })

  it('stream đóng sớm: nối lại một lần bằng after_seq = lastSeq và chạy tới done', async () => {
    const sessionId = await createSampleSession()
    const full = syntheticRun('r_short', 'initial')
    const first3 = full.slice(0, 3)

    let resumeAfterSeq: string | null = null
    server.use(
      http.post('*/api/sessions/:id/runs', () => sseResponse(first3)),
      http.get('*/api/sessions/:id/runs/:runId/events', ({ request }) => {
        const url = new URL(request.url)
        resumeAfterSeq = url.searchParams.get('after_seq')
        const after = Number(resumeAfterSeq ?? '0')
        return sseResponse(full.filter((ev) => ev.seq > after))
      }),
    )

    await useRunStore.getState().startRun(sessionId, { kind: 'initial' })

    expect(resumeAfterSeq).toBe('3')
    const run = useRunStore.getState().runs.at(-1)
    expect(run?.status).toBe('done')
  })

  it('stream đóng sớm và nối lại cũng hỏng: status error + stream_ended, giữ finding', async () => {
    const sessionId = await createSampleSession()
    const full = syntheticRun('r_broken', 'initial')
    const first3 = full.slice(0, 3)

    server.use(
      http.post('*/api/sessions/:id/runs', () => sseResponse(first3)),
      http.get('*/api/sessions/:id/runs/:runId/events', () =>
        new Response(JSON.stringify({ error: { code: 'not_found', message: 'x' } }), { status: 404 }),
      ),
    )

    await useRunStore.getState().startRun(sessionId, { kind: 'initial' })

    const run = useRunStore.getState().runs.at(-1)
    expect(run?.status).toBe('error')
    expect(run?.error?.code).toBe('stream_ended')
    expect(run?.error?.message).toBe('Kết nối bị gián đoạn')
    expect(run?.findings.map((f) => f.id)).toContain('f1')
  })

  it('chuyển session khi đang chạy: sự kiện của session cũ không ghi vào session đang mở', async () => {
    server.use(http.post('*/api/sessions/s1/runs', () => sseResponse(syntheticRun('r_s1'))))

    const pending = useRunStore.getState().startRun('s1', { kind: 'initial' })

    const detailS2: SessionDetail = {
      id: 's2',
      title: 'Session hai',
      created_at: '2026-12-01T00:00:00Z',
      updated_at: '2026-12-01T00:00:00Z',
      counts: { illegal: 0, unfavorable: 0 },
      status: 'done',
      role: 'auto',
      source_name: 's2.pdf',
      runs: [],
    }
    useRunStore.getState().loadFromDetail(detailS2)

    await pending

    const state = useRunStore.getState()
    expect(state.sessionId).toBe('s2')
    expect(state.runs).toHaveLength(0)
    expect(state.runs.some((r) => r.runId === 'r_s1')).toBe(false)
  })

  it('mọi request của api (trừ health) gửi X-Client-Id giống nhau qua hai lần gọi', async () => {
    const seen: (string | null)[] = []
    server.use(
      http.get('*/api/sessions', ({ request }) => {
        seen.push(request.headers.get('X-Client-Id'))
        return new Response('[]', { status: 200, headers: { 'Content-Type': 'application/json' } })
      }),
    )

    await api.listSessions()
    await api.listSessions()

    expect(seen).toHaveLength(2)
    expect(seen[0]).toBeTruthy()
    expect(seen[0]).toBe(seen[1])
    // UUIDv4 sinh bằng crypto.randomUUID, lưu localStorage["client_id"].
    expect(localStorage.getItem('client_id')).toBe(seen[0])
  })

  it('khi một run kết thúc, store invalidate query ["sessions"]', async () => {
    const spy = vi.spyOn(queryClient, 'invalidateQueries').mockResolvedValue(undefined)
    const sessionId = await createSampleSession()

    await useRunStore.getState().startRun(sessionId, { kind: 'initial' })

    expect(spy).toHaveBeenCalledWith({ queryKey: ['sessions'] })
  })
})

describe('useRunStore.loadFromDetail', () => {
  it('dựng lại đúng RunState từ events đã lưu: cùng kết quả với stream trực tiếp', async () => {
    const sessionId = await createSampleSession()
    await useRunStore.getState().startRun(sessionId, { kind: 'initial' })
    const liveRuns = useRunStore.getState().runs
    expect(liveRuns.at(-1)?.status).toBe('done')

    const detail = await api.getSession(sessionId)

    resetStore()
    useRunStore.getState().loadFromDetail(detail)

    expect(useRunStore.getState().sessionId).toBe(sessionId)
    expect(useRunStore.getState().runs).toEqual(liveRuns)
  })

  it('replay thủ công bằng reduceRun cho cùng kết quả', () => {
    const events = syntheticRun('r_x')
    let state: RunState | null = null
    for (const ev of events) state = reduceRun(state, ev)

    const detail: SessionDetail = {
      id: 's9',
      title: 't',
      created_at: '2026-12-01T00:00:00Z',
      updated_at: '2026-12-01T00:00:00Z',
      counts: { illegal: 1, unfavorable: 1 },
      status: 'done',
      role: 'auto',
      source_name: 'x',
      runs: [{ run_id: 'r_x', request: { kind: 'initial' }, events }],
    }
    useRunStore.getState().loadFromDetail(detail)
    expect(useRunStore.getState().runs).toEqual([{ ...state, request: { kind: 'initial' } }])
  })
})

describe('currentReport', () => {
  function reportRun(partial: Partial<RunState> & { kind: RunState['kind'] }): RunState {
    return {
      runId: 'r',
      lastSeq: 1,
      status: 'done',
      steps: [],
      assumptions: [],
      findings: [],
      message: '',
      ...partial,
    }
  }

  it('sau một initial + một rerun: mặc định version 2; version 1 trả bản 1', () => {
    const runs: RunState[] = [
      reportRun({
        runId: 'r1',
        kind: 'initial',
        version: 1,
        findings: [FINDING_1],
        assumptions: [{ id: 'a1', text: 'x', editable: true }],
      }),
      reportRun({ runId: 'r2', kind: 'rerun', version: 2, findings: [FINDING_2] }),
    ]

    const latest = currentReport(runs)
    expect(latest.version).toBe(2)
    expect(latest.findings).toEqual([FINDING_2])

    const v1 = currentReport(runs, 1)
    expect(v1.version).toBe(1)
    expect(v1.findings).toEqual([FINDING_1])
    expect(v1.assumptions).toHaveLength(1)
  })

  it('không tính lượt followup khi chọn báo cáo', () => {
    const runs: RunState[] = [
      reportRun({ runId: 'r1', kind: 'initial', version: 1, findings: [FINDING_1] }),
      reportRun({ runId: 'r2', kind: 'followup', message: 'trả lời' }),
    ]
    const report = currentReport(runs)
    expect(report.version).toBe(1)
    expect(report.findings).toEqual([FINDING_1])
  })

  it('không truyền version + rerun đang chạy (chưa report_ready): chọn rerun, version = max+1', () => {
    const runs: RunState[] = [
      reportRun({ runId: 'r1', kind: 'initial', version: 1, findings: [FINDING_1, FINDING_2] }),
      reportRun({ runId: 'r2', kind: 'rerun', status: 'running', findings: [FINDING_1] }),
    ]

    const latest = currentReport(runs)
    expect(latest.version).toBe(2)
    expect(latest.findings).toEqual([FINDING_1])

    const v1 = currentReport(runs, 1)
    expect(v1.version).toBe(1)
    expect(v1.findings).toEqual([FINDING_1, FINDING_2])
  })

  it('run lỗi thì incomplete = true', () => {
    const runs: RunState[] = [
      reportRun({
        runId: 'r1',
        kind: 'initial',
        version: 1,
        findings: [FINDING_1],
        status: 'error',
        error: { code: 'stream_ended', message: 'Kết nối bị gián đoạn', retryable: true },
      }),
    ]
    expect(currentReport(runs).incomplete).toBe(true)
  })
})
