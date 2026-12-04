/**
 * Đánh thức máy chủ ngủ (spec frontend 5.5, spec backend mục 12).
 *
 * - Gọi `api.health` với timeout 5 giây.
 * - Sau 2 giây chưa có phản hồi thì `waking`.
 * - Lặp mỗi 3 giây, tối đa 120 giây; quá hạn thì `failed`.
 * - `retry()` chạy lại từ đầu.
 */
import { useCallback, useEffect, useState } from 'react'
import { useOutletContext } from 'react-router'
import { api } from '../lib/api'

export type WakeState = 'checking' | 'waking' | 'ready' | 'failed'

const WAKING_AFTER_MS = 2_000
const HEALTH_TIMEOUT_MS = 5_000
const POLL_INTERVAL_MS = 3_000
const DEADLINE_MS = 120_000

type WakeStatus = { attempt: number; state: WakeState }

export function useServerWake(): { state: WakeState; retry(): void } {
  const [status, setStatus] = useState<WakeStatus>({ attempt: 0, state: 'checking' })

  useEffect(() => {
    const startedAt = Date.now()
    let cancelled = false
    let controller: AbortController | undefined
    let pollTimer: ReturnType<typeof setTimeout> | undefined

    const wakingTimer = setTimeout(() => {
      if (!cancelled) setStatus((prev) => ({ ...prev, state: 'waking' }))
    }, WAKING_AFTER_MS)
    const deadlineTimer = setTimeout(() => {
      if (cancelled) return
      setStatus((prev) => ({ ...prev, state: 'failed' }))
      controller?.abort()
    }, DEADLINE_MS)

    function settle(next: WakeState): void {
      if (cancelled) return
      setStatus((prev) => ({ ...prev, state: next }))
      clearTimeout(wakingTimer)
      clearTimeout(deadlineTimer)
    }

    async function poll(): Promise<void> {
      if (cancelled) return
      controller = new AbortController()
      const signal = controller.signal
      let rejectTimer: ReturnType<typeof setTimeout> | undefined
      const timeout = new Promise<never>((_resolve, reject) => {
        rejectTimer = setTimeout(() => {
          controller?.abort()
          reject(new Error('health timeout'))
        }, HEALTH_TIMEOUT_MS)
      })

      try {
        await Promise.race([api.health(signal), timeout])
        settle('ready')
      } catch {
        if (cancelled) return
        if (Date.now() - startedAt >= DEADLINE_MS) {
          settle('failed')
          return
        }
        pollTimer = setTimeout(() => void poll(), POLL_INTERVAL_MS)
      } finally {
        clearTimeout(rejectTimer)
      }
    }

    void poll()

    return () => {
      cancelled = true
      clearTimeout(wakingTimer)
      clearTimeout(deadlineTimer)
      clearTimeout(pollTimer)
      controller?.abort()
    }
  }, [status.attempt])

  const retry = useCallback(() => {
    setStatus((prev) => ({ attempt: prev.attempt + 1, state: 'checking' }))
  }, [])

  return { state: status.state, retry }
}

/** Trạng thái wake do AppLayout truyền qua outlet context; mặc định ready cho trang render độc lập. */
export function useWakeState(): WakeState {
  const context = useOutletContext<{ wake?: WakeState } | undefined>()
  return context?.wake ?? 'ready'
}
