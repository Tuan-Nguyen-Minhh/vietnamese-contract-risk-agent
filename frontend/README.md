# Frontend — rà soát hợp đồng bằng AI

SPA Vite + React 19 + TypeScript (strict) + Tailwind v4 + shadcn/ui. Giao diện tiếng Việt.
Mọi gọi server đi qua `src/lib/api.ts`; luồng agent đọc SSE bằng `src/lib/sse.ts`, gộp vào trạng thái
bằng reducer thuần `src/features/chat/run-reducer.ts`, lưu ở store Zustand `src/features/chat/run-store.ts`.
Backend thật là FastAPI; địa chỉ API lấy từ `VITE_API_BASE` (mặc định cùng origin).

## Cách chạy

Cần Node.js (≥ 20). Trong thư mục `frontend/`:

```sh
npm i
VITE_USE_MOCK=1 npm run dev    # chạy hoàn toàn trên mock API (MSW), không cần backend
npm test                       # vitest run
npm run build                  # kiểm tra TypeScript + build
npm run lint                   # ESLint
```

Trên Windows PowerShell, bật mock bằng:

```powershell
$env:VITE_USE_MOCK = "1"; npm run dev
```

Khi `VITE_USE_MOCK=1`, MSW phát lại các fixture `.jsonl` trong `src/mocks/fixtures/` thay cho backend.
Có sẵn hợp đồng mẫu; không cần đăng nhập. Độ trễ giả lập chỉnh bằng `MOCK_DELAY_MS` / `VITE_MOCK_DELAY_MS`
(mặc định 400ms trong trình duyệt, 0 trong test).

Biến môi trường `VITE_*` chỉ đọc lúc build/dev và được nhúng vào bundle trình duyệt;
**không đưa API key hay bí mật vào frontend** (CLAUDE.md mục 7). Xem danh sách biến mẫu ở `.env.example`.

## Chạy với backend thật và triển khai

### Dev cục bộ với backend thật

1. Ở thư mục gốc repo, khởi động backend FastAPI (không đặt `DATABASE_URL` sẽ dùng `InMemoryStore`; cần `.env` và `config/llm.yaml` khi chạy kho luật / LLM thật):

```powershell
uv run uvicorn src.api.app:app --reload
```

2. Trong thư mục `frontend/`, chạy dev server không bật mock (tùy chọn sao chép `.env.example` thành `.env`, để `VITE_USE_MOCK=0` và `VITE_API_BASE=`):

```powershell
npm run dev
```

`vite.config.ts` tự proxy mọi request `/api/*` (gồm cả luồng SSE `POST /api/sessions/:id/runs` và `GET .../events`) sang `VITE_DEV_API_PROXY` (mặc định `http://127.0.0.1:8000`), nên gọi cùng origin mà không vướng CORS.

### Build và triển khai tĩnh (production)

- **Biến môi trường build frontend:** đặt `VITE_API_BASE` bằng URL gốc của backend đã triển khai (ví dụ `https://your-api.onrender.com`, không có dấu `/` ở cuối) và `VITE_USE_MOCK=0` (hoặc không đặt) trước khi chạy `npm run build`.
- **CORS trên backend:** đặt biến `FRONTEND_ORIGIN` trên dịch vụ backend khớp đúng origin của frontend (ví dụ `https://your-app.vercel.app`, không có dấu `/` ở cuối) để middleware CORS (`src/api/app.py`) cho phép trình duyệt gọi API kèm các header `X-Client-Id`, `Content-Type`, `Last-Event-ID`.
- **Rewrite SPA cho deep link (`/s/:sessionId`):** repo đã có sẵn hai file cấu hình fallback mọi đường dẫn về `index.html` khi tải lại trang:
  - `vercel.json` cho Vercel.
  - `public/_redirects` cho Cloudflare Pages và Netlify (Vite tự chép thành `dist/_redirects` khi build).

## Cấu trúc `src/`

```
src/
├── app/          # router, layout, provider, hook app-level
├── features/
│   ├── sessions/ # sidebar session, hook dữ liệu
│   ├── upload/   # màn "Rà soát mới"
│   ├── chat/     # cột chat, khối tiến trình, store lượt chạy, reducer
│   └── report/   # panel báo cáo, thẻ lỗi, popover điều luật, đổi vai trò
├── components/ui # shadcn (không sửa tay)
├── lib/          # api client, đọc SSE, kiểu sự kiện `events.ts`
└── mocks/        # mock API MSW + fixture `.jsonl`
```

Kiểu sự kiện SSE và `Finding` chỉ khai báo ở `src/lib/events.ts`. Component `PascalCase.tsx`,
hook `useXxx.ts`, file khác `kebab-case.ts`. Chuỗi tiếng Việt viết thẳng trong code.

**Không ghi nội dung hợp đồng ra `console.log` hay log** (CLAUDE.md mục 7). Không dùng cookie;
id ẩn danh lưu `localStorage["client_id"]`, gửi header `X-Client-Id`.

## Cách thêm fixture (kịch bản mock)

1. Tạo file `src/mocks/fixtures/<tên>.jsonl`, **một sự kiện mỗi dòng**, mỗi dòng một JSON đúng
   `AgentEvent`: `{ "event": "...", "run_id": "...", "seq": n, "data": {...} }`.
   - `seq` tăng dần trong một `run_id`; `run_started` đầu, `run_finished` hoặc `error` cuối.
   - `event` ∈ `run_started`, `step_started`, `tool_call`, `tool_result`, `step_finished`,
     `metadata`, `assumption`, `finding`, `finding_retracted`, `message_delta`, `report_ready`,
     `run_finished`, `error`. Schema `data` xem `src/lib/events.ts` và spec agent mục 6.2.
   - `report_ready.version` quyết định "Bản n"; `finding_retracted.id` gỡ một `finding` trước đó.
   - **Chuẩn hóa Unicode NFC**; file UTF-8. Hợp đồng trong fixture phải là hợp đồng tự soạn /
     đã ẩn danh, không dùng hợp đồng thật (CLAUDE.md mục 7).
2. Nạp trong `src/mocks/db.ts`: `import xxxRaw from './fixtures/<tên>.jsonl?raw'`, parse bằng
   `parseFixture`, thêm vào `FIXTURES`, chọn kịch bản trong `startRun` (`initial` / `followup` /
   `rerun` / `error` / `interrupted`, hoặc thêm nhánh mới).
3. Nếu fixture kiểm tra luật (`legal_basis`, trích dẫn nguyên văn), đối chiếu `src/mocks/laws.ts`.
4. Chạy `npm test`. Trong trình duyệt mock, độ trễ giữa các sự kiện chỉnh bằng `MOCK_DELAY_MS`.
