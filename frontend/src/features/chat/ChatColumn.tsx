/**
 * Task 8 — cột chat của màn session.
 *
 * Cột chat rộng tối đa 620px. Tin nhắn người dùng đầu tiên hiện tên file +
 * "Vai trò: …" (+ "(agent đoán)" khi agent tự đoán vai trò). Mỗi lượt chạy hiện
 * `ProgressBlock`, tin nhắn agent (`AgentMessage`, font-serif + Markdown).
 *
 * - `useSession(sessionId)` lấy tên file / vai trò.
 * - `useRunStore` nguồn lượt chạy; không sửa store (Task 5). `RunState.request`
 *   là request đã gửi của run.
 * - Hỏi tiếp: Enter gửi `startRun(id, { kind: "followup", text })`. Bong bóng
 *   tin nhắn hỏi tiếp của người dùng lấy từ `run.request.text`
 *   khi `run.request.kind === "followup"`.
 * - Run lỗi hiện thẻ lỗi `error.message` + nhãn "chưa hoàn tất" + nút "Thử lại"
 *   (gọi lại `startRun(sessionId, run.request)`; không có `run.request` thì
 *   không hiện nút "Thử lại").
 * - Tự cuộn xuống cuối khi có sự kiện mới, trừ khi người dùng đã cuộn lên.
 * Không ghi log nội dung hợp đồng (CLAUDE.md mục 7).
 */
import { useCallback, useEffect, useMemo, useRef } from 'react'
import { ROLE_LABELS, type RoleCode, type SessionDetail } from '../../lib/events'
import { useSession } from '../sessions/useSessions'
import { AgentMessage } from './AgentMessage'
import { ChatInput } from './ChatInput'
import { ProgressBlock } from './ProgressBlock'
import { currentReport, useRunStore, type RunState } from './run-store'

type Props = { sessionId: string }

export function ChatColumn({ sessionId }: Props) {
  const runs = useRunStore((s) => s.runs)
  const startRun = useRunStore((s) => s.startRun)
  const sessionQuery = useSession(sessionId)
  const detail: SessionDetail | undefined = sessionQuery.data

  const onSendFollowup = useCallback(
    (text: string): void => {
      void startRun(sessionId, { kind: 'followup', text })
    },
    [sessionId, startRun],
  )

  const onRetry = useCallback(
    (run: RunState): void => {
      if (run.request === undefined) return
      void startRun(sessionId, run.request)
    },
    [sessionId, startRun],
  )

  // ---------- tự cuộn xuống cuối, trừ khi người dùng đã cuộn lên ----------
  const scrollRef = useRef<HTMLDivElement | null>(null)
  const stickToBottom = useRef(true)

  const scrollToBottom = useCallback((): void => {
    const el = scrollRef.current
    if (el !== null) el.scrollTop = el.scrollHeight
  }, [])

  useEffect(() => {
    if (stickToBottom.current) scrollToBottom()
  }, [runs, scrollToBottom])

  const onScroll = useCallback((): void => {
    const el = scrollRef.current
    if (el === null) return
    stickToBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 48
  }, [])

  // ---------- thông tin đầu cuộc ----------
  const report = useMemo(() => currentReport(runs), [runs])
  const firstUserMessage = useMemo(() => {
    const sourceName = detail?.source_name ?? report.metadata?.title ?? ''
    const roleCode: RoleCode = report.metadata?.user_party ?? detail?.role ?? 'auto'
    const roleLabel = ROLE_LABELS[roleCode] ?? roleCode
    const guessed = report.metadata?.user_party_guessed === true
    return { sourceName, roleLabel, guessed }
  }, [detail, report])

  const anyRunning = runs.some((r) => r.status === 'running')

  return (
    <section className="chat flex min-h-0 min-w-0 flex-1 flex-col">
      <div
        ref={scrollRef}
        onScroll={onScroll}
        className="scroll min-h-0 flex-1 overflow-auto px-7 pt-7 pb-2"
      >
        <div className="col mx-auto flex max-w-[620px] flex-col gap-4">
          {/* Tin nhắn người dùng đầu tiên: tên file + vai trò */}
          <div className="user ml-auto max-w-[85%] self-end rounded-[14px] bg-oat px-3.5 py-2.5">
            {firstUserMessage.sourceName !== '' && (
              <span className="filechip inline-flex items-center gap-2 rounded-[10px] bg-white px-2.5 py-1.5 text-sm">
                {firstUserMessage.sourceName}
              </span>
            )}
            <div className="meta mt-1 text-[13px] text-ink-2">
              Vai trò: {firstUserMessage.roleLabel}
              {firstUserMessage.guessed && ' (agent đoán)'}
            </div>
          </div>

          {runs.map((run) => (
            <div key={run.runId} className="run flex flex-col gap-2">
              {/* Bong bóng hỏi tiếp của người dùng: lấy từ run.request.text */}
              {run.request?.kind === 'followup' && run.request.text !== '' && (
                <div className="user ml-auto max-w-[85%] self-end rounded-[14px] bg-oat px-3.5 py-2.5">
                  {run.request.text}
                </div>
              )}
              <ProgressBlock run={run} />
              {run.message !== '' && <AgentMessage text={run.message} />}
              {run.status === 'error' && (
                <div role="alert" className="rounded-[14px] border border-line bg-white px-3.5 py-3">
                  <p className="m-0 text-[15px] text-ink">{run.error?.message ?? 'Có lỗi khi rà soát.'}</p>
                  <div className="mt-2 flex items-center gap-3">
                    <span className="rounded-full bg-oat px-2.5 py-0.5 text-[12px] text-ink-2">
                      chưa hoàn tất
                    </span>
                    {run.request !== undefined && (
                      <button
                        type="button"
                        className="rounded-lg bg-primary px-3 py-1.5 text-[13px] font-medium text-white hover:bg-primary-hover"
                        onClick={() => onRetry(run)}
                      >
                        Thử lại
                      </button>
                    )}
                  </div>
                </div>
              )}
            </div>
          ))}
        </div>
      </div>

      <div className="inputbar px-7 pt-2.5 pb-[22px]">
        <div className="mx-auto max-w-[620px]">
          <ChatInput disabled={anyRunning} onSend={onSendFollowup} />
        </div>
      </div>
    </section>
  )
}
