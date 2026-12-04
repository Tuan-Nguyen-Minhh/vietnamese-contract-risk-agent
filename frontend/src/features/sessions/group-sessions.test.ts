/**
 * Task 6 — nhóm session theo thời gian cập nhật (TDD: test trước).
 */
import { describe, expect, it } from 'vitest'
import type { SessionSummary } from '../../lib/events'
import { groupSessions } from './group-sessions'

const NOW = new Date(2026, 11, 4, 12, 0, 0) // 04/12/2026 12:00 giờ địa phương

function session(id: string, when: Date): SessionSummary {
  return {
    id,
    title: id,
    created_at: when.toISOString(),
    updated_at: when.toISOString(),
    counts: { illegal: 0, unfavorable: 0 },
    status: 'done',
  }
}

describe('groupSessions', () => {
  it('xếp đúng nhóm Hôm nay / 7 ngày trước / Cũ hơn', () => {
    const list = [
      session('cu', new Date(2026, 10, 24, 9, 0, 0)), // 10 ngày trước
      session('wan', new Date(2026, 11, 1, 9, 0, 0)), // 3 ngày trước
      session('today', new Date(2026, 11, 4, 8, 0, 0)), // 08:00 hôm nay
    ]

    expect(groupSessions(list, NOW)).toEqual([
      { label: 'Hôm nay', items: [list[2]] },
      { label: '7 ngày trước', items: [list[1]] },
      { label: 'Cũ hơn', items: [list[0]] },
    ])
  })

  it('bỏ nhóm rỗng và xếp item mới trước cũ sau', () => {
    const older = session('older', new Date(2026, 10, 30, 9, 0, 0))
    const newer = session('newer', new Date(2026, 11, 2, 9, 0, 0))

    const groups = groupSessions([older, newer], NOW)

    expect(groups.map((group) => group.label)).toEqual(['7 ngày trước'])
    expect(groups[0].items.map((item) => item.id)).toEqual(['newer', 'older'])
  })
})
