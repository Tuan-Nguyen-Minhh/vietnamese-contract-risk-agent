/**
 * Task 9 — panel báo cáo.
 * Test viết trước (TDD): dựng `RunState` tổng hợp trong store, không dùng hợp đồng thật.
 */
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Assumption, Finding, Metadata } from '../../lib/events'
import { server } from '../../mocks/node'
import { useRunStore, type RunState } from '../chat/run-store'
import { ReportPanel } from './ReportPanel'

// Radix Select cần mấy API không có trong jsdom (chỉ ảnh hưởng bộ chọn phiên bản).
beforeAll(() => {
  Element.prototype.hasPointerCapture = () => false
  Element.prototype.setPointerCapture = () => {}
  Element.prototype.releasePointerCapture = () => {}
  Element.prototype.scrollIntoView = () => {}
})

const METADATA: Metadata = {
  contract_type: 'mua_ban_hang_hoa',
  contract_type_label: 'Mua bán hàng hóa',
  title: 'Hợp đồng mua bán thiết bị số 12/2026/HDMB',
  signed_date: '2026-03-15',
  parties: [
    { id: 'p1', name: 'Công ty TNHH Minh An', role_code: 'ben_mua', is_user: true },
    { id: 'p2', name: 'Công ty CP Thiết bị Bình Phú', role_code: 'ben_ban', is_user: false },
  ],
  user_party: 'ben_mua',
  user_party_guessed: true,
}

const ILLEGAL: Finding = {
  id: 'f1',
  category: 'illegal',
  group: 'L1',
  severity: 'critical',
  title: 'Mức phạt 15% vượt trần 8%',
  clause_id: null,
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

const ASSUMPTION: Assumption = {
  id: 'a1',
  text: 'Bạn là Bên mua — Công ty TNHH Minh An.',
  editable: true,
}

const STATS = {
  steps: 5,
  tool_calls: 10,
  duration_ms: 38000,
  llm_calls: 6,
  tokens_in: 48210,
  tokens_out: 5310,
  models: ['mock/fixture-a'],
  incomplete: false,
  trace_export_errors: 0,
}

function makeRun(overrides: Partial<RunState> = {}): RunState {
  return {
    runId: 'r1',
    kind: 'initial',
    lastSeq: 45,
    status: 'done',
    steps: [],
    metadata: METADATA,
    assumptions: [ASSUMPTION],
    findings: [ILLEGAL, UNFAVORABLE],
    message: '',
    version: 1,
    stats: STATS,
    ...overrides,
  }
}

const initialStore = useRunStore.getState()
const originalStartRun = initialStore.startRun

function setReport(runs: RunState[], sessionId = 's1') {
  useRunStore.setState({ sessionId, runs })
}

function renderPanel(sessionId = 's1') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <ReportPanel sessionId={sessionId} />
    </QueryClientProvider>,
  )
}

afterEach(() => {
  useRunStore.setState(initialStore, true)
})

beforeEach(() => {
  useRunStore.setState({ sessionId: null, runs: [], startRun: originalStartRun })
})

describe('ReportPanel — đầu panel', () => {
  it('hiện tiêu đề serif, loại hợp đồng, ngày ký, vai trò và nhãn phiên bản', () => {
    setReport([makeRun()])
    renderPanel()

    const header = screen.getByRole('banner')
    expect(within(header).getByText(METADATA.title)).toHaveClass('font-serif')
    expect(within(header).getByText('Mua bán hàng hóa')).toBeInTheDocument()
    expect(within(header).getByText('Ký ngày 15/03/2026')).toBeInTheDocument()
    expect(within(header).getByText('Bên mua')).toBeInTheDocument()
    expect(within(header).getByText(/\(agent đoán\)/)).toBeInTheDocument()
    expect(within(header).getByText('Bản 1')).toBeInTheDocument()
  })
})

describe('ReportPanel — tab', () => {
  it('ba tab có số đếm; lỗi illegal ở tab đầu, unfavorable ở tab hai', async () => {
    const user = userEvent.setup()
    setReport([makeRun()])
    renderPanel()

    expect(screen.getByRole('tab', { name: /Sai luật/ })).toHaveTextContent('1')
    expect(screen.getByRole('tab', { name: /Bất lợi/ })).toHaveTextContent('1')
    expect(screen.getByRole('tab', { name: /Giả định/ })).toHaveTextContent('1')

    expect(screen.getByText(ILLEGAL.title)).toBeInTheDocument()
    expect(screen.queryByText(UNFAVORABLE.title)).toBeNull()

    await user.click(screen.getByRole('tab', { name: /Bất lợi/ }))
    expect(await screen.findByText(UNFAVORABLE.title)).toBeInTheDocument()
    expect(screen.queryByText(ILLEGAL.title)).toBeNull()
  })

  it('tab rỗng: "Agent đang tìm…" khi đang chạy', () => {
    setReport([
      makeRun({
        status: 'running',
        version: undefined,
        stats: undefined,
        findings: [],
        assumptions: [],
      }),
    ])
    renderPanel()

    expect(screen.getByText('Agent đang tìm…')).toBeInTheDocument()
  })

  it('tab rỗng: "Không có mục nào trong phần này." khi đã xong', () => {
    setReport([makeRun({ findings: [], assumptions: [] })])
    renderPanel()

    expect(screen.getByText('Không có mục nào trong phần này.')).toBeInTheDocument()
  })

  it('incomplete hiện dải báo cáo chưa hoàn tất', () => {
    setReport([makeRun({ status: 'error' })])
    renderPanel()

    expect(
      screen.getByText('Báo cáo chưa hoàn tất do lượt rà soát bị gián đoạn.'),
    ).toBeInTheDocument()
  })
})

describe('ReportPanel — căn cứ', () => {
  it('tra điều luật theo signed_date của báo cáo', async () => {
    const user = userEvent.setup()
    const urls: string[] = []
    server.events.on('request:start', ({ request }) => {
      if (request.url.includes('/api/laws/article')) urls.push(request.url)
    })

    try {
      setReport([makeRun()])
      renderPanel()

      await user.click(screen.getByRole('button', { name: new RegExp(ILLEGAL.title) }))
      await user.click(screen.getByRole('button', { name: 'Đ.301 Luật Thương mại 2005' }))

      await waitFor(() => expect(urls).toHaveLength(1))
      const url = new URL(urls[0])
      expect(url.searchParams.get('law')).toBe('36/2005/QH11')
      expect(url.searchParams.get('article')).toBe('301')
      expect(url.searchParams.get('date')).toBe('2026-03-15')
    } finally {
      server.events.removeAllListeners('request:start')
    }
  })
})

describe('ReportPanel — đổi vai trò', () => {
  it('chọn Bên bán rồi Rà soát lại gọi rerun với vai trò mới', async () => {
    const user = userEvent.setup()
    const startRun = vi.fn().mockResolvedValue(undefined)
    useRunStore.setState({ startRun })
    setReport([makeRun()])
    renderPanel()

    await user.click(screen.getByRole('button', { name: 'Đổi' }))
    const dialog = await screen.findByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Bên bán' }))
    await user.click(within(dialog).getByRole('button', { name: 'Rà soát lại' }))

    expect(startRun).toHaveBeenCalledWith('s1', { kind: 'rerun', role: 'ben_ban' })
  })
})

describe('ReportPanel — giả định', () => {
  it('sửa giả định rồi lưu gọi rerun với edits', async () => {
    const user = userEvent.setup()
    const startRun = vi.fn().mockResolvedValue(undefined)
    useRunStore.setState({ startRun })
    setReport([makeRun()])
    renderPanel()

    await user.click(screen.getByRole('tab', { name: /Giả định/ }))
    expect(screen.getByText(ASSUMPTION.text)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Sửa giả định này' }))
    const input = screen.getByRole('textbox')
    await user.clear(input)
    await user.type(input, 'Bạn là Bên bán')
    await user.click(screen.getByRole('button', { name: 'Lưu' }))

    expect(startRun).toHaveBeenCalledWith('s1', {
      kind: 'rerun',
      edits: [{ assumption_id: 'a1', value: 'Bạn là Bên bán' }],
    })
  })
})

describe('ReportPanel — phiên bản', () => {
  it('có từ hai phiên bản thì chọn xem lại bản cũ và ẩn nút sửa, nút đổi vai trò', async () => {
    const user = userEvent.setup()
    setReport([
      makeRun({ runId: 'r1', version: 1, findings: [ILLEGAL] }),
      makeRun({ runId: 'r2', version: 2, findings: [UNFAVORABLE] }),
    ])
    renderPanel()

    const trigger = screen.getByRole('combobox', { name: 'Phiên bản báo cáo' })
    expect(trigger).toHaveTextContent('Bản 2')

    await user.click(trigger)
    await user.click(await screen.findByRole('option', { name: 'Bản 1' }))

    expect(await screen.findByText(ILLEGAL.title)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Đổi' })).toBeNull()

    await user.click(screen.getByRole('tab', { name: /Giả định/ }))
    expect(screen.getByText(ASSUMPTION.text)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Sửa giả định này' })).toBeNull()
  })

  it('chỉ một phiên bản thì không có bộ chọn', () => {
    setReport([makeRun()])
    renderPanel()

    expect(screen.queryByRole('combobox', { name: 'Phiên bản báo cáo' })).toBeNull()
  })
})

describe('ReportPanel — chân panel', () => {
  it('luôn có dòng miễn trừ trách nhiệm', () => {
    setReport([makeRun()])
    renderPanel()

    expect(
      screen.getByText(
        'Mọi trích dẫn luật đã được đối chiếu nguyên văn. Báo cáo chỉ mang tính tham khảo, không thay thế tư vấn của luật sư.',
      ),
    ).toBeInTheDocument()
  })
})
