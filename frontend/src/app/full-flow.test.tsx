/**
 * Task 10 — test luồng đầy đủ trên mock API (MSW), `MOCK_DELAY_MS=0`.
 *
 * Luồng chính: bấm mẫu → chạy xong → hỏi tiếp → đổi vai trò (rerun v2)
 * → chuyển session seed → quay lại session, báo cáo và tiến trình cũ còn nguyên.
 * Không ghi nội dung hợp đồng ra log (CLAUDE.md mục 7).
 */
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { queryClient } from '../features/sessions/useSessions'
import { resetDb } from '../mocks/db'
import App from './App'
import { router } from './router'

const SAMPLE_LABEL = 'Hợp đồng mua bán'
const SEED_SESSION_TITLE = 'HĐ thuê nhà Quận 3'
const FOLLOWUP = 'Viết lại Điều 8 giúp tôi'

/** MSW đọc `globalThis.MOCK_DELAY_MS` ở mỗi request. */
function setMockDelay(ms: number): void {
  ;(globalThis as { MOCK_DELAY_MS?: number }).MOCK_DELAY_MS = ms
}

function sidebarNav(): HTMLElement {
  return screen.getByRole('navigation', { name: 'Danh sách rà soát' })
}

/** Tên session bắt đầu bằng tên mẫu (session sau khi chạy lấy tên hợp đồng); không khớp nút "Tùy chọn cho …". */
function sessionNamePattern(label: string): RegExp {
  return new RegExp(`^${label.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}`)
}

beforeEach(async () => {
  localStorage.clear()
  resetDb()
  queryClient.clear()
  setMockDelay(0)
  await router.navigate('/')
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('full flow trên mock API', () => {
  it('mẫu → chạy xong → hỏi tiếp → đổi vai trò → chuyển session → quay lại', async () => {
    const user = userEvent.setup()
    render(<App />)

    // 1. Bấm mẫu "Hợp đồng mua bán" → tới /s/:id, chạy trên fixture.
    const sampleButton = await screen.findByRole('button', { name: SAMPLE_LABEL })
    await user.click(sampleButton)

    await waitFor(() => expect(window.location.pathname).toMatch(/^\/s\/.+/))
    await screen.findByText(/Đã rà soát xong/)

    // tab "Sai luật" đếm 2, "Bất lợi" đếm 3
    await waitFor(() => {
      expect(within(screen.getByRole('tab', { name: /Sai luật/ })).getByText('2')).toBeInTheDocument()
      expect(within(screen.getByRole('tab', { name: /Bất lợi/ })).getByText('3')).toBeInTheDocument()
    })

    // Sidebar có session mới ở nhóm "Hôm nay" với huy hiệu 2 và 3
    await waitFor(() => {
      const nav = sidebarNav()
      expect(within(nav).getByText('Hôm nay')).toBeInTheDocument()
      const row = within(nav).getByRole('button', { name: sessionNamePattern(SAMPLE_LABEL) })
      expect(within(row).getByTitle('Sai luật')).toHaveTextContent('2')
      expect(within(row).getByTitle('Bất lợi')).toHaveTextContent('3')
    })

    // 2. Gửi "Viết lại Điều 8 giúp tôi": câu trả lời của agent, báo cáo vẫn "Bản 1".
    await user.type(screen.getByRole('textbox', { name: 'Hỏi tiếp' }), FOLLOWUP)
    await user.click(screen.getByRole('button', { name: 'Gửi' }))

    await screen.findByText(/Bản viết lại Điều 8\.2/)
    await waitFor(() => expect(screen.getByText('Bản 1')).toBeInTheDocument())
    expect(screen.queryByText('Bản 2')).not.toBeInTheDocument()

    // 3. Đổi vai trò sang "Bên bán": báo cáo thành "Bản 2".
    await user.click(screen.getByRole('button', { name: 'Đổi' }))
    const dialog = await screen.findByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Bên bán' }))
    await user.click(within(dialog).getByRole('button', { name: 'Rà soát lại' }))

    await screen.findByText('Bản 2')

    // 4. Bấm session seed rồi bấm lại session mới: báo cáo vẫn "Bản 2", tiến trình cũ xem lại được.
    await user.click(within(sidebarNav()).getByRole('button', { name: sessionNamePattern(SEED_SESSION_TITLE) }))
    await screen.findByText('Hợp đồng thuê nhà Quận 3')

    await user.click(within(sidebarNav()).getByRole('button', { name: sessionNamePattern(SAMPLE_LABEL) }))
    await screen.findByText('Bản 2')

    // các lượt cũ (initial + followup + rerun) đều render lại
    await waitFor(() => {
      expect(screen.getAllByText(/Đã rà soát xong/).length).toBeGreaterThanOrEqual(3)
    })
  }, 15_000)

  it('màn hẹp dưới 900px: tab Chat / Báo cáo phía trên, nút mở menu', async () => {
    vi.stubGlobal(
      'matchMedia',
      (query: string) => ({
        matches: query.includes('max-width'),
        media: query,
        onchange: null,
        addEventListener: () => undefined,
        removeEventListener: () => undefined,
        addListener: () => undefined,
        removeListener: () => undefined,
        dispatchEvent: () => false,
      }),
    )

    const user = userEvent.setup()
    render(<App />)

    // nút mở menu sidebar trên màn hẹp
    expect(screen.getByRole('button', { name: 'Mở menu' })).toBeInTheDocument()

    const nav = await screen.findByRole('navigation', { name: 'Danh sách rà soát' })
    await user.click(await within(nav).findByRole('button', { name: sessionNamePattern(SEED_SESSION_TITLE) }))

    // hai tab phía trên nội dung: Chat / Báo cáo
    const viewTabs = await screen.findByRole('tablist', { name: 'Khung nhìn' })
    expect(within(viewTabs).getByRole('tab', { name: 'Chat' })).toBeInTheDocument()
    const reportTab = within(viewTabs).getByRole('tab', { name: 'Báo cáo' })

    // mặc định tab Chat; chuyển sang Báo cáo thì hiện panel báo cáo
    expect(within(viewTabs).getByRole('tab', { name: 'Chat' })).toHaveAttribute('aria-selected', 'true')
    await user.click(reportTab)
    expect(await screen.findByRole('tab', { name: /Sai luật/ })).toBeInTheDocument()
  })
})
