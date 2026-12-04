/** Khung ứng dụng: sidebar + nội dung route, với banner đánh thức máy chủ. */
import { Outlet } from 'react-router'
import Sidebar from '../features/sessions/Sidebar'
import { useAppConfig } from '../features/sessions/useSessions'
import WakeBanner from './WakeBanner'
import { useServerWake } from './useServerWake'

/** Chỉ fetch config khi máy chủ đã trả lời `/api/health`. */
function ReadyConfig() {
  useAppConfig()
  return null
}

export default function AppLayout() {
  const { state, retry } = useServerWake()
  const ready = state === 'ready'

  return (
    <div className="flex h-screen bg-ivory font-sans text-ink">
      <Sidebar ready={ready} />
      <main className="flex min-w-0 flex-1 flex-col">
        <div className="px-4 pt-4">
          <WakeBanner state={state} onRetry={retry} />
        </div>
        {ready && <ReadyConfig />}
        <div className="min-h-0 flex-1">
          <Outlet context={{ wake: state }} />
        </div>
      </main>
    </div>
  )
}
