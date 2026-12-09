import { describe, expect, it } from 'vitest'
import type { AgentEvent, Finding, Metadata, RunStats } from '../../lib/events'
import { endOfStream, initialRunState, reduceRun } from './run-reducer'
import type { RunState } from './run-reducer'

/** helper dựng sự kiện dạng lồng `data` (spec backend mục 8.3). */
function ev(event: string, data: unknown, seq: number, runId = 'r1'): AgentEvent {
  return { event, run_id: runId, seq, data } as AgentEvent
}

function run(events: AgentEvent[]): RunState | null {
  return events.reduce<RunState | null>((state, event) => reduceRun(state, event), initialRunState())
}

function makeFinding(id: string): Finding {
  return {
    id,
    category: 'illegal',
    group: 'L2',
    severity: 'critical',
    title: `Lỗi ${id}`,
    clause_id: null,
    location: 'Điều 1',
    quote: null,
    legal_basis: [],
    disadvantaged_parties: [],
    explanation: 'Giải thích',
    suggestion: 'Đề xuất',
    confidence: 'high',
    source: 'rule',
    rule_id: null,
  }
}

const started = ev('run_started', { kind: 'initial' }, 1)

const stats: RunStats = {
  steps: 5,
  tool_calls: 10,
  duration_ms: 38000,
  llm_calls: 12,
  tokens_in: 1000,
  tokens_out: 200,
  models: ['provider/model'],
  incomplete: false,
  trace_export_errors: 0,
}

const metadata: Metadata = {
  contract_type: 'mua_ban_hang_hoa',
  contract_type_label: 'Mua bán hàng hóa',
  title: 'Hợp đồng mua bán',
  signed_date: '2026-03-15',
  parties: [
    { id: 'p1', name: 'Công ty A', role_code: 'ben_ban', is_user: false },
    { id: 'p2', name: 'Công ty B', role_code: 'ben_mua', is_user: true },
  ],
  user_party: 'ben_mua',
  user_party_guessed: false,
}

describe('initialRunState', () => {
  it('trả về null khi chưa có lượt chạy', () => {
    expect(initialRunState()).toBeNull()
  })
})

describe('reduceRun', () => {
  it('run_started tạo state status "running" với kind đúng', () => {
    const state = reduceRun(initialRunState(), started)
    expect(state).not.toBeNull()
    expect(state?.status).toBe('running')
    expect(state?.kind).toBe('initial')
    expect(state?.runId).toBe('r1')
    expect(state?.lastSeq).toBe(1)
    expect(state?.steps).toEqual([])
    expect(state?.findings).toEqual([])
    expect(state?.assumptions).toEqual([])
    expect(state?.message).toBe('')

    const rerun = reduceRun(initialRunState(), ev('run_started', { kind: 'rerun' }, 1))
    expect(rerun?.kind).toBe('rerun')
  })

  it('step_started rồi tool_call thì steps[0].tools[0].status === "running"', () => {
    const state = run([
      started,
      ev('step_started', { step: 'B3', title: 'Tìm điều khoản sai luật' }, 2),
      ev(
        'tool_call',
        {
          step: 'B3',
          call_id: 'c1',
          tool: 'search_law',
          args_summary: 'luật phạt vi phạm',
          by: 'llm',
        },
        3,
      ),
    ])
    expect(state?.steps[0].status).toBe('running')
    expect(state?.steps[0].tools[0].status).toBe('running')
    expect(state?.steps[0].tools[0].call_id).toBe('c1')
    expect(state?.steps[0].tools[0].tool).toBe('search_law')
    expect(state?.steps[0].tools[0].args_summary).toBe('luật phạt vi phạm')
  })

  it('tool_result ok:true thì tool chuyển sang "ok"', () => {
    const state = run([
      started,
      ev('step_started', { step: 'B3', title: 'B3' }, 2),
      ev('tool_call', { step: 'B3', call_id: 'c1', tool: 'get_article', args_summary: 'Đ.301', by: 'code' }, 3),
      ev('tool_result', { call_id: 'c1', ok: true, summary: 'Đã lấy điều luật', duration_ms: 12 }, 4),
    ])
    expect(state?.steps[0].tools[0].status).toBe('ok')
    expect(state?.steps[0].tools[0].summary).toBe('Đã lấy điều luật')
  })

  it('tool_result ok:false thì tool chuyển sang "failed"', () => {
    const state = run([
      started,
      ev('step_started', { step: 'B3', title: 'B3' }, 2),
      ev('tool_call', { step: 'B3', call_id: 'c1', tool: 'get_article', args_summary: 'Đ.301', by: 'code' }, 3),
      ev('tool_result', { call_id: 'c1', ok: false, summary: 'Không tìm thấy', duration_ms: 5 }, 4),
    ])
    expect(state?.steps[0].tools[0].status).toBe('failed')
    expect(state?.steps[0].tools[0].summary).toBe('Không tìm thấy')
  })

  it('step_finished đánh dấu bước xong và lưu summary', () => {
    const state = run([
      started,
      ev('step_started', { step: 'B1', title: 'Hiểu hợp đồng' }, 2),
      ev('step_finished', { step: 'B1', summary: '24 điều khoản' }, 3),
    ])
    expect(state?.steps[0].status).toBe('done')
    expect(state?.steps[0].summary).toBe('24 điều khoản')
  })

  it('hai finding rồi finding_retracted cho id đầu: còn 1 finding', () => {
    const state = run([
      started,
      ev('finding', makeFinding('f1'), 2),
      ev('finding', makeFinding('f2'), 3),
      ev('finding_retracted', { id: 'f1', reason: 'Không khớp nguyên văn', replaced_by: null }, 4),
    ])
    expect(state?.findings).toHaveLength(1)
    expect(state?.findings[0].id).toBe('f2')
  })

  it('ba message_delta có text "Tôi ", "tìm ", "thấy" ghép thành "Tôi tìm thấy"', () => {
    const state = run([
      started,
      ev('message_delta', { text: 'Tôi ' }, 2),
      ev('message_delta', { text: 'tìm ' }, 3),
      ev('message_delta', { text: 'thấy' }, 4),
    ])
    expect(state?.message).toBe('Tôi tìm thấy')
  })

  it('sự kiện có seq <= lastSeq bị bỏ qua', () => {
    const once = run([started, ev('finding', makeFinding('f1'), 5)])
    expect(once?.findings).toHaveLength(1)

    const repeated = reduceRun(once, ev('finding', makeFinding('f1'), 5))
    expect(repeated).toBe(once)
    expect(repeated?.findings).toHaveLength(1)

    const older = reduceRun(once, ev('finding', makeFinding('f9'), 3))
    expect(older).toBe(once)
    expect(older?.findings).toHaveLength(1)
  })

  it('sự kiện có run_id khác state.runId bị bỏ qua, trừ run_started', () => {
    const state = run([started, ev('finding', makeFinding('f1'), 2)])
    const foreign = reduceRun(state, ev('finding', makeFinding('fx'), 3, 'other-run'))
    expect(foreign).toBe(state)
    expect(foreign?.findings).toHaveLength(1)

    const restarted = reduceRun(state, ev('run_started', { kind: 'followup' }, 1, 'other-run'))
    expect(restarted?.runId).toBe('other-run')
    expect(restarted?.kind).toBe('followup')
    expect(restarted?.findings).toEqual([])
  })

  it('metadata và assumption được lưu', () => {
    const state = run([
      started,
      ev('metadata', metadata, 2),
      ev('assumption', { id: 'a1', text: 'Ngày ký lấy ngày upload', editable: true }, 3),
    ])
    expect(state?.metadata).toEqual(metadata)
    expect(state?.assumptions).toEqual([{ id: 'a1', text: 'Ngày ký lấy ngày upload', editable: true }])
  })

  it('report_ready lưu version', () => {
    const state = run([started, ev('report_ready', { version: 2 }, 2)])
    expect(state?.version).toBe(2)
  })

  it('run_finished cho status "done" và stats', () => {
    const state = run([started, ev('run_finished', { stats }, 2)])
    expect(state?.status).toBe('done')
    expect(state?.stats).toEqual(stats)
  })

  it('error cho status "error"', () => {
    const state = run([
      started,
      ev('error', { code: 'llm_unavailable', message: 'Agent gặp lỗi', retryable: true }, 2),
    ])
    expect(state?.status).toBe('error')
    expect(state?.error).toEqual({ code: 'llm_unavailable', message: 'Agent gặp lỗi', retryable: true })
  })
})

describe('endOfStream', () => {
  it('state đang running chuyển sang error stream_ended, giữ nguyên findings', () => {
    const state = run([
      started,
      ev('step_started', { step: 'B1', title: 'Hiểu hợp đồng' }, 2),
      ev('finding', makeFinding('f1'), 3),
    ])
    expect(state?.status).toBe('running')

    const ended = endOfStream(state as RunState)
    expect(ended.status).toBe('error')
    expect(ended.error).toEqual({ code: 'stream_ended', message: 'Kết nối bị gián đoạn', retryable: true })
    expect(ended.findings).toEqual((state as RunState).findings)
    expect(ended.findings).toHaveLength(1)
  })

  it('state không đang running giữ nguyên', () => {
    const done = run([started, ev('run_finished', { stats }, 2)]) as RunState
    expect(done.status).toBe('done')
    expect(endOfStream(done)).toEqual(done)
  })
})
