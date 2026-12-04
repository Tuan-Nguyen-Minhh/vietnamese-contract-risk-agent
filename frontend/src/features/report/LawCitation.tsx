/**
 * Căn cứ pháp lý của một finding: nút nhãn điều luật, bấm mở popover tải nguyên văn.
 * Nguyên văn lấy từ `useArticle` (GET /api/laws/article, không cần X-Client-Id).
 */
import type { LegalBasis } from '../../lib/events'
import { useArticle } from '../sessions/useSessions'
import { Popover, PopoverContent, PopoverTrigger } from '../../components/ui/popover'

type Props = {
  basis: LegalBasis
  /** `metadata.signed_date`; truyền xuống `useArticle` để chỉ lấy bản còn hiệu lực. */
  signedDate?: string
}

export function LawCitation({ basis, signedDate }: Props) {
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button
          type="button"
          className="rounded-full bg-sky px-2 py-0.5 text-[12px] text-sky-ink underline decoration-sky-ink/40 underline-offset-2 hover:decoration-sky-ink"
        >
          {basis.label}
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-80 text-[13px]">
        <ArticleBody law={basis.law} article={basis.article} signedDate={signedDate} />
      </PopoverContent>
    </Popover>
  )
}

function ArticleBody({
  law,
  article,
  signedDate,
}: {
  law: string
  article: string
  signedDate?: string
}) {
  const { data, isPending, isError } = useArticle(law, article, signedDate)

  if (isError) {
    return <p className="text-ink-2">Không tải được nguyên văn điều luật.</p>
  }
  if (isPending || data === undefined) {
    return <p className="text-ink-2">Đang tải điều luật…</p>
  }

  return (
    <div className="flex flex-col gap-1.5">
      <p className="font-medium text-ink">{data.law_label}</p>
      <p className="text-[12px] text-ink-2">{data.effective_text}</p>
      <p className="font-serif leading-relaxed text-ink">{data.text}</p>
    </div>
  )
}
