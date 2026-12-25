# Thiết kế backend

Ngày: 2026-12-04
Trạng thái: đã duyệt (2026-12-04). Các câu hỏi ở mục 18 vẫn mở.

Spec này chốt phần bao quanh agent để thành dịch vụ web cho demo công khai: H8 (vận chuyển sự kiện và API), H9 (lưu trữ session), H13 (chế độ demo) và lớp guardrail vận hành của H7. Mã H1–H13 theo bảng ở `CLAUDE.md` mục 5.1.

Thay thế phần backend trong [`2026-12-03-architecture-notes.md`](2026-12-03-architecture-notes.md). Khi hai tài liệu khác nhau, spec này đúng.

Ngoài phạm vi:

- Bên trong một lượt chạy (vòng lặp, tools, prompt, LLM client, sự kiện, `Finding`): [spec agent](2026-12-03-agent-design.md). Spec này chỉ gọi `run_agent` và nhận sự kiện qua `EventSink`.
- Kho luật, quy tắc, eval: spec riêng. Backend chỉ dùng `LawStore.get` cho popover điều luật.

Các chỗ ghi **(Claude đề xuất)** là quyết định của Claude khi viết spec, chưa được người dùng duyệt riêng. Danh sách ở mục 16.

## 1. Mục đích

Người xem CV mở link, không đăng nhập, bấm hợp đồng mẫu và thấy agent chạy thật trong 1–2 phút (`CLAUDE.md` mục 1). Backend phải làm được việc đó trên **nền tảng miễn phí**: máy ngủ khi rảnh, ổ đĩa không giữ dữ liệu, quota LLM dùng chung cho mọi người xem.

Thứ người xem thấy được ở backend là giao thức sự kiện: có kiểu, có `run_id` + `seq`, nối lại được, phát lại được. Phần đó phải gọn và đúng; phần còn lại giữ đơn giản.

## 2. Mục tiêu, không làm, phản mục tiêu

**Mục tiêu**

- Chạy trên một container miễn phí, ngủ khi rảnh, thức khi có người vào.
- Không mất dữ liệu khi máy ngủ hoặc khởi động lại: mọi trạng thái nằm trong Postgres bên ngoài.
- Lượt chạy tiếp tục khi trình duyệt mất kết nối; trình duyệt nối lại được bằng `after_seq`; mở lại session là phát lại sự kiện.
- Mỗi id ẩn danh chỉ thấy session của mình. Dữ liệu tự xóa sau 7 ngày.
- Quota LLM free được chia đều: trần theo id và toàn hệ thống; hết thì báo rõ.
- Upload thật làm đủ (giới hạn, thông báo, xóa thật) nhưng tắt được bằng cờ. Chỉ nhận file, không dán văn bản.

**Không làm**

- Nhiều instance, hàng đợi, worker riêng.
- Đăng nhập, tài khoản, chia sẻ session.
- Hủy lượt chạy từ UI (chỉ hủy khi xóa session).
- Trình xem trace trên web.
- Giữ máy luôn thức. Script ping là tùy chọn vận hành (mục 12), không phải yêu cầu.

**Phản mục tiêu** (xảy ra thì coi như hỏng, kể cả khi chạy được)

- Một id đọc được session, sự kiện hay file của id khác.
- Nội dung hợp đồng xuất hiện trong log, trace, thông báo lỗi hay analytics.
- Xóa session mà file hoặc nội dung hợp đồng còn lại ở đâu đó.
- Người xem mở link lúc máy ngủ và thấy trang trắng hoặc lỗi không giải thích.
- Một người bấm liên tục làm hết quota của mọi người.

## 3. Ràng buộc

Tra cứu ngày 2026-12-04. Render và Neon chỉ là nền tảng tham chiếu; backend không được phụ thuộc riêng vào chúng.

- Web service free kiểu Render: ngủ sau 15 phút không có request vào, thức mất khoảng 1 phút, ổ đĩa mất dữ liệu khi ngủ, khởi động lại hoặc deploy, có thể bị khởi động lại bất kỳ lúc nào. 750 giờ mỗi tháng. Nhân viên Render khuyên không ping giữ máy thức. Nguồn: [render.com/docs/free](https://render.com/docs/free).
- Postgres free của Render hết hạn sau 30 ngày, nên không dùng. Postgres free kiểu Neon: 1 GB mỗi project, tự tắt sau 5 phút rảnh. Nguồn: [neon.com/faqs/free-plan-limits-and-quotas](https://neon.com/faqs/free-plan-limits-and-quotas).
- Một lượt chạy kéo dài tối đa `run_timeout_s = 360` (spec agent mục 14) và tốn 15–40 lời gọi LLM.
- Frontend là SPA tĩnh, host riêng, khác domain với API.
- Python 3.12, `uv` (theo plan agent).

## 4. Các cách đã cân nhắc

**Nơi chạy và cách đánh thức** (người dùng chọn):

| Cách | Mô tả | Kết quả |
|---|---|---|
| Máy trả phí có ổ đĩa | SQLite + file trên đĩa | Loại: người dùng muốn nền tảng miễn phí |
| Free, có người vào mới đánh thức | Frontend gọi `/api/health`, hiện banner trong lúc chờ | **Đã chọn** |
| Free, script ping định kỳ | Giữ máy thức | Chỉ là tùy chọn vận hành, vẫn cần banner vì máy có thể khởi động lại |

**Cách chạy lượt chạy và truyền sự kiện** (người dùng chọn cách 1):

| Cách | Mô tả | Đánh đổi | Kết quả |
|---|---|---|---|
| 1. Một service, task asyncio | Sự kiện ghi Postgres rồi đẩy qua hàng đợi trong bộ nhớ tới các kết nối SSE | Một instance; mất task khi restart | **Đã chọn** |
| 2. API + worker + Redis | Hàng đợi ngoài, worker riêng | Ba service free, phức tạp hơn nhu cầu | Loại |
| 3. Như 1 + `LISTEN/NOTIFY` | Nhiều instance | Pooler của Neon không hợp với `LISTEN`; không cần nhiều instance | Loại |

**Upload thật** (người dùng chọn): làm đủ, tắt mặc định bằng cờ. Người dùng cho phép gửi nội dung upload tới provider có `trains_on_data: true`, với điều kiện người upload thấy dòng thông báo (không có checkbox; Đổi ngày 2026-12-04 theo quyết định của người dùng: bỏ checkbox đồng ý, chỉ hiện dòng thông báo; bỏ dán văn bản, chỉ nhận file.)

**Hết quota** (người dùng chọn): xoay vòng nhiều provider free (cơ chế của spec agent mục 10); hết tất cả thì báo "hết lượt". Không phát lại bản ghi thay cho lượt chạy thật.

## 5. Kiến trúc

```
Trình duyệt ──► host tĩnh (SPA, luôn sẵn sàng)
     │
     │ fetch + header X-Client-Id
     ▼
FastAPI (1 tiến trình, uvicorn --workers 1, container free)
  ├─ api/        REST + SSE, CORS chỉ cho origin frontend
  ├─ runs/       RunManager: tạo task asyncio cho run_agent, giữ Broadcaster
  ├─ storage/    Store (Postgres) : session, run, event, file, snapshot, usage, trace
  ├─ quota/      trần theo id, theo IP, toàn hệ thống; dung lượng provider
  └─ jobs/       dọn dữ liệu 7 ngày, xử lý lượt chạy mồ côi khi khởi động
     │
     ▼
Postgres free bên ngoài (DATABASE_URL)
```

- Thư mục mã: `src/api/`, `src/storage/`, `src/runs/`, `src/quota/`, `src/jobs/` **(Claude đề xuất `runs/`, `quota/`, `jobs/`)**. Cây trong `CLAUDE.md` mục 4 thêm ba mục này khi spec được duyệt.
- Một tiến trình là bắt buộc: `Broadcaster` nằm trong bộ nhớ. Dockerfile chạy `uvicorn src.api.app:app --workers 1`.
- Không đọc ghi gì trên ổ đĩa của container ngoài file trong image (`samples/`, `laws/`, `rules/`, `src/prompts/`). File tạm cho `read_contract` (nếu cần đường dẫn) dùng thư mục tạm và xóa ngay sau khi đọc.

## 6. Danh tính ẩn danh

Thay cookie `HttpOnly` trong architecture-notes bằng header, vì frontend và API khác domain nên cookie `SameSite=Lax` không được gửi **(Claude đề xuất)**.

- Lần đầu vào, frontend sinh UUIDv4 bằng `crypto.randomUUID()`, lưu `localStorage["client_id"]`, gửi trong header `X-Client-Id` ở mọi request `/api/*` trừ `/api/health`.
- Server chỉ nhận UUID đúng định dạng; sai hoặc thiếu thì `400 invalid_client_id`. Server lưu `client_id` dưới dạng SHA-256 (không lưu bản gốc), để lộ DB không cho phép giả danh.
- Mọi truy vấn session, run, event, file đều có `WHERE client_hash = :h`. Session của id khác trả `404` (không phải `403`), để không lộ là session tồn tại.
- CORS: chỉ `FRONTEND_ORIGIN`; cho phép header `X-Client-Id`, `Content-Type`, `Last-Event-ID`; không dùng credentials. Không cần chống CSRF vì không có cookie.
- Xóa `localStorage` là mất quyền truy cập session cũ. Chấp nhận với demo; UI không cần nói thêm.
- Tạo id mới để lách quota được chặn bằng trần theo IP (mục 9).

## 7. API

Mọi đường dẫn có tiền tố `/api`. Lỗi trả `{"error": {"code": "...", "message": "..."}}`, `message` tiếng Việt, không chứa nội dung hợp đồng.

| Method | Path | Mục đích |
|---|---|---|
| `GET` | `/health` | Đánh thức máy. Không chạm DB. Trả `{"status": "ok"}` |
| `GET` | `/config` | Cờ và hạn mức hiển thị cho UI (mục 7.1) |
| `GET` | `/samples` | `[{id, label}]` từ `samples/samples.yaml` |
| `GET` | `/sessions` | `SessionSummary[]` của id hiện tại, mới nhất trước |
| `POST` | `/sessions` | Tạo session (mục 7.2). Trả `201 {session_id}` |
| `GET` | `/sessions/{id}` | `SessionDetail`: session + mọi run kèm toàn bộ sự kiện |
| `PATCH` | `/sessions/{id}` | `{title}`, 1–120 ký tự |
| `DELETE` | `/sessions/{id}` | Hủy run đang chạy, xóa thật mọi thứ. `204` |
| `POST` | `/sessions/{id}/runs` | Bắt đầu run, trả luồng SSE (mục 8) |
| `GET` | `/sessions/{id}/runs/{run_id}/events?after_seq=N` | Nối lại: sự kiện `seq > N`, rồi stream tiếp nếu run chưa xong |
| `GET` | `/laws/article?law=36/2005/QH11&article=301&date=2026-03-15` | Nguyên văn điều luật cho popover |

- `SessionSummary`, `SessionDetail`, `RunRequest` đúng kiểu trong plan frontend Task 4. `SessionSummary.status` thêm `incomplete` và `interrupted`; giá trị bằng `status` của run mới nhất (bảng ở mục 8.5).
- Endpoint điều luật đổi từ `/laws/{law_id}/articles/{article}` sang query string **(Claude đề xuất)**: số hiệu văn bản chứa `/` (`36/2005/QH11`), và `%2F` trong path hay bị proxy giải mã sai. Trả `{law_label, article, effective_text, text}`; `404` khi không có điều luật hiệu lực tại `date`. Không cần `X-Client-Id` vì luật là dữ liệu công khai.

### 7.1. `GET /config`

```json
{
  "upload_enabled": false,
  "upload_trains_on_data": true,
  "upload_max_bytes": 2097152,
  "upload_max_pages": 30,
  "quota": { "runs_left_today": 8, "uploads_left_today": 3, "resets_at": "2026-12-05T00:00:00+07:00" }
}
```

`quota` tính cho id gửi request. Ngày tính theo giờ Việt Nam (UTC+7) **(Claude đề xuất)**.

### 7.2. `POST /sessions`

`multipart/form-data`, đúng một trong `sample_id`, `file`; kèm `role` (mặc định `auto`). Không có trường `text` và `consent` (Đổi ngày 2026-12-04 theo quyết định của người dùng: bỏ checkbox đồng ý, chỉ hiện dòng thông báo; bỏ dán văn bản, chỉ nhận file.)

| Kiểm tra | Lỗi |
|---|---|
| Không có hoặc có nhiều hơn một nguồn | `400 invalid_source` |
| `sample_id` không có trong `samples.yaml` | `404 sample_not_found` |
| `file` khi `UPLOAD_ENABLED=false` | `403 upload_disabled` |
| MIME không phải `.pdf`, `.docx` (kiểm cả magic bytes, không tin đuôi file) | `415 unsupported_type` |
| File > `upload_max_bytes`, PDF > `upload_max_pages` trang | `413 too_large` |
| Hết lượt upload trong ngày | `429 quota_exhausted` |
| `role` ngoài danh sách mã vai trò | `400 invalid_role` |

- Văn bản dán chuẩn hóa NFC trước khi đếm và lưu.
- Session mới có `title` = nhãn mẫu, tên file, hoặc "Văn bản dán"; agent cập nhật lại từ `metadata.title` (mục 8.3).
- Tạo session không tự chạy. Frontend gọi tiếp `POST /runs {kind: "initial"}`, như mock hiện tại.

## 8. Lượt chạy và SSE

### 8.1. Bắt đầu

`POST /sessions/{id}/runs` với `RunRequest`. Thứ tự kiểm tra:

1. Session thuộc id hiện tại, không thì `404`.
2. Session đang có run `running`: `409 run_in_progress`.
3. `initial` chỉ được khi session chưa có run nào có snapshot (tức chưa có run nào qua được B1); `followup`, `rerun` cần ít nhất một snapshot (mục 8.5): sai thì `409 invalid_run_kind`. Nhờ vậy "Thử lại" sau một `initial` hỏng trước B1 vẫn là `initial`, còn hỏng sau B1 thì frontend gửi `rerun` không kèm sửa đổi.
4. Quota (mục 9): `429 quota_exhausted` kèm `resets_at`.
5. Dung lượng provider: không còn provider nào phục vụ được `content_origin` của session cho các `purpose` của `kind` này: `429 quota_exhausted`, `message` "Demo đã hết lượt gọi LLM hôm nay".

Qua hết thì: tạo bản ghi `runs` (`status = running`), trừ quota, gán `report_version` (= số phiên bản lớn nhất đã có sự kiện `report_ready` trong session + 1 với `initial`, `rerun`; `None` với `followup`; run hỏng trước `report_ready` không giữ số, nên lần thử lại dùng lại số đó và không có lỗ hổng), dựng `RunInput` (với `followup`, `rerun`: `previous` lấy từ snapshot gần nhất), giao cho `RunManager`, trả `200 text/event-stream`.

Quota trừ ngay khi run bắt đầu, kể cả khi run lỗi sau đó **(Claude đề xuất)**: đơn giản, và chặn được việc bấm lại liên tục khi provider lỗi.

### 8.2. `RunManager` và `Broadcaster`

- `RunManager.start(run)` tạo `asyncio.Task` chạy `run_agent(inp, sink, deps)`. Task không gắn với request HTTP: client ngắt kết nối không hủy task.
- `sink` là `PersistingSink`: với mỗi `AgentEvent`, (1) ghi `run_events(run_id, seq, event, data)` trong một transaction, (2) đẩy vào `Broadcaster` của run đó. Ghi DB trước, đẩy sau, để client nối lại không bao giờ thấy lỗ hổng `seq`.
- `Broadcaster`: mỗi run một danh sách `asyncio.Queue` cho các subscriber. Subscriber chậm (hàng đợi đầy 1000 sự kiện) bị ngắt; client nối lại bằng `after_seq`.
- Task kết thúc (bình thường, lỗi hay bị hủy): cập nhật `runs.status`, `finished_at`, lưu snapshot nếu có, đóng `Broadcaster`.
- Ghi DB lỗi giữa chừng: hủy task, cố ghi `runs.status = error`. Client đang stream nhận sự kiện `error {code: "internal"}` do backend sinh (không lưu được thì chỉ gửi qua stream).
- Hủy: `DELETE /sessions/{id}` gọi `cancel()` trên token của run đang chạy, chờ task dừng tối đa 70 giây (một lời gọi LLM tối đa 60 giây), rồi xóa.

### 8.3. Định dạng luồng

```
event: tool_call
id: 7
data: {"event":"tool_call","run_id":"r_...","seq":7,"data":{...}}

: ping
```

- `data` là đúng dòng JSONL của fixture frontend; `id` = `seq` để dùng được `Last-Event-ID`.
- Comment `: ping` mỗi 15 giây **(Claude đề xuất)**: giữ kết nối qua proxy của nền tảng và tính là có traffic, nên máy không ngủ giữa lượt chạy khi người xem còn mở tab.
- Header: `Cache-Control: no-cache`, `X-Accel-Buffering: no`.
- Luồng đóng sau sự kiện cuối (`run_finished` hoặc `error`).
- Khi nhận `metadata`, backend cập nhật `sessions.title` nếu người dùng chưa đổi tên (`title_locked = false`) và `metadata.title` không rỗng. Title là nội dung do agent tóm tắt từ hợp đồng; chỉ lưu DB, không log.

### 8.4. Nối lại, phát lại, lượt chạy mồ côi

- `GET .../events?after_seq=N` (hoặc header `Last-Event-ID: N`): đăng ký vào `Broadcaster` trước, đọc DB `seq > N`, gửi; rồi gửi các sự kiện từ hàng đợi có `seq` lớn hơn sự kiện cuối đã gửi. Run đã xong thì chỉ gửi từ DB rồi đóng.
- `GET /sessions/{id}` trả mọi sự kiện của mọi run; frontend dựng bằng reducer như khi stream.
- **Lượt chạy mồ côi:** khi khởi động, mọi run `running` là mồ côi (task đã mất cùng tiến trình cũ). Backend ghi thêm sự kiện `error {code: "interrupted", message: "Lượt chạy bị gián đoạn do máy chủ khởi động lại", retryable: true}` với `seq` kế tiếp, đặt `status = interrupted`. Finding đã phát vẫn giữ; frontend hiện nhãn "chưa hoàn tất" và nút "Thử lại" như với mọi lỗi giữa chừng. Run mồ côi không hoàn lại quota.

### 8.5. Trạng thái run và snapshot

| Kết thúc | `runs.status` | Lưu snapshot |
|---|---|---|
| `RunResult.status = done` | `done` | Có, nếu `kind` là `initial`/`rerun` |
| `RunResult.status = incomplete` | `incomplete` | Có, nếu `kind` là `initial`/`rerun` và `snapshot` khác `None` |
| `RunResult.status = error` (kể cả `cancelled`) | `error` | Có, nếu `snapshot` khác `None` (đã qua B1) |
| Mồ côi khi khởi động | `interrupted` | Không |

- `followup` không tạo snapshot mới: hỏi tiếp không đổi điều khoản, metadata hay báo cáo.
- `previous` của run mới = snapshot gần nhất của session. Run `rerun` áp sửa đổi lên snapshot đó; snapshot mới chứa giá trị đã sửa.
- Frontend hiện `incomplete` và `interrupted` cùng nhãn "chưa hoàn tất".

## 9. Quota và dung lượng provider

Giá trị khởi đầu, đặt bằng biến môi trường **(Claude đề xuất)**:

| Trần | Mặc định | Đếm |
|---|---|---|
| `RUNS_PER_CLIENT_PER_DAY` | 10 | mọi `kind` |
| `UPLOADS_PER_CLIENT_PER_DAY` | 3 | session tạo từ `file` |
| `RUNS_PER_IP_PER_DAY` | 30 | mọi `kind`, chặn lách bằng id mới |
| `RUNS_GLOBAL_PER_DAY` | 150 | mọi `kind` |
| `REQUESTS_PER_CLIENT_PER_MINUTE` | 60 | mọi request `/api/*` trừ `/health`, đếm trong bộ nhớ |

- Đếm theo ngày lưu trong bảng `quota_usage(scope, key, day, count)`; tăng bằng `INSERT ... ON CONFLICT DO UPDATE ... RETURNING count` trong cùng transaction với tạo run, để hai request đồng thời không cùng lọt.
- IP lấy từ `X-Forwarded-For` chỉ khi `TRUST_PROXY=true` (lấy phần tử bên phải nhất, xem mục 9.1); lưu dưới dạng HMAC-SHA256 với `IP_HASH_SECRET`, không lưu IP gốc.
- **Dung lượng provider:** spec agent giữ bộ đếm RPM/RPD trong bộ nhớ; trên máy free, bộ đếm về 0 mỗi lần máy thức và gửi vượt quota thật. Spec này yêu cầu `RateLimiter` đọc ghi qua một `UsageStore` (mục 15). Backend cài `PostgresUsageStore`: bảng `llm_usage(provider, window, window_start, count)` với cửa sổ phút và ngày. Kiểm tra ở bước 5 mục 8.1 dùng cùng store: ước tính một run cần `max_llm_calls_per_run` lời gọi; nếu tổng RPD còn lại của các provider phù hợp ít hơn số đó, từ chối.
- Hết quota giữa chừng: agent xử lý theo spec agent mục 14 (bỏ lô, `incomplete`, hoặc `llm_unavailable`).

### 9.1. Địa chỉ IP và giới hạn body (bổ sung 2026-12-06)

1. **`X-Forwarded-For` khi `TRUST_PROXY=true`:** giả định đúng một proxy tin cậy đứng trước backend và proxy đó **nối** IP thật của client vào cuối header. Backend lấy phần tử không rỗng **bên phải nhất**. Phần bên trái do client tự chèn nên bỏ qua; lấy phần tử đầu thì client chỉ cần gửi `X-Forwarded-For: <IP giả>` là lách được trần theo IP. Khi `TRUST_PROXY=false` header bị bỏ qua. Nếu sau này có thêm một tầng proxy, phải sửa luật chọn phần tử (đếm từ phải theo số tầng).
2. **Trần body tính trên byte thật nhận được:** ngoài kiểm `Content-Length` sớm, một middleware ASGI thuần bọc `receive`, cộng dồn byte của các message `http.request`. Vượt `UPLOAD_MAX_BYTES + 65536` thì dừng đọc và trả `413 too_large` (cùng nội dung với kiểm `Content-Length`). Nhờ vậy request chunked, không có `Content-Length`, không làm bộ parse form ghi tạm lên đĩa quá trần. Middleware nằm trong cùng (trong log và CORS) nên dòng log vẫn ghi status 413 và response vẫn có header CORS.

Hai việc dưới đây chưa làm; chúng nằm ở mục 18 (câu hỏi 3 và 4) và **phải xong trước khi bật `UPLOAD_ENABLED=true`**.

## 10. Lưu trữ (Postgres)

SQLAlchemy 2 async + `asyncpg`, migration bằng Alembic, chạy `alembic upgrade head` khi container khởi động **(Claude đề xuất)**.

| Bảng | Cột chính | Ghi chú |
|---|---|---|
| `sessions` | `id`, `client_hash`, `title`, `title_locked`, `role`, `source_kind` (`sample`/`file`), `sample_id`, `source_name`, `created_at`, `last_active_at` | `status` tính từ run mới nhất |
| `session_sources` | `session_id`, `mime`, `size`, `bytes` (`bytea`) | Chỉ có với `file`. Mẫu đọc từ image |
| `runs` | `id`, `session_id`, `kind`, `request` (jsonb), `status` (`running`/`done`/`incomplete`/`error`/`interrupted`), `report_version`, `started_at`, `finished_at` | |
| `run_events` | `run_id`, `seq`, `event`, `data` (jsonb), `created_at` | Khóa chính `(run_id, seq)` |
| `run_snapshots` | `run_id`, `data` (jsonb) | `PreviousRun` cho `followup`/`rerun` (mục 15) |
| `traces` | `run_id`, `line` (jsonb) | `TraceSink` của agent; chỉ metadata |
| `quota_usage` | `scope`, `key`, `day`, `count` | |
| `llm_usage` | `provider`, `window`, `window_start`, `count` | |

- Mọi bảng con có `ON DELETE CASCADE` theo `sessions.id`. Xóa session là một câu `DELETE`; file nằm trong DB nên không còn bản nào ở chỗ khác.
- File upload lưu trong DB thay vì kho file **(Claude đề xuất)**: giới hạn 2 MB, không cần thêm dịch vụ, xóa thật dễ chứng minh.
- `last_active_at` cập nhật khi tạo session, tạo run, đổi tên, và khi `GET /sessions/{id}`.
- `run_snapshots` và `session_sources` chứa nội dung hợp đồng. Không bảng nào khác được chứa nội dung hợp đồng, trừ `run_events` (trích dẫn trong `finding`, `message_delta`, `metadata` là thứ người dùng cần xem lại) và `sessions.title`.
- Neon qua pooler (PgBouncer chế độ transaction) không hợp với prepared statement của `asyncpg`: dùng chuỗi kết nối trực tiếp, hoặc đặt `statement_cache_size=0`. Người triển khai chọn và ghi vào `.env.example`.
- Test: `Store` là Protocol, có `InMemoryStore` cho unit test; test tích hợp với Postgres thật chạy khi có `TEST_DATABASE_URL`, bỏ qua khi không có.

## 11. Dọn dữ liệu

- `jobs.cleanup()` chạy khi khởi động (sau khi xử lý run mồ côi) và mỗi 60 phút trong tiến trình. Máy ngủ thì không chạy, cũng không cần: không ai dùng thì không có gì mới để dọn, và lần thức sau sẽ dọn ngay.
- Xóa `sessions` có `last_active_at < now - 7 ngày` và không có run `running`.
- Xóa `quota_usage`, `llm_usage` cũ hơn 2 ngày.
- Mỗi lần dọn ghi log: số session đã xóa, thời gian chạy.

## 12. Đánh thức và triển khai

- Frontend khi mở trang: gọi `GET /api/health` timeout 5 giây, lặp mỗi 3 giây tới tối đa 120 giây. Chưa có phản hồi sau 2 giây thì hiện banner "Đang khởi động agent, khoảng 1 phút". Có phản hồi thì gọi `/api/config`, bật nút chạy mẫu và ô upload. Quá 120 giây: "Máy chủ chưa phản hồi" kèm nút thử lại. Danh sách session cũ và nút chạy mẫu bị khóa trong lúc chờ.
- Backend: một `Dockerfile` (Python 3.12, `uv sync --frozen`), cấu hình hoàn toàn qua biến môi trường. Biến bắt buộc: `DATABASE_URL`, `FRONTEND_ORIGIN`, `IP_HASH_SECRET`, key các provider (theo `api_key_env` trong cấu hình provider). Tùy chọn: `UPLOAD_ENABLED` (mặc định `false`), `UPLOAD_ALLOW_TRAINING_PROVIDERS` (mặc định `false`), `TRUST_PROXY`, các trần ở mục 9.
- Frontend: host tĩnh bất kỳ có fallback SPA về `index.html`; `VITE_API_BASE` trỏ tới URL backend. Chọn host cụ thể khi triển khai.
- Script ping (tùy chọn vận hành, không có trong code mặc định): một cron gọi `/api/health` khoảng 10 phút một lần trong những tuần cần demo. Trái khuyến nghị của Render; người dùng tự quyết khi bật.

## 13. Upload và nhà cung cấp

- `UPLOAD_ENABLED=false`: `/config` báo tắt, frontend hiện ô upload bị khóa kèm dòng "Bản demo hiện chỉ chạy hợp đồng mẫu", `POST /sessions` với `file` trả `403`.
- `UPLOAD_ALLOW_TRAINING_PROVIDERS=true` (người dùng chọn): backend báo cho agent bỏ chặn provider `trains_on_data: true` với `content_origin = "upload"` (mục 15). Khi đó `upload_trains_on_data = true`, frontend hiện dòng thông báo "Nội dung sẽ được gửi tới LLM bên thứ ba và có thể được dùng để huấn luyện. Đừng upload hợp đồng thật.", không có checkbox.

**Rủi ro pháp lý đã nêu với người dùng (2026-12-04):** README §4 liệt kê Luật Bảo vệ dữ liệu cá nhân 2025 (91/2025/QH15) và Nghị định 356/2025/NĐ-CP với điểm kiểm "sự đồng ý của chủ thể dữ liệu" và "chuyển dữ liệu ra nước ngoài". Một dòng thông báo bị động có thể không được tính là đồng ý khi hợp đồng upload chứa dữ liệu cá nhân và được gửi tới provider nước ngoài có dùng dữ liệu để huấn luyện. Chưa đối chiếu nguyên văn trên nguồn chính thức. Người dùng chọn chỉ hiện thông báo; giảm rủi ro bằng việc upload tắt mặc định và chỉ bật `UPLOAD_ALLOW_TRAINING_PROVIDERS` khi chấp nhận rủi ro này.

- `UPLOAD_ALLOW_TRAINING_PROVIDERS=false`: chỉ provider `trains_on_data: false` nhận upload; `upload_trains_on_data = false`. Không còn provider như vậy thì bước 5 mục 8.1 trả `429`, và `/config` báo `upload_enabled: false`.
- Hợp đồng mẫu (`content_origin = "sample"`) luôn đi được mọi provider.

## 14. Guardrail vận hành

- **Log:** JSON có cấu trúc; chỉ ghi method, route template (`/api/sessions/{id}`), status, thời gian, `run_id`, mã lỗi, kích thước. Không log body, query string của `/sessions`, header `X-Client-Id`, hay `title`. Access log mặc định của uvicorn tắt, thay bằng middleware này.
- **Lỗi:** handler chung trả `{"error": {"code": "internal", "message": "Lỗi hệ thống"}}`; log chỉ tên lớp lỗi và vị trí, không có `str(exc)` (có thể chứa nội dung từ parser file).
- **Trace:** `PostgresTraceSink` ghi vào `traces`, dùng đúng bộ lọc khóa cấm của plan agent (`text`, `content`, `prompt`, `quote`, `query`, `messages`).
- Cập nhật theo [spec eval](2026-12-04-eval-design.md) (đã duyệt 2026-12-04) mục 9: `build_services` dựng `PostgresTraceSink` + `LangfuseTraceSink` qua `build_trace_sinks(entry="api", ..., trace_content=False)`, không có tham số bật nội dung; `.env.example` thêm `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST`; hợp đồng mẫu trong `samples/` sinh bằng `scripts/eval/promote_sample.py` (spec eval mục 5). Sửa đổi code là task của plan eval.
- **Giới hạn:** body request tối đa `upload_max_bytes` + 64 KB; mọi trần ở mục 9.
- **Mỗi guardrail có test với input cố ý vi phạm:** id khác đọc session (`404`), body quá lớn (`413`), file `.exe` đổi đuôi `.pdf` (`415`), log của một lượt chạy upload không chứa chuỗi đánh dấu đặt trong hợp đồng thử, hai request đồng thời ở trần quota cuối chỉ một qua.

## 15. Thay đổi kéo theo khi spec được duyệt

Sửa trong cùng một thay đổi (`CLAUDE.md` mục 9, 14):

**Spec agent và plan agent**

- `RunResult` thêm `snapshot: PreviousRun | None` (văn bản đã chuẩn hóa, điều khoản, metadata, giả định, chủ đề, báo cáo), để backend lưu cho `followup`/`rerun`. Spec agent mục 6.1 chưa nói `previous` lấy ở đâu.
- `RateLimiter` nhận `UsageStore` (Protocol: `async incr(provider, window, start) -> int`, `async get(...) -> int`); mặc định `InMemoryUsageStore`. `LLMClient` có thêm `async capacity(purposes, content_origin) -> int` (số lời gọi còn lại theo RPD).
- Cấu hình định tuyến thêm `allow_training_providers_for_upload: bool` (mặc định `false`).
- Danh sách `error.code` (spec agent mục 14) thêm `interrupted` (do backend sinh, không do agent).

**Spec và plan frontend**

- Bỏ cookie; gửi `X-Client-Id` từ `localStorage` ở mọi request `/api/*` trừ `/health`.
- Banner đánh thức và `GET /api/health`, `GET /api/config` (mục 12, 7.1).
- Ô upload: trạng thái khóa khi `upload_enabled = false`; dòng thông báo khi `upload_trains_on_data = true`; hiện lượt còn lại.
- Endpoint điều luật đổi sang `/api/laws/article?law=&article=&date=`.
- Xử lý `429 quota_exhausted` (hiện "Demo đã hết lượt hôm nay", kèm giờ reset) và `409 run_in_progress`.
- `SessionSummary.status` thêm `interrupted`; `error.code = "interrupted"` dùng cùng nhãn "chưa hoàn tất".
- Nối lại dùng `GET .../events?after_seq=N`; fixture mock thêm một kịch bản `interrupted`.

**Tài liệu khác**

- Architecture-notes: ghi đầu file rằng phần backend đã chuyển sang spec này.
- `CLAUDE.md` mục 2, 4, 5 (H7 vận hành, H8, H9, H13), mục 9 (backend), mục 10 (lệnh khi có).

### 15.1. Thứ tự triển khai **(Claude đề xuất)**

- Theo quyết định ngày 2026-12-03 của người dùng, viết hết các spec rồi mới triển khai. Plan backend viết sau khi spec này được duyệt; triển khai sau plan agent.
- Các thay đổi agent ở mục 15 được thêm thành bước trong plan agent (Task 9, 18) khi spec này được duyệt, để plan backend dùng `run_agent`, `RunResult.snapshot`, `UsageStore` thật thay vì bản giả.
- Plan backend chỉ làm phần backend. Các sửa đổi frontend ở mục 15 đi vào plan frontend (sửa tài liệu trong cùng thay đổi khi duyệt spec), làm trong phiên frontend.
- Trước khi có kho luật thật, backend dùng `InMemoryLawStore` của plan agent (luật giả "01/2026/TEST") cho cả agent lẫn endpoint điều luật. [Spec kho luật](2026-12-04-law-retrieval-design.md) (đã duyệt 2026-12-04) thay bằng `HybridLawStore` trên cùng Postgres: thêm bảng `law_*` và extension `vector` qua Alembic, job dọn 7 ngày không đụng bảng `law_*`, `/api/health` báo trạng thái kho luật, image không cần `laws/` (spec kho luật mục 14). Điều kiện xong của plan backend: chạy đầu-cuối một lượt `initial` trên hợp đồng mẫu với `FakeLLM` qua API thật (SSE, nối lại, phát lại, xóa). Demo công khai chỉ triển khai khi đã có kho luật thật.
- Hợp đồng mẫu: plan backend tạo `samples/samples.yaml` (`id`, `label`, `file`, `mime`, `default_role`) và một hợp đồng mua bán tự soạn, ghi rõ là mẫu giả. Nội dung mẫu chính thức thuộc spec Eval (mục 18).

## 16. Quyết định

**Người dùng chọn**

1. Nền tảng free, ngủ khi rảnh; có người vào mới đánh thức, frontend hiện banner. Script ping chỉ là tùy chọn.
2. Một service FastAPI, lượt chạy là task asyncio, sự kiện ghi Postgres rồi đẩy qua hàng đợi trong bộ nhớ.
3. Upload làm đủ, tắt mặc định bằng cờ.
4. Cho phép gửi upload tới provider dùng dữ liệu để huấn luyện, kèm dòng thông báo (không checkbox, đổi 2026-12-04).
5. Hết quota thì báo hết lượt; mỗi id có quota riêng mỗi ngày.

**Claude đề xuất**

6. Postgres free bên ngoài cho mọi trạng thái; file upload lưu trong DB (mục 10).
7. Id ẩn danh trong `localStorage` + header `X-Client-Id`, server lưu SHA-256 (mục 6).
8. Endpoint điều luật dùng query string (mục 7).
9. Giá trị các trần quota và giới hạn upload; ngày tính theo UTC+7; quota trừ khi run bắt đầu (mục 7.1, 8.1, 9).
10. Bộ đếm RPM/RPD của provider lưu DB qua `UsageStore` (mục 9, 15).
11. `: ping` mỗi 15 giây trong luồng SSE (mục 8.3).
12. Run mồ côi đánh dấu `interrupted` khi khởi động (mục 8.4).
13. Dọn dữ liệu khi khởi động và mỗi 60 phút (mục 11).
14. SQLAlchemy async + Alembic; `Store` Protocol với bản trong bộ nhớ cho test (mục 10).
15. Thư mục `src/runs/`, `src/quota/`, `src/jobs/` (mục 5).
16. Trạng thái run, khi nào lưu snapshot, cách đánh số phiên bản báo cáo (mục 8.1, 8.5).
17. Thứ tự triển khai, điều kiện xong của plan backend, hợp đồng mẫu tạm (mục 15.1).

## 17. Để người triển khai quyết định

- Nền tảng host backend và frontend cụ thể (giữ yêu cầu ở mục 3, 12).
- Kết nối Neon trực tiếp hay qua pooler (mục 10).
- Thư viện multipart và kiểm magic bytes.
- Cách ước tính chính xác hơn số lời gọi LLM một run cần (mục 9), sau khi có số đo thật.

## 18. Câu hỏi còn mở

1. Danh sách provider free cụ thể và cờ `trains_on_data` của từng cái (vẫn mở từ spec agent mục 19).
2. Nội dung hợp đồng mẫu chính thức: đề xuất thuộc spec Eval, cùng chỗ soạn hợp đồng có đáp án. Schema `samples.yaml` đã chốt ở mục 15.1.
3. **Việc mở, phải làm trước khi bật `UPLOAD_ENABLED=true`: chống zip bomb với DOCX — đã cài đặt (2026-12-25).** `src/api/uploads.py` kiểm số entry (`<= 500`), tổng dung lượng giải nén (`<= 20 MB`, kiểm cả header lẫn giải nén giới hạn từng chunk), tỉ lệ nén (`<= 100x` khi giải nén `> 1 MB`) và chỉ cho phép phương thức nén `ZIP_STORED`/`ZIP_DEFLATED`; vượt ngưỡng trả `413 too_large` trước khi trừ quota.
4. **Việc mở, phải làm trước khi bật `UPLOAD_ENABLED=true`: quota upload theo IP và trần upload toàn hệ thống mỗi ngày — đã cài đặt (2026-12-25).** `DailyQuota.take_upload` kiểm thêm `UPLOADS_PER_IP_PER_DAY` (`upload_ip`) và `UPLOADS_GLOBAL_PER_DAY` (`upload_global`); `current_client` kiểm thêm `REQUESTS_PER_IP_PER_MINUTE` trên `ip_minute_limiter` theo `ip_hash`.
