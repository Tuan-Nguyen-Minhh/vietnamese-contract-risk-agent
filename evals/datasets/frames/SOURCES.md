# Nguồn khung hợp đồng eval

Mọi khung trong thư mục này là khung LLM tự soạn theo quyết định duyệt 2026-12-09 trong docs/eval/frames-review.md; không chép mẫu ngành nào.

| File | Loại hợp đồng | frame.kind | Căn cứ dựng cấu trúc |
|---|---|---|---|
| `mua_ban_hang_hoa.txt` | `mua_ban_hang_hoa` | `llm_frame` | Cấu trúc thông dụng spec eval mục 4.2 (thông tin các bên, đối tượng, giá, thanh toán, giao nhận, quyền và nghĩa vụ, vi phạm, chấm dứt, tranh chấp, điều khoản chung); hình thức văn bản theo Điều 24 Luật Thương mại số 36/2005/QH11 |
| `dich_vu.txt` | `dich_vu` | `llm_frame` | Cấu trúc thông dụng spec eval mục 4.2 (thông tin các bên, đối tượng, giá, thanh toán, nghiệm thu, quyền và nghĩa vụ, bảo mật, vi phạm, chấm dứt, tranh chấp, điều khoản chung) |
| `lao_dong.txt` | `lao_dong` | `llm_frame` | Nội dung chủ yếu của hợp đồng lao động theo Điều 21 Bộ luật Lao động số 45/2019/QH14 (thông tin hai bên, công việc và địa điểm, thời hạn, lương và phụ cấp, nâng bậc/nâng lương, thời giờ làm việc/nghỉ ngơi, bảo hộ lao động, bảo hiểm xã hội/y tế/thất nghiệp, đào tạo) |

Ngày tạo: 2026-12-09. Nguồn duyệt: `docs/eval/frames-review.md` mục 4.2 và mục 5 (quyết định đã duyệt ngày 2026-12-09: cả sáu loại dùng khung LLM, `frame.kind: llm_frame`).
