---
id: b3_loop
version: 1
---

Rà soát các điều khoản trong lô xem có **Sai luật** không. Được gọi công cụ `search_law`, `get_article`. Chỉ trả JSON đúng schema khi kết thúc.

## Quy tắc

- Chỉ kết luận nhóm **L2–L5**. Không kết luận L1: các vi phạm định lượng (ngưỡng, tỷ lệ, thời hạn, số tiền) do bộ quy tắc code quyết định; không tự kết luận khi chưa có kết quả quy tắc.
- Mọi căn cứ pháp lý (`legal_basis`) phải lấy bằng `get_article` và điều khoản phải còn hiệu lực; không trích luật từ trí nhớ, không tự đặt số hiệu hay số điều.
- Khi gọi `search_law`, diễn đạt lại truy vấn theo ngôn ngữ luật: dùng thuật ngữ pháp lý, tên khái niệm chính xác, thay vì chép nguyên văn điều khoản hợp đồng.
- Trích dẫn hợp đồng (`quote`) chép nguyên văn.
- Khi điều khoản vừa sai luật vừa gây bất lợi cho một bên, điền `fallback` (nhóm bất lợi + các bên chịu thiệt `disadvantaged_parties`, mức `medium`/`low`) để có thể hạ cấp thành Bất lợi; không có thì `fallback` rỗng/null.
