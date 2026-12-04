/**
 * Task 6 — sidebar session (TDD: test trước).
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '../../lib/api'
import type { SessionSummary } from '../../lib/events'
import { resetDb } from '../../mocks/db'
import { server } from '../../mocks/node'
import Sidebar from './Sidebar'

let client: QueryClient

beforeEach(() => {
  localStorage.clear()
  resetDb()
  client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
})

afterEach(() => {
  vi.restoreAllMocks()
})

function renderSidebar(path = '/') {
  const router = createMemoryRouter(
    [
      { path: '/', element: <Sidebar /> },
      {
        path: '/s/:sessionId',
        element: (
          <>
            <Sidebar />
            <div data-testid="outlet" />
          </>
        ),
      },
    ],
    { initialEntries: [path] },
  )
  const user = userEvent.setup()
  render(
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return { router, user }
}

function rowOf(title: string): HTMLElement {
  const item = screen.getByText(title).closest('[data-testid="session-row"]')
  if (item === null) throw new Error(`Không tìm thấy dòng session: ${title}`)
  return item as HTMLElement
}

describe('Sidebar', () => {
  it('render session seed với huy hiệu số lỗi', async () => {
    renderSidebar()

    const labor = await screen.findByText('HĐ lao động Công ty ABC')
    expect(screen.getByText('HĐ thuê nhà Quận 3')).toBeInTheDocument()
    expect(within(labor.closest('[data-testid="session-row"]') as HTMLElement).getByText('1')).toBeInTheDocument()
    expect(within(rowOf('HĐ thuê nhà Quận 3')).getByText('2')).toBeInTheDocument()
  })

  it('bấm "Rà soát mới" điều hướng tới /', async () => {
    const { router, user } = renderSidebar('/s/s_seed_1')

    await user.click(screen.getByRole('button', { name: 'Rà soát mới' }))

    expect(router.state.location.pathname).toBe('/')
  })

  it('menu Xóa hỏi xác nhận; Hủy không gọi API, Xóa thì xóa session', async () => {
    const del = vi.spyOn(api, 'deleteSession')
    const { user } = renderSidebar()

    const title = 'HĐ thuê nhà Quận 3'
    const row = rowOf(await findTitle(title))
    await user.click(within(row).getByRole('button', { name: /Tùy chọn/ }))
    await user.click(await screen.findByRole('menuitem', { name: 'Xóa' }))

    expect(
      screen.getByText('Xóa rà soát này? Hợp đồng và báo cáo sẽ bị xóa vĩnh viễn.'),
    ).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Hủy' }))
    expect(del).not.toHaveBeenCalled()
    expect(screen.getByText(title)).toBeInTheDocument()

    await user.click(within(row).getByRole('button', { name: /Tùy chọn/ }))
    await user.click(await screen.findByRole('menuitem', { name: 'Xóa' }))
    await user.click(screen.getByRole('button', { name: 'Xóa' }))

    await waitFor(() => expect(screen.queryByText(title)).not.toBeInTheDocument())
    expect(del).toHaveBeenCalledTimes(1)
  })

  it('xóa đúng session đang mở thì điều hướng về /', async () => {
    const { router, user } = renderSidebar('/s/s_seed_1')
    const title = 'HĐ lao động Công ty ABC'

    const row = rowOf(await findTitle(title))
    await user.click(within(row).getByRole('button', { name: /Tùy chọn/ }))
    await user.click(await screen.findByRole('menuitem', { name: 'Xóa' }))
    await user.click(screen.getByRole('button', { name: 'Xóa' }))

    await waitFor(() => expect(router.state.location.pathname).toBe('/'))
    expect(screen.queryByText(title)).not.toBeInTheDocument()
  })

  it('xóa session khác thì giữ nguyên trang', async () => {
    const current = '/s/s_seed_1'
    const { router, user } = renderSidebar(current)
    const title = 'HĐ thuê nhà Quận 3'

    const row = rowOf(await findTitle(title))
    await user.click(within(row).getByRole('button', { name: /Tùy chọn/ }))
    await user.click(await screen.findByRole('menuitem', { name: 'Xóa' }))
    await user.click(screen.getByRole('button', { name: 'Xóa' }))

    await waitFor(() => expect(screen.queryByText(title)).not.toBeInTheDocument())
    expect(router.state.location.pathname).toBe(current)
  })

  it('Đổi tên sửa tại chỗ, Enter lưu', async () => {
    const { user } = renderSidebar()

    const row = rowOf(await findTitle('HĐ thuê nhà Quận 3'))
    await user.click(within(row).getByRole('button', { name: /Tùy chọn/ }))
    await user.click(await screen.findByRole('menuitem', { name: 'Đổi tên' }))

    const input = within(row).getByRole('textbox', { name: /Tên phiên rà soát/ })
    await user.clear(input)
    await user.type(input, 'HĐ thuê nhà Quận 7{Enter}')

    await waitFor(() => expect(screen.getByText('HĐ thuê nhà Quận 7')).toBeInTheDocument())
    expect((await api.listSessions()).some((item) => item.title === 'HĐ thuê nhà Quận 7')).toBe(true)
  })

  it('Đổi tên, Esc hủy', async () => {
    const { user } = renderSidebar()

    const title = 'HĐ lao động Công ty ABC'
    const row = rowOf(await findTitle(title))
    await user.click(within(row).getByRole('button', { name: /Tùy chọn/ }))
    await user.click(await screen.findByRole('menuitem', { name: 'Đổi tên' }))

    const input = within(row).getByRole('textbox', { name: /Tên phiên rà soát/ })
    await user.clear(input)
    await user.type(input, 'Tên tạm{Escape}')

    expect(screen.getByText(title)).toBeInTheDocument()
    expect(within(row).queryByRole('textbox')).not.toBeInTheDocument()
  })

  it('tên dài bị cắt bằng truncate, huy badge vẫn nằm trong dòng', async () => {
    const title = 'Hợp đồng '.repeat(25).trim() // 200+ ký tự
    const longSession: SessionSummary = {
      id: 's_long',
      title,
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
      counts: { illegal: 3, unfavorable: 0 },
      status: 'incomplete',
    }
    server.use(http.get('*/api/sessions', () => HttpResponse.json([longSession])))

    renderSidebar()

    const name = await screen.findByText(title)
    expect(name).toHaveClass('truncate')
    const row = name.closest('[data-testid="session-row"]') as HTMLElement
    expect(within(row).getByText('3')).toBeInTheDocument()
    expect(within(row).getByText('chưa hoàn tất')).toBeInTheDocument()
  })

  it('session interrupted hiện nhãn "chưa hoàn tất"; chân sidebar có dòng miễn trừ', async () => {
    renderSidebar()

    const row = rowOf(await findTitle('HĐ mua bán thiết bị (gián đoạn)'))
    expect(within(row).getByText('chưa hoàn tất')).toBeInTheDocument()
    expect(
      screen.getByText('Không cần đăng nhập. Hợp đồng và báo cáo tự xóa sau 7 ngày.'),
    ).toBeInTheDocument()
  })
})

async function findTitle(title: string): Promise<string> {
  await screen.findByText(title)
  return title
}
