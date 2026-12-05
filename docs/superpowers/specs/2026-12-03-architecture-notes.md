# Ghi chú kiến trúc (chưa chốt)

> Từ 2026-12-04, phần backend (API, SSE, nối lại, session ẩn danh, lưu trữ, triển khai) do [spec backend](2026-12-04-backend-design.md) quyết định; danh sách sự kiện do [spec agent](2026-12-03-agent-design.md) quyết định. File này chỉ còn giá trị lịch sử. Khác biệt chính: id ẩn danh gửi qua header `X-Client-Id` thay cho cookie; endpoint điều luật dùng query string; frontend host tĩnh tách khỏi API.

Tách ra từ bản thiết kế frontend ngày 2026-12-03. Các mục dưới đây thuộc phần kiến trúc backend và giao tiếp agent–UI, sẽ bàn trong một phiên riêng. Câu còn mở: demo công khai chạy agent thật hay phát lại kết quả ghi sẵn (chi phí LLM).

### 5.4. Session ẩn danh

- Lần đầu vào trang, server cấp một id ẩn danh trong cookie `HttpOnly`, `Secure`, `SameSite=Lax`.
- Session và file gắn với id đó. Mọi API đều lọc theo id, nên không ai xem được session của người khác.
- Dữ liệu tự xóa sau 7 ngày kể từ lần hoạt động cuối.

### 6.2. API (bản nháp, chốt cùng backend)

| Method | Path | Mục đích |
|---|---|---|
| `GET` | `/api/sessions` | Danh sách session của id ẩn danh hiện tại |
| `POST` | `/api/sessions` | Tạo session: `multipart` gồm file hoặc text, `role` (có thể rỗng) hoặc `sample_id`. Trả về `session_id` |
| `GET` | `/api/sessions/{id}` | Chi tiết: tin nhắn, các phiên bản báo cáo, trạng thái |
| `PATCH` | `/api/sessions/{id}` | Đổi tên |
| `DELETE` | `/api/sessions/{id}` | Xóa session và file |
| `POST` | `/api/sessions/{id}/runs` | Bắt đầu một lượt chạy (lần đầu, hỏi tiếp, sửa giả định). Trả về luồng SSE |
| `GET` | `/api/laws/{law_id}/articles/{article}?date=` | Nguyên văn điều luật cho popover |
| `GET` | `/api/samples` | Danh sách hợp đồng mẫu |

### 6.3. Giao thức sự kiện SSE (lõi của thiết kế)

> Từ 2026-12-03, danh sách sự kiện và schema `finding` do [spec agent](2026-12-03-agent-design.md) (mục 6.2, 13) quyết định. Bảng dưới là bản nháp gốc; khi khác nhau, spec agent đúng. Phần vận chuyển (SSE, nối lại, phát lại) vẫn chờ spec Backend.

Mỗi sự kiện là một dòng `event: <type>` cộng `data: <json>`. Mọi sự kiện đều có `run_id` và `seq` (số thứ tự tăng dần).

| `event` | `data` chính | UI làm gì |
|---|---|---|
| `run_started` | `kind`: `initial` / `followup` / `rerun` | Mở khối tiến trình |
| `step_started` | `step`: `B1`…`B5`, `title` | Thêm dòng bước, trạng thái đang chạy |
| `tool_call` | `call_id`, `tool`, `args_summary` | Thêm tool call dưới bước hiện tại |
| `tool_result` | `call_id`, `ok`, `summary`, `duration_ms` | Đánh dấu tool call xong hoặc lỗi |
| `step_finished` | `step`, `summary` | Đánh dấu bước xong |
| `metadata` | `contract_type`, `title`, `signed_date`, `parties`, `user_party` | Cập nhật tên session và đầu báo cáo |
| `assumption` | `id`, `text`, `editable` | Thêm vào tab Giả định |
| `finding` | một phần tử `findings` theo schema JSON trong README | Thêm lỗi vào panel |
| `finding_retracted` | `id`, `reason` | Bỏ lỗi đã hiện, khi B5 hạ cấp hoặc loại bỏ nó |
| `message_delta` | `text` | Stream câu trả lời chat |
| `report_ready` | `version` | Chốt phiên bản báo cáo |
| `run_finished` | `stats`: số bước, số tool call, thời gian | Thu gọn khối tiến trình |
| `error` | `code`, `message`, `retryable` | Hiện lỗi và nút thử lại |

Chi tiết `args_summary` và `summary` do backend tóm tắt, và **không chứa nguyên văn hợp đồng**.

**Các quy tắc bổ sung** (đề xuất của Claude, người dùng có thể sửa):

- **Id của lỗi.** Mỗi `finding` có thêm trường `id`, ổn định trong một lượt chạy. Schema JSON trong README cần bổ sung trường này.
- **Mỗi phiên bản báo cáo là bản đầy đủ.** Lượt chạy lại phát lại toàn bộ lỗi của phiên bản mới, không gửi phần chênh lệch so với bản cũ. Nhờ vậy mỗi phiên bản tự đứng được và reducer đơn giản. So sánh v1 với v2 chưa nằm trong phạm vi.
- **Mỗi session chỉ chạy một lượt tại một thời điểm.** Khi đang chạy, ô chat và các nút sửa bị khóa. Nếu vẫn có yêu cầu gửi lên, server trả `409`.
- **Lượt chạy không phụ thuộc kết nối.** Agent vẫn chạy trên server khi người dùng reload trang, chuyển session hoặc mất mạng. Server lưu toàn bộ sự kiện của mỗi lượt chạy.
- **Nối lại luồng.** Frontend gọi `GET /api/sessions/{id}/runs/{run_id}/events?after_seq=N` để nhận các sự kiện còn thiếu, rồi stream tiếp nếu lượt chạy chưa xong.
- **Mở lại session = phát lại sự kiện.** `GET /api/sessions/{id}` trả về metadata của session, danh sách lượt chạy và toàn bộ sự kiện của chúng. Frontend dựng giao diện bằng đúng reducer dùng khi đang stream. Live và mở lại dùng chung một đường hiển thị, và tiến trình B1–B5 của các lượt cũ vẫn xem lại được.
- **Lượt chạy hỏng giữa chừng.** Các lỗi đã tìm ra vẫn được giữ và hiện kèm nhãn "chưa hoàn tất". Nút "Thử lại" chạy lại từ đầu, tạo một lượt chạy mới.

**Body của `POST /api/sessions/{id}/runs`:**

```json
{ "kind": "followup", "text": "Viết lại Điều 8 giúp tôi" }
{ "kind": "rerun", "edits": [{ "assumption_id": "a1", "value": "Ngày ký là 01/02/2025" }] }
{ "kind": "rerun", "role": "ben_ban" }
```

- Frontend tự quyết `kind`: ô chat gửi `followup`; nút sửa trên giả định và nút đổi vai trò gửi `rerun`. Vì vậy UI biết trước khi nào sẽ có phiên bản báo cáo mới.
- Đầu panel báo cáo hiện vai trò hiện tại kèm nút "Đổi". Bấm "Đổi" mở cùng danh sách vai trò như màn Rà soát mới.

**Vai trò:**

- Frontend gửi một mã chung trong danh sách cố định: `auto`, `ben_ban`, `ben_mua`, `ben_cung_cap_dich_vu`, `ben_su_dung_dich_vu`, `nguoi_lao_dong`, `nguoi_su_dung_lao_dong`, `ben_cho_thue`, `ben_thue`.
- `metadata.parties` có dạng `[{ "id": "p1", "name": "Công ty TNHH Minh An", "role_code": "ben_mua", "is_user": true }]`.
- Agent chịu trách nhiệm map mã chung sang bên thật trong hợp đồng. Frontend chỉ hiển thị theo `is_user` và `name`.

**Triển khai:** frontend và API dùng chung một domain. FastAPI hoặc reverse proxy phục vụ file tĩnh của frontend, nhờ vậy cookie `SameSite=Lax` của session ẩn danh hoạt động.

### 6.4. Phát triển khi chưa có agent

Có một **mock server** phát lại các kịch bản sự kiện được ghi sẵn trong `frontend/mocks/fixtures/*.jsonl`, có độ trễ giống thật. Các kịch bản tối thiểu:

- Hợp đồng mua bán đầy đủ: có 2 lỗi sai luật, 3 điểm bất lợi, và một lỗi bị `finding_retracted`.
- Hỏi tiếp.
- Sửa giả định, sinh báo cáo v2.
- Lỗi giữa chừng.

Các fixture này cũng chính là spec của giao thức cho backend.

