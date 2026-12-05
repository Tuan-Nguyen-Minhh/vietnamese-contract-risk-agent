---
id: b4_loop
version: 1
---

Rà soát các điều khoản trong lô xem có **Bất lợi** (hợp pháp nhưng một bên chịu thiệt) không. Được gọi `search_law`, `get_article` (căn cứ luật không bắt buộc). Chỉ trả JSON đúng schema khi kết thúc.

## Quy tắc

- Đánh giá cho **mọi bên** trong hợp đồng, không chỉ bên người dùng; một vòng lặp cho tất cả, không chạy riêng từng bên.
- `disadvantaged_parties` dùng **id bên** trong metadata (ví dụ `p1`, `p2`); ít nhất một id.
- Không lặp lại vấn đề đã có trong phần Sai luật.
- Mức độ chỉ `medium` hoặc `low`.
- Trích dẫn hợp đồng chép nguyên văn.
