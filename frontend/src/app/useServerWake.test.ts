/**
 * Task 6 — đánh thức máy chủ (TDD: test trước, dùng fake timers).
 * File .ts nên dựng phần tử bằng createElement thay vì JSX.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, render, renderHook, screen } from '@testing-library/react'
import { createElement } from 'react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { api } from '../lib/api'
import AppLayout from './AppLayout'
import WakeBanner from './WakeBanner'
import { useServerWake, useWakeState } from './useServerWake'

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
})

function hang(): Promise<void> {
  return new Promise<void>(() => {})
}

describe('useServerWake', () => {
  it('health trả lời ngay thì ready và không hiện banner', async () => {
    vi.useFakeTimers()
    vi.spyOn(api, 'health').mockResolvedValue(undefined)

    const { result } = renderHook(() => useServerWake())
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0)
    })

    expect(result.current.state).toBe('ready')
    const banner = render(
      createElement(WakeBanner, { state: result.current.state, onRetry: result.current.retry }),
    )
    expect(banner.queryByText('Đang khởi động agent, khoảng 1 phút')).not.toBeInTheDocument()
    expect(banner.queryByText('Máy chủ chưa phản hồi')).not.toBeInTheDocument()
  })

  it('health treo 2 giây thì chuyển waking và hiện banner', async () => {
    vi.useFakeTimers()
    vi.spyOn(api, 'health').mockImplementation(hang)

    const { result } = renderHook(() => useServerWake())
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2000)
    })

    expect(result.current.state).toBe('waking')
    const banner = render(
      createElement(WakeBanner, { state: result.current.state, onRetry: result.current.retry }),
    )
    expect(banner.getByText('Đang khởi động agent, khoảng 1 phút')).toBeInTheDocument()
  })

  it('health treo quá 120 giây thì failed kèm nút Thử lại', async () => {
    vi.useFakeTimers()
    vi.spyOn(api, 'health').mockImplementation(hang)

    const { result } = renderHook(() => useServerWake())
    await act(async () => {
      await vi.advanceTimersByTimeAsync(120000)
    })

    expect(result.current.state).toBe('failed')
    const banner = render(
      createElement(WakeBanner, { state: result.current.state, onRetry: result.current.retry }),
    )
    expect(banner.getByText('Máy chủ chưa phản hồi')).toBeInTheDocument()
    expect(banner.getByRole('button', { name: 'Thử lại' })).toBeInTheDocument()
  })

  it('retry() chạy lại từ đầu: failed rồi health trả lời thì ready', async () => {
    vi.useFakeTimers()
    const health = vi.spyOn(api, 'health').mockImplementation(hang)

    const { result } = renderHook(() => useServerWake())
    await act(async () => {
      await vi.advanceTimersByTimeAsync(120000)
    })
    expect(result.current.state).toBe('failed')

    health.mockResolvedValue(undefined)
    act(() => {
      result.current.retry()
    })
    expect(result.current.state).toBe('checking')

    await act(async () => {
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(result.current.state).toBe('ready')
  })

  it('useWakeState trả ready khi không có outlet context', () => {
    const { result } = renderHook(() => useWakeState())
    expect(result.current).toBe('ready')
  })

  it('AppLayout truyền trạng thái wake xuống route con qua outlet context', async () => {
    vi.useFakeTimers()
    vi.spyOn(api, 'health').mockResolvedValue(undefined)

    function Child() {
      return createElement('span', { 'data-testid': 'wake' }, useWakeState())
    }
    const router = createMemoryRouter([
      {
        element: createElement(AppLayout),
        children: [{ path: '/', element: createElement(Child) }],
      },
    ])

    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      createElement(
        QueryClientProvider,
        { client },
        createElement(RouterProvider, { router }),
      ),
    )
    expect(screen.getByTestId('wake')).toHaveTextContent('checking')

    await act(async () => {
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(screen.getByTestId('wake')).toHaveTextContent('ready')
  })
})
