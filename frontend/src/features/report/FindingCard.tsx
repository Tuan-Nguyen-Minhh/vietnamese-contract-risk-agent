/**
 * Thẻ một mục trong báo cáo. Mặc định thu gọn (vị trí + tiêu đề), bấm thì mở
 * trích dẫn, giải thích, căn cứ pháp lý và đề xuất viết lại.
 *
 * Nền theo loại: `bg-rose` cho Sai luật, `bg-apricot` cho Bất lợi.
 */
import { useState } from 'react'
import { ChevronDown } from 'lucide-react'
import type { Finding } from '../../lib/events'
import { cn } from '../../lib/utils'
import { LawCitation } from './LawCitation'

type Props = {
  finding: Finding
  /** `metadata.signed_date`: chọn bản điều luật còn hiệu lực tại ngày ký. */
  signedDate?: string
}

const CATEGORY_BG: Record<Finding['category'], string> = {
  illegal: 'bg-rose',
  unfavorable: 'bg-apricot',
}

const CATEGORY_INK: Record<Finding['category'], string> = {
  illegal: 'text-rose-ink',
  unfavorable: 'text-apricot-ink',
}

export function FindingCard({ finding, signedDate }: Props) {
  const [open, setOpen] = useState(false)
  const [copied, setCopied] = useState(false)

  async function copySuggestion() {
    try {
      await navigator.clipboard.writeText(finding.suggestion)
      setCopied(true)
    } catch {
      // Clipboard không khả dụng: giữ nguyên nhãn.
    }
  }

  return (
    <article
      data-category={finding.category}
      className={cn(
        'animate-in fade-in slide-in-from-right-2 rounded-xl px-3.5 py-2.5 motion-reduce:animate-none',
        CATEGORY_BG[finding.category],
      )}
    >
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-start gap-2 text-left"
      >
        <span className="mt-0.5 flex min-w-0 flex-1 flex-col gap-0.5">
          <span className={cn('text-[12px] font-medium', CATEGORY_INK[finding.category])}>
            {finding.location}
          </span>
          <span className="text-[14px] font-medium text-ink">{finding.title}</span>
        </span>
        <ChevronDown
          aria-hidden="true"
          className={cn(
            'mt-0.5 size-4 shrink-0 text-ink-2 transition-transform motion-reduce:transition-none',
            open && 'rotate-180',
          )}
        />
      </button>

      {open && (
        <div className="mt-2.5 flex flex-col gap-2.5 text-[13px] text-ink">
          {finding.quote !== null && (
            <blockquote className="border-l-2 border-ink/15 pl-2.5 font-serif leading-relaxed text-ink">
              “{finding.quote}”
            </blockquote>
          )}

          <p className="leading-relaxed">{finding.explanation}</p>

          {finding.legal_basis.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-[12px] font-medium text-ink-2">Căn cứ:</span>
              {finding.legal_basis.map((basis) => (
                <LawCitation
                  key={`${basis.law}/${basis.article}`}
                  basis={basis}
                  signedDate={signedDate}
                />
              ))}
            </div>
          )}

          <div className="rounded-lg bg-white/60 px-2.5 py-2">
            <div className="flex items-center justify-between gap-2">
              <p className="text-[12px] font-medium text-ink-2">Đề xuất viết lại:</p>
              <button
                type="button"
                onClick={() => void copySuggestion()}
                className="rounded-md border border-ink/15 bg-white px-2 py-0.5 text-[12px] text-ink hover:bg-oat"
              >
                {copied ? 'Đã sao chép' : 'Sao chép'}
              </button>
            </div>
            <p className="mt-1 leading-relaxed text-ink">{finding.suggestion}</p>
          </div>

          {finding.category === 'illegal' && finding.severity === 'critical' && (
            <p className="text-[13px] text-rose-ink">
              Nên hỏi ý kiến luật sư về điều khoản này trước khi ký.
            </p>
          )}
        </div>
      )}
    </article>
  )
}
