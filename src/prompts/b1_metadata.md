---
id: b1_metadata
version: 3
---

Đọc nội dung hợp đồng trong `<contract_data>` và trích xuất metadata. Chỉ trả JSON đúng schema.

## Mã loại hợp đồng (`contract_type`)

Chọn đúng một mã trong danh sách; không chắc hoặc không khớp thì dùng `khac` và điền `uncertain`:

{% for code, label in contract_types.items() %}
- `{{ code }}`: {{ label }}
{% endfor %}

## Mã chủ đề điều khoản (`clause_topics`)

BẮT BUỘC điền `clause_topics` cho MỌI thẻ `<clause id="...">` có trong `<contract_data>`, không được bỏ trống `{}`.
- Khóa JSON phải là đúng thuộc tính `id` của thẻ `<clause>` (ví dụ `"c1"`, `"c2"`, `"c3"`, ...), KHÔNG dùng tiêu đề điều khoản làm khóa.
- Giá trị là mảng 1–3 mã chủ đề trong danh sách dưới đây; chỉ dùng `khac` khi điều khoản không thuộc chủ đề nào trong danh sách (ví dụ phần mở đầu, thông tin các bên, phần chữ ký).
- Ví dụ: `{"c1": ["khac"], "c2": ["doi_tuong"], "c3": ["thanh_toan"], "c7": ["phat_vi_pham", "boi_thuong"]}`.

{% for code, label in clause_topics.items() %}
- `{{ code }}`: {{ label }}
{% endfor %}

## Mã vai trò (`role_code`)

Mỗi bên chọn đúng một `role_code` trong danh sách:

{% for code in role_codes %}
- `{{ code }}`
{% endfor %}

## Khi không chắc (`uncertain`)

Điền tên trường vào `uncertain` khi không chắc: `signed_date`, `contract_type`, `parties`, `title`.

## Ngày ký (`signed_date`)

Định dạng `YYYY-MM-DD`. Nếu hợp đồng không ghi ngày ký hoặc không đọc được ngày ký thì trả `null`; không đoán ngày.

## Trường khác

`title`: tên hợp đồng. `value`: giá trị hợp đồng dạng chuỗi nếu có (ví dụ `"500000000"`), nếu không trả `null`. `parties`: danh sách bên `{id, name, role_code}`.
