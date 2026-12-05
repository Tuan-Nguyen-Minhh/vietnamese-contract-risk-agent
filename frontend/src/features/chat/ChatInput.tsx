/**
 * Task 8 — ô nhập chat.
 * `ChatInput({ disabled: boolean; onSend(text: string): void })`.
 * - Enter gửi; Shift+Enter xuống dòng; chỉ gửi khi có chữ và không `disabled`.
 * - Khi `disabled` (agent đang rà soát): khóa ô nhập + nút, placeholder
 *   "Agent đang rà soát…"; khi rảnh placeholder "Hỏi tiếp, ví dụ: Viết lại Điều 8 giúp tôi".
 * - Sau khi gửi, xóa nội dung ô nhập.
 */
import { useState } from 'react'

type Props = {
  disabled: boolean
  onSend(text: string): void
}

export function ChatInput({ disabled, onSend }: Props) {
  const [text, setText] = useState('')

  function submit(): void {
    const trimmed = text.trim()
    if (trimmed === '' || disabled) return
    onSend(trimmed)
    setText('')
  }

  return (
    <div className="flex items-end gap-2 rounded-2xl border border-line bg-white p-2 pl-3.5">
      <textarea
        rows={1}
        value={text}
        disabled={disabled}
        placeholder={disabled ? 'Agent đang rà soát…' : 'Hỏi tiếp, ví dụ: Viết lại Điều 8 giúp tôi'}
        aria-label="Hỏi tiếp"
        className="max-h-[120px] min-h-6 flex-1 resize-none bg-transparent py-1.5 text-[15px] outline-none placeholder:text-ink-2 disabled:cursor-not-allowed"
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          // Enter gửi; Shift+Enter xuống dòng.
          if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault()
            submit()
          }
        }}
      />
      <button
        type="button"
        aria-label="Gửi"
        disabled={disabled || text.trim() === ''}
        onClick={submit}
        className="grid h-[34px] w-[34px] place-items-center rounded-[10px] bg-primary text-white disabled:cursor-not-allowed disabled:opacity-40 hover:bg-primary-hover"
      >
        ↑
      </button>
    </div>
  )
}
