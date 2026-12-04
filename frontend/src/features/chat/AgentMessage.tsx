/**
 * Task 8 — tin nhắn agent.
 * `message` của agent render Markdown bằng react-markdown, font `font-serif`
 * (Lora; spec frontend mục 5.4, mục 7; không dùng Georgia).
 */
import ReactMarkdown from 'react-markdown'

type Props = { text: string }

export function AgentMessage({ text }: Props) {
  return (
    <div className="agent font-serif text-[16px] leading-[1.7] text-ink [&_p]:mb-2 [&_p:last-child]:mb-0">
      <ReactMarkdown>{text}</ReactMarkdown>
    </div>
  )
}
