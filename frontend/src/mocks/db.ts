/**
 * Cơ sở dữ liệu trong bộ nhớ của mock API.
 *
 * Fixture `.jsonl` là nguồn sự kiện; mỗi lượt chạy mới được cấp `run_id` riêng
 * và các sự kiện được ghi dần khi stream phát, giống backend thật.
 */
import type {
  AgentEvent,
  AppConfig,
  Finding,
  Metadata,
  RoleCode,
  RunRequest,
  SessionDetail,
  SessionStatus,
  SessionSummary,
} from '../lib/events'
import salesErrorRaw from './fixtures/sales-error.jsonl?raw'
import salesFollowupRaw from './fixtures/sales-followup.jsonl?raw'
import salesInitialRaw from './fixtures/sales-initial.jsonl?raw'
import salesInterruptedRaw from './fixtures/sales-interrupted.jsonl?raw'
import salesRerunRaw from './fixtures/sales-rerun.jsonl?raw'

const DAY_MS = 24 * 60 * 60 * 1000

export const SAMPLES = [
  { id: 'sales', label: 'Hợp đồng mua bán' },
  { id: 'labor', label: 'Hợp đồng lao động' },
  { id: 'lease', label: 'Hợp đồng thuê nhà' },
] as const

type StoredRun = {
  run_id: string
  request: RunRequest
  events: AgentEvent[]
  status: SessionStatus
}

type StoredSession = {
  id: string
  title: string
  title_locked: boolean
  role: RoleCode
  source_name: string
  /** id ẩn danh đã tạo session; `null` = session seed, mọi client đều thấy. */
  client_id: string | null
  source_text?: string
  sample_id?: string
  created_at: string
  updated_at: string
  runs: StoredRun[]
}

const sessions = new Map<string, StoredSession>()
let idCounter = 0

function clientMatch(session: StoredSession, clientId?: string | null): boolean {
  // session seed không gắn client; session tạo bởi client chỉ trả cho đúng id đó.
  if (session.client_id === null) return true
  if (clientId === undefined || clientId === null) return false
  return session.client_id === clientId
}
let runCounter = 0

function parseFixture(raw: string): AgentEvent[] {
  return raw
    // Chuẩn hóa NFC trước khi đọc (CLAUDE.md mục 8): dấu tiếng Việt có thể là NFD.
    .normalize('NFC')
    .split(/\r?\n/)
    .filter((line) => line.trim() !== '')
    .map((line) => JSON.parse(line) as AgentEvent)
}

const FIXTURES = {
  initial: parseFixture(salesInitialRaw),
  followup: parseFixture(salesFollowupRaw),
  rerun: parseFixture(salesRerunRaw),
  error: parseFixture(salesErrorRaw),
  interrupted: parseFixture(salesInterruptedRaw),
}

function nowIso(): string {
  return new Date().toISOString()
}

function nextResetAt(now = new Date()): string {
  const vn = new Date(now.getTime() + 7 * 60 * 60 * 1000)
  const nextDay = new Date(Date.UTC(vn.getUTCFullYear(), vn.getUTCMonth(), vn.getUTCDate() + 1))
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${nextDay.getUTCFullYear()}-${pad(nextDay.getUTCMonth() + 1)}-${pad(nextDay.getUTCDate())}T00:00:00+07:00`
}

export function getConfig(): AppConfig {
  return {
    upload_enabled: true,
    upload_requires_consent: true,
    upload_max_bytes: 2_097_152,
    upload_max_pages: 30,
    paste_max_chars: 60_000,
    quota: {
      runs_left_today: 8,
      uploads_left_today: 3,
      resets_at: nextResetAt(),
    },
  }
}

export function getResetsAt(): string {
  return nextResetAt()
}

export function sampleLabel(sampleId: string): string | null {
  const sample = SAMPLES.find((item) => item.id === sampleId)
  return sample ? sample.label : null
}

export type CreateSessionInput = {
  role: RoleCode
  title: string
  sourceName: string
  sampleId?: string
  sourceText?: string
  /** id ẩn danh gửi `X-Client-Id`. */
  clientId?: string | null
}

export function createSession(input: CreateSessionInput): { id: string } {
  const timestamp = nowIso()
  const id = `s_${Date.now().toString(36)}_${++idCounter}`
  sessions.set(id, {
    id,
    title: input.title,
    title_locked: false,
    role: input.role,
    source_name: input.sourceName,
    client_id: input.clientId ?? null,
    source_text: input.sourceText,
    sample_id: input.sampleId,
    created_at: timestamp,
    updated_at: timestamp,
    runs: [],
  })
  return { id }
}

export function listSessions(clientId?: string | null): SessionSummary[] {
  return [...sessions.values()]
    .filter((session) => clientMatch(session, clientId))
    .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
    .map(toSummary)
}

export function getSession(id: string, clientId?: string | null): SessionDetail | null {
  const session = sessions.get(id)
  if (!session) return null
  if (!clientMatch(session, clientId)) return null
  return {
    ...toSummary(session),
    role: session.role,
    source_name: session.source_name,
    runs: session.runs.map((run) => ({
      run_id: run.run_id,
      request: run.request,
      events: run.events,
    })),
  }
}

export function renameSession(id: string, title: string, clientId?: string | null): boolean {
  const session = sessions.get(id)
  if (!session) return false
  if (!clientMatch(session, clientId)) return false
  session.title = title
  session.title_locked = true
  session.updated_at = nowIso()
  return true
}

export function deleteSession(id: string, clientId?: string | null): boolean {
  const session = sessions.get(id)
  if (!session) return false
  if (!clientMatch(session, clientId)) return false
  return sessions.delete(id)
}

export function startRun(
  id: string,
  request: RunRequest,
  clientId?: string | null,
): { runId: string; events: AgentEvent[] } | null {
  const session = sessions.get(id)
  if (!session) return null
  if (!clientMatch(session, clientId)) return null

  const runId = `r_${Date.now().toString(36)}_${++runCounter}`
  const template = selectFixture(session, request)
  const events = template.map((event) => ({ ...event, run_id: runId }) as AgentEvent)

  session.runs.push({ run_id: runId, request, events: [], status: 'running' })
  session.updated_at = nowIso()
  return { runId, events }
}

export function appendRunEvent(sessionId: string, runId: string, event: AgentEvent): void {
  const session = sessions.get(sessionId)
  if (!session) return
  const run = session.runs.find((item) => item.run_id === runId)
  if (!run) return

  run.events.push(event)
  session.updated_at = nowIso()

  if (event.event === 'metadata' && !session.title_locked && event.data.title.trim() !== '') {
    session.title = event.data.title
  }
  if (event.event === 'run_finished') {
    run.status = event.data.stats.incomplete ? 'incomplete' : 'done'
  }
  if (event.event === 'error') {
    run.status = event.data.code === 'interrupted' ? 'interrupted' : 'error'
  }
}

export function getRunEvents(
  sessionId: string,
  runId: string,
  afterSeq: number,
  clientId?: string | null,
): AgentEvent[] | null {
  const session = sessions.get(sessionId)
  if (!session) return null
  if (!clientMatch(session, clientId)) return null
  const run = session.runs.find((item) => item.run_id === runId)
  if (!run) return null
  return run.events.filter((event) => event.seq > afterSeq)
}

export function resetDb(): void {
  sessions.clear()
  idCounter = 0
  runCounter = 0
  seed()
}

function selectFixture(session: StoredSession, request: RunRequest): AgentEvent[] {
  if (request.kind === 'followup') return FIXTURES.followup
  if (request.kind === 'rerun') return FIXTURES.rerun
  if (session.source_text && /lỗi/i.test(session.source_text)) return FIXTURES.error
  return FIXTURES.initial
}

function toSummary(session: StoredSession): SessionSummary {
  const latest = session.runs.at(-1)
  const countsRun = summaryRun(session)
  const findings = countsRun ? findingsOfRun(countsRun) : []
  return {
    id: session.id,
    title: session.title,
    created_at: session.created_at,
    updated_at: session.updated_at,
    counts: {
      illegal: findings.filter((finding) => finding.category === 'illegal').length,
      unfavorable: findings.filter((finding) => finding.category === 'unfavorable').length,
    },
    status: latest?.status ?? 'done',
  }
}

/**
 * Lượt chạy dùng để đếm lỗi trên sidebar.
 * `followup` không tạo báo cáo mới, nên rơi về lượt chạy có `report_ready` gần nhất;
 * lượt chạy lỗi đã phát finding thì vẫn đếm các finding đó.
 */
function summaryRun(session: StoredSession): StoredRun | undefined {
  const latest = session.runs.at(-1)
  if (!latest) return undefined

  const hasReport = latest.events.some((event) => event.event === 'report_ready')
  if (hasReport || findingsOfRun(latest).length > 0) return latest

  return (
    [...session.runs]
      .reverse()
      .find((run) => run.events.some((event) => event.event === 'report_ready')) ?? latest
  )
}

function findingsOfRun(run: StoredRun): Finding[] {
  const byId = new Map<string, Finding>()
  for (const event of run.events) {
    if (event.event === 'finding') byId.set(event.data.id, event.data)
    if (event.event === 'finding_retracted') byId.delete(event.data.id)
  }
  return [...byId.values()]
}

// ---------------------------------------------------------------------------
// Seed: hai session cũ đã xong và một session bị gián đoạn (Task 4).
// ---------------------------------------------------------------------------

type SeedRunInput = {
  request: RunRequest
  metadata: Metadata
  findings: Finding[]
  status: 'done' | 'interrupted'
}

function buildSeedRun(runId: string, input: SeedRunInput): StoredRun {
  const events: AgentEvent[] = []
  let seq = 1
  const push = <T extends AgentEvent['event']>(
    event: T,
    data: Extract<AgentEvent, { event: T }>['data'],
  ) => {
    events.push({ event, run_id: runId, seq: seq++, data } as AgentEvent)
  }

  push('run_started', { kind: input.request.kind })
  push('metadata', input.metadata)
  for (const finding of input.findings) push('finding', finding)

  if (input.status === 'done') {
    push('report_ready', { version: 1 })
    push('run_finished', {
      stats: {
        steps: 5,
        tool_calls: 6,
        duration_ms: 24_000,
        llm_calls: 3,
        tokens_in: 12_000,
        tokens_out: 1_800,
        models: ['mock/seed'],
        incomplete: false,
      },
    })
  } else {
    push('error', {
      code: 'interrupted',
      message: 'Lượt chạy bị gián đoạn do máy chủ khởi động lại',
      retryable: true,
    })
  }

  return { run_id: runId, request: input.request, events, status: input.status }
}

function addSeedSession(input: {
  title: string
  role: RoleCode
  sourceName: string
  ageMs: number
  run: StoredRun
}): void {
  const timestamp = new Date(Date.now() - input.ageMs).toISOString()
  const id = `s_seed_${++idCounter}`
  sessions.set(id, {
    id,
    title: input.title,
    title_locked: false,
    role: input.role,
    source_name: input.sourceName,
    client_id: null,
    created_at: timestamp,
    updated_at: timestamp,
    runs: [input.run],
  })
}

function seed(): void {
  addSeedSession({
    title: 'HĐ lao động Công ty ABC',
    role: 'nguoi_lao_dong',
    sourceName: 'HD-lao-dong-ABC.pdf',
    ageMs: 6 * DAY_MS,
    run: buildSeedRun('r_seed_labor', {
      request: { kind: 'initial' },
      metadata: {
        contract_type: 'lao_dong',
        contract_type_label: 'Lao động',
        title: 'Hợp đồng lao động Công ty ABC',
        signed_date: '2026-02-01',
        parties: [
          {
            id: 'p1',
            name: 'Công ty TNHH ABC',
            role_code: 'nguoi_su_dung_lao_dong',
            is_user: false,
          },
          { id: 'p2', name: 'Nguyễn Văn An', role_code: 'nguoi_lao_dong', is_user: true },
        ],
        user_party: 'nguoi_lao_dong',
        user_party_guessed: false,
      },
      findings: [
        {
          id: 'f_l1',
          category: 'illegal',
          group: 'L4',
          severity: 'critical',
          title: 'Người ký hợp đồng không rõ thẩm quyền',
          clause_id: null,
          location: 'Phần ký kết',
          quote: 'Đại diện Công ty: Ông Nguyễn Văn Bình – Trưởng phòng Nhân sự.',
          legal_basis: [
            {
              law: '91/2015/QH13',
              article: '141–142',
              label: 'Đ.141, Đ.142 Bộ luật Dân sự 2015',
            },
          ],
          disadvantaged_parties: [],
          explanation:
            'Trưởng phòng Nhân sự không phải người đại diện theo pháp luật, và hợp đồng không nhắc tới giấy ủy quyền.',
          suggestion: 'Bổ sung giấy ủy quyền, hoặc để Giám đốc ký.',
          confidence: 'medium',
          source: 'llm',
          rule_id: null,
        },
        {
          id: 'f_l2',
          category: 'unfavorable',
          group: 'B1',
          severity: 'medium',
          title: 'Chỉ công ty được đơn phương chấm dứt',
          clause_id: null,
          location: 'Điều 9',
          quote: 'Công ty có quyền đơn phương chấm dứt hợp đồng lao động bất cứ lúc nào.',
          legal_basis: [],
          disadvantaged_parties: ['p2'],
          explanation: 'Người lao động không có quyền chấm dứt tương ứng.',
          suggestion: 'Bổ sung quyền chấm dứt cho người lao động theo đúng thời hạn báo trước.',
          confidence: 'medium',
          source: 'llm',
          rule_id: null,
        },
        {
          id: 'f_l3',
          category: 'unfavorable',
          group: 'B2',
          severity: 'low',
          title: 'Không có điều khoản làm thêm giờ',
          clause_id: null,
          location: 'Toàn bộ hợp đồng',
          quote: null,
          legal_basis: [],
          disadvantaged_parties: ['p2'],
          explanation: 'Hợp đồng không nói cách tính lương làm thêm giờ.',
          suggestion: 'Bổ sung mức lương làm thêm giờ theo quy định.',
          confidence: 'medium',
          source: 'checklist',
          rule_id: 'checklist:lam_them_gio',
        },
      ],
      status: 'done',
    }),
  })

  addSeedSession({
    title: 'HĐ thuê nhà Quận 3',
    role: 'ben_thue',
    sourceName: 'HD-thue-nha-Q3.pdf',
    ageMs: 3 * DAY_MS,
    run: buildSeedRun('r_seed_lease', {
      request: { kind: 'initial' },
      metadata: {
        contract_type: 'thue_tai_san',
        contract_type_label: 'Thuê tài sản',
        title: 'Hợp đồng thuê nhà Quận 3',
        signed_date: '2026-01-20',
        parties: [
          { id: 'p1', name: 'Ông Lê Văn Hòa', role_code: 'ben_cho_thue', is_user: false },
          { id: 'p2', name: 'Bà Trần Thị Mai', role_code: 'ben_thue', is_user: true },
        ],
        user_party: 'ben_thue',
        user_party_guessed: false,
      },
      findings: [
        {
          id: 'f_t1',
          category: 'unfavorable',
          group: 'B1',
          severity: 'medium',
          title: 'Chỉ bên cho thuê được đơn phương chấm dứt',
          clause_id: null,
          location: 'Điều 7',
          quote: 'Bên cho thuê có quyền chấm dứt hợp đồng trước hạn mà không cần báo trước.',
          legal_basis: [],
          disadvantaged_parties: ['p2'],
          explanation: 'Bên thuê không có quyền chấm dứt tương ứng và có thể mất tiền thuê đã trả.',
          suggestion: 'Bổ sung quyền chấm dứt cho bên thuê và thời hạn báo trước tối thiểu 30 ngày.',
          confidence: 'medium',
          source: 'llm',
          rule_id: null,
        },
        {
          id: 'f_t2',
          category: 'unfavorable',
          group: 'B2',
          severity: 'low',
          title: 'Không có điều khoản hoàn tiền cọc',
          clause_id: null,
          location: 'Toàn bộ hợp đồng',
          quote: null,
          legal_basis: [],
          disadvantaged_parties: ['p2'],
          explanation: 'Hợp đồng không nói khi nào bên thuê được nhận lại tiền cọc.',
          suggestion: 'Bổ sung thời hạn hoàn cọc trong 07 ngày kể từ ngày bàn giao lại nhà.',
          confidence: 'medium',
          source: 'checklist',
          rule_id: 'checklist:hoan_coc',
        },
      ],
      status: 'done',
    }),
  })

  const interruptedEvents = FIXTURES.interrupted.map(
    (event) => ({ ...event, run_id: 'r_seed_interrupted' }) as AgentEvent,
  )
  addSeedSession({
    title: 'HĐ mua bán thiết bị (gián đoạn)',
    role: 'ben_mua',
    sourceName: 'HD-mua-ban-thiet-bi.pdf',
    ageMs: 1 * DAY_MS,
    run: {
      run_id: 'r_seed_interrupted',
      request: { kind: 'initial' },
      events: interruptedEvents,
      status: 'interrupted',
    },
  })
}

resetDb()
