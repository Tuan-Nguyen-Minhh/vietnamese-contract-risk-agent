/**
 * Task 7 — màn Rà soát mới (TDD: test trước).
 *
 * Render trang trong memory router + QueryClientProvider (QueryClient mới mỗi
 * test). Router thật của Task 6 không được dùng ở đây. Khi cần giả trạng thái
 * đánh thức máy chủ, bọc trang bằng `<Outlet context={{ wake }} />`.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse, type DefaultBodyType } from 'msw'
import { createMemoryRouter, Outlet, RouterProvider, type RouteObject } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { WakeState } from '../../app/useServerWake'
import { api, ApiError } from '../../lib/api'
import { getConfig, getResetsAt, resetDb } from '../../mocks/db'
import { server } from '../../mocks/node'
import { useRunStore } from '../chat/run-store'
import NewReviewPage from './NewReviewPage'

const MB = 1024 * 1024
const FILE_INPUT = /Chọn file hợp đồng/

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

function fileOf(name: string, size: number): File {
  // Dùng byte thật: MSW đọc multipart và cần File hợp lệ khi clone request.
  return new File([new Uint8Array(size)], name)
}

function renderPage(wake?: WakeState) {
  // Không truyền `wake` → context `{ wake: undefined }` → useWakeState() = 'ready'.
  const home: RouteObject = {
    path: '/',
    element: <Outlet context={{ wake }} />,
    children: [{ index: true, element: <NewReviewPage /> }],
  }
  const router = createMemoryRouter(
    [home, { path: '/s/:sessionId', element: <div>Màn session</div> }],
    { initialEntries: ['/'] },
  )
  // applyAccept=false: user-event mặc định lọc theo `accept`, nhưng trình duyệt thật
  // vẫn cho chọn file sai kiểu rồi app tự báo lỗi; test cần verify `validateFile`.
  const user = userEvent.setup({ applyAccept: false })
  render(
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return { router, user }
}

/** Config nạp qua MSW nên input chỉ bấm được sau khi query resolve. */
async function enabledFileInput(): Promise<HTMLElement> {
  const input = await screen.findByLabelText(FILE_INPUT)
  await waitFor(() => expect(input).toBeEnabled())
  return input
}

function quotaError(): HttpResponse<DefaultBodyType> {
  return HttpResponse.json(
    {
      error: {
        code: 'quota_exhausted',
        message: 'Demo đã hết lượt hôm nay',
        resets_at: getResetsAt(),
      },
    },
    { status: 429 },
  )
}

describe('NewReviewPage', () => {
  it('hiện tiêu đề và chip "Để agent đoán" được chọn mặc định', () => {
    renderPage()
    expect(screen.getByRole('heading', { name: 'Hợp đồng này có gì đáng lo?' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Để agent đoán' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('nút "Rà soát" bị disable khi chưa có file', () => {
    renderPage()
    expect(screen.getByRole('button', { name: 'Rà soát' })).toBeDisabled()
  })

  it('upload_enabled = false: vùng upload bị khóa, mẫu vẫn bấm được', async () => {
    server.use(
      http.get('*/api/config', () => HttpResponse.json({ ...getConfig(), upload_enabled: false })),
    )
    const { user, router } = renderPage()

    expect(await screen.findByText('Bản demo hiện chỉ chạy hợp đồng mẫu')).toBeInTheDocument()
    expect(screen.getByLabelText(FILE_INPUT)).toBeDisabled()

    await user.click(await screen.findByRole('button', { name: 'Hợp đồng mua bán' }))
    await waitFor(() => expect(router.state.location.pathname).toMatch(/^\/s\//))
  })

  it('config chưa tải xong thì upload bị khóa, tải xong thì mở', async () => {
    server.use(
      http.get('*/api/config', async () => {
        await new Promise((resolve) => setTimeout(resolve, 40))
        return HttpResponse.json(getConfig())
      }),
    )
    renderPage()
    const input = screen.getByLabelText(FILE_INPUT)
    expect(input).toBeDisabled()
    await waitFor(() => expect(input).toBeEnabled())
  })

  it('không còn checkbox đồng ý; hiện dòng thông báo khi upload_trains_on_data; nút "Rà soát" bật khi có file hợp lệ', async () => {
    const { user } = renderPage()
    await user.upload(await enabledFileInput(), fileOf('HD-mua-ban.pdf', MB))

    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument()
    expect(
      screen.getByText(
        'Nội dung sẽ được gửi tới LLM bên thứ ba và có thể được dùng để huấn luyện. Đừng upload hợp đồng thật.',
      ),
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Rà soát' })).toBeEnabled()
  })

  it('không còn nút "Dán văn bản"', () => {
    renderPage()
    expect(screen.queryByRole('button', { name: 'Dán văn bản' })).not.toBeInTheDocument()
  })

  it('chọn file .png hiện thông báo lỗi và nút vẫn disable', async () => {
    const { user } = renderPage()
    await user.upload(await enabledFileInput(), fileOf('hinh.png', 1024))

    expect(await screen.findByText('Chỉ nhận file .pdf hoặc .docx.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Rà soát' })).toBeDisabled()
  })

  it('chọn file hợp lệ và vai trò Bên mua rồi Rà soát: tạo session đúng role, điều hướng', async () => {
    // jsdom `File.stream()` không tương thích undici khi MSW đọc multipart;
    // handler trả 201 không đọc body để test xác nhận `api.createSession` nhận đúng role.
    server.use(http.post('*/api/sessions', () => HttpResponse.json({ session_id: 's_mua' }, { status: 201 })))
    const createSpy = vi.spyOn(api, 'createSession')
    const { user, router } = renderPage()

    await user.upload(await enabledFileInput(), fileOf('HD-mua-ban.pdf', MB))
    await user.click(screen.getByRole('button', { name: 'Bên mua' }))
    await user.click(screen.getByRole('button', { name: 'Rà soát' }))

    await waitFor(() => expect(router.state.location.pathname).toMatch(/^\/s\//))
    expect(createSpy).toHaveBeenCalledWith(expect.objectContaining({ role: 'ben_mua' }))
  })

  it('bấm Rà soát hai lần liên tiếp chỉ tạo một session', async () => {
    server.use(
      http.post('*/api/sessions', async () => {
        await new Promise((resolve) => setTimeout(resolve, 60))
        return HttpResponse.json({ session_id: 's_cham' }, { status: 201 })
      }),
    )
    const createSpy = vi.spyOn(api, 'createSession')
    const { user } = renderPage()

    await user.upload(await enabledFileInput(), fileOf('HD.pdf', MB))
    const go = screen.getByRole('button', { name: 'Rà soát' })
    fireEvent.click(go)
    fireEvent.click(go)

    expect(go).toBeDisabled()
    await waitFor(() => expect(createSpy).toHaveBeenCalledTimes(1))
  })

  it('bấm mẫu Hợp đồng mua bán: tạo session sales/auto rồi điều hướng', async () => {
    const createSpy = vi.spyOn(api, 'createSession')
    const { user, router } = renderPage()

    await user.click(await screen.findByRole('button', { name: 'Hợp đồng mua bán' }))

    await waitFor(() => expect(router.state.location.pathname).toMatch(/^\/s\//))
    expect(createSpy).toHaveBeenCalledWith({ sampleId: 'sales', role: 'auto' })
  })

  it('file tên het-luot.pdf: hiện hết lượt kèm giờ reset, không điều hướng', async () => {
    // Mock trả 429 khi tên file chứa `het-luot` (mocks/handlers.ts + handlers.test.ts);
    // jsdom + MSW không đọc được multipart file thật, nên giả `api.createSession` trả 429.
    const createSpy = vi
      .spyOn(api, 'createSession')
      .mockRejectedValueOnce(new ApiError(429, 'quota_exhausted', 'Demo đã hết lượt hôm nay', getResetsAt()))
    const { user, router } = renderPage()

    await user.upload(await enabledFileInput(), fileOf('het-luot.pdf', MB))
    await user.click(screen.getByRole('button', { name: 'Rà soát' }))

    expect(await screen.findByText('Demo đã hết lượt hôm nay')).toBeInTheDocument()
    expect(screen.getByText(/\d{2}:\d{2} \d{2}\/\d{2}/)).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/')
    expect(createSpy).toHaveBeenCalledWith(
      expect.objectContaining({ file: expect.objectContaining({ name: 'het-luot.pdf' }) }),
    )
  })

  it('createSession trả 429: hiện hết lượt kèm giờ reset, không điều hướng', async () => {
    server.use(http.post('*/api/sessions', () => quotaError()))
    const { user, router } = renderPage()

    await user.upload(await enabledFileInput(), fileOf('HD.pdf', MB))
    await user.click(screen.getByRole('button', { name: 'Rà soát' }))

    expect(await screen.findByText('Demo đã hết lượt hôm nay')).toBeInTheDocument()
    expect(screen.getByText(/\d{2}:\d{2} \d{2}\/\d{2}/)).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/')
  })

  it('startRun trả 429: cũng hiện hết lượt và không điều hướng', async () => {
    server.use(http.post('*/api/sessions/:id/runs', () => quotaError()))
    const { user, router } = renderPage()

    await user.click(await screen.findByRole('button', { name: 'Hợp đồng mua bán' }))

    expect(await screen.findByText('Demo đã hết lượt hôm nay')).toBeInTheDocument()
    await waitFor(() => expect(router.state.location.pathname).toBe('/'))
  })

  it('máy chủ chưa sẵn sàng thì khóa nút mẫu và nút Rà soát', async () => {
    const { user } = renderPage('waking')

    expect(await screen.findByRole('button', { name: 'Hợp đồng mua bán' })).toBeDisabled()
    await user.upload(await enabledFileInput(), fileOf('HD.pdf', MB))
    expect(screen.getByRole('button', { name: 'Rà soát' })).toBeDisabled()
  })

  it('máy chủ sẵn sàng thì gọi startRun với lượt initial', async () => {
    const startSpy = vi.spyOn(useRunStore.getState(), 'startRun')
    const { user } = renderPage('ready')

    await user.click(await screen.findByRole('button', { name: 'Hợp đồng mua bán' }))

    await waitFor(() =>
      expect(startSpy).toHaveBeenCalledWith(expect.stringMatching(/^s_/), { kind: 'initial' }),
    )
  })
})
