/**
 * Màn session `/s/:sessionId`.
 *
 * Route `/s/:sessionId`, đọc `:sessionId` bằng `useParams`.
 * Bố cục: cột chat bên trái + panel báo cáo `ReportPanel` bên phải.
 * Khi mount gọi `loadFromDetail` **trừ khi store đã giữ đúng session này**
 * (đang chạy live — không ghi đè bằng dữ liệu vừa fetch).
 *
 * Màn hẹp (dưới 900px): không đặt hai cột song song; chuyển sang hai tab
 * "Chat" / "Báo cáo" phía trên nội dung, panel báo cáo rộng toàn màn.
 */
import { useEffect, useState } from 'react'
import { useParams } from 'react-router'
import { useMediaQuery } from '../../app/useMediaQuery'
import { ReportPanel } from '../report/ReportPanel'
import { useSession } from '../sessions/useSessions'
import { useRunStore } from './run-store'
import { ChatColumn } from './ChatColumn'

/** Ngưỡng màn hẹp (px): dưới ngưỡng này chuyển sang tab + ẩn sidebar. */
const NARROW_QUERY = '(max-width: 899px)'

type SessionView = 'chat' | 'report'

export function SessionPage() {
  const { sessionId = '' } = useParams<{ sessionId: string }>()
  const sessionQuery = useSession(sessionId)
  const detail = sessionQuery.data
  const loadFromDetail = useRunStore((s) => s.loadFromDetail)

  const narrow = useMediaQuery(NARROW_QUERY)
  const [view, setView] = useState<SessionView>('chat')

  const isFetching = sessionQuery.isFetching

  useEffect(() => {
    if (sessionId === '' || detail === undefined) return
    // Đang lấy bản mới hơn từ server (kể cả bản cache cũ đã render trước): chờ bản mới.
    if (isFetching) return
    // Store đã giữ đúng session này (đang chạy live hoặc đã nạp): không ghi đè.
    if (useRunStore.getState().sessionId === sessionId) return
    loadFromDetail(detail)
  }, [sessionId, detail, isFetching, loadFromDetail])

  const chat = <ChatColumn sessionId={sessionId} />
  const report = <ReportPanel sessionId={sessionId} />

  if (narrow) {
    return (
      <div className="session flex min-h-0 min-w-0 flex-1 flex-col">
        <div
          role="tablist"
          aria-label="Khung nhìn"
          className="flex shrink-0 border-b border-line bg-white"
        >
          <ViewTab label="Chat" active={view === 'chat'} onSelect={() => setView('chat')} />
          <ViewTab label="Báo cáo" active={view === 'report'} onSelect={() => setView('report')} />
        </div>
        <div className="flex min-h-0 flex-1 flex-col">
          {view === 'chat' ? (
            chat
          ) : (
            <div className="flex min-h-0 flex-1 flex-col [&>div]:max-w-none [&>div]:w-full [&>div]:flex-1 [&>div]:border-l-0">
              {report}
            </div>
          )}
        </div>
      </div>
    )
  }

  return (
    <div className="session flex min-h-0 min-w-0 flex-1">
      {chat}
      {report}
    </div>
  )
}

function ViewTab({ label, active, onSelect }: { label: string; active: boolean; onSelect(): void }) {
  return (
    <button
      type="button"
      role="tab"
      aria-selected={active}
      onClick={onSelect}
      className={`flex-1 px-4 py-2.5 text-[14px] font-medium ${
        active ? 'border-b-2 border-primary text-ink' : 'text-ink-2 hover:text-ink'
      }`}
    >
      {label}
    </button>
  )
}

export default SessionPage
