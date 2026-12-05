# Thiết kế frontend: giao diện chat rà soát hợp đồng

Ngày: 2026-12-03 · Trạng thái: đã duyệt (2026-12-03); bổ sung mục 5.5 theo [spec backend](2026-12-04-backend-design.md) (duyệt 2026-12-04)

## 1. Mục đích và lý do

Dự án là portfolio cho vị trí **AI engineer**. Frontend là "sân khấu" cho agent: người xem CV (HR, tech lead) mở link demo và trong 1–2 phút phải **thấy agent làm việc**: lập kế hoạch, gọi tool, tự kiểm chứng trích dẫn luật, rồi ra báo cáo có căn cứ.

Giao diện lấy cảm hứng từ claude.ai: chat ở giữa, báo cáo trong một panel bên phải giống Artifacts.

## 2. Mục tiêu, phi mục tiêu, chống mục tiêu

**Mục tiêu**
- Upload hợp đồng (`.pdf`, `.docx`; chưa hỗ trợ bản scan) hoặc bấm một hợp đồng mẫu để thử ngay. Không có ô dán văn bản (người dùng bỏ ngày 2026-12-04).
- Chọn vai trò trước khi chạy, có mặc định "Để agent đoán".
- Thấy tiến trình agent theo thời gian thực: bước B1–B5, từng tool call và kết quả tóm tắt. Mỗi tool call hiện bằng việc đang làm tiếng Việt ("Tra cứu luật", "Tách điều khoản"), không hiện tên tool kỹ thuật; bảng nhãn ở `frontend/src/lib/tool-labels.ts` (người dùng chốt 2026-12-05).
- Đọc báo cáo trong panel cố định: tab Sai luật / Bất lợi / Giả định; bấm vào căn cứ pháp lý thì hiện nguyên văn điều luật.
- Hỏi tiếp và sửa giả định; báo cáo lên phiên bản mới (v2, v3…) và vẫn xem lại được bản cũ.
- Danh sách session ở sidebar: mở lại, đổi tên, xóa.

**Phi mục tiêu (chưa làm)**
- Login / đăng ký. Có thể thêm "Đăng nhập bằng Google" sau, gắn session ẩn danh vào tài khoản.
- Hiện văn bản hợp đồng với điều khoản được tô màu (bố cục 3 cột). Để dành làm bản nâng cấp sau.
- Tìm kiếm session, chia sẻ báo cáo, xuất PDF từ giao diện.
- Giao diện mobile hoàn chỉnh. Chỉ cần không vỡ trên màn hẹp, panel báo cáo có thể chuyển thành tab.

**Chống mục tiêu (làm ra mà dính những điều này là thất bại)**
- Người xem phải đăng ký hoặc phải tự tìm hợp đồng mới thấy được agent chạy.
- Màn hình trống hoặc spinner suốt 30–60 giây trong khi agent chạy.
- Báo cáo trôi mất khi người dùng hỏi tiếp.
- Nội dung hợp đồng bị ghi log, hoặc người này xem được session của người khác.

## 3. Ràng buộc

- Repo chưa có code. Agent và backend dự kiến viết bằng **Python (FastAPI)**, theo README (`src/agent`, `src/tools`, OCR bằng Tesseract/VietOCR).
- Agent chưa tồn tại khi bắt đầu làm frontend, nên frontend phải phát triển được độc lập (mock server, xem [ghi chú kiến trúc](2026-12-03-architecture-notes.md)).
- Hợp đồng là dữ liệu nhạy cảm: không lưu log nội dung, dữ liệu tự xóa sau 7 ngày.
- Toàn bộ giao diện bằng tiếng Việt.

## 4. Các phương án đã cân nhắc

| Phương án | Đánh đổi | Kết quả |
|---|---|---|
| **Vite + React + TypeScript + Tailwind + shadcn/ui**, SPA gọi FastAPI, nhận tiến trình qua SSE | Phổ biến, chỉ một backend, deploy tĩnh miễn phí. Phải tự viết phần đọc SSE và quản lý trạng thái chat. | **Đã chọn** |
| Next.js + Vercel AI SDK | Có sẵn `useChat`, nhưng thêm một server Node chồng vai với FastAPI, và phải giả lập giao thức stream của AI SDK. | Loại |
| Chainlit (Python thuần) | Có demo trong một ngày, nhưng rất khó làm panel báo cáo và màn chọn vai trò; trên CV trông như demo dựng sẵn. | Loại |

Lý do chọn: giữ agent Python làm phần chính, và **giao thức sự kiện giữa agent và UI** (xem ghi chú kiến trúc) tự nó là thứ đáng khoe với vị trí AI engineer.

Bố cục màn hình chính đã cân nhắc 3 kiểu: chat thuần, chat + panel báo cáo, workspace 3 cột. Người dùng chọn **chat + panel báo cáo**. Cách bắt đầu đã cân nhắc "chọn vai trò trước" và "chạy ngay, agent tự đoán"; người dùng chọn **chọn vai trò trước**.

## 5. Giao diện (đã chốt)

### 5.1. Màn "Rà soát mới"

```
┌──────────┬─────────────────────────────────────────────┐
│ Sidebar  │        Rà soát hợp đồng của bạn             │
│          │  ┌───────────────────────────────────────┐  │
│          │  │  Kéo thả .pdf / .docx                   │  │
│          │  │  📄 HD-mua-ban.pdf ✕                    │  │
│          │  │  Bạn là bên nào? (không bắt buộc)       │  │
│          │  │  [Bên A/Bên bán] [Bên B/Bên mua]        │  │
│          │  │  [Người lao động] [Bên thuê]            │  │
│          │  │  [● Để agent đoán]                      │  │
│          │  └───────────────────────────────────────┘  │
│          │               [ Rà soát → ]                 │
│          │  Hoặc thử: [HĐ mua bán] [HĐ lao động]       │
│          │            [HĐ thuê nhà]                    │
└──────────┴─────────────────────────────────────────────┘
```

- Vai trò mặc định là "Để agent đoán", nên chỉ cần một lần bấm "Rà soát".
- Danh sách vai trò là danh sách chung, cố định ở frontend.
- Bấm một hợp đồng mẫu thì chạy luôn với vai trò "Để agent đoán".
- Nếu agent tự đoán vai trò, phỏng đoán xuất hiện trong tab Giả định và có nút sửa.
- Upload có thể bị tắt trên demo, hoặc kèm dòng thông báo về provider dùng dữ liệu để huấn luyện (mục 5.5).

### 5.2. Màn session (sau khi bấm "Rà soát")

```
┌──────────┬──────────────────────────┬───────────────────────────┐
│ Sidebar  │ Chat                     │ Báo cáo v1 · Bên mua      │
│          │ 📄 HD-mua-ban.pdf        │ [⚖️ Sai luật 2][⚠️ Bất lợi 3]│
│          │ Vai trò: Bên mua         │ [Giả định 0]   [v1 ▾]     │
│          │ ✓ B1 Hiểu hợp đồng       │ 🔴 Điều 8.2: Phạt vượt 8%  │
│          │   read_contract, …       │   "…phạt 15% giá trị…"    │
│          │ ✓ B2 Lập kế hoạch        │   Căn cứ: Đ.301 LTM ⓘ     │
│          │ ● B5 Tự kiểm chứng       │   ┌ nguyên văn điều luật ┐│
│          │   get_article(…)         │   └──────────────────────┘│
│          │ [Hỏi tiếp, sửa giả định…]│ 🔴 Ký kết: thiếu thẩm quyền│
└──────────┴──────────────────────────┴───────────────────────────┘
```

- **Cột chat:** tin nhắn người dùng, tin nhắn agent, và khối tiến trình. Khối tiến trình hiện từng bước B1–B5 kèm các tool call trong bước đó. Bước xong thì có thể thu gọn. Khi chạy xong, khối thu thành một dòng tóm tắt (số bước, số tool call, thời gian) và bấm để mở lại.
- **Panel báo cáo:** đứng cố định bên phải. Có 3 tab Sai luật / Bất lợi / Giả định, mỗi tab có số đếm. Panel hiện ngay khi bắt đầu chạy và điền dần từng lỗi khi agent tìm ra.
- **Mỗi lỗi** hiện: mức độ, vị trí, tiêu đề, trích dẫn nguyên văn hợp đồng, giải thích, đề xuất viết lại (kèm nút copy), và căn cứ pháp lý nếu có. Bấm vào căn cứ thì mở popover với nguyên văn điều luật và khoảng hiệu lực.
- **Phiên bản báo cáo:** khi người dùng sửa giả định hoặc vai trò, agent chạy lại và tạo phiên bản mới. Bộ chọn `v1 ▾` cho xem lại bản cũ.
- **Hỏi tiếp** (ví dụ "Viết lại Điều 8 giúp tôi"): agent trả lời trong chat và không tạo phiên bản báo cáo mới.

### 5.3. Sidebar session

```
+ Rà soát mới
Hôm nay
  HĐ mua bán 12/2026   🔴2 🟠3   ⋯
7 ngày trước
  HĐ lao động ABC      🔴1
  HĐ thuê nhà Q3       🟠2
ⓘ Dữ liệu tự xóa sau 7 ngày · không cần đăng nhập
```

- Session được nhóm theo thời gian. Tên session lấy tự động từ tên hợp đồng mà agent đọc ra ở bước B1; trước đó tạm dùng tên file.
- Mỗi session có huy hiệu số lỗi 🔴 / 🟠.
- Menu `⋯` có Đổi tên và Xóa. Xóa phải hỏi xác nhận, và xóa thật cả file trên server.

### 5.4. Phong cách hình ảnh

Phong cách giống claude.ai trên web: nền sáng, nhiều khoảng trống, ít viền, không có chi tiết trang trí.

Bảng màu đã chọn là **Bạc hà & tử đinh hương**: nền trắng hơi xanh bạc hà, các màu pastel tươi, và nút chính màu tím chàm. Mỗi màu pastel **mang một nghĩa cố định**, không dùng để trang trí. Tên trong cột đầu là tên biến CSS trong mockup.

| Tên | Nền | Chữ / viền | Dùng cho |
|---|---|---|---|
| Ivory | `#F6F8F7` | | Nền chính |
| Oat | `#E8EFEC` (hover `#DAE4E0`) | viền `#DDE5E2` | Sidebar, ô nhập, tin nhắn người dùng |
| Ink | | `#1F2A27` / phụ `#5E6B67` | Chữ |
| Rose | `#FFD9DF` | `#B0244A` | Sai luật (🔴) |
| Apricot | `#FFE7C4` | `#955600` | Bất lợi (🟠 / 🟡) |
| Sky | `#D9E5FF` | `#2C4D9E` | Giả định, căn cứ pháp lý |
| Sage | `#D3F1E3` | `#1D6E4F` | Bước agent đã xong |
| Lavender | `#EADFFF` | `#6A3DC0` | Bước agent đang chạy |
| Clay | `#5B5BD6` (hover `#4A4AC0`) | chữ trắng | Nút chính duy nhất trên màn hình ("Rà soát", "Gửi") |

Các bảng màu khác (Kem Claude, Giấy dó & mực lam, Hồ sen, Hoàng hôn) vẫn còn trong bộ chọn của mockup để tham khảo. Bộ chọn này chỉ có trong mockup, không đưa vào sản phẩm.

**Chữ:**
- Giao diện: **Be Vietnam Pro**. Font này được thiết kế cho tiếng Việt nên dấu hiển thị đẹp.
- Câu trả lời của agent và tiêu đề báo cáo: **Lora** (serif), giống cách Claude dùng serif cho câu trả lời.
- Cỡ chữ: 15px nội dung, 13px chữ phụ, 22px tiêu đề. Dòng chữ trong chat rộng tối đa khoảng 70 ký tự.

**Nguyên tắc:**
- Bo góc lớn cho ô nhập và thẻ (12–16px), bo vừa cho chip (999px).
- Gần như không dùng bóng đổ. Tách vùng bằng màu nền.
- Chuyển động chỉ khi người dùng thao tác hoặc agent có kết quả mới: bước mới hiện ra, lỗi mới trượt vào panel.
- Có focus bàn phím rõ ràng; tôn trọng `prefers-reduced-motion`.

Mockup bấm thử được: [`docs/design/mockup.html`](../../design/mockup.html).

### 5.5. Demo trên máy chủ miễn phí

Theo [spec backend](2026-12-04-backend-design.md) mục 6, 7, 12, 13:

- **Đánh thức máy chủ:** frontend host tĩnh nên trang hiện ngay. Trang gọi `/api/health`; sau 2 giây chưa có phản hồi thì hiện banner "Đang khởi động agent, khoảng 1 phút". Nút chạy mẫu và danh sách session bị khóa tới khi máy chủ trả lời. Quá 120 giây: "Máy chủ chưa phản hồi" kèm nút Thử lại.
- **Danh tính ẩn danh:** id sinh ở trình duyệt, lưu `localStorage`, gửi qua header `X-Client-Id` (không dùng cookie vì frontend và API khác domain).
- **Upload theo cấu hình** (`GET /api/config`): khi tắt, vùng upload bị khóa kèm dòng "Bản demo hiện chỉ chạy hợp đồng mẫu". Khi `upload_trains_on_data = true`, hiện dòng thông báo "Nội dung sẽ được gửi tới LLM bên thứ ba và có thể được dùng để huấn luyện. Đừng upload hợp đồng thật.", không có checkbox (người dùng chốt 2026-12-04; rủi ro pháp lý ghi ở spec backend mục 13). Giới hạn kích thước lấy từ cấu hình.
- **Hết lượt:** hiện "Demo đã hết lượt hôm nay" kèm giờ reset; màn Rà soát mới hiện số lượt còn lại.
- **Lượt chạy bị gián đoạn** (máy chủ khởi động lại) hiện nhãn "chưa hoàn tất" và nút Thử lại như mọi lỗi giữa chừng.

## 6. Cách xây

### 6.1. Stack

- Vite, React 19, TypeScript ở chế độ `strict`.
- Tailwind CSS và shadcn/ui (Radix).
- TanStack Query cho dữ liệu REST (danh sách session, chi tiết session).
- Zustand cho trạng thái stream của session đang mở.
- React Router.
- Dùng `fetch` + `ReadableStream` để đọc SSE, vì cần gửi POST kèm body. `EventSource` chỉ hỗ trợ GET.
- Vitest + Testing Library cho test; MSW để giả lập API khi test.

### 6.2. Quy ước code

- Đặt `frontend/` ở gốc repo, cạnh `src/` của agent Python.
- Cấu trúc thư mục:
  ```
  frontend/src/
  ├── app/          # router, providers, layout
  ├── features/
  │   ├── sessions/ # sidebar, API session
  │   ├── upload/   # màn Rà soát mới
  │   ├── chat/     # cột chat, khối tiến trình
  │   └── report/   # panel báo cáo, popover điều luật
  ├── lib/          # sse client, api client, kiểu dữ liệu sự kiện
  └── components/ui # shadcn
  ```
- Kiểu dữ liệu sự kiện SSE và báo cáo nằm ở một chỗ (`lib/events.ts`), dạng discriminated union theo `event`.
- File component đặt tên `PascalCase.tsx`; hook là `useXxx.ts`; các file khác `kebab-case.ts`.
- Chuỗi giao diện tiếng Việt viết thẳng trong code, chưa dùng thư viện i18n.
- ESLint + Prettier; commit theo Conventional Commits.

## 7. Để lại cho người xây

- Dark mode (màu và font đã chốt ở mục 5.4).
- Hiệu ứng chuyển cảnh và cách thu gọn khối tiến trình.
- Cách hiển thị trên màn hẹp, miễn là không vỡ.
- Chọn thư viện hiển thị Markdown cho câu trả lời chat.
