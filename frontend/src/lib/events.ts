/**
 * Kiểu dữ liệu sự kiện SSE và báo cáo — nguồn duy nhất (CLAUDE.md mục 9).
 * Nguồn phía backend: `src/report/schema.py` + `src/agent/events.py`
 * (spec agent mục 6.2, 13; ghi chú kiến trúc §6.3; spec backend mục 8.3).
 *
 * Dạng trên dây (spec backend mục 8.3):
 *   event: <type>
 *   id: <seq>
 *   data: {"event":"<type>","run_id":"...","seq":N,"data":<payload>}
 * `data` là đúng một dòng JSONL của fixture frontend; payload lồng trong `data`.
 */

// ---------------------------------------------------------------------------
// Vai trò (mã cố định, snake_case không dấu — CLAUDE.md mục 6)
// ---------------------------------------------------------------------------

export type RoleCode =
  | 'auto'
  | 'ben_ban'
  | 'ben_mua'
  | 'ben_cung_cap_dich_vu'
  | 'ben_su_dung_dich_vu'
  | 'nguoi_lao_dong'
  | 'nguoi_su_dung_lao_dong'
  | 'ben_cho_thue'
  | 'ben_thue'

export const ROLE_LABELS: Record<RoleCode, string> = {
  auto: 'Để agent đoán',
  ben_ban: 'Bên bán',
  ben_mua: 'Bên mua',
  ben_cung_cap_dich_vu: 'Bên cung cấp dịch vụ',
  ben_su_dung_dich_vu: 'Bên sử dụng dịch vụ',
  nguoi_lao_dong: 'Người lao động',
  nguoi_su_dung_lao_dong: 'Người sử dụng lao động',
  ben_cho_thue: 'Bên cho thuê',
  ben_thue: 'Bên thuê',
}

// ---------------------------------------------------------------------------
// Loại lượt chạy và bước agent
// ---------------------------------------------------------------------------

export type RunKind = 'initial' | 'followup' | 'rerun'

/** Bước agent `AgentStep`; không nhầm với `UnfavorableGroup` B1–B5. */
export type AgentStep = 'B1' | 'B2' | 'B3' | 'B4' | 'B5' | 'QA'

// ---------------------------------------------------------------------------
// Báo cáo (spec agent mục 13)
// ---------------------------------------------------------------------------

export type FindingCategory = 'illegal' | 'unfavorable'
/** `IllegalGroup` L1–L5 hoặc `UnfavorableGroup` B1–B5; kiểu phụ thuộc `category`. */
export type FindingGroup = string
export type Severity = 'critical' | 'medium' | 'low'
export type Confidence = 'high' | 'medium' | 'low'
export type FindingSource = 'rule' | 'checklist' | 'llm'

export type LegalBasis = {
  law: string
  article: string
  label: string
}

export type Finding = {
  id: string
  category: FindingCategory
  group: FindingGroup
  severity: Severity
  title: string
  clause_id: string | null
  location: string
  quote: string | null
  legal_basis: LegalBasis[]
  /** id bên trong `Metadata.parties`; bắt buộc không rỗng khi `unfavorable`. */
  disadvantaged_parties: string[]
  explanation: string
  suggestion: string
  confidence: Confidence
  source: FindingSource
  rule_id: string | null
}

export type Party = {
  id: string
  name: string
  role_code: RoleCode
  is_user: boolean
}

export type Metadata = {
  contract_type: string
  contract_type_label: string
  title: string
  signed_date: string
  parties: Party[]
  user_party: RoleCode
  user_party_guessed: boolean
}

export type Assumption = {
  id: string
  text: string
  editable: boolean
}

export type LawArticle = {
  law_label: string
  article: string
  effective_text: string
  text: string
}

// ---------------------------------------------------------------------------
// Sự kiện agent (spec agent mục 6.2 + ghi chú kiến trúc §6.3 + spec backend mục 8.3)
// ---------------------------------------------------------------------------

export type RunStats = {
  steps: number
  tool_calls: number
  duration_ms: number
  llm_calls: number
  tokens_in: number
  tokens_out: number
  /** danh sách `provider/model` đã dùng */
  models: string[]
  incomplete: boolean
  /** số lỗi ghi trace ra sink ngoài (Langfuse...); mặc định 0 */
  trace_export_errors: number
}

export type ErrorData = {
  /** mã lỗi thuộc danh sách cố định spec agent mục 14 */
  code: string
  message: string
  retryable: boolean
}

// Payload `data` từng loại sự kiện.
export type RunStartedData = { kind: RunKind }
export type StepData = { step: AgentStep; title: string }
export type ToolCallData = {
  step: AgentStep
  call_id: string
  tool: string
  /** không chứa nội dung hợp đồng */
  args_summary: string
  /** `code` = code gọi, `llm` = agent tự gọi */
  by: 'code' | 'llm'
}
export type ToolResultData = {
  call_id: string
  ok: boolean
  summary?: string
  duration_ms?: number
}
export type StepFinishedData = { step: AgentStep; summary?: string }
export type RetractedData = {
  id: string
  /** câu tiếng Việt ngắn, không chứa nội dung hợp đồng */
  reason: string
  /** id finding mới khi hạ cấp; `null` khi rút hẳn */
  replaced_by: string | null
}
export type MessageDeltaData = { text: string }
export type ReportReadyData = { version: number }
export type RunFinishedData = { stats: RunStats }

interface EventBase {
  run_id: string
  seq: number
}

export type AgentEvent =
  | (EventBase & { event: 'run_started'; data: RunStartedData })
  | (EventBase & { event: 'step_started'; data: StepData })
  | (EventBase & { event: 'tool_call'; data: ToolCallData })
  | (EventBase & { event: 'tool_result'; data: ToolResultData })
  | (EventBase & { event: 'step_finished'; data: StepFinishedData })
  | (EventBase & { event: 'metadata'; data: Metadata })
  | (EventBase & { event: 'assumption'; data: Assumption })
  | (EventBase & { event: 'finding'; data: Finding })
  | (EventBase & { event: 'finding_retracted'; data: RetractedData })
  | (EventBase & { event: 'message_delta'; data: MessageDeltaData })
  | (EventBase & { event: 'report_ready'; data: ReportReadyData })
  | (EventBase & { event: 'run_finished'; data: RunFinishedData })
  | (EventBase & { event: 'error'; data: ErrorData })

// ---------------------------------------------------------------------------
// Session và API (spec backend mục 7, 8.5)
// ---------------------------------------------------------------------------

export type SessionStatus = 'running' | 'done' | 'incomplete' | 'error' | 'interrupted'

export type SessionSummary = {
  id: string
  title: string
  created_at: string
  updated_at: string
  counts: { illegal: number; unfavorable: number }
  status: SessionStatus
}

export type AppConfig = {
  upload_enabled: boolean
  /** `true`: hiện dòng thông báo nội dung có thể dùng để huấn luyện; không có checkbox (spec backend mục 13). */
  upload_trains_on_data: boolean
  upload_max_bytes: number
  upload_max_pages: number
  quota: {
    runs_left_today: number
    uploads_left_today: number
    resets_at: string
  }
}

export type RunRequest =
  | { kind: 'initial' }
  | { kind: 'followup'; text: string }
  | { kind: 'rerun'; role?: RoleCode; edits?: { assumption_id: string; value: string }[] }

export type SessionDetail = SessionSummary & {
  role: RoleCode
  source_name: string
  runs: { run_id: string; request: RunRequest; events: AgentEvent[] }[]
}
