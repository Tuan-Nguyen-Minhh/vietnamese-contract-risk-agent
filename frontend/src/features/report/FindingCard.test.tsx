/**
 * Task 9 — thẻ lỗi và popover căn cứ pháp lý.
 * Test viết trước (TDD): dựng `Finding` tổng hợp, không dùng hợp đồng thật.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { HttpResponse, http } from 'msw'
import type { Finding } from '../../lib/events'
import { server } from '../../mocks/node'
import { FindingCard } from './FindingCard'

const ILLEGAL: Finding = {
  id: 'f1',
  category: 'illegal',
  group: 'L1',
  severity: 'critical',
  title: 'Mức phạt 15% vượt trần 8%',
  clause_id: 'c8',
  location: 'Điều 8.2',
  quote: 'Bên vi phạm nghĩa vụ giao hàng phải chịu phạt 15% giá trị hợp đồng.',
  legal_basis: [{ law: '36/2005/QH11', article: '301', label: 'Đ.301 Luật Thương mại 2005' }],
  disadvantaged_parties: [],
  explanation: 'Mức phạt vượt trần 8%. Phần vượt sẽ không được tòa án chấp nhận.',
  suggestion: 'Bên vi phạm nghĩa vụ giao hàng phải chịu phạt 8% giá trị phần hàng hóa giao chậm.',
  confidence: 'high',
  source: 'rule',
  rule_id: null,
}

const UNFAVORABLE: Finding = {
  ...ILLEGAL,
  id: 'f2',
  category: 'unfavorable',
  group: 'B1',
  severity: 'medium',
  title: 'Chỉ Bên bán được đơn phương chấm dứt',
  location: 'Điều 11',
  quote: 'Bên bán có quyền đơn phương chấm dứt hợp đồng bằng văn bản báo trước 07 ngày.',
  legal_basis: [],
  disadvantaged_parties: ['p1'],
  explanation: 'Bên mua không có quyền tương ứng.',
  suggestion: 'Bổ sung quyền chấm dứt cho Bên mua.',
  confidence: 'medium',
  source: 'llm',
  rule_id: null,
}

function renderCard(finding: Finding, signedDate?: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <FindingCard finding={finding} signedDate={signedDate} />
    </QueryClientProvider>,
  )
}

function expand(finding: Finding) {
  fireEvent.click(screen.getByRole('button', { name: new RegExp(finding.title) }))
}

beforeEach(() => {
  vi.restoreAllMocks()
})

describe('FindingCard', () => {
  it('mặc định thu gọn: chỉ hiện vị trí và tiêu đề', () => {
    renderCard(ILLEGAL)

    expect(screen.getByText('Điều 8.2')).toBeInTheDocument()
    expect(screen.getByText(ILLEGAL.title)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: new RegExp(ILLEGAL.title) })).toHaveAttribute(
      'aria-expanded',
      'false',
    )
    expect(screen.queryByText(ILLEGAL.explanation)).toBeNull()
    expect(screen.queryByRole('button', { name: 'Sao chép' })).toBeNull()
  })

  it('bấm thì mở: trích dẫn serif, giải thích, căn cứ và đề xuất viết lại', () => {
    renderCard(ILLEGAL)
    expand(ILLEGAL)

    const quote = screen.getByText(/^“Bên vi phạm nghĩa vụ giao hàng/)
    expect(quote).toHaveClass('font-serif')
    expect(quote).toHaveTextContent(`“${ILLEGAL.quote}”`)

    expect(screen.getByText(ILLEGAL.explanation)).toBeInTheDocument()
    expect(screen.getByText('Căn cứ:')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Đ.301 Luật Thương mại 2005' })).toBeInTheDocument()
    expect(screen.getByText('Đề xuất viết lại:')).toBeInTheDocument()
    expect(screen.getByText(ILLEGAL.suggestion)).toBeInTheDocument()

    expect(
      screen.getByText('Nên hỏi ý kiến luật sư về điều khoản này trước khi ký.'),
    ).toHaveClass('text-[13px]', 'text-rose-ink')
  })

  it('thẻ unfavorable không có khuyến nghị hỏi luật sư', () => {
    renderCard(UNFAVORABLE)
    expand(UNFAVORABLE)

    expect(screen.getByText(UNFAVORABLE.explanation)).toBeInTheDocument()
    expect(
      screen.queryByText('Nên hỏi ý kiến luật sư về điều khoản này trước khi ký.'),
    ).toBeNull()
  })

  it('bấm "Sao chép" chép đề xuất và đổi nhãn thành "Đã sao chép"', async () => {
    const writeText = vi
      .fn<(text: string) => Promise<void>>()
      .mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText },
    })

    renderCard(ILLEGAL)
    expand(ILLEGAL)
    fireEvent.click(screen.getByRole('button', { name: 'Sao chép' }))

    await waitFor(() => expect(writeText).toHaveBeenCalledWith(ILLEGAL.suggestion))
    expect(await screen.findByRole('button', { name: 'Đã sao chép' })).toBeInTheDocument()
  })

  it('nền thẻ: bg-rose cho illegal, bg-apricot cho unfavorable', () => {
    const { unmount } = renderCard(ILLEGAL)
    expect(screen.getByText(ILLEGAL.title).closest('[data-category]')).toHaveClass('bg-rose')
    unmount()

    renderCard(UNFAVORABLE)
    expect(screen.getByText(UNFAVORABLE.title).closest('[data-category]')).toHaveClass(
      'bg-apricot',
    )
  })

  it('bấm căn cứ thì tải nguyên văn điều luật và hiện nhãn, hiệu lực, nội dung', async () => {
    renderCard(ILLEGAL)
    expand(ILLEGAL)

    fireEvent.click(screen.getByRole('button', { name: 'Đ.301 Luật Thương mại 2005' }))

    expect(await screen.findByText('Hiệu lực đến 31/12/2027')).toBeInTheDocument()
    expect(screen.getByText(/không quá 8% giá trị phần nghĩa vụ hợp đồng bị vi phạm/)).toBeInTheDocument()
  })

  it('lỗi tải điều luật hiện "Không tải được nguyên văn điều luật."', async () => {
    server.use(
      http.get('*/api/laws/article', () =>
        HttpResponse.json(
          { error: { code: 'internal', message: 'lỗi' } },
          { status: 500 },
        ),
      ),
    )

    renderCard(ILLEGAL)
    expand(ILLEGAL)
    fireEvent.click(screen.getByRole('button', { name: 'Đ.301 Luật Thương mại 2005' }))

    expect(await screen.findByText('Không tải được nguyên văn điều luật.')).toBeInTheDocument()
  })
})
