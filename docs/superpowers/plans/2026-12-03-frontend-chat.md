# Frontend chat rà soát hợp đồng — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Dựng frontend chat (Rà soát mới, màn session với tiến trình agent + panel báo cáo, sidebar session) chạy được hoàn toàn trên mock API, giống mockup đã duyệt.

**Architecture:** SPA Vite + React. Mọi gọi server đi qua `src/lib/api.ts`; luồng agent đọc qua `src/lib/sse.ts` rồi gộp vào trạng thái bằng một reducer thuần (`run-reducer.ts`). Backend chưa có, nên MSW chạy trong trình duyệt khi `VITE_USE_MOCK=1` và phát lại các fixture `.jsonl`. API và giao thức sự kiện lấy theo bản nháp trong ghi chú kiến trúc. Khi kiến trúc chốt khác đi, chỉ `lib/` và `mocks/` phải sửa.

**Tech Stack:** Vite, React 19, TypeScript strict, Tailwind CSS v4, shadcn/ui (Radix), TanStack Query, Zustand, React Router, Vitest, Testing Library, MSW 3 (bản 2 ghi lúc viết plan; khi cài, npm cho bản 3, API tương thích, `onUnhandledRequest` đổi thành `onUnhandledFrame`).

**Spec:** `docs/superpowers/specs/2026-12-03-frontend-chat-design.md` (đã duyệt). Tham chiếu hình ảnh: `docs/design/mockup.html`. Hợp đồng API tạm thời: `docs/superpowers/specs/2026-12-03-architecture-notes.md`. Danh sách sự kiện và schema `Finding`: `docs/superpowers/specs/2026-12-03-agent-design.md` (đã duyệt), mục 6.2 và 13.

## Global Constraints

- Mọi code frontend nằm trong `frontend/` ở gốc repo. Cấu trúc thư mục theo spec mục 6.2.
- File component `PascalCase.tsx`; hook `useXxx.ts`; file khác `kebab-case.ts`.
- Kiểu sự kiện SSE và báo cáo chỉ khai báo ở `src/lib/events.ts`.
- Chuỗi giao diện tiếng Việt viết thẳng trong code, không dùng i18n.
- Bảng màu "Bạc hà & tử đinh hương" (spec 5.4), khai báo một lần thành CSS variables trong `src/index.css`:
  `--ivory #F6F8F7`, `--oat #E8EFEC`, `--oat-2 #DAE4E0`, `--line #DDE5E2`, `--ink #1F2A27`, `--ink-2 #5E6B67`, `--rose #FFD9DF`/`--rose-ink #B0244A`, `--apricot #FFE7C4`/`--apricot-ink #955600`, `--sky #D9E5FF`/`--sky-ink #2C4D9E`, `--sage #D3F1E3`/`--sage-ink #1D6E4F`, `--lav #EADFFF`/`--lav-ink #6A3DC0`, `--primary #5B5BD6`/`--primary-hover #4A4AC0`.
- Màu mang nghĩa cố định: rose = Sai luật, apricot = Bất lợi, sky = Giả định và căn cứ, sage = bước xong, lav = bước đang chạy, primary = nút chính duy nhất mỗi màn.
- Font: Be Vietnam Pro cho giao diện; Lora cho câu trả lời agent và tiêu đề báo cáo. Fallback serif là `"Noto Serif", Cambria, "Times New Roman", serif`. Không dùng Georgia, vì nó làm vỡ dấu tiếng Việt.
- Cỡ chữ: 15px nội dung, 13px chữ phụ, 22px tiêu đề. Cột chat rộng tối đa 620px.
- Không ghi log nội dung hợp đồng ra console.
- Không dùng cookie. Mọi request `/api/*` trừ `/api/health` gửi header `X-Client-Id` (UUIDv4 sinh một lần, lưu `localStorage["client_id"]`). Gốc API lấy từ `import.meta.env.VITE_API_BASE` (mặc định chuỗi rỗng, tức cùng origin). Nguồn: [spec backend](../specs/2026-12-04-backend-design.md) mục 6, 7, 12.
- Có focus bàn phím rõ ràng; tôn trọng `prefers-reduced-motion`.
- Commit theo Conventional Commits.

## Review Focus

- **Mất kết nối giữa chừng:** luồng kết thúc mà không có `run_finished` hay `error`. Store nối lại một lần bằng `GET .../events?after_seq=lastSeq`; nối lại vẫn hỏng thì run chuyển sang `status: "error"`, hiện "Kết nối bị gián đoạn" kèm nút Thử lại, và giữ các lỗi đã tìm thấy với nhãn "chưa hoàn tất". Test nằm ở Task 5.
- **Máy chủ đang ngủ khi mở trang:** trang hiện ngay, banner "Đang khởi động agent, khoảng 1 phút" sau 2 giây không có phản hồi, nút chạy mẫu khóa tới khi `/api/health` trả lời. Test nằm ở Task 6.
- **Hết lượt (`429 quota_exhausted`):** hiện "Demo đã hết lượt hôm nay" kèm giờ reset, không tạo session rỗng. Test nằm ở Task 7.
- **Chuyển session khi đang chạy:** sự kiện của session cũ không được ghi vào session đang mở. Test nằm ở Task 5.
- **Bấm "Rà soát" hai lần liên tiếp:** chỉ được tạo một session. Test nằm ở Task 7.
- **Tên hợp đồng rất dài:** sidebar cắt bằng dấu `…`, không xuống dòng và không đẩy huy hiệu ra ngoài. Test nằm ở Task 6.
- **Báo cáo 0 lỗi ở một tab:** hiện "Không có mục nào trong phần này." khi đã chạy xong, và "Agent đang tìm…" khi đang chạy. Test nằm ở Task 9.

---

### Task 1: Khởi tạo dự án, bảng màu, font

**Files:**
- Create: `frontend/` (Vite react-ts template), `frontend/src/index.css`, `frontend/src/app/App.tsx`, `frontend/src/main.tsx`, `frontend/vitest.config.ts`, `frontend/src/test/setup.ts`, `frontend/components.json` (shadcn)
- Test: `frontend/src/app/App.test.tsx`

**Interfaces:**
- Produces: `App` component; Tailwind utilities `bg-ivory`, `bg-oat`, `text-ink`, `text-ink-2`, `bg-rose`, `text-rose-ink`, … ánh xạ tới các CSS variable ở Global Constraints (qua `@theme` của Tailwind v4); `font-sans` = Be Vietnam Pro, `font-serif` = Lora với fallback đã ghi.

- [x] **Step 1:** `npm create vite@latest frontend -- --template react-ts`. Bật `"strict": true`. Cài Tailwind v4, shadcn (style mặc định, base color neutral), Vitest, jsdom, Testing Library, ESLint, Prettier. Thêm script `"test": "vitest run"`.
- [x] **Step 2: Viết test thất bại** `App.test.tsx`: render `<App />` thì `getByRole("button", { name: "Rà soát mới" })` tồn tại.
- [x] **Step 3:** Chạy `npm test`. Kỳ vọng FAIL.
- [x] **Step 4:** Khai báo token trong `index.css`. Nạp font Google (Be Vietnam Pro 400/500/600, Lora 500/600) trong `index.html`. `App` tạm render nút "Rà soát mới".
- [x] **Step 5:** Chạy `npm test` (PASS) và `npm run build` (không lỗi TypeScript).
- [x] **Step 6:** Commit `chore(frontend): scaffold vite app with mint pastel tokens`.

### Task 2: Kiểu sự kiện và reducer của một lượt chạy

**Files:**
- Create: `frontend/src/lib/events.ts`, `frontend/src/features/chat/run-reducer.ts`
- Test: `frontend/src/features/chat/run-reducer.test.ts`

**Interfaces:**
- Produces (`events.ts`):
  - `type RoleCode = "auto" | "ben_ban" | "ben_mua" | "ben_cung_cap_dich_vu" | "ben_su_dung_dich_vu" | "nguoi_lao_dong" | "nguoi_su_dung_lao_dong" | "ben_cho_thue" | "ben_thue"`
  - `const ROLE_LABELS: Record<RoleCode, string>`, gồm "Bên bán", "Bên mua", "Bên cung cấp dịch vụ", "Bên sử dụng dịch vụ", "Người lao động", "Người sử dụng lao động", "Bên cho thuê", "Bên thuê", và "Để agent đoán" cho `auto`.
  - `type Finding = { id: string; category: "illegal" | "unfavorable"; group: string; severity: "critical" | "medium" | "low"; title: string; clause_id: string | null; location: string; quote: string | null; legal_basis: { law: string; article: string; label: string }[]; disadvantaged_parties: string[]; explanation: string; suggestion: string; confidence: "high" | "medium" | "low"; source: "rule" | "checklist" | "llm"; rule_id: string | null }` (theo spec agent mục 13; `disadvantaged_parties` là id bên trong `Metadata.parties`)
  - `type Party = { id: string; name: string; role_code: RoleCode; is_user: boolean }`
  - `type Metadata = { contract_type: string; contract_type_label: string; title: string; signed_date: string; parties: Party[]; user_party: RoleCode; user_party_guessed: boolean }`
  - `type Assumption = { id: string; text: string; editable: boolean }`
  - `type LawArticle = { law_label: string; article: string; effective_text: string; text: string }`
  - `type AgentEvent`: discriminated union theo `event`. Gồm `run_started`, `step_started`, `tool_call`, `tool_result`, `step_finished`, `metadata`, `assumption`, `finding`, `finding_retracted`, `message_delta`, `report_ready`, `run_finished`, `error`. Mỗi thành viên có dạng đúng như dòng JSONL trên dây ([spec backend](../specs/2026-12-04-backend-design.md) mục 8): `{ event, run_id: string, seq: number, data: {...} }`, trong đó `data` chứa các field theo bảng trong ghi chú kiến trúc §6.3 cộng các thay đổi ở spec agent mục 6.2: `step` gồm `B1`…`B5` và `QA`; `tool_call` thêm `step` và `by: "code" | "llm"`; `finding_retracted` thêm `replaced_by: string | null`.
  - `type RunKind = "initial" | "followup" | "rerun"`
- Produces (`run-reducer.ts`):
  - `type RunState = { runId: string; kind: RunKind; lastSeq: number; status: "running" | "done" | "error"; steps: StepState[]; metadata?: Metadata; assumptions: Assumption[]; findings: Finding[]; message: string; version?: number; stats?: { steps: number; tool_calls: number; duration_ms: number; llm_calls: number; tokens_in: number; tokens_out: number; models: string[]; incomplete: boolean }; error?: { code: string; message: string; retryable: boolean } }`
  - `type StepState = { step: string; title: string; status: "running" | "done"; summary?: string; tools: { call_id: string; tool: string; args_summary: string; status: "running" | "ok" | "failed"; summary?: string }[] }`
  - `function initialRunState(): RunState | null` (null nghĩa là chưa có lượt chạy)
  - `function reduceRun(state: RunState | null, ev: AgentEvent): RunState | null`
  - `function endOfStream(state: RunState): RunState`: nếu `status === "running"` thì chuyển sang `error` với `{ code: "stream_ended", message: "Kết nối bị gián đoạn", retryable: true }`.

- [x] **Step 1: Viết test thất bại**, mỗi test dựng chuỗi sự kiện bằng một helper `ev(event, data, seq)`:
  - `run_started` tạo state `status: "running"` với `kind` đúng.
  - `step_started` rồi `tool_call` thì `steps[0].tools[0].status === "running"`; sau `tool_result` có `ok: false` thì thành `"failed"`.
  - Hai `finding` rồi `finding_retracted` cho id đầu: còn 1 finding.
  - Ba `message_delta` có text "Tôi ", "tìm ", "thấy" ghép thành `"Tôi tìm thấy"`.
  - Sự kiện có `seq <= lastSeq` bị bỏ qua: gửi lặp `finding` seq 5 chỉ tạo 1 finding.
  - Sự kiện có `run_id` khác `state.runId` (trừ `run_started`) bị bỏ qua.
  - `run_finished` cho `status: "done"` và `stats`; `error` cho `status: "error"`.
  - `endOfStream` trên state đang running cho `error.code === "stream_ended"` và giữ nguyên `findings`.
- [x] **Step 2:** `npx vitest run src/features/chat`. Kỳ vọng FAIL.
- [x] **Step 3:** Viết `events.ts` và `run-reducer.ts` (hàm thuần, không mutate).
- [x] **Step 4:** Chạy lại test. Kỳ vọng PASS.
- [x] **Step 5:** Commit `feat(frontend): agent event types and run reducer`.

### Task 3: Bộ đọc SSE

**Files:**
- Create: `frontend/src/lib/sse.ts`
- Test: `frontend/src/lib/sse.test.ts`

**Interfaces:**
- Consumes: `AgentEvent` (Task 2).
- Produces: `async function* readSSE(body: ReadableStream<Uint8Array>, signal?: AbortSignal): AsyncGenerator<AgentEvent>`. Hàm parse `data:` (JSON đã có sẵn `event`, `run_id`, `seq`, `data`, theo spec backend mục 8; dòng `event:` và `id:` chỉ dùng đối chiếu), bỏ qua dòng `:` (comment, heartbeat) và khối rỗng.

- [x] **Step 1: Viết test thất bại**, dựng stream từ các mảng chunk:
  - Một sự kiện bị cắt giữa chừng qua 3 chunk vẫn ra đúng 1 sự kiện.
  - Hai sự kiện trong cùng một chunk ra 2 sự kiện theo thứ tự.
  - Xuống dòng kiểu `\r\n` parse giống `\n`.
  - Dòng `: ping` không sinh sự kiện.
  - Chữ tiếng Việt bị cắt giữa byte UTF-8, ví dụ "Điều" tách giữa hai byte của "Đ", vẫn giải mã đúng. Dùng `TextDecoder` với `stream: true`.
  - Khi `signal` bị abort, generator dừng và không ném lỗi ra ngoài.
- [x] **Step 2:** `npx vitest run src/lib/sse.test.ts`. Kỳ vọng FAIL.
- [x] **Step 3:** Viết `readSSE`.
- [x] **Step 4:** Chạy lại test. Kỳ vọng PASS.
- [x] **Step 5:** Commit `feat(frontend): streaming SSE reader`.

### Task 4: Mock API và fixtures

**Files:**
- Create: `frontend/src/mocks/fixtures/sales-initial.jsonl`, `sales-followup.jsonl`, `sales-rerun.jsonl`, `sales-error.jsonl`, `frontend/src/mocks/laws.ts`, `frontend/src/mocks/db.ts`, `frontend/src/mocks/handlers.ts`, `frontend/src/mocks/browser.ts`, `frontend/src/mocks/node.ts`
- Modify: `frontend/src/main.tsx` (khởi động worker khi `import.meta.env.VITE_USE_MOCK === "1"`), `frontend/src/test/setup.ts` (dùng `node.ts` server)
- Test: `frontend/src/mocks/handlers.test.ts`

**Interfaces:**
- Consumes: `AgentEvent`, `Finding`, `readSSE`.
- Produces: các endpoint mock theo bảng API trong ghi chú kiến trúc:
  - `GET /api/sessions` trả `SessionSummary[]`.
  - `POST /api/sessions` nhận multipart `file` | `text` | `sample_id`, `role`; trả `{ session_id }`. *(Đổi ở Task 11.)*
  - `GET`, `PATCH { title }`, `DELETE /api/sessions/:id`.
  - `POST /api/sessions/:id/runs` nhận `RunRequest`, trả `text/event-stream`.
  - `GET /api/laws/article?law=&article=&date=` trả `{ law_label, article, effective_text, text }` (số hiệu văn bản chứa `/`, nên dùng query string).
  - `GET /api/samples` trả `{ id, label }[]`.
  - `GET /api/health` trả `{ status: "ok" }`; `GET /api/config` trả `AppConfig` (mặc định mock: `upload_enabled: true`, `upload_trains_on_data: true`, `upload_max_bytes: 2097152`).
  - `GET /api/sessions/:id/runs/:runId/events?after_seq=N` phát lại sự kiện `seq > N` của run đã lưu.
  - Request thiếu `X-Client-Id` (trừ `/api/health`) trả `400 { error: { code: "invalid_client_id" } }`. Lỗi luôn có dạng `{ error: { code, message } }`.
  - Mock trả `429 { error: { code: "quota_exhausted", message: "Demo đã hết lượt hôm nay", resets_at } }` khi `text` dán chứa "hết lượt" (để demo). *(Đổi ở Task 11.)*
- Kiểu dữ liệu (thêm vào `events.ts`):
  - `type SessionSummary = { id: string; title: string; created_at: string; updated_at: string; counts: { illegal: number; unfavorable: number }; status: "running" | "done" | "incomplete" | "error" | "interrupted" }` (spec backend mục 7, 8.5)
  - `type AppConfig = { upload_enabled: boolean; upload_trains_on_data: boolean; upload_max_bytes: number; upload_max_pages: number; quota: { runs_left_today: number; uploads_left_today: number; resets_at: string } }` (spec backend mục 7.1)
  - `type RunRequest = { kind: "initial" } | { kind: "followup"; text: string } | { kind: "rerun"; role?: RoleCode; edits?: { assumption_id: string; value: string }[] }`
  - `type SessionDetail = SessionSummary & { role: RoleCode; source_name: string; runs: { run_id: string; request: RunRequest; events: AgentEvent[] }[] }`
- `db.ts` giữ dữ liệu trong bộ nhớ. Khi khởi động, seed sẵn 2 session cũ: "HĐ lao động Công ty ABC" (6 ngày trước) và "HĐ thuê nhà Quận 3" (3 ngày trước), mỗi session đã có một run hoàn tất.
- Mẫu: `sales` = "Hợp đồng mua bán", `labor` = "Hợp đồng lao động", `lease` = "Hợp đồng thuê nhà". Cả 3 đều phát lại `sales-initial.jsonl` (đủ cho mock).
- Delay mỗi sự kiện là 400ms trong trình duyệt và 0ms trong test (`MOCK_DELAY_MS`).
- Nội dung fixture lấy đúng 5 lỗi và 5 bước của mockup (`FINDINGS`, `STEPS` trong `docs/design/mockup.html`). Thêm một lỗi thứ 6 bị `finding_retracted` ở B5 với `reason: "Không tìm được căn cứ còn hiệu lực"`.
  - `sales-error.jsonl` dừng sau B3 bằng sự kiện `error { code: "llm_unavailable", message: "Agent gặp lỗi khi tra cứu luật", retryable: true }` (mã lỗi theo spec agent mục 14).
  - Mock chọn `sales-error` khi `text` của request chứa "lỗi" (để demo). *(Đổi ở Task 11.)*
  - `rerun` dùng `sales-rerun.jsonl`: phát lại toàn bộ lỗi, version 2.
  - `sales-interrupted.jsonl` dừng sau B3 bằng `error { code: "interrupted", message: "Lượt chạy bị gián đoạn do máy chủ khởi động lại", retryable: true }`; seed thêm một session cũ ở trạng thái `interrupted` dùng fixture này.

- [x] **Step 1: Viết test thất bại**:
  - `POST /api/sessions` với `sample_id: "sales"` rồi `POST .../runs {kind:"initial"}`: đọc stream bằng `readSSE` và gộp bằng `reduceRun` thì được `status: "done"`, 2 finding `illegal`, 3 finding `unfavorable`, `version: 1`.
  - Sau đó `GET /api/sessions` có session mới với `counts {illegal:2, unfavorable:3}` và `title` lấy từ `metadata.title`.
  - `DELETE` xong thì `GET /api/sessions/:id` trả 404.
- [x] **Step 2:** `npx vitest run src/mocks`. Kỳ vọng FAIL.
- [x] **Step 3:** Viết fixtures, `db.ts`, `handlers.ts`, `browser.ts`, `node.ts`. Chạy `npx msw init public`.
- [x] **Step 4:** Chạy lại test. Kỳ vọng PASS. Bỏ qua kiểm tra `VITE_USE_MOCK=1 npm run dev` (không chạy lệnh chặn); đã thay bằng `VITE_USE_MOCK=1 npm run build` để xác nhận worker được đóng gói.
- [x] **Step 5:** Commit `feat(frontend): MSW mock API with replayable agent fixtures` (chưa commit theo yêu cầu của người dùng).

### Task 5: API client, hook dữ liệu, store lượt chạy

**Files:**
- Create: `frontend/src/lib/api.ts`, `frontend/src/features/sessions/useSessions.ts`, `frontend/src/features/chat/run-store.ts`
- Test: `frontend/src/features/chat/run-store.test.ts`, `frontend/src/features/sessions/useSessions.test.tsx`

**Interfaces:**
- Consumes: kiểu ở Task 2 và 4, `readSSE`, `reduceRun`, `endOfStream`.
- Produces:
  - `api.listSessions(): Promise<SessionSummary[]>`
  - `api.createSession(input: { file?: File; text?: string; sampleId?: string; role: RoleCode }): Promise<{ session_id: string }>`
  - `api.getSession(id): Promise<SessionDetail>`
  - `api.renameSession(id, title): Promise<void>`
  - `api.deleteSession(id): Promise<void>`
  - `api.startRun(id, req: RunRequest, signal): Promise<ReadableStream<Uint8Array>>`
  - `api.resumeRun(id, runId, afterSeq: number, signal): Promise<ReadableStream<Uint8Array>>`
  - `api.getArticle(law, article, date?): Promise<LawArticle>`
  - `api.listSamples()`, `api.health(signal): Promise<void>`, `api.getConfig(): Promise<AppConfig>`
  - `getClientId(): string` sinh và lưu UUIDv4 lần đầu; mọi hàm trên (trừ `health`) gửi `X-Client-Id`.
  - Mọi lỗi HTTP ném `ApiError { status: number; code: string; message: string; resetsAt?: string }`, đọc từ body `{ error }`.
  - Hook: `useSessions()`, `useSession(id)`, `useCreateSession()`, `useRenameSession()`, `useDeleteSession()`, `useArticle(law, article)`, `useAppConfig()`. Query key là `["sessions"]`, `["session", id]`, `["article", law, article]`, `["config"]`.
  - `useRunStore` (Zustand):
    - State: `{ sessionId: string | null; runs: RunState[]; startRun(sessionId: string, req: RunRequest): Promise<void>; loadFromDetail(detail: SessionDetail): void; abort(): void }`.
    - `runs` là các lượt chạy của session đang mở, cũ trước mới sau.
    - Khi một run kết thúc, store gọi `queryClient.invalidateQueries(["sessions"])`.
  - Helper `currentReport(runs: RunState[], version?: number): { version: number; findings: Finding[]; assumptions: Assumption[]; metadata?: Metadata; incomplete: boolean }`. Hàm chọn run mới nhất có `kind !== "followup"` và có `version` bằng tham số (mặc định là bản mới nhất). Nếu run đó lỗi thì `incomplete` là true.

- [x] **Step 1: Viết test thất bại** (`run-store.test.ts`, dùng MSW node server):
  - `startRun` với sample: `runs.at(-1).status === "done"`.
  - Mock trả stream bị đóng sớm (handler override chỉ phát 3 sự kiện rồi đóng) thì store gọi `resumeRun` với `afterSeq = 3` và run kết thúc `done` khi endpoint nối lại phát nốt.
  - Stream đóng sớm và `resumeRun` cũng hỏng thì `status === "error"`, `error.code === "stream_ended"`, và các finding đã nhận vẫn còn.
  - Mọi request của `api` (trừ `health`) có header `X-Client-Id` giống nhau qua hai lần gọi.
  - Chuyển session khi đang chạy: gọi `startRun("s1")`, rồi `loadFromDetail(detailOf("s2"))` trước khi s1 xong. Sau khi s1 phát hết, `sessionId === "s2"` và `runs` chỉ chứa run của s2.
  - `loadFromDetail` dựng lại đúng `RunState` từ `events` đã lưu: cùng kết quả với stream trực tiếp.
  - `currentReport` sau một initial và một rerun: mặc định cho version 2; với `version: 1` cho bản 1.
- [x] **Step 2:** `npx vitest run src/features`. Kỳ vọng FAIL.
- [x] **Step 3:** Viết `api.ts`, `useSessions.ts`, `run-store.ts`. `startRun` giữ một `AbortController`; `loadFromDetail` và `abort` hủy controller cũ. Mọi sự kiện kiểm tra `sessionId` của store trước khi ghi.
- [x] **Step 4:** Chạy lại test. Kỳ vọng PASS.
- [x] **Step 5:** Commit `feat(frontend): api client, session queries and run store`.

### Task 6: Khung ứng dụng và sidebar session

**Files:**
- Create: `frontend/src/app/router.tsx`, `frontend/src/app/AppLayout.tsx`, `frontend/src/app/useServerWake.ts`, `frontend/src/app/WakeBanner.tsx`, `frontend/src/features/sessions/Sidebar.tsx`, `frontend/src/features/sessions/group-sessions.ts`
- Modify: `frontend/src/app/App.tsx`
- Test: `frontend/src/features/sessions/group-sessions.test.ts`, `frontend/src/features/sessions/Sidebar.test.tsx`

**Interfaces:**
- Consumes: `useSessions`, `useRenameSession`, `useDeleteSession`.
- Produces:
  - Route `/` là màn Rà soát mới (Task 7), route `/s/:sessionId` là màn session (Task 8–10). `AppLayout` = sidebar + `<Outlet/>`.
  - `groupSessions(list: SessionSummary[], now: Date): { label: "Hôm nay" | "7 ngày trước" | "Cũ hơn"; items: SessionSummary[] }[]`. Nhóm theo `updated_at`, bỏ nhóm rỗng, mới trước cũ sau.
  - `useServerWake(): { state: "checking" | "waking" | "ready" | "failed"; retry(): void }` (spec backend mục 12): gọi `api.health` timeout 5 giây, lặp mỗi 3 giây tới tối đa 120 giây; sau 2 giây chưa có phản hồi thì `waking`; quá 120 giây thì `failed`. `AppLayout` chỉ chạy query session và config khi `ready`.
  - `WakeBanner`: `waking` hiện "Đang khởi động agent, khoảng 1 phút" (nền `lav`); `failed` hiện "Máy chủ chưa phản hồi" kèm nút "Thử lại".

- [x] **Step 1: Viết test thất bại**:
  - `groupSessions`: session cập nhật lúc 08:00 hôm nay vào "Hôm nay"; 3 ngày trước vào "7 ngày trước"; 10 ngày trước vào "Cũ hơn".
  - `Sidebar`:
    - Render 2 session seed với huy hiệu số lỗi (`1`, `2`).
    - Bấm "Rà soát mới" điều hướng tới `/`.
    - Menu `⋯` → "Xóa" mở hộp xác nhận "Xóa rà soát này? Hợp đồng và báo cáo sẽ bị xóa vĩnh viễn." Bấm "Hủy" không gọi API; bấm "Xóa" gọi `DELETE` và session biến khỏi danh sách.
    - "Đổi tên" cho sửa tên tại chỗ; Enter lưu, Esc hủy.
    - Tên dài 200 ký tự: phần tử tên có class `truncate`, và huy hiệu vẫn nằm trong DOM của dòng.
    - Dòng chân sidebar: "Không cần đăng nhập. Hợp đồng và báo cáo tự xóa sau 7 ngày."
    - Session `interrupted` hoặc `incomplete` hiện nhãn "chưa hoàn tất".
  - `useServerWake` (fake timers): health trả lời ngay thì `ready` và không có banner; health treo 2 giây thì `waking`; treo 120 giây thì `failed`; `retry()` chạy lại từ đầu.
- [x] **Step 2:** Chạy test. Kỳ vọng FAIL.
- [x] **Step 3:** Viết các file. Giao diện theo mockup: nền `oat`, rộng 264px, nút "+" màu primary. Dùng shadcn `DropdownMenu` và `AlertDialog`. Session đang mở có nền `oat-2`.
- [x] **Step 4:** Chạy test. Kỳ vọng PASS.
- [x] **Step 5:** Commit `feat(frontend): app layout and session sidebar`.

### Task 7: Màn Rà soát mới

**Files:**
- Create: `frontend/src/features/upload/NewReviewPage.tsx`, `frontend/src/features/upload/RolePicker.tsx`, `frontend/src/features/upload/validate-file.ts`
- Test: `frontend/src/features/upload/NewReviewPage.test.tsx`, `frontend/src/features/upload/validate-file.test.ts`

**Interfaces:**
- Consumes: `useCreateSession`, `api.listSamples`, `useRunStore.startRun`, `ROLE_LABELS`.
- Produces:
  - `RolePicker({ value: RoleCode; onChange(v: RoleCode): void })`: nhóm chip có `aria-pressed`. Dialog đổi vai trò ở Task 9 cũng dùng component này.
  - `validateFile(f: File, maxBytes: number): string | null`. Chỉ nhận `.pdf` và `.docx`, tối đa `maxBytes` (lấy từ `AppConfig.upload_max_bytes`, hiện 2 MB). Thông báo lỗi: "Chỉ nhận file .pdf hoặc .docx." / "File lớn hơn {N} MB. Hãy tách hoặc nén file rồi thử lại."
  - Theo `AppConfig` (spec backend mục 13): `upload_enabled = false` thì vùng upload bị khóa, kèm dòng "Bản demo hiện chỉ chạy hợp đồng mẫu". `upload_trains_on_data = true` thì hiện dòng thông báo "Nội dung sẽ được gửi tới LLM bên thứ ba và có thể được dùng để huấn luyện. Đừng upload hợp đồng thật.", không có checkbox. Hiện "Còn {n} lượt hôm nay" từ `quota.runs_left_today`. *(Đổi ở Task 11.)*

- [x] **Step 1: Viết test thất bại**:
  - `validateFile(f, 2 MB)`: `.pdf` 1 MB trả null; `.png` và `.docx` 3 MB trả đúng các câu trên ("File lớn hơn 2 MB…").
  - Config `upload_enabled: false`: vùng upload bị disable và có dòng "Bản demo hiện chỉ chạy hợp đồng mẫu"; mẫu vẫn bấm được.
  - Config `upload_trains_on_data: true`: có file hợp lệ nhưng chưa tick checkbox thì nút "Rà soát" disable. *(Đổi ở Task 11.)*
  - `createSession` hoặc `startRun` trả `429 quota_exhausted`: hiện "Demo đã hết lượt hôm nay" kèm giờ reset (định dạng `HH:mm dd/MM`), không điều hướng.
  - Trang:
    - Tiêu đề "Hợp đồng này có gì đáng lo?" hiển thị.
    - Nút "Rà soát" bị disable khi chưa có file hay văn bản.
    - Chip "Để agent đoán" có `aria-pressed="true"` mặc định.
    - Chọn file `.png` hiện thông báo lỗi và nút vẫn disable.
    - Chọn `.pdf` hợp lệ, chọn "Bên mua", bấm "Rà soát": gọi `createSession` với `role: "ben_mua"` rồi điều hướng tới `/s/:id`.
    - Bấm "Rà soát" hai lần liên tiếp chỉ gọi `createSession` một lần. Nút bị disable khi mutation đang chạy.
    - Bấm mẫu "Hợp đồng mua bán" tạo session với `sampleId: "sales"`, `role: "auto"` và điều hướng.
    - Có tab hoặc nút "Dán văn bản" mở textarea. Văn bản dưới 200 ký tự thì nút disable, kèm gợi ý "Dán ít nhất 200 ký tự của hợp đồng." *(Đổi ở Task 11.)*
- [x] **Step 2:** Chạy test. Kỳ vọng FAIL.
- [x] **Step 3:** Viết các file theo mockup:
  - Vùng kéo-thả viền đứt `oat-2`. Khi có file thì hiện chip tên file và nút ✕.
  - Dòng nhắc "Chỉ mang tính tham khảo, không thay thế luật sư."
  - Dòng mẫu "Chưa có hợp đồng? Thử ngay:".
  - Điều hướng xong thì gọi `startRun(id, { kind: "initial" })`.
- [x] **Step 4:** Chạy test. Kỳ vọng PASS.
- [x] **Step 5:** Commit `feat(frontend): new review screen with upload, paste, role and samples`.

### Task 8: Cột chat và khối tiến trình

**Files:**
- Create: `frontend/src/features/chat/SessionPage.tsx`, `frontend/src/features/chat/ChatColumn.tsx`, `frontend/src/features/chat/ProgressBlock.tsx`, `frontend/src/features/chat/ChatInput.tsx`, `frontend/src/features/chat/AgentMessage.tsx`
- Test: `frontend/src/features/chat/ProgressBlock.test.tsx`, `frontend/src/features/chat/ChatColumn.test.tsx`

**Interfaces:**
- Consumes: `useSession`, `useRunStore`, `RunState`.
- Produces:
  - `SessionPage`: route `/s/:sessionId`, bố cục chat bên trái + `ReportPanel` (Task 9) bên phải. Khi mount, gọi `loadFromDetail` trừ khi store đã giữ đúng session này.
  - `ProgressBlock({ run: RunState })`.
  - `ChatInput({ disabled: boolean; onSend(text: string): void })`.

- [x] **Step 1: Viết test thất bại**:
  - `ProgressBlock` với run đang chạy: tiêu đề "Agent đang rà soát". Mỗi bước có tên; mỗi tool call hiện tên tool và `args_summary`. Bước đang chạy có `aria-busy="true"`.
  - `ProgressBlock` với run xong (`stats {steps:5, tool_calls:10, duration_ms:38000}`): mặc định thu gọn, tiêu đề "Đã rà soát xong: 5 bước, 10 lần gọi công cụ, 38 giây". Bấm vào thì mở ra.
  - Tool call `failed` hiện nhãn "lỗi" màu `rose-ink`.
  - `ChatColumn`:
    - Tin nhắn đầu tiên của người dùng hiện tên file và "Vai trò: …".
    - Khi run đang chạy, ô nhập bị disable với placeholder "Agent đang rà soát…".
    - Khi xong, placeholder là "Hỏi tiếp, ví dụ: Viết lại Điều 8 giúp tôi".
    - Enter gửi `startRun(id, { kind: "followup", text })`; Shift+Enter xuống dòng.
    - Run lỗi hiện thẻ lỗi với `error.message` và nút "Thử lại". Bấm thì gọi lại `startRun` với `request` của run lỗi.
    - `message` của agent render trong `AgentMessage` với `font-serif`.
- [x] **Step 2:** Chạy test. Kỳ vọng FAIL.
- [x] **Step 3:** Viết các component.
  - Màu: bước xong dùng badge `sage`, bước đang chạy dùng badge `lav` có chấm nhấp nháy. Tắt nhấp nháy khi `prefers-reduced-motion`.
  - Tự cuộn xuống cuối khi có sự kiện mới, trừ khi người dùng đã cuộn lên.
  - Markdown trong `AgentMessage` dùng `react-markdown` (lựa chọn của người xây theo spec mục 7).
- [x] **Step 4:** Chạy test. Kỳ vọng PASS.
- [x] **Step 5:** Commit `feat(frontend): chat column with live agent progress`.

### Task 9: Panel báo cáo

**Files:**
- Create: `frontend/src/features/report/ReportPanel.tsx`, `frontend/src/features/report/FindingCard.tsx`, `frontend/src/features/report/LawCitation.tsx`, `frontend/src/features/report/RoleDialog.tsx`, `frontend/src/features/report/AssumptionCard.tsx`
- Test: `frontend/src/features/report/ReportPanel.test.tsx`, `frontend/src/features/report/FindingCard.test.tsx`

**Interfaces:**
- Consumes: `currentReport`, `useRunStore.startRun`, `useArticle`, `RolePicker`, `ROLE_LABELS`.
- Produces: `ReportPanel({ sessionId: string })`.

- [x] **Step 1: Viết test thất bại**:
  - Đầu panel:
    - Hiện `metadata.title` bằng `font-serif`.
    - Hiện loại hợp đồng, "Ký ngày 15/03/2026", và "Bạn là **Bên mua**". Nếu vai trò do agent đoán thì thêm "(agent đoán)".
    - Hiện nhãn "Bản 1".
  - Tab "Sai luật", "Bất lợi", "Giả định" có `role="tab"` và số đếm. Lỗi `illegal` nằm ở tab đầu, `unfavorable` ở tab thứ hai.
  - Tab không có mục: "Agent đang tìm…" khi run đang chạy, "Không có mục nào trong phần này." khi đã xong.
  - `incomplete` hiện dải "Báo cáo chưa hoàn tất do lượt rà soát bị gián đoạn."
  - `FindingCard`:
    - Mặc định thu gọn, chỉ hiện `location` và `title`.
    - Bấm thì mở: trích dẫn "“…”" bằng serif, `explanation`, "Căn cứ:" kèm nút điều luật, và khối "Đề xuất viết lại:" có nút "Sao chép". Bấm "Sao chép" gọi `navigator.clipboard.writeText(suggestion)` và đổi nhãn thành "Đã sao chép".
    - Nền thẻ: `bg-rose` cho illegal, `bg-apricot` cho unfavorable.
  - `LawCitation`: bấm "Đ.301 Luật Thương mại 2005" thì gọi `useArticle(law, article)` (gọi `GET /api/laws/article?law=36/2005/QH11&article=301&date=…`) và hiện `law_label`, `effective_text` và nguyên văn `text`. Lỗi tải hiện "Không tải được nguyên văn điều luật."
  - Nút "Đổi" vai trò mở `RoleDialog`. Chọn "Bên bán" rồi "Rà soát lại" gọi `startRun(id, { kind: "rerun", role: "ben_ban" })`.
  - `AssumptionCard` có nút "Sửa giả định này" mở ô sửa. Lưu thì gọi `startRun(id, { kind: "rerun", edits: [{ assumption_id, value }] })`.
  - Khi có từ 2 phiên bản trở lên, bộ chọn phiên bản cho xem lại "Bản 1". Khi đang xem bản cũ, nút sửa và nút đổi vai trò bị ẩn.
  - Chân panel: "Mọi trích dẫn luật đã được đối chiếu nguyên văn. Báo cáo chỉ mang tính tham khảo, không thay thế tư vấn của luật sư."
- [x] **Step 2:** Chạy test. Kỳ vọng FAIL.
- [x] **Step 3:** Viết các component.
  - Dùng shadcn `Tabs`, `Popover` cho căn cứ, `Dialog` cho đổi vai trò, `Select` cho phiên bản.
  - Panel rộng 44%, tối đa 560px, nền trắng, viền trái `line`.
  - Lỗi mới xuất hiện có hiệu ứng trượt vào nhẹ. Không có hiệu ứng khi `prefers-reduced-motion`.
- [x] **Step 4:** Chạy test. Kỳ vọng PASS.
- [x] **Step 5:** Commit `feat(frontend): report panel with tabs, citations, versions and reruns`.

### Task 10: Luồng đầy đủ, màn hẹp, kiểm tra với mockup

**Files:**
- Modify: `frontend/src/features/chat/SessionPage.tsx` (bố cục màn hẹp)
- Create: `frontend/src/app/full-flow.test.tsx`, `frontend/README.md`

**Interfaces:**
- Consumes: toàn bộ các task trước.

- [x] **Step 1: Viết test luồng** `full-flow.test.tsx`, render `<App/>` với MSW và `MOCK_DELAY_MS=0`:
  - Bấm mẫu "Hợp đồng mua bán" thì tới `/s/:id`. Chờ "Đã rà soát xong"; tab "Sai luật" đếm 2, "Bất lợi" đếm 3. Sidebar có session mới ở nhóm "Hôm nay" với huy hiệu 2 và 3.
  - Gửi "Viết lại Điều 8 giúp tôi": xuất hiện câu trả lời của agent, báo cáo vẫn là "Bản 1".
  - Đổi vai trò sang "Bên bán": báo cáo thành "Bản 2".
  - Bấm session seed "HĐ thuê nhà Quận 3" rồi bấm lại session mới: báo cáo vẫn là "Bản 2" và tiến trình các lượt cũ xem lại được.
- [x] **Step 2:** Chạy `npm test`. Kỳ vọng FAIL ở những chỗ chưa nối, sửa cho tới khi PASS.
- [x] **Step 3:** Dưới 900px: ẩn sidebar (thay bằng nút menu mở `Sheet`), và panel báo cáo chuyển thành tab "Chat" / "Báo cáo" phía trên nội dung.
- [x] **Step 4:** Chạy `VITE_USE_MOCK=1 npm run dev` và so sánh với `docs/design/mockup.html` ở 1440px và 375px:
  - Màu, font, khoảng cách của sidebar, màn Rà soát mới, khối tiến trình, thẻ lỗi, popover căn cứ.
  - Dùng Tab để duyệt toàn bộ luồng; focus phải luôn thấy được.
  - Ghi các chỗ lệch vào PR. (Đã kiểm 2026-12-04: sửa chiều cao bố cục, MSW `quiet`; các chỗ lệch còn lại chuyển sang Task 11.)
- [x] **Step 5:** Viết `frontend/README.md` với cách chạy (`npm i`, `VITE_USE_MOCK=1 npm run dev`, `npm test`) và cách thêm fixture.
- [x] **Step 6:** Chạy `npm test`, `npm run build`, `npm run lint`. Kỳ vọng cả ba không lỗi.
- [x] **Step 7:** Commit `feat(frontend): end-to-end mock flow and responsive layout`.

### Task 11: Bỏ checkbox đồng ý và ô dán văn bản (quyết định 2026-12-04)

Người dùng chốt sau khi xem bản chạy thật: dòng về provider huấn luyện chỉ là thông báo, không có checkbox; màn Rà soát mới chỉ nhận file, không có ô dán văn bản. Rủi ro pháp lý về sự đồng ý (Luật BVDLCN 2025) đã nêu và ghi ở spec backend mục 13. Spec backend mục 7.1, 7.2, 13 và spec frontend mục 5.5 đã sửa theo.

**Files:**
- Modify: `frontend/src/lib/events.ts` (`AppConfig`), `frontend/src/lib/api.ts` (`createSession`), `frontend/src/mocks/handlers.ts`, `frontend/src/mocks/db.ts`, `frontend/src/features/upload/NewReviewPage.tsx` và test liên quan.

**Interfaces:**
- `AppConfig`: `upload_requires_consent` đổi tên thành `upload_trains_on_data`; bỏ `paste_max_chars`.
- `api.createSession(input: { file?: File; sampleId?: string; role: RoleCode })`: bỏ `text`, `consent`.
- Mock: `POST /api/sessions` chỉ nhận `file` hoặc `sample_id`; bỏ `consent_required`. Kịch bản demo đổi sang dựa vào tên file: tên chứa `het-luot` thì `429 quota_exhausted`; tên chứa `loi` thì chạy `sales-error`.

- [x] **Step 1: Sửa test trước:** không còn checkbox; dòng thông báo hiện khi `upload_trains_on_data` và nút "Rà soát" bật được khi có file hợp lệ; không còn nút "Dán văn bản"; 429 kích hoạt bằng file tên `het-luot.pdf`.
- [x] **Step 2:** Chạy test. Kỳ vọng FAIL.
- [x] **Step 3:** Sửa code. Dòng gợi ý vùng upload đổi thành ".pdf hoặc .docx, tối đa {N} MB. Chưa hỗ trợ bản scan." (mockup ghi "kể cả bản scan", nhưng spec agent chưa hỗ trợ OCR). Nút "Rà soát" không xuống dòng ở 375px.
- [x] **Step 4:** Chạy `npm test`, `npm run build`, `npm run lint`.
- [x] **Step 5:** Commit `feat(frontend): notice-only upload warning and file-only upload`.
