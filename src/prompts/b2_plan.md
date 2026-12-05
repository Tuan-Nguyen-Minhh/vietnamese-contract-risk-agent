---
id: b2_plan
version: 1
---

Đọc metadata và danh sách điều khoản (trong `<contract_data>`, kèm `id`, `label`, `heading`, chủ đề) rồi lập kế hoạch rà soát. Chỉ trả JSON đúng schema.

## Việc cần làm

- Chọn các điều khoản đáng soi cho `illegal` (sai luật) và/hoặc `unfavorable` (bất lợi); bỏ qua điều khoản không rủi ro.
- Gộp các điều khoản liên quan vào một mục.
- Mỗi mục ghi `clause_ids` (id điều khoản có thật), `checks` (`illegal`, `unfavorable`, hoặc cả hai), `reason` ngắn.
- Tối đa {{ plan_max_items }} mục.
