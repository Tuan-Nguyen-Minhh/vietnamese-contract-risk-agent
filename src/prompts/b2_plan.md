---
id: b2_plan
version: 2
---

Đọc metadata và danh sách điều khoản (trong `<contract_data>`, kèm `id`, `label`, `heading`, chủ đề) rồi lập kế hoạch rà soát. Chỉ trả JSON đúng schema.

## Việc cần làm

- Liệt kê MỌI điều khoản trong đúng một mục trở lên: mỗi điều khoản phải xuất hiện trong `clause_ids` của ít nhất một mục. Với điều khoản ít rủi ro, vẫn đưa vào mục và chọn loại kiểm tra phù hợp nhất thay vì bỏ sót.
- Gộp các điều khoản liên quan vào một mục.
- Mỗi mục ghi `clause_ids` (id điều khoản có thật), `checks` (`illegal`, `unfavorable`, hoặc cả hai), `reason` ngắn.
- Tối đa {{ plan_max_items }} mục.
