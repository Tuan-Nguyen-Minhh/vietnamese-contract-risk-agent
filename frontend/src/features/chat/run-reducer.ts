/**
 * Reducer thuần gộp `AgentEvent` thành trạng thái một lượt chạy.
 * Không mutate; sự kiện lặp (`seq <= lastSeq`) hoặc `run_id` khác bị bỏ qua
 * (trừ `run_started`, luôn mở lượt chạy mới).
 *
 * Sự kiện trên dây lồng payload trong `data` (spec backend mục 8.3).
 */
import type {
  AgentEvent,
  Assumption,
  Finding,
  Metadata,
  RunKind,
  RunRequest,
  RunStats,
} from '../../lib/events'

export type ToolCallState = {
  call_id: string
  tool: string
  args_summary: string
  status: 'running' | 'ok' | 'failed'
  summary?: string
}

export type StepState = {
  step: string
  title: string
  status: 'running' | 'done'
  summary?: string
  tools: ToolCallState[]
}

export type RunState = {
  runId: string
  kind: RunKind
  lastSeq: number
  status: 'running' | 'done' | 'error'
  steps: StepState[]
  metadata?: Metadata
  assumptions: Assumption[]
  findings: Finding[]
  message: string
  version?: number
  stats?: RunStats
  error?: { code: string; message: string; retryable: boolean }
  /** Request đã gửi cho run này. Reducer không đặt; store gắn vào để "Thử lại" và hiện câu hỏi tiếp. */
  request?: RunRequest
}

export function initialRunState(): RunState | null {
  return null
}

export function reduceRun(state: RunState | null, ev: AgentEvent): RunState | null {
  if (ev.event === 'run_started') {
    return {
      runId: ev.run_id,
      kind: ev.data.kind,
      lastSeq: ev.seq,
      status: 'running',
      steps: [],
      assumptions: [],
      findings: [],
      message: '',
    }
  }

  // Chưa có lượt chạy: bỏ qua mọi sự kiện khác.
  if (state === null) return null
  // Sự kiện của lượt chạy khác không được ghi vào lượt chạy đang mở.
  if (ev.run_id !== state.runId) return state
  // Sự kiện lặp hoặc cũ bị bỏ qua.
  if (ev.seq <= state.lastSeq) return state

  const next: RunState = { ...state, lastSeq: ev.seq }

  switch (ev.event) {
    case 'step_started':
      return {
        ...next,
        steps: [
          ...next.steps,
          { step: ev.data.step, title: ev.data.title, status: 'running', tools: [] },
        ],
      }

    case 'tool_call':
      return {
        ...next,
        steps: addToolCall(next.steps, ev.data.step, {
          call_id: ev.data.call_id,
          tool: ev.data.tool,
          args_summary: ev.data.args_summary,
          status: 'running',
        }),
      }

    case 'tool_result':
      return {
        ...next,
        steps: finishToolCall(next.steps, ev.data.call_id, ev.data.ok, ev.data.summary),
      }

    case 'step_finished':
      return { ...next, steps: finishStep(next.steps, ev.data.step, ev.data.summary) }

    case 'metadata':
      return { ...next, metadata: { ...ev.data, parties: [...ev.data.parties] } }

    case 'assumption':
      return { ...next, assumptions: [...next.assumptions, { ...ev.data }] }

    case 'finding':
      return { ...next, findings: [...next.findings, { ...ev.data }] }

    case 'finding_retracted':
      return { ...next, findings: next.findings.filter((finding) => finding.id !== ev.data.id) }

    case 'message_delta':
      return { ...next, message: next.message + ev.data.text }

    case 'report_ready':
      return { ...next, version: ev.data.version }

    case 'run_finished':
      return { ...next, status: 'done', stats: ev.data.stats }

    case 'error':
      return {
        ...next,
        status: 'error',
        error: {
          code: ev.data.code,
          message: ev.data.message,
          retryable: ev.data.retryable,
        },
      }

    default:
      return next
  }
}

export function endOfStream(state: RunState): RunState {
  if (state.status !== 'running') return state
  return {
    ...state,
    status: 'error',
    error: { code: 'stream_ended', message: 'Kết nối bị gián đoạn', retryable: true },
  }
}

// ---------------------------------------------------------------------------

function addToolCall(steps: StepState[], stepName: string, tool: ToolCallState): StepState[] {
  // Gắn tool vào bước đang chạy khớp `step`; không có thì bước đang chạy cuối.
  let target = -1
  for (let i = steps.length - 1; i >= 0; i--) {
    const s = steps[i]
    if (s.status === 'running' && s.step === stepName) {
      target = i
      break
    }
  }
  if (target === -1) {
    for (let i = steps.length - 1; i >= 0; i--) {
      if (steps[i].status === 'running') {
        target = i
        break
      }
    }
  }
  if (target === -1) target = steps.length - 1
  if (target === -1) {
    // Chưa có bước nào (không lẽ tool_call trước step_started): tạo bước giữ chỗ.
    return [{ step: stepName, title: stepName, status: 'running', tools: [tool] }]
  }
  return steps.map((s, i) => (i === target ? { ...s, tools: [...s.tools, tool] } : s))
}

function finishToolCall(
  steps: StepState[],
  callId: string,
  ok: boolean,
  summary?: string,
): StepState[] {
  return steps.map((s) => ({
    ...s,
    tools: s.tools.map((t) =>
      t.call_id === callId
        ? { ...t, status: ok ? ('ok' as const) : ('failed' as const), summary: summary ?? t.summary }
        : t,
    ),
  }))
}

function finishStep(steps: StepState[], stepName: string, summary?: string): StepState[] {
  let target = -1
  for (let i = steps.length - 1; i >= 0; i--) {
    if (steps[i].step === stepName && steps[i].status === 'running') {
      target = i
      break
    }
  }
  if (target === -1) {
    for (let i = steps.length - 1; i >= 0; i--) {
      if (steps[i].step === stepName) {
        target = i
        break
      }
    }
  }
  if (target === -1) return steps
  return steps.map((s, i) =>
    i === target ? { ...s, status: 'done' as const, summary: summary ?? s.summary } : s,
  )
}
