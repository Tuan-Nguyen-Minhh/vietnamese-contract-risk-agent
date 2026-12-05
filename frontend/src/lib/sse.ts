import type { AgentEvent } from './events'

/**
 * Đọc một luồng SSE (text/event-stream) và phát từng sự kiện AgentEvent.
 *
 * - `data:` là một dòng JSONL đã có sẵn `event`, `run_id`, `seq`, `data` lồng nhau.
 * - Chỉ điền `event` từ dòng `event:` khi JSON thiếu; bỏ qua dòng `id:`.
 * - Bỏ qua dòng comment/heartbeat (`:`) và khối rỗng.
 * - TextDecoder(stream: true) xử lý đúng chữ tiếng Việt bị cắt giữa byte UTF-8.
 * - `signal` cho phép dừng generator mà không ném lỗi ra ngoài.
 */
export async function* readSSE(
  body: ReadableStream<Uint8Array>,
  signal?: AbortSignal,
): AsyncGenerator<AgentEvent> {
  const decoder = new TextDecoder('utf-8')
  const reader = body.getReader()
  let buffer = ''
  let eventName = ''
  const dataLines: string[] = []

  function dispatch(): AgentEvent | null {
    if (dataLines.length === 0) {
      eventName = ''
      return null
    }
    const payload = JSON.parse(dataLines.join('\n')) as Record<string, unknown>
    // Dạng chuẩn theo spec backend mục 8: mọi field đã nằm trong JSON của `data:`.
    // Không gộp hay ghi đè `event`; chỉ điền từ dòng `event:` khi JSON thiếu.
    if (payload.event === undefined && eventName) payload.event = eventName
    const ev = payload as unknown as AgentEvent
    eventName = ''
    dataLines.length = 0
    return ev
  }

  function processLine(line: string): AgentEvent | null {
    if (line === '') return dispatch()
    if (line.startsWith(':')) return null
    if (line.startsWith('event:')) {
      eventName = line.slice('event:'.length).trimStart()
      return null
    }
    if (line.startsWith('data:')) {
      dataLines.push(line.slice('data:'.length))
      return null
    }
    // `id:`/`retry:` là field vận chuyển của SSE, không nằm trong payload AgentEvent.
    if (line.startsWith('id:') || line.startsWith('retry:')) return null
    return null
  }

  function consumeText(text: string): AgentEvent[] {
    const out: AgentEvent[] = []
    const lines = text.split('\n')
    buffer = lines.pop() ?? ''
    for (const raw of lines) {
      const line = raw.endsWith('\r') ? raw.slice(0, -1) : raw
      const ev = processLine(line)
      if (ev) out.push(ev)
    }
    return out
  }

  const onAbort = () => {
    void reader.cancel().catch(() => undefined)
  }
  signal?.addEventListener('abort', onAbort, { once: true })

  try {
    if (signal?.aborted) {
      onAbort()
      return
    }

    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      const text = decoder.decode(value, { stream: true })
      for (const ev of consumeText(buffer + text)) yield ev
      if (signal?.aborted) break
    }

    if (signal?.aborted) return

    // Xả byte còn dở ở cuối luồng rồi xử lý phần còn lại.
    const tail = decoder.decode()
    if (tail) {
      for (const ev of consumeText(buffer + tail)) yield ev
    }
    if (buffer !== '') {
      const line = buffer.endsWith('\r') ? buffer.slice(0, -1) : buffer
      const ev = processLine(line)
      if (ev) yield ev
      buffer = ''
    }
    // Sự kiện cuối có thể không có dòng trắng kết thúc.
    const last = dispatch()
    if (last) yield last
  } finally {
    signal?.removeEventListener('abort', onAbort)
    reader.releaseLock()
  }
}
