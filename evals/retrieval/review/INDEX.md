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

Tổng: 152 câu (149 `reviewed`, 3 `rejected`). Lưu ý máy đã phát hiện: q145 kỳ vọng
Điều 82 Luật Xây dựng 2025 nhưng on_date 2026-06-15 trước hiệu lực 2026-07-01
(xem cảnh báo trong phiếu 135-2025-qh15).

must_not hiện có 10 câu `reviewed` (q141, q143, q144, q146–q152), spec ≥10. q147–q152
là câu lọc ngày viết tay ngày 2026-12-16, chưa có phiếu đối chiếu riêng (xem
`queries.yaml`): q147–q148 sau mốc cắt Luật Thương mại 2005 / BVQLNTD (01/7/2027),
q149–q152 sau mốc cắt Bộ luật Lao động 2019 (01/3/2027); các câu này đặt `expected: []`
và chỉ kiểm `must_not`. q042/q136 đã bỏ `must_not` Điều 1 của 293/2025/NĐ-CP vì điều đó
còn hiệu lực và không phải lọc ngày.
