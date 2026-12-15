/**
 * Task 8 — khối tiến trình agent (TDD: test trước).
 */
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import type { RunState } from './run-reducer'
import { ProgressBlock } from './ProgressBlock'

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

function makeRun(partial: Partial<RunState>): RunState {
  return {
    runId: 'r1',
    kind: 'initial',
    lastSeq: 1,
    status: 'running',
    steps: [],
    assumptions: [],
    findings: [],
    message: '',
    ...partial,
  }
}

describe('ProgressBlock', () => {
  it('run đang chạy: tiêu đề "Agent đang rà soát", mỗi bước có tên, mỗi tool call hiện việc đang làm bằng tiếng Việt + args_summary, không hiện tên tool, bước đang chạy aria-busy', () => {
    render(
      <ProgressBlock
        run={makeRun({
          status: 'running',
          steps: [
            {
              step: 'B1',
              title: 'Đọc hợp đồng',
              status: 'done',
              tools: [
                { call_id: 'c1', tool: 'read_contract', args_summary: 'HD-mua-ban.pdf, 6 trang', status: 'ok' },
              ],
            },
            {
              step: 'B2',
              title: 'Lập kế hoạch kiểm tra',
              status: 'running',
              tools: [
                { call_id: 'c2', tool: 'search_law', args_summary: 'luật có hiệu lực ngày 15/03/2026', status: 'running' },
              ],
            },
          ],
        })}
      />,
    )

    expect(screen.getByText('Agent đang rà soát')).toBeInTheDocument()
    expect(screen.getByText('Đọc hợp đồng')).toBeInTheDocument()
    expect(screen.getByText('Lập kế hoạch kiểm tra')).toBeInTheDocument()
    expect(screen.getByText('Đọc file')).toBeInTheDocument()
    expect(screen.getByText('HD-mua-ban.pdf, 6 trang')).toBeInTheDocument()
    expect(screen.getByText('Tra cứu luật')).toBeInTheDocument()
    expect(screen.getByText('luật có hiệu lực ngày 15/03/2026')).toBeInTheDocument()
    expect(screen.queryByText(/read_contract|search_law/)).not.toBeInTheDocument()

    const runningStep = screen.getByText('Lập kế hoạch kiểm tra').closest('[aria-busy]')
    expect(runningStep).toHaveAttribute('aria-busy', 'true')
  })

  it('run xong: mặc định thu gọn, tiêu đề "Đã rà soát xong: 5 bước, 10 lần gọi công cụ, 38 giây", bấm mở ra', async () => {
    const user = userEvent.setup()
    render(
      <ProgressBlock
        run={makeRun({
          status: 'done',
          stats: STATS,
          steps: [
            { step: 'B1', title: 'Đọc hợp đồng', status: 'done', tools: [] },
            { step: 'B2', title: 'Lập kế hoạch kiểm tra', status: 'done', tools: [] },
          ],
        })}
      />,
    )

    const header = screen.getByRole('button', { name: /Đã rà soát xong: 5 bước, 10 lần gọi công cụ, 38 giây/ })
    expect(header).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByText('Đọc hợp đồng')).not.toBeInTheDocument()

    await user.click(header)

    expect(header).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByText('Đọc hợp đồng')).toBeInTheDocument()
    expect(screen.getByText('Lập kế hoạch kiểm tra')).toBeInTheDocument()
  })

  it('tool call xong: kết quả tách khỏi đầu vào bằng "→"; tool lạ hiện nhãn chung, không lộ tên', () => {
    render(
      <ProgressBlock
        run={makeRun({
          steps: [
            {
              step: 'B3',
              title: 'Tìm điều khoản sai luật',
              status: 'running',
              tools: [
                { call_id: 'c1', tool: 'search_law', args_summary: 'thẩm quyền ký kết', status: 'ok', summary: 'Đ.141–142 Bộ luật Dân sự' },
                { call_id: 'c2', tool: 'some_new_tool', args_summary: 'x', status: 'running' },
              ],
            },
          ],
        })}
      />,
    )

    const item = screen.getByText('thẩm quyền ký kết').closest('li') as HTMLElement
    expect(item).toHaveTextContent('Tra cứu luật thẩm quyền ký kết → Đ.141–142 Bộ luật Dân sự')
    expect(screen.getByText('Gọi công cụ')).toBeInTheDocument()
    expect(screen.queryByText('some_new_tool')).not.toBeInTheDocument()
  })

  it('tool call failed hiện nhãn "lỗi" màu rose-ink', () => {
    render(
      <ProgressBlock
        run={makeRun({
          steps: [
            {
              step: 'B3',
              title: 'Tìm điều khoản sai luật',
              status: 'running',
              tools: [{ call_id: 'c1', tool: 'search_law', args_summary: 'thẩm quyền ký kết', status: 'failed' }],
            },
          ],
        })}
      />,
    )

    const label = screen.getByText('lỗi')
    expect(label.className).toContain('rose-ink')
  })

  it('bước xong có badge sage, bước đang chạy có badge lav', () => {
    render(
      <ProgressBlock
        run={makeRun({
          steps: [
            { step: 'B1', title: 'Đọc hợp đồng', status: 'done', tools: [] },
            { step: 'B2', title: 'Lập kế hoạch kiểm tra', status: 'running', tools: [] },
          ],
        })}
      />,
    )

    const doneStep = screen.getByText('Đọc hợp đồng').closest('li, [data-status]') as HTMLElement
    const runningStep = screen.getByText('Lập kế hoạch kiểm tra').closest('li, [data-status]') as HTMLElement
    expect(doneStep.querySelector('.bg-sage')).not.toBeNull()
    expect(runningStep.querySelector('.bg-lav')).not.toBeNull()
  })
})
