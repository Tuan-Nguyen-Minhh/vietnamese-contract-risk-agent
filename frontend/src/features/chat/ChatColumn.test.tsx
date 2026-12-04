/**
 * Task 8 — cột chat (TDD: test trước).
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { SessionDetail } from '../../lib/events'
import { server } from '../../mocks/node'
import { resetDb } from '../../mocks/db'
import type { RunState } from './run-reducer'
import { useRunStore } from './run-store'
import { ChatColumn } from './ChatColumn'

const SESSION_ID = 's1'

const DETAIL: SessionDetail = {
  id: SESSION_ID,
  title: 'Hợp đồng mua bán thiết bị số 12/2026/HĐMB',
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z',
  counts: { illegal: 2, unfavorable: 3 },
  status: 'done',
  role: 'ben_mua',
  source_name: 'HD-mua-ban.pdf',
  runs: [],
}

function makeRun(partial: Partial<RunState>): RunState {
  return {
    runId: 'r1',
    kind: 'initial',
    lastSeq: 1,
    status: 'done',
    steps: [],
    assumptions: [],
    findings: [],
    message: '',
    ...partial,
  }
}

let client: QueryClient

beforeEach(() => {
  localStorage.clear()
  resetDb()
  client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  server.use(
    http.get(`/api/sessions/${SESSION_ID}`, () => HttpResponse.json(DETAIL)),
  )
  useRunStore.getState().abort()
  useRunStore.setState({ sessionId: SESSION_ID, runs: [] })
})

function renderColumn() {
  const user = userEvent.setup()
  render(
    <QueryClientProvider client={client}>
      <ChatColumn sessionId={SESSION_ID} />
    </QueryClientProvider>,
  )
  return { user }
}

describe('ChatColumn', () => {
  it('tin nhắn đầu tiên của người dùng hiện tên file và "Vai trò: …"', async () => {
    renderColumn()

    expect(await screen.findByText('HD-mua-ban.pdf')).toBeInTheDocument()
    expect(await screen.findByText(/Vai trò:\s*Bên mua/)).toBeInTheDocument()
  })

  it('run đang chạy: ô nhập disable, placeholder "Agent đang rà soát…"', () => {
    useRunStore.setState({ runs: [makeRun({ status: 'running' })] })
    renderColumn()

    const input = screen.getByRole('textbox')
    expect(input).toBeDisabled()
    expect(input).toHaveAttribute('placeholder', 'Agent đang rà soát…')
  })

  it('run đã xong: placeholder "Hỏi tiếp, ví dụ: Viết lại Điều 8 giúp tôi", ô nhập bật', () => {
    useRunStore.setState({ runs: [makeRun({ status: 'done' })] })
    renderColumn()

    const input = screen.getByRole('textbox')
    expect(input).toBeEnabled()
    expect(input).toHaveAttribute('placeholder', 'Hỏi tiếp, ví dụ: Viết lại Điều 8 giúp tôi')
  })

  it('Enter gửi startRun(id, { kind: "followup", text }); Shift+Enter xuống dòng không gửi', async () => {
    const startRun = vi.fn().mockResolvedValue(undefined)
    useRunStore.setState({ runs: [makeRun({ status: 'done' })], startRun })
    const { user } = renderColumn()

    const input = screen.getByRole('textbox')
    await user.type(input, 'Viết lại Điều 8 giúp tôi')
    await user.keyboard('{Shift>}{Enter}{/Shift}')
    expect(startRun).not.toHaveBeenCalled()

    await user.keyboard('{Enter}')
    expect(startRun).toHaveBeenCalledTimes(1)
    expect(startRun).toHaveBeenCalledWith(SESSION_ID, { kind: 'followup', text: 'Viết lại Điều 8 giúp tôi' })
  })

  it('run lỗi hiện thẻ lỗi với error.message và nút "Thử lại"; bấm gọi lại startRun với request của run lỗi', async () => {
    const startRun = vi.fn().mockResolvedValue(undefined)
    useRunStore.setState({
      startRun,
      runs: [
        makeRun({
          status: 'error',
          kind: 'initial',
          request: { kind: 'initial' },
          error: { code: 'llm_unavailable', message: 'Agent gặp lỗi khi tra cứu luật', retryable: true },
          findings: [],
        }),
      ],
    })
    const { user } = renderColumn()

    expect(screen.getByText('Agent gặp lỗi khi tra cứu luật')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Thử lại' }))

    expect(startRun).toHaveBeenCalledWith(SESSION_ID, { kind: 'initial' })
  })

  it('run lỗi không có run.request thì không hiện nút "Thử lại"', () => {
    useRunStore.setState({
      runs: [
        makeRun({
          status: 'error',
          error: { code: 'stream_ended', message: 'Kết nối bị gián đoạn', retryable: true },
        }),
      ],
    })
    renderColumn()

    expect(screen.getByText('Kết nối bị gián đoạn')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Thử lại' })).not.toBeInTheDocument()
  })

  it('run lỗi kind followup bấm "Thử lại" gọi startRun với đúng request followup của run đó', async () => {
    const startRun = vi.fn().mockResolvedValue(undefined)
    const request = { kind: 'followup' as const, text: 'Viết lại Điều 8 giúp tôi' }
    useRunStore.setState({
      startRun,
      runs: [
        makeRun({
          runId: 'r1',
          kind: 'initial',
          request: { kind: 'initial' },
        }),
        makeRun({
          runId: 'r2',
          kind: 'followup',
          status: 'error',
          request,
          error: { code: 'llm_unavailable', message: 'Agent gặp lỗi', retryable: true },
        }),
      ],
    })
    const { user } = renderColumn()

    await user.click(screen.getByRole('button', { name: 'Thử lại' }))

    expect(startRun).toHaveBeenCalledWith(SESSION_ID, request)
  })

  it('message của agent render trong AgentMessage với font-serif, Markdown được render', () => {
    useRunStore.setState({
      runs: [makeRun({ message: 'Tôi tìm thấy **2 điều khoản sai luật** và 3 điểm bất lợi.' })],
    })
    renderColumn()

    const bold = screen.getByText('2 điều khoản sai luật')
    expect(bold.tagName).toBe('STRONG')
    const container = bold.closest('.font-serif')
    expect(container).not.toBeNull()
  })
})

