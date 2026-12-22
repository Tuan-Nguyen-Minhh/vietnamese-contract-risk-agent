# Nguồn khung hợp đồng eval

Mọi khung trong thư mục này là khung LLM tự soạn theo quyết định duyệt 2026-12-09 trong docs/eval/frames-review.md; không chép mẫu ngành nào.

| File | Loại hợp đồng | frame.kind | Căn cứ dựng cấu trúc |
|---|---|---|---|
| `mua_ban_hang_hoa.txt` | `mua_ban_hang_hoa` | `llm_frame` | Cấu trúc thông dụng spec eval mục 4.2 (thông tin các bên, đối tượng, giá, thanh toán, giao nhận, quyền và nghĩa vụ, vi phạm, chấm dứt, tranh chấp, điều khoản chung); hình thức văn bản theo Điều 24 Luật Thương mại số 36/2005/QH11 |
| `dich_vu.txt` | `dich_vu` | `llm_frame` | Cấu trúc thông dụng spec eval mục 4.2 (thông tin các bên, đối tượng, giá, thanh toán, nghiệm thu, quyền và nghĩa vụ, bảo mật, vi phạm, chấm dứt, tranh chấp, điều khoản chung) |
| `lao_dong.txt` | `lao_dong` | `llm_frame` | Nội dung chủ yếu của hợp đồng lao động theo Điều 21 Bộ luật Lao động số 45/2019/QH14 (thông tin hai bên, công việc và địa điểm, thời hạn, lương và phụ cấp, nâng bậc/nâng lương, thời giờ làm việc/nghỉ ngơi, bảo hộ lao động, bảo hiểm xã hội/y tế/thất nghiệp, đào tạo) |
| `thuong_mai.txt` | `thuong_mai` | `llm_frame` | Cấu trúc hợp đồng đại lý thương mại theo Chương V (Điều 166–177) Luật Thương mại số 36/2005/QH11 và quy định chế tài thương mại (phạm vi đại lý, giá và thù lao, giao nhận/bảo quản, quyền và nghĩa vụ, khiếu nại, phạt vi phạm, chấm dứt, tranh chấp) |
| `thue_tai_san.txt` | `thue_tai_san` | `llm_frame` | Cấu trúc hợp đồng thuê tài sản theo Mục 5 Chương XVI (Điều 472–482) Bộ luật Dân sự số 91/2015/QH13 (đối tượng thuê, thời hạn và bàn giao, giá thuê và đặt cọc, quyền và nghĩa vụ, sửa chữa/cho thuê lại, phạt/bồi thường, chấm dứt trước hạn, tranh chấp) |
| `vay.txt` | `vay` | `llm_frame` | Cấu trúc hợp đồng vay tài sản theo Mục 4 Chương XVI (Điều 463–471) Bộ luật Dân sự số 91/2015/QH13 (số tiền và mục đích vay, thời hạn và giải ngân, lãi suất và lãi quá hạn, lịch trả nợ, bảo đảm, quyền và nghĩa vụ, thu hồi nợ trước hạn, tranh chấp) |

Ngày tạo: 2026-12-09. Cập nhật: 2026-12-22 (bổ sung 3 khung đợt 2: `thuong_mai`, `thue_tai_san`, `vay`). Nguồn duyệt: `docs/eval/frames-review.md` mục 4.2 và mục 5 (quyết định đã duyệt ngày 2026-12-09: cả sáu loại dùng khung LLM, `frame.kind: llm_frame`).
