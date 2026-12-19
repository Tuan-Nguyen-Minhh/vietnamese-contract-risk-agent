# Mục lục phiếu đối chiếu câu recall (queries.yaml)

Mỗi file ứng với một văn bản; trong file, mỗi câu đặt cạnh nguyên văn điều kỳ vọng
(phiên bản hiệu lực tại `on_date`). Đánh dấu cuối mỗi câu: `OK` / `LOẠI` / ghi chú sửa,
rồi báo lại để áp dụng vào `queries.yaml` (đặt `status`, `reviewed_by`).

| Văn bản | File | Số câu |
|---|---|---|
| 91/2015/QH13 | [91-2015-qh13.md](91-2015-qh13.md) | 18 |
| 36/2005/QH11 | [36-2005-qh11.md](36-2005-qh11.md) | 17 |
| 45/2019/QH14 | [45-2019-qh14.md](45-2019-qh14.md) | 16 |
| 145/2020/NĐ-CP | [145-2020-nd-cp.md](145-2020-nd-cp.md) | 8 |
| 293/2025/NĐ-CP | [293-2025-nd-cp.md](293-2025-nd-cp.md) | 7 |
| 54/2010/QH12 | [54-2010-qh12.md](54-2010-qh12.md) | 5 |
| 20/2023/QH15 | [20-2023-qh15.md](20-2023-qh15.md) | 5 |
| 19/2023/QH15 | [19-2023-qh15.md](19-2023-qh15.md) | 5 |
| 27/2023/QH15 | [27-2023-qh15.md](27-2023-qh15.md) | 6 |
| 29/2023/QH15 | [29-2023-qh15.md](29-2023-qh15.md) | 5 |
| 31/2024/QH15 | [31-2024-qh15.md](31-2024-qh15.md) | 6 |
| 91/2025/QH15 | [91-2025-qh15.md](91-2025-qh15.md) | 8 |
| 356/2025/NĐ-CP | [356-2025-nd-cp.md](356-2025-nd-cp.md) | 5 |
| 50/2005/QH11 | [50-2005-qh11.md](50-2005-qh11.md) | 8 |
| 59/2020/QH14 | [59-2020-qh14.md](59-2020-qh14.md) | 5 |
| 143/2025/QH15 | [143-2025-qh15.md](143-2025-qh15.md) | 6 |
| 135/2025/QH15 | [135-2025-qh15.md](135-2025-qh15.md) | 7 |
| 210/2026/NĐ-CP | [210-2026-nd-cp.md](210-2026-nd-cp.md) | 9 |

Tổng: **168 câu** (**165 `reviewed`**, 3 `rejected`: `q044`, `q100`, `q142`).
- `q001`–`q146`: 146 câu từ 18 phiếu đối chiếu phía trên (`q145` đã cập nhật `on_date: 2026-09-15` ở commit `02b4529`).
- `q147`–`q152`: 6 câu kiểm lọc ngày viết tay ngày 2026-12-16 (`q147`–`q148` sau mốc cắt Luật Thương mại 2005 / BVQLNTD `01/7/2027`; `q149`–`q152` sau mốc cắt Bộ luật Lao động 2019 `01/3/2027`, đặt `expected: []` và chỉ kiểm `must_not`). Tổng số câu `reviewed` có `must_not` = **10 câu** (`q141, q143, q144, q146–q152`, đạt spec ≥10). `q042`/`q136` đã bỏ `must_not` Điều 1 của `293/2025/NĐ-CP` vì điều đó còn hiệu lực và không phải lọc ngày.
- `q153`–`q168`: 16 câu bổ sung và đối chiếu trực tiếp nguyên văn `laws/parsed/` ngày 2026-12-19 để phủ đủ các nhóm còn thiếu (`L3`: 3, `B2`: 3, `B3`: 3, `B4`: 3, `B5`: 3, `L2`: +1) và mở rộng câu `cross_doc: true` lên **23 câu** (kèm `contract_type` trên 59 câu phục vụ `--use-prefer-laws`).
