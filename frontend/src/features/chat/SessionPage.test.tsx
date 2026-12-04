/**
 * Task 8 — màn session /s/:sessionId (TDD).
 * Khi mount gọi `loadFromDetail` trừ khi store đã giữ đúng session này (đang chạy live).
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { SessionDetail } from '../../lib/events'
import { resetDb } from '../../mocks/db'
import { server } from '../../mocks/node'
import { useRunStore } from './run-store'
import { SessionPage } from './SessionPage'

const SESSION_ID = 's1'

const DETAIL: SessionDetail = {
  id: SESSION_ID,
  title: 'Hợp đồng mua bán',
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z',
  counts: { illegal: 0, unfavorable: 0 },
  status: 'done',
  role: 'auto',
  source_name: 'HD-mua-ban.pdf',
  runs: [],
}

let client: QueryClient

// Giữ method gốc để khôi phục sau các test thay mock lên store chung.
const realLoadFromDetail = useRunStore.getState().loadFromDetail

beforeEach(() => {
  localStorage.clear()
  resetDb()
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  server.use(http.get(`/api/sessions/${SESSION_ID}`, () => HttpResponse.json(DETAIL)))
  useRunStore.getState().abort()
  useRunStore.setState({ sessionId: null, runs: [], loadFromDetail: realLoadFromDetail })
})

function renderPage(path = `/s/${SESSION_ID}`) {
  const router = createMemoryRouter([{ path: '/s/:sessionId', element: <SessionPage /> }], {
    initialEntries: [path],
  })
  render(
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
}

describe('SessionPage', () => {
  it('route /s/:sessionId, bố cục chat trái + slot panel phải, khi mount gọi loadFromDetail', async () => {
    const loadFromDetail = vi.fn()
    useRunStore.setState({ loadFromDetail })

    renderPage()

    // panel phải tạm placeholder (TODO nối ReportPanel Task 9)
    expect(await screen.findByTestId('report-panel-slot')).toBeInTheDocument()
    await waitFor(() => expect(loadFromDetail).toHaveBeenCalledTimes(1))
    expect(loadFromDetail).toHaveBeenCalledWith(DETAIL)
    // tên file đọc từ session hiện ở tin nhắn đầu
    expect(await screen.findByText('HD-mua-ban.pdf')).toBeInTheDocument()
  })

  it('nạp session từ detail có một run followup thì hiện đúng câu hỏi hỏi tiếp', async () => {
    const QUESTION = 'Viết lại Điều 8 giúp tôi'
    const detailWithFollowup: SessionDetail = {
      ...DETAIL,
      runs: [
        {
          run_id: 'r1',
          request: { kind: 'initial' },
          events: [{ event: 'run_started', run_id: 'r1', seq: 1, data: { kind: 'initial' } }],
        },
        {
          run_id: 'r2',
          request: { kind: 'followup', text: QUESTION },
          events: [{ event: 'run_started', run_id: 'r2', seq: 1, data: { kind: 'followup' } }],
        },
      ],
    }
    server.use(http.get(`/api/sessions/${SESSION_ID}`, () => HttpResponse.json(detailWithFollowup)))

    renderPage()

    expect(await screen.findByText(QUESTION)).toBeInTheDocument()
  })

  it('store đã giữ đúng session này (đang chạy live): KHÔNG gọi loadFromDetail', async () => {
    const loadFromDetail = vi.fn()
    useRunStore.setState({ sessionId: SESSION_ID, runs: [], loadFromDetail })

    renderPage()

    expect(await screen.findByText('HD-mua-ban.pdf')).toBeInTheDocument()
    // đợi query fetch xong rồi chắc chắn không ai gọi
    await new Promise((r) => setTimeout(r, 50))
    expect(loadFromDetail).not.toHaveBeenCalled()
  })
})
