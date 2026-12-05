/**
 * Task 8 — khối tiến trình agent.
 *
 * `ProgressBlock({ run: RunState })`:
 * - Đang chạy: tiêu đề "Agent đang rà soát", mặc định mở; mỗi bước có tên,
 *   bước đang chạy `aria-busy="true"`, mỗi tool call hiện việc đang làm bằng
 *   tiếng Việt (`lib/tool-labels.ts`, không hiện tên tool) + `args_summary`,
 *   kết quả sau dấu "→".
 * - Bước xong badge `sage`, bước đang chạy badge `lav` có chấm nhấp nháy
 *   (tắt khi `prefers-reduced-motion`, xem index.css).
 * - Tool call `failed` hiện nhãn "lỗi" màu `rose-ink`.
 * - Run xong/ lỗi: mặc định thu gọn; khi xong tiêu đề
 *   "Đã rà soát xong: {n} bước, {n} lần gọi công cụ, {giây} giây". Bấm mở lại.
 * Không ghi log nội dung hợp đồng (CLAUDE.md mục 7).
 */
import { useState } from 'react'
import { toolLabel } from '../../lib/tool-labels'
import type { RunState, StepState, ToolCallState } from './run-reducer'

type Props = { run: RunState }

export function ProgressBlock({ run }: Props) {
  const isRunning = run.status === 'running'
  // null = chưa ai bấm: đang chạy thì mở, kết thúc thì thu gọn.
  const [override, setOverride] = useState<boolean | null>(null)
  const open = override ?? isRunning

  const title = isRunning
    ? 'Agent đang rà soát'
    : run.status === 'done'
      ? doneTitle(run)
      : 'Đã dừng giữa chừng'

  return (
    <section
      className="progress my-3 overflow-hidden rounded-[14px] border border-line bg-white"
      aria-label="Tiến trình agent"
    >
      <button
        type="button"
        className="flex w-full items-center gap-2 px-3.5 py-2.5 text-left text-sm"
        aria-expanded={open}
        onClick={() => setOverride(!open)}
      >
        <span aria-hidden className={open ? 'text-ink-2' : '-rotate-90 text-ink-2'}>
          ▾
        </span>
        <span>{title}</span>
      </button>
      {open && (
        <ol className="steps m-0 list-none px-3.5 pb-3">
          {run.steps.map((step, index) => (
            <StepItem key={`${step.step}-${index}`} step={step} />
          ))}
        </ol>
      )}
    </section>
  )
}

function doneTitle(run: RunState): string {
  const toolCalls =
    run.stats?.tool_calls ?? run.steps.reduce((n, s) => n + s.tools.length, 0)
  const steps = run.stats?.steps ?? run.steps.length
  const seconds = Math.round((run.stats?.duration_ms ?? 0) / 1000)
  return `Đã rà soát xong: ${steps} bước, ${toolCalls} lần gọi công cụ, ${seconds} giây`
}

function StepItem({ step }: { step: StepState }) {
  const running = step.status === 'running'
  return (
    <li
      className="step py-1.5"
      data-status={step.status}
      aria-busy={running ? true : undefined}
    >
      <div className="step-t flex items-center gap-2 text-sm font-medium">
        <span
          aria-hidden
          className={
            running
              ? 'grid h-5 w-5 flex-none place-items-center rounded-full bg-lav text-[11px] text-lav-ink'
              : 'grid h-5 w-5 flex-none place-items-center rounded-full bg-sage text-[11px] text-sage-ink'
          }
        >
          {!running && '✓'}
          {running && (
            <span className="h-2 w-2 rounded-full bg-lav-ink motion-safe:animate-pulse" />
          )}
        </span>
        <span>{step.title}</span>
      </div>
      {step.tools.length > 0 && (
        <ul className="m-0 mt-1 ml-7 flex list-none flex-col gap-0.5 p-0">
          {step.tools.map((tool) => (
            <ToolItem key={tool.call_id} tool={tool} />
          ))}
        </ul>
      )}
      {step.summary !== undefined && step.summary !== '' && (
        <p className="m-0 ml-7 text-[13px] text-ink-2">{step.summary}</p>
      )}
    </li>
  )
}

function ToolItem({ tool }: { tool: ToolCallState }) {
  const hasResult = tool.summary !== undefined && tool.summary !== ''
  return (
    <li className="tool text-[13px] leading-snug text-ink-2" data-status={tool.status}>
      <span className="font-medium text-ink">{toolLabel(tool.tool)}</span>{' '}
      <span>{tool.args_summary}</span>
      {tool.status === 'failed' && (
        <>
          {' '}
          <span className="font-medium text-rose-ink">lỗi</span>
        </>
      )}
      {hasResult && (
        <>
          {' '}
          <span aria-hidden className="text-ink-2">→</span>{' '}
          <span>{tool.summary}</span>
        </>
      )}
    </li>
  )
}
