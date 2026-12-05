import { describe, expect, it } from 'vitest'
import { readSSE } from './sse'

const enc = new TextEncoder()

function textStream(chunks: string[]): ReadableStream<Uint8Array> {
  return new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(enc.encode(chunk))
      controller.close()
    },
  })
}

function byteStream(chunks: Uint8Array[]): ReadableStream<Uint8Array> {
  return new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(chunk)
      controller.close()
    },
  })
}

async function collect(body: ReadableStream<Uint8Array>, signal?: AbortSignal) {
  const events: unknown[] = []
  for await (const ev of readSSE(body, signal)) events.push(ev)
  return events
}

describe('readSSE', () => {
  it('một sự kiện bị cắt giữa chừng qua 3 chunk vẫn ra đúng 1 sự kiện', async () => {
    const text =
      'event: run_started\nid: 1\ndata: {"event":"run_started","run_id":"r1","seq":1,"data":{"kind":"initial"}}\n\n'
    const bytes = enc.encode(text)
    const a = Math.floor(bytes.length / 3)
    const b = Math.floor((bytes.length * 2) / 3)

    const events = await collect(byteStream([bytes.slice(0, a), bytes.slice(a, b), bytes.slice(b)]))

    expect(events).toEqual([
      { event: 'run_started', run_id: 'r1', seq: 1, data: { kind: 'initial' } },
    ])
  })

  it('hai sự kiện trong cùng một chunk ra 2 sự kiện theo thứ tự', async () => {
    const text =
      'event: step_started\nid: 2\n' +
      'data: {"event":"step_started","run_id":"r1","seq":2,"data":{"step":"B1","title":"Hiểu hợp đồng"}}\n\n' +
      'event: tool_call\nid: 3\n' +
      'data: {"event":"tool_call","run_id":"r1","seq":3,"data":{"call_id":"c1","tool":"read_contract","args_summary":"doc"}}\n\n'

    const events = await collect(textStream([text]))

    expect(events).toEqual([
      {
        event: 'step_started',
        run_id: 'r1',
        seq: 2,
        data: { step: 'B1', title: 'Hiểu hợp đồng' },
      },
      {
        event: 'tool_call',
        run_id: 'r1',
        seq: 3,
        data: { call_id: 'c1', tool: 'read_contract', args_summary: 'doc' },
      },
    ])
  })

  it('xuống dòng kiểu \\r\\n parse giống \\n', async () => {
    const text =
      'event: message_delta\r\nid: 4\r\n' +
      'data: {"event":"message_delta","run_id":"r1","seq":4,"data":{"text":"ok"}}\r\n\r\n'

    const events = await collect(textStream([text]))

    expect(events).toEqual([
      { event: 'message_delta', run_id: 'r1', seq: 4, data: { text: 'ok' } },
    ])
  })

  it('dòng : ping và khối rỗng không sinh sự kiện', async () => {
    const text =
      ': ping\n\n' +
      'event: run_started\nid: 5\n' +
      'data: {"event":"run_started","run_id":"r1","seq":5,"data":{"kind":"initial"}}\n\n' +
      '\n\n'

    const events = await collect(textStream([text]))

    expect(events).toEqual([
      { event: 'run_started', run_id: 'r1', seq: 5, data: { kind: 'initial' } },
    ])
  })

  it('chữ tiếng Việt bị cắt giữa byte UTF-8 vẫn giải mã đúng', async () => {
    const text =
      'event: finding\nid: 6\n' +
      'data: {"event":"finding","run_id":"r1","seq":6,"data":{"title":"Điều 8"}}\n\n'
    const bytes = enc.encode(text)
    const charIndex = text.indexOf('Điều')
    // "Đ" là 2 byte (0xC4 0x90): cắt sau byte đầu để test TextDecoder stream:true.
    const splitAt = enc.encode(text.slice(0, charIndex)).length + 1

    const events = await collect(byteStream([bytes.slice(0, splitAt), bytes.slice(splitAt)]))

    expect(events).toEqual([
      { event: 'finding', run_id: 'r1', seq: 6, data: { title: 'Điều 8' } },
    ])
  })

  it('khi signal bị abort, generator dừng và không ném lỗi ra ngoài', async () => {
    const controller = new AbortController()
    const body = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(
          enc.encode(
            'event: run_started\nid: 7\n' +
              'data: {"event":"run_started","run_id":"r1","seq":7,"data":{"kind":"initial"}}\n\n',
          ),
        )
        // Không đóng stream: lần read() tiếp theo sẽ treo cho đến khi cancel().
      },
    })

    const iterator = readSSE(body, controller.signal)
    const first = await iterator.next()
    expect(first.value).toEqual({
      event: 'run_started',
      run_id: 'r1',
      seq: 7,
      data: { kind: 'initial' },
    })

    controller.abort()
    const rest: unknown[] = []
    for await (const ev of iterator) rest.push(ev)

    expect(rest).toEqual([])
  })

  it('khối có data: nhưng thiếu dòng event: vẫn sinh sự kiện', async () => {
    const text = 'data: {"event":"finding","run_id":"r1","seq":8,"data":{"title":"Điều 9"}}\n\n'

    const events = await collect(textStream([text]))

    expect(events).toEqual([
      { event: 'finding', run_id: 'r1', seq: 8, data: { title: 'Điều 9' } },
    ])
  })

  it('event từ JSON không bị dòng event: ghi đè, và được điền khi JSON thiếu', async () => {
    const text =
      'event: wrong_type\nid: 9\n' +
      'data: {"event":"finding","run_id":"r1","seq":9,"data":{"title":"A"}}\n\n' +
      'event: step_started\nid: 10\n' +
      'data: {"run_id":"r1","seq":10,"data":{"step":"B2"}}\n\n'

    const events = await collect(textStream([text]))

    expect(events).toEqual([
      { event: 'finding', run_id: 'r1', seq: 9, data: { title: 'A' } },
      { event: 'step_started', run_id: 'r1', seq: 10, data: { step: 'B2' } },
    ])
  })
})
