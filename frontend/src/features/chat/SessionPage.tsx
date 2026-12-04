/**
 * Task 8 — màn session `/s/:sessionId`.
 *
 * Route `/s/:sessionId`, đọc `:sessionId` bằng `useParams`.
 * Bố cục: cột chat bên trái + panel báo cáo bên phải.
 * Khi mount gọi `loadFromDetail` **trừ khi store đã giữ đúng session này**
 * (đang chạy live — không ghi đè bằng dữ liệu vừa fetch).
 *
 * `ReportPanel` (Task 9) đang viết song song — tạm render placeholder.
 */
import { useEffect } from 'react'
import { useParams } from 'react-router'
import { useSession } from '../sessions/useSessions'
import { useRunStore } from './run-store'
import { ChatColumn } from './ChatColumn'

export function SessionPage() {
  const { sessionId = '' } = useParams<{ sessionId: string }>()
  const sessionQuery = useSession(sessionId)
  const detail = sessionQuery.data
  const loadFromDetail = useRunStore((s) => s.loadFromDetail)

  useEffect(() => {
    if (sessionId === '' || detail === undefined) return
    // Store đã giữ đúng session này (đang chạy live hoặc đã nạp): không ghi đè.
    if (useRunStore.getState().sessionId === sessionId) return
    loadFromDetail(detail)
  }, [sessionId, detail, loadFromDetail])

  return (
    <div className="session flex min-h-0 min-w-0 flex-1">
      <ChatColumn sessionId={sessionId} />
      {/* TODO(review): nối ReportPanel */}
      <aside data-testid="report-panel-slot" />
    </div>
  )
}

export default SessionPage
