/**
 * Nhóm session theo thời gian cập nhật để hiện ở sidebar (spec frontend mục 5.3).
 */
import type { SessionSummary } from '../../lib/events'

export type SessionGroupLabel = 'Hôm nay' | '7 ngày trước' | 'Cũ hơn'
export type SessionGroup = { label: SessionGroupLabel; items: SessionSummary[] }

const DAY_MS = 24 * 60 * 60 * 1000
const ORDER: readonly SessionGroupLabel[] = ['Hôm nay', '7 ngày trước', 'Cũ hơn']

/** Nhóm theo `updated_at`; bỏ nhóm rỗng, mới trước cũ sau. */
export function groupSessions(list: SessionSummary[], now: Date): SessionGroup[] {
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
  const buckets: Record<SessionGroupLabel, SessionSummary[]> = {
    'Hôm nay': [],
    '7 ngày trước': [],
    'Cũ hơn': [],
  }

  for (const session of [...list].sort((a, b) => b.updated_at.localeCompare(a.updated_at))) {
    const updated = new Date(session.updated_at).getTime()
    if (!Number.isFinite(updated)) {
      buckets['Cũ hơn'].push(session)
    } else if (updated >= startOfToday) {
      buckets['Hôm nay'].push(session)
    } else if (updated >= startOfToday - 7 * DAY_MS) {
      buckets['7 ngày trước'].push(session)
    } else {
      buckets['Cũ hơn'].push(session)
    }
  }

  return ORDER.filter((label) => buckets[label].length > 0).map((label) => ({
    label,
    items: buckets[label],
  }))
}
