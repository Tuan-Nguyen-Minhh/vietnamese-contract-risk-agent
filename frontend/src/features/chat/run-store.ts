/**
 * Store lượt chạy (Zustand) — trạng thái stream của session đang mở.
 *
 * - `runs` các lượt chạy của session đang mở, cũ trước mới sau.
 * - `startRun` giữ một `AbortController`; `loadFromDetail` và `abort` hủy controller cũ.
 * - Mất kết nối giữa chừng (luồng kết thúc không có `run_finished`/`error`):
 *   nối lại **một lần** bằng `GET .../events?after_seq=lastSeq`; nối lại vẫn hỏng
 *   thì `endOfStream` → `status: "error"`, `error.code: "stream_ended"`, giữ finding.
 * - Mọi sự kiện kiểm tra `sessionId` của store trước khi ghi (Review Focus Task 5).
 * - Khi một run kết thúc, `queryClient.invalidateQueries(["sessions"])`.
 *
 * Nguồn sự kiện `src/lib/events.ts`; reducer thuần `run-reducer.ts`.
 * Không ghi log nội dung hợp đồng (CLAUDE.md mục 7).
 */
import { create } from 'zustand'
import type { AgentEvent, Assumption, Finding, Metadata, RunRequest, SessionDetail } from '../../lib/events'
import { api } from '../../lib/api'
import { readSSE } from '../../lib/sse'
import { endOfStream, reduceRun, type RunState } from './run-reducer'
import { queryClient } from '../sessions/useSessions'

export type { RunState }

export type RunStore = {
  /** session đang mở; null = chưa có. */
  sessionId: string | null
  /** lượt chạy của session đang mở, cũ trước mới sau. */
  runs: RunState[]
  /** chạy một lượt; hủy lượt/stream trước; nối lại một lần khi mất kết nối. */
  startRun(sessionId: string, req: RunRequest): Promise<void>
  /** nạp session đã lưu; hủy controller cũ; dựng `RunState` từ events đã lưu. */
  loadFromDetail(detail: SessionDetail): void
  /** hủy controller đang chạy. */
  abort(): void
}

/** `AbortController` của lượt đang chạy (một lúc một controller). */
let currentController: AbortController | null = null

export const useRunStore = create<RunStore>((set, get) => ({
  sessionId: null,
  runs: [],

  async startRun(sessionId: string, req: RunRequest): Promise<void> {
    currentController?.abort()
    const ac = new AbortController()
    currentController = ac

    // Chuyển session khác khi gọi startRun: reset danh sách lượt chạy.
    set((state) => (state.sessionId === sessionId ? { sessionId } : { sessionId, runs: [] }))

    let activeRunId: string | null = null

    const applyEvent = (ev: AgentEvent): void => {
      // Sự kiện không ghi khi đã hủy hoặc session đang mở không còn là session này.
      if (ac.signal.aborted) return
      if (get().sessionId !== sessionId) return
      if (ev.event === 'run_started') activeRunId = ev.run_id
      set((state) => ({ runs: applyEventToRuns(state.runs, ev, req) }))
    }

    try {
      let body: ReadableStream<Uint8Array>
      try {
        body = await api.startRun(sessionId, req, ac.signal)
      } catch (err) {
        // Đã hủy (chuyển session / abort): dừng lặng lẽ, không ghi gì.
        if (ac.signal.aborted) return
        // Lỗi trước khi mở stream (429, 404, mất mạng...): ném lại, không tạo run.
        throw err
      }

      // Kiểm tra lại sau await: có thể đã chuyển session / hủy trong lúc chờ.
      if (!ac.signal.aborted && get().sessionId === sessionId) {
        try {
          await pumpStream(body, ac.signal, applyEvent)
        } catch {
          // Stream hỏng giữa chừng: thử nối lại một lần bên dưới.
        }

        const runId = activeRunId
        if (!ac.signal.aborted && get().sessionId === sessionId && runId !== null) {
          const run = get().runs.find((r) => r.runId === runId)
          // Kết thúc mà không có run_finished/error → nối lại đúng một lần.
          if (run !== undefined && run.status === 'running') {
            try {
              const replay = await api.resumeRun(sessionId, runId, run.lastSeq, ac.signal)
              if (!ac.signal.aborted && get().sessionId === sessionId) {
                try {
                  await pumpStream(replay, ac.signal, applyEvent)
                } catch {
                  // Nối lại cũng hỏng → endOfStream.
                }
              }
            } catch {
              // resumeRun hỏng → endOfStream.
            }

            if (!ac.signal.aborted && get().sessionId === sessionId) {
              const current = get().runs.find((r) => r.runId === runId)
              if (current !== undefined && current.status === 'running') {
                set((state) => ({
                  runs: state.runs.map((r) => (r.runId === runId ? endOfStream(r) : r)),
                }))
              }
            }
          }
        }
      }

      // Khi một run kết thúc: invalidate danh sách session.
      if (!ac.signal.aborted && get().sessionId === sessionId) {
        void queryClient.invalidateQueries({ queryKey: ['sessions'] })
      }
    } finally {
      if (currentController === ac) currentController = null
    }
  },

  loadFromDetail(detail: SessionDetail): void {
    currentController?.abort()
    currentController = null
    set({ sessionId: detail.id, runs: replayDetail(detail) })
  },

  abort(): void {
    currentController?.abort()
    currentController = null
  },
}))

// ---------------------------------------------------------------------------
// currentReport
// ---------------------------------------------------------------------------

export type CurrentReport = {
  version: number
  findings: Finding[]
  assumptions: Assumption[]
  metadata?: Metadata
  incomplete: boolean
}

/**
 * Chọn run mới nhất có `kind !== "followup"`.
 * - Không truyền `version`: run mới nhất kể cả đang chạy (chưa có `report_ready`).
 * - Có truyền `version`: run `kind !== "followup"` có `version` bằng tham số.
 * - `version` trả về: `chosen.version` nếu có; chưa có thì (version lớn nhất
 *   trong các run không phải followup) + 1, tối thiểu 1.
 * Run lỗi (hoặc `stats.incomplete`) → `incomplete: true`.
 */
export function currentReport(runs: RunState[], version?: number): CurrentReport {
  const pool = runs.filter((r) => r.kind !== 'followup')

  let chosen: RunState | undefined
  if (version !== undefined) {
    chosen = [...pool].reverse().find((r) => r.version === version)
  } else {
    // Không truyền version: run không phải followup mới nhất, kể cả đang chạy.
    chosen = pool.at(-1)
  }

  if (chosen === undefined) {
    return { version: version ?? 0, findings: [], assumptions: [], incomplete: false }
  }

  const maxVersion = Math.max(0, ...pool.map((r) => r.version ?? 0))
  const reportedVersion = chosen.version ?? Math.max(1, maxVersion + 1)

  return {
    version: reportedVersion,
    findings: chosen.findings,
    assumptions: chosen.assumptions,
    ...(chosen.metadata !== undefined ? { metadata: chosen.metadata } : {}),
    incomplete: chosen.status === 'error' || chosen.stats?.incomplete === true,
  }
}

// ---------------------------------------------------------------------------

/** Áp một sự kiện lên danh sách run (thuần, không mutate). */
function applyEventToRuns(runs: RunState[], ev: AgentEvent, request: RunRequest): RunState[] {
  if (ev.event === 'run_started') {
    const started = reduceRun(null, ev)
    return started === null ? runs : [...runs, { ...started, request }]
  }
  const idx = runs.findIndex((r) => r.runId === ev.run_id)
  if (idx === -1) return runs
  const next = reduceRun(runs[idx], ev)
  if (next === null) return runs
  const copy = [...runs]
  copy[idx] = next
  return copy
}

/** Đọc stream SSE và áp từng sự kiện; dừng khi abort. */
async function pumpStream(
  body: ReadableStream<Uint8Array>,
  signal: AbortSignal,
  apply: (ev: AgentEvent) => void,
): Promise<void> {
  for await (const ev of readSSE(body, signal)) {
    if (signal.aborted) break
    apply(ev)
  }
}

/** Dựng lại `RunState[]` từ events đã lưu trong `SessionDetail`. */
function replayDetail(detail: SessionDetail): RunState[] {
  const runs: RunState[] = []
  for (const run of detail.runs) {
    let state: RunState | null = null
    for (const ev of run.events) state = reduceRun(state, ev)
    if (state !== null) runs.push({ ...state, request: run.request })
  }
  return runs
}
