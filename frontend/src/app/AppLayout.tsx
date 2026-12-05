/**
 * Khung ứng dụng: sidebar + nội dung route, với banner đánh thức máy chủ.
 *
 * Chiều cao đầy khung (`h-screen` + `min-h-0 flex-1`); cuộn nằm trong từng cột, trang không cuộn toàn bộ.
 * Hàng trên cùng chỉ render khi có banner (state khác `ready`) hoặc ở màn hẹp (nút menu).
 *
 * Màn hẹp (dưới 900px): ẩn sidebar tĩnh, hiện nút menu mở `Sheet` từ trái;
 * chọn một session trong sheet thì sheet tự đóng.
 */
import { useState } from 'react'
import { Outlet, useLocation } from 'react-router'
import {
  Sheet,
  SheetContent,
  SheetTitle,
  SheetTrigger,
} from '../components/ui/sheet'
import Sidebar from '../features/sessions/Sidebar'
import { useAppConfig } from '../features/sessions/useSessions'
import { useMediaQuery } from './useMediaQuery'
import WakeBanner from './WakeBanner'
import { useServerWake } from './useServerWake'

/** Chỉ fetch config khi máy chủ đã trả lời `/api/health`. */
function ReadyConfig() {
  useAppConfig()
  return null
}

/** Ngưỡng màn hẹp (px); khớp `max-[899px]` trong Tailwind. */
const NARROW_QUERY = '(max-width: 899px)'

export default function AppLayout() {
  const { state, retry } = useServerWake()
  const ready = state === 'ready'
  const location = useLocation()
  const narrow = useMediaQuery(NARROW_QUERY)

  // Sheet chỉ mở đúng trên trang đã mở nó; chuyển trang (chọn session, rà soát mới...) thì tự đóng.
  const [navOpenPath, setNavOpenPath] = useState<string | null>(null)
  const navOpen = navOpenPath === location.pathname

  // Hàng trên cùng chỉ chiếm chỗ khi có nội dung: banner hoặc nút menu màn hẹp.
  const showHeader = state !== 'ready' || narrow

  return (
    <div className="flex h-screen min-h-0 bg-ivory font-sans text-ink">
      {/* sidebar tĩnh cao đầy khung; dưới 900px ẩn, dùng Sheet */}
      <div className="flex shrink-0 max-[899px]:hidden">
        <Sidebar ready={ready} />
      </div>
      <main className="flex min-h-0 min-w-0 flex-1 flex-col">
        {showHeader && (
          <div className="flex shrink-0 items-center gap-2 px-4 pt-4">
            <Sheet
              open={navOpen}
              onOpenChange={(open) => setNavOpenPath(open ? location.pathname : null)}
            >
              {narrow && (
                <SheetTrigger asChild>
                  <button
                    type="button"
                    aria-label="Mở menu"
                    className="rounded-lg border border-line bg-white px-2.5 py-1.5 text-[15px] leading-none hover:bg-oat"
                  >
                    <span aria-hidden="true">☰</span>
                  </button>
                </SheetTrigger>
              )}
              <SheetContent side="left" className="w-[264px] max-w-[85vw] gap-0 p-0">
                <SheetTitle className="sr-only">Menu điều hướng</SheetTitle>
                <div className="flex min-h-0 flex-1">
                  <Sidebar ready={ready} />
                </div>
              </SheetContent>
            </Sheet>
            <div className="min-w-0 flex-1">
              <WakeBanner state={state} onRetry={retry} />
            </div>
          </div>
        )}
        {ready && <ReadyConfig />}
        <div className="flex min-h-0 flex-1 flex-col">
          <Outlet context={{ wake: state }} />
        </div>
      </main>
    </div>
  )
}
