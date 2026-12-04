/**
 * Task 5 — hook dữ liệu TanStack Query (useSessions.ts).
 * Test viết trước (TDD): MSW node server + QueryClientProvider riêng cho test.
 */
import { describe, expect, it, beforeEach } from 'vitest'
import { renderHook, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { server } from '../../mocks/node'
import {
  useAppConfig,
  useArticle,
  useCreateSession,
  useDeleteSession,
  useRenameSession,
  useSession,
  useSessions,
} from './useSessions'
import { api } from '../../lib/api'

function makeWrapper(client: QueryClient) {
  return function Wrapper({ children }: { children: ReactNode }) {
    return <QueryClientProvider client={client}>{children}</QueryClientProvider>
  }
}

let client: QueryClient

beforeEach(() => {
  localStorage.clear()
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
})

describe('hook dữ liệu session', () => {
  it('useSessions: query key ["sessions"], trả SessionSummary[]', async () => {
    const { result } = renderHook(() => useSessions(), { wrapper: makeWrapper(client) })

    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    expect(Array.isArray(result.current.data)).toBe(true)
    expect(client.getQueryData(['sessions'])).toEqual(result.current.data)
  })

  it('useSession(id): query key ["session", id]', async () => {
    const { session_id } = await api.createSession({ sampleId: 'sales', role: 'auto' })

    const { result } = renderHook(() => useSession(session_id), { wrapper: makeWrapper(client) })

    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    expect(result.current.data?.id).toBe(session_id)
    expect(client.getQueryData(['session', session_id])).toEqual(result.current.data)
  })

  it('useCreateSession: tạo session qua mutation', async () => {
    const { result } = renderHook(() => useCreateSession(), { wrapper: makeWrapper(client) })

    const created = await result.current.mutateAsync({ sampleId: 'labor', role: 'nguoi_lao_dong' })
    expect(created.session_id).toBeTruthy()
  })

  it('useRenameSession: đổi tên', async () => {
    const { session_id } = await api.createSession({ sampleId: 'sales', role: 'auto' })
    const { result } = renderHook(() => useRenameSession(), { wrapper: makeWrapper(client) })

    await result.current.mutateAsync({ id: session_id, title: 'Tên mới' })

    const detail = await api.getSession(session_id)
    expect(detail.title).toBe('Tên mới')
  })

  it('useDeleteSession: xóa session', async () => {
    const { session_id } = await api.createSession({ sampleId: 'sales', role: 'auto' })
    const { result } = renderHook(() => useDeleteSession(), { wrapper: makeWrapper(client) })

    await result.current.mutateAsync(session_id)

    await expect(api.getSession(session_id)).rejects.toMatchObject({ status: 404 })
  })
})

describe('hook khác', () => {
  it('useArticle(law, article, date): query key ["article", law, article, date], gửi date', async () => {
    let seenDate: string | null = null
    server.events.on('request:start', ({ request }) => {
      const url = new URL(request.url)
      if (url.pathname.endsWith('/api/laws/article')) seenDate = url.searchParams.get('date')
    })
    const { result } = renderHook(() => useArticle('36/2005/QH11', '301', '2026-03-15'), {
      wrapper: makeWrapper(client),
    })

    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    expect(result.current.data?.law_label).toContain('Luật Thương mại')
    expect(client.getQueryData(['article', '36/2005/QH11', '301', '2026-03-15'])).toEqual(
      result.current.data,
    )
    expect(seenDate).toBe('2026-03-15')
    server.events.removeAllListeners()
  })

  it('useAppConfig: query key ["config"]', async () => {
    const { result } = renderHook(() => useAppConfig(), { wrapper: makeWrapper(client) })

    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    expect(result.current.data?.upload_max_bytes).toBe(2_097_152)
    expect(client.getQueryData(['config'])).toEqual(result.current.data)
  })
})
