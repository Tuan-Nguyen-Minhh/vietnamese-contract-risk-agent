/** Banner đánh thức máy chủ: hiện giữa lúc chờ /api/health (spec frontend 5.5). */
import type { ReactNode } from 'react'
import { Button } from '../components/ui/button'
import type { WakeState } from './useServerWake'

export default function WakeBanner({
  state,
  onRetry,
}: {
  state: WakeState
  onRetry(): void
}): ReactNode {
  if (state === 'waking') {
    return (
      <div
        role="status"
        className="rounded-xl bg-lav px-4 py-3 text-[13px] font-medium text-lav-ink"
      >
        Đang khởi động agent, khoảng 1 phút
      </div>
    )
  }

  if (state === 'failed') {
    return (
      <div
        role="alert"
        className="flex items-center justify-between gap-3 rounded-xl bg-rose px-4 py-3 text-[13px] font-medium text-rose-ink"
      >
        <span>Máy chủ chưa phản hồi</span>
        <Button type="button" variant="outline" size="sm" onClick={onRetry}>
          Thử lại
        </Button>
      </div>
    )
  }

  return null
}
