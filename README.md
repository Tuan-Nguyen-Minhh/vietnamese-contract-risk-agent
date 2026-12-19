# vietnamese-contract-risk-agent

AI agent rà soát hợp đồng tiếng Việt. Người dùng upload hợp đồng, agent tự động phân tích và trả về báo cáo gồm hai phần tách biệt:

1. **Sai luật**: điều khoản trái pháp luật Việt Nam, có thể bị vô hiệu hoặc không thi hành được.
2. **Bất lợi**: điều khoản hợp pháp nhưng gây thiệt cho một bên. Mỗi điểm ghi rõ bất lợi cho bên nào.

Mỗi vấn đề đều chỉ rõ vị trí trong hợp đồng, trích nguyên văn, nêu căn cứ pháp lý (với lỗi sai luật) và đề xuất cách viết lại.

> **Lưu ý:** Kết quả của agent chỉ mang tính tham khảo, **không thay thế ý kiến tư vấn của luật sư**. Văn bản pháp luật thay đổi thường xuyên, luôn kiểm tra hiệu lực văn bản trước khi áp dụng.

## Mục lục

1. [Trải nghiệm người dùng](#1-trải-nghiệm-người-dùng)
2. [Agent kiểm tra những gì](#2-agent-kiểm-tra-những-gì)
3. [Báo cáo mẫu](#3-báo-cáo-mẫu)
4. [Văn bản pháp luật làm cơ sở đối chiếu](#4-văn-bản-pháp-luật-làm-cơ-sở-đối-chiếu)
5. [Kiến trúc agent](#5-kiến-trúc-agent)
6. [Lộ trình](#6-lộ-trình)
7. [Nguồn văn bản pháp luật](#7-nguồn-văn-bản-pháp-luật)
8. [Đóng góp](#8-đóng-góp)
- [Phụ lục A. Kết quả đo retrieval kho luật](#phụ-lục-a-kết-quả-đo-retrieval-kho-luật)

---

## 1. Trải nghiệm người dùng

```
Upload hợp đồng ──► (tùy chọn) Chọn vai trò ──► Agent tự phân tích ──► Báo cáo ──► Hỏi tiếp
```

1. **Upload** file `.docx` hoặc `.pdf` có lớp chữ. Bản scan cần OCR, chưa hỗ trợ.
2. **Chọn vai trò (tùy chọn):** bạn là bên nào trong hợp đồng, ví dụ Bên mua, người lao động, bên thuê nhà.
   - Agent luôn báo bất lợi cho **tất cả các bên**, mỗi điểm ghi rõ bất lợi cho bên nào.
   - Nếu bạn chọn vai trò, các điểm bất lợi cho bạn được đưa lên đầu phần Bất lợi.
   - Nếu bạn bỏ qua, phần Bất lợi được nhóm theo từng bên.
3. **Agent tự chạy đến hết, không cần nhập lệnh.** Khi thiếu thông tin, agent không dừng lại để hỏi. Nó dùng giả định hợp lý, ví dụ thiếu ngày ký thì lấy ngày upload, rồi ghi rõ giả định vào báo cáo.
4. **Nhận báo cáo** với phần Sai luật trước, phần Bất lợi sau.
5. **Hỏi tiếp** nếu cần, ví dụ: "Nếu tôi muốn đơn phương chấm dứt thì sao?" hoặc "Viết lại Điều 8 giúp tôi". Bạn cũng có thể sửa giả định, ví dụ: "Ngày ký là 01/02/2025". Khi đó agent phân tích lại.

---

## 2. Agent kiểm tra những gì

### So sánh hai loại vấn đề

| | Sai luật | Bất lợi |
|---|---|---|
| **Bản chất** | Trái quy định bắt buộc của pháp luật | Hợp pháp, nhưng một bên chịu thiệt |
| **Hậu quả** | Điều khoản hoặc cả hợp đồng có thể vô hiệu; có thể bị xử phạt | Vẫn có hiệu lực, bên chịu thiệt phải chấp nhận nếu đã ký |
| **Gắn với bên nào?** | Không, sai với mọi bên | Có, mỗi điểm ghi rõ bất lợi cho bên nào |
| **Căn cứ** | Bắt buộc trích dẫn điều luật cụ thể | Dựa trên thông lệ, so sánh với điều khoản cân bằng; trích luật nếu có liên quan |
| **Mức độ** | Luôn là **Nghiêm trọng** | **Trung bình** hoặc **Thấp** |
| **Thứ tự trong báo cáo** | Đứng đầu | Đứng sau |

### 2.1. Sai luật

Agent chỉ kết luận "sai luật" khi tìm được điều luật cụ thể, **còn hiệu lực tại ngày ký hợp đồng**. Nếu không tìm được căn cứ, vấn đề bị hạ xuống phần Bất lợi hoặc bị loại khỏi báo cáo.

| Nhóm | Ví dụ |
|---|---|
| **L1. Vượt ngưỡng luật định** | Phạt vi phạm hợp đồng thương mại vượt 8% (Đ.301 Luật Thương mại thuộc Chương VII bị bãi bỏ từ 01/01/2028; kho luật cắt hiệu lực đến 30/6/2027 — xem mục dưới); lãi suất vay vượt 20%/năm (Đ.468 BLDS); thử việc quá thời hạn hoặc lương thử việc dưới 85% (Đ.25–26 BLLĐ); lương thấp hơn lương tối thiểu vùng; cọc nhà hình thành trong tương lai vượt 5% giá bán (Đ.23 Luật KDBĐS) |
| **L2. Điều khoản bị luật cấm** | Người sử dụng lao động giữ giấy tờ gốc hoặc buộc người lao động đặt cọc (Đ.17 BLLĐ); điều khoản không có hiệu lực trong hợp đồng theo mẫu với người tiêu dùng (Luật BVQLNTD 2023); xử lý dữ liệu cá nhân không có sự đồng ý (Luật BVDLCN 2025) |
| **L3. Sai hình thức** | Thiếu công chứng/chứng thực khi luật bắt buộc, ví dụ mua bán nhà ở; sai loại hợp đồng lao động (Đ.20 BLLĐ) |
| **L4. Sai chủ thể / thẩm quyền** | Người ký không phải người đại diện theo pháp luật và không có giấy ủy quyền; chủ thể không đủ điều kiện kinh doanh BĐS |
| **L5. Nội dung vô hiệu** | Mục đích hoặc nội dung vi phạm điều cấm của luật, trái đạo đức xã hội (Đ.123 BLDS); giao dịch giả tạo (Đ.124 BLDS) |

### 2.2. Bất lợi

Agent đánh giá các điều khoản **từ phía từng bên**, so sánh với một điều khoản cân bằng thông thường. Mỗi điểm bất lợi ghi rõ bên chịu thiệt. Một số điểm, như mâu thuẫn nội bộ hay ngôn ngữ mơ hồ, có thể bất lợi cho cả hai bên.

| Nhóm | Ví dụ | Mức độ thường gặp |
|---|---|---|
| **B1. Mất cân bằng quyền lợi** | Chỉ một bên được đơn phương chấm dứt hoặc sửa đổi; một bên được miễn trừ toàn bộ trách nhiệm; một bên bồi thường không giới hạn; phạt chỉ áp dụng một chiều | Trung bình |
| **B2. Thiếu điều khoản bảo vệ** | Không có bất khả kháng, giải quyết tranh chấp, luật áp dụng, bảo mật, bảo hành, thời hạn thanh toán, điều kiện nghiệm thu | Trung bình / Thấp |
| **B3. Ngôn ngữ mơ hồ** | "trong thời gian hợp lý", "theo quyết định của Bên A", "các chi phí phát sinh khác" không có giới hạn | Trung bình / Thấp |
| **B4. Mâu thuẫn nội bộ** | Số tiền bằng số và bằng chữ khác nhau; hai điều khoản quy định khác nhau về cùng một việc; phụ lục trái với hợp đồng chính | Trung bình |
| **B5. Bất lợi về thủ tục** | Giải quyết tranh chấp tại nơi xa một bên; trọng tài tốn kém với hợp đồng giá trị nhỏ; thời hạn khiếu nại quá ngắn | Thấp |

Một điều khoản có thể vừa sai luật vừa bất lợi. Khi đó agent xếp nó vào **Sai luật** và ghi thêm ảnh hưởng bất lợi trong phần giải thích.

---

## 3. Báo cáo mẫu

Ví dụ báo cáo cho hợp đồng mua bán hàng hóa. Người dùng chọn vai trò **Bên mua**.

```markdown
# Báo cáo rà soát: Hợp đồng mua bán thiết bị số 12/2026/HĐMB

Loại hợp đồng: Mua bán hàng hóa (thương mại)
Ngày ký:       15/03/2026 (áp dụng luật có hiệu lực tại ngày này)
Vai trò:       Bên mua
Giả định:      Không có

Tóm tắt: 2 lỗi sai luật; 4 điểm bất lợi (Bên mua: 2, Bên bán: 1, cả hai bên: 1)

## Phần 1. Sai luật

### [L1 · Nghiêm trọng] Điều 8, khoản 2: Mức phạt vượt trần luật định
> "Bên vi phạm nghĩa vụ giao hàng phải chịu phạt 15% giá trị hợp đồng."

- Căn cứ: Điều 301 Luật Thương mại 2005 (36/2005/QH11): mức phạt không quá 8% giá trị
  phần nghĩa vụ bị vi phạm.
- Vì sao sai: Mức 15% vượt trần 8%, và tính trên toàn bộ giá trị hợp đồng thay vì
  phần nghĩa vụ bị vi phạm.
- Hậu quả: Phần vượt 8% không được tòa án/trọng tài chấp nhận.
- Đề xuất viết lại: "Bên vi phạm nghĩa vụ giao hàng phải chịu phạt 8% giá trị phần
  hàng hóa giao chậm hoặc không giao."

### [L4 · Nghiêm trọng] Phần ký kết: Người ký không có thẩm quyền rõ ràng
...

## Phần 2. Bất lợi

### Bất lợi cho Bên mua (vai trò của bạn)

#### [B1 · Trung bình] Điều 11: Chỉ Bên bán được đơn phương chấm dứt
> "Bên bán có quyền đơn phương chấm dứt hợp đồng bằng văn bản báo trước 07 ngày."

- Vì sao bất lợi: Bên mua không có quyền tương ứng, kể cả khi Bên bán giao hàng chậm.
- Đề xuất: Bổ sung quyền đơn phương chấm dứt cho Bên mua khi Bên bán chậm giao hàng
  quá 15 ngày, kèm quyền đòi hoàn tiền đã thanh toán.

#### [B2 · Thấp] Thiếu điều khoản bảo hành
...

### Bất lợi cho Bên bán

#### [B1 · Trung bình] Điều 6: Bên mua được trả lại hàng không cần lý do trong 60 ngày
...

### Bất lợi cho cả hai bên

#### [B4 · Trung bình] Điều 3 và Điều 5: Mâu thuẫn thời hạn thanh toán
...

---
Các trích dẫn pháp luật đã được đối chiếu với nguyên văn tại ngày 15/03/2026.
Báo cáo mang tính tham khảo, không thay thế tư vấn của luật sư.
```

Báo cáo cũng xuất được dạng JSON để tích hợp vào hệ thống khác:

```json
{
  "contract_type": "mua_ban_hang_hoa",
  "signed_date": "2026-03-15",
  "user_party": "ben_mua",
  "parties": [
    {"id": "p1", "name": "Công ty TNHH Minh An", "role_code": "ben_mua", "is_user": true},
    {"id": "p2", "name": "Công ty CP Thiết bị Bình Phú", "role_code": "ben_ban", "is_user": false}
  ],
  "assumptions": [],
  "findings": [
    {
      "id": "f1",
      "category": "illegal",
      "group": "L1",
      "severity": "critical",
      "title": "Mức phạt vượt trần luật định",
      "clause_id": "c14",
      "location": "Điều 8, khoản 2",
      "quote": "Bên vi phạm nghĩa vụ giao hàng phải chịu phạt 15% giá trị hợp đồng.",
      "legal_basis": [{"law": "36/2005/QH11", "article": "301", "label": "Điều 301 Luật Thương mại 2005"}],
      "disadvantaged_parties": [],
      "explanation": "Mức 15% vượt trần 8%...",
      "suggestion": "Bên vi phạm nghĩa vụ giao hàng phải chịu phạt 8%...",
      "confidence": "high",
      "source": "rule",
      "rule_id": "TM-301-PENALTY-CAP"
    },
    {
      "id": "f3",
      "category": "unfavorable",
      "group": "B1",
      "severity": "medium",
      "title": "Chỉ Bên bán được đơn phương chấm dứt",
      "clause_id": "c21",
      "location": "Điều 11",
      "quote": "Bên bán có quyền đơn phương chấm dứt hợp đồng bằng văn bản báo trước 07 ngày.",
      "legal_basis": [],
      "disadvantaged_parties": ["p1"],
      "explanation": "Bên mua không có quyền tương ứng...",
      "suggestion": "Bổ sung quyền đơn phương chấm dứt cho Bên mua...",
      "confidence": "medium",
      "source": "llm",
      "rule_id": null
    }
  ]
}
```

Ý nghĩa từng trường và quy tắc độ tin cậy: [spec agent](docs/superpowers/specs/2026-12-03-agent-design.md) mục 13.

---

## 4. Văn bản pháp luật làm cơ sở đối chiếu

Tình trạng hiệu lực tra cứu ngày **03/12/2026**. Nguồn chủ yếu là báo chí và các trang thư viện pháp luật. Một số luật mới thông qua chưa công bố số hiệu, cần đối chiếu Công báo trước khi đưa vào quy tắc.

### Thay đổi lớn cần lưu ý

- **Luật Thương mại sẽ bỏ chế tài và trần phạt 8%.** Ngày 13/11/2026, Quốc hội thông qua Luật sửa đổi, bổ sung Luật Thương mại, Luật Cạnh tranh, Luật Quản lý ngoại thương và Luật Bảo vệ quyền lợi người tiêu dùng.
  - Luật có hiệu lực chung từ **01/7/2027**.
  - Từ **01/01/2028**, Chương VII Luật Thương mại 2005 bị bãi bỏ. Chương này gồm Đ.292–319: chế tài, trần phạt 8% (Đ.301), miễn trách nhiệm (Đ.294) và thời hiệu 2 năm (Đ.319).
  - Sau mốc đó, phạt vi phạm trong hợp đồng thương mại theo Bộ luật Dân sự: các bên tự thỏa thuận mức phạt (Đ.418).
  - Số hiệu luật chưa xác nhận. Cần kiểm tra điều khoản chuyển tiếp: trần 8% áp dụng theo ngày ký hay ngày vi phạm.
- **Bộ luật Lao động có luật sửa đổi.** Quốc hội thông qua ngày 21/11/2026, hiệu lực **01/3/2027**. Nội dung chính: thêm ngày nghỉ và đổi cơ chế cho thuê lại lao động. Số hiệu chưa xác nhận.
- **Luật Đầu tư 2020 đã bị thay thế** bởi Luật Đầu tư 2025 (143/2025/QH15), hiệu lực 01/3/2026.
- **Luật Xây dựng 2014 đã bị thay thế** bởi Luật Xây dựng 2025 (135/2025/QH15), hiệu lực 01/7/2026. Nghị định 37/2015/NĐ-CP về hợp đồng xây dựng được thay bằng **Nghị định 210/2026/NĐ-CP**.
- **Nghị định 13/2023/NĐ-CP đã hết hiệu lực** từ 01/01/2026. Văn bản thay thế là Luật Bảo vệ dữ liệu cá nhân (91/2025/QH15) và Nghị định 356/2025/NĐ-CP.

Vì vậy, mỗi văn bản luật và mỗi quy tắc đều phải có **khoảng hiệu lực** (`effective_from` / `effective_to`). Agent chọn luật và quy tắc theo **ngày ký hợp đồng**.

### Nền tảng (áp dụng cho mọi hợp đồng)

| Văn bản | Số hiệu | Tình trạng | Nội dung trọng tâm |
|---|---|---|---|
| Bộ luật Dân sự 2015 | 91/2015/QH13 | Còn hiệu lực, chưa thấy sửa đổi | Giao dịch vô hiệu (Đ.117–133), bất khả kháng (Đ.156), đặt cọc (Đ.328), lãi chậm trả (Đ.357), hợp đồng theo mẫu (Đ.405), phạt vi phạm (Đ.418), thời hiệu khởi kiện (Đ.429), lãi suất vay tối đa 20%/năm (Đ.468) |
| Luật Thương mại 2005 | 36/2005/QH11 | Còn hiệu lực. Chương VII bị bãi bỏ từ 01/01/2028 | Phạt vi phạm tối đa 8% (Đ.301), bồi thường thiệt hại (Đ.302–303), miễn trách nhiệm (Đ.294), thời hiệu 2 năm (Đ.319). Các điều này bị bãi bỏ cùng Chương VII từ 01/01/2028; **kho luật cắt hiệu lực toàn văn bản đến 30/6/2027** do luật sửa đổi chưa xác nhận số hiệu và chưa nạp |
| Luật Trọng tài thương mại 2010 | 54/2010/QH12 | Còn hiệu lực. Luật 81/2025/QH15 sửa đổi một phần; dùng văn bản hợp nhất 60/VBHN-VPQH (2025) | Hiệu lực thỏa thuận trọng tài, điều khoản giải quyết tranh chấp |
| Luật Giao dịch điện tử 2023 | 20/2023/QH15 | Còn hiệu lực. Luật Dữ liệu 60/2024/QH15 sửa một phần | Hợp đồng điện tử, chữ ký điện tử |

### Theo loại hợp đồng

| Loại hợp đồng | Văn bản | Tình trạng | Điểm cần kiểm tra |
|---|---|---|---|
| Lao động | Bộ luật Lao động 2019 (45/2019/QH14), Nghị định 145/2020/NĐ-CP, Nghị định 293/2025/NĐ-CP (lương tối thiểu vùng từ 01/01/2026) | Còn hiệu lực. Luật sửa đổi có hiệu lực từ 01/3/2027 | Hành vi cấm như giữ giấy tờ gốc, buộc đặt cọc (Đ.17); loại hợp đồng (Đ.20); thời gian thử việc (Đ.25) và lương thử việc ≥ 85% (Đ.26); đơn phương chấm dứt (Đ.35–36); lương tối thiểu vùng (Vùng I: 5.310.000 đ/tháng) |
| Nhà ở / bất động sản | Luật Nhà ở 2023 (27/2023/QH15), Luật Kinh doanh BĐS 2023 (29/2023/QH15), Luật Đất đai 2024 (31/2024/QH15) | Còn hiệu lực, có hiệu lực sớm từ 01/8/2024 theo Luật 43/2024/QH15. Luật Đất đai đã bị nhiều luật năm 2024–2025 sửa một phần, và Luật Đất đai (sửa đổi) có trong chương trình Kỳ họp 2 khóa XVI | Yêu cầu công chứng/chứng thực; tiền cọc nhà hình thành trong tương lai ≤ 5% giá bán (Đ.23 KDBĐS); lần thanh toán đầu ≤ 30% giá trị hợp đồng, kể cả tiền cọc (Đ.25 KDBĐS); điều kiện chủ thể và pháp lý dự án |
| Với người tiêu dùng | Luật Bảo vệ quyền lợi người tiêu dùng 2023 (19/2023/QH15) | Còn hiệu lực. Sẽ được sửa từ 01/7/2027 theo luật sửa đổi 4 luật | Điều khoản không có hiệu lực trong hợp đồng theo mẫu / điều kiện giao dịch chung |
| Dữ liệu cá nhân | Luật Bảo vệ dữ liệu cá nhân 2025 (91/2025/QH15), Nghị định 356/2025/NĐ-CP | Hiệu lực từ 01/01/2026, thay Nghị định 13/2023/NĐ-CP | Sự đồng ý của chủ thể dữ liệu, mục đích xử lý, chuyển dữ liệu ra nước ngoài |
| Sở hữu trí tuệ / phần mềm | Luật Sở hữu trí tuệ 2005, sửa đổi 2009, 2019, 2022 và 2025 (131/2025/QH15) | Bản sửa đổi 2025 có hiệu lực từ 01/4/2026 | Chuyển nhượng vs. chuyển quyền sử dụng, phạm vi license, quyền nhân thân tác giả, tác phẩm có dùng AI |
| Doanh nghiệp / góp vốn | Luật Doanh nghiệp 2020 (59/2020/QH14), sửa đổi bởi 76/2025/QH15; Luật Đầu tư 2025 (143/2025/QH15) | Luật Doanh nghiệp sửa đổi có hiệu lực 01/7/2025. Luật Đầu tư 2025 có hiệu lực 01/3/2026 | Thẩm quyền ký kết, người đại diện theo pháp luật, góp vốn, chuyển nhượng phần vốn, chủ sở hữu hưởng lợi |
| Xây dựng | Luật Xây dựng 2025 (135/2025/QH15), Nghị định 210/2026/NĐ-CP | Hiệu lực 01/7/2026, thay Luật 50/2014/QH13 và Nghị định 37/2015/NĐ-CP | Bảo đảm thực hiện hợp đồng, tạm ứng, nghiệm thu, điều chỉnh giá (cả hợp đồng trọn gói) |

Gợi ý thứ tự làm: **Bộ luật Dân sự, Luật Thương mại và Bộ luật Lao động** trước, vì ba luật này phủ phần lớn hợp đồng phổ biến. Sau đó mở rộng sang nhà ở và người tiêu dùng.

---

## 5. Kiến trúc agent

### 5.1. Luồng xử lý khi upload

```
Upload hợp đồng (+ vai trò người dùng, nếu có)
        │
        ▼
┌──────────────────────────────────────────────────────────────┐
│  AGENT (LLM có tool use), tự chạy đến hết, không chờ lệnh    │
│                                                              │
│  B1. Hiểu hợp đồng                                           │
│      đọc file → tách Điều/Khoản/Điểm → xác định loại hợp     │
│      đồng, các bên, ngày ký, giá trị, vai trò người dùng     │
│      Thiếu thông tin → đặt giả định, ghi lại                 │
│                                                              │
│  B2. Lập kế hoạch                                            │
│      chọn văn bản luật còn hiệu lực tại ngày ký              │
│      chọn bộ quy tắc và nhóm rủi ro cần kiểm tra             │
│                                                              │
│  B3. Kiểm tra SAI LUẬT (L1–L5)                               │
│      • chạy quy tắc cứng (ngưỡng %, thời hạn, hình thức)     │
│      • tra điều luật, phân tích các điều khoản còn lại       │
│                                                              │
│  B4. Kiểm tra BẤT LỢI (B1–B5) cho từng bên                   │
│      • so với điều khoản cân bằng thông thường               │
│      • rà điều khoản bị thiếu theo checklist loại hợp đồng   │
│                                                              │
│  B5. Tự kiểm chứng                                           │
│      • mở lại nguyên văn từng điều luật được trích dẫn       │
│      • lỗi "sai luật" không có căn cứ → hạ xuống bất lợi     │
│        hoặc loại bỏ                                          │
│      • kiểm tra trích dẫn hợp đồng khớp nguyên văn           │
└──────────────────────────────────────────────────────────────┘
        │
        ▼
Báo cáo: Giả định → Sai luật → Bất lợi (nhóm theo từng bên)
        │
        ▼
Người dùng hỏi tiếp / sửa giả định → agent phân tích lại phần liên quan
```

### 5.2. Bộ công cụ (tools) của agent

| Tool | Chức năng | Dùng ở bước |
|---|---|---|
| `read_contract(file)` | Đọc `.docx` / `.pdf`, chạy OCR nếu là bản scan (Tesseract `vie` / VietOCR) | B1 |
| `segment_clauses(text)` | Tách Điều / Khoản / Điểm, trả về danh sách điều khoản có id và vị trí | B1 |
| `extract_metadata(text)` | Lấy các bên, ngày ký, giá trị, loại hợp đồng | B1 |
| `search_law(query, date)` | Tìm điều luật liên quan trong kho `laws/`, chỉ trả bản có hiệu lực tại `date` | B2, B3 |
| `get_article(law_id, article, date)` | Lấy nguyên văn một điều luật để trích dẫn và kiểm chứng | B3, B5 |
| `run_rules(clauses, contract_type, date)` | Chạy quy tắc cứng trong `rules/`, trả về các vi phạm định lượng | B3, B4 |
| `get_checklist(contract_type, party)` | Danh sách điều khoản cần có để bảo vệ một bên, theo loại hợp đồng | B4 |
| `write_report(findings, assumptions)` | Xuất báo cáo Markdown / HTML / PDF / JSON | Cuối |

### 5.3. Nguyên tắc an toàn (guardrails)

- **"Sai luật" phải có căn cứ.** Mọi điều luật trong phần Sai luật phải lấy qua `get_article` và còn hiệu lực tại ngày ký. Thiếu căn cứ thì không được gọi là sai luật.
- **Không trích dẫn từ trí nhớ.** Trích dẫn không khớp nguyên văn sẽ bị loại.
- **Quy tắc cứng được ưu tiên.** Với vi phạm định lượng (phạt %, lãi suất, thời gian thử việc), kết quả của `run_rules` quyết định. LLM chỉ giải thích và đề xuất cách sửa.
- **Không dừng giữa chừng.** Thiếu thông tin thì đặt giả định, ghi rõ ở đầu báo cáo, và cho người dùng sửa sau.
- **Bất lợi luôn gắn với một bên cụ thể.** Mỗi điểm phải ghi rõ bất lợi cho bên nào, không đánh giá chung chung.
- **Không chắc thì nói không chắc.** Agent ghi rõ mức độ tin cậy và khuyên hỏi luật sư với mọi lỗi Nghiêm trọng.
- **Bảo mật.** Hợp đồng là dữ liệu nhạy cảm: không lưu log nội dung và có thể chạy với model triển khai nội bộ.

### 5.4. Quy tắc cứng

Quy tắc là YAML trong `rules/illegal/` và `rules/unfavorable/`, mỗi quy tắc một file kèm test. Code trích dữ kiện (số, phần trăm, số tiền, thời hạn viết kiểu Việt) trong các điều khoản đúng chủ đề. Khi code không tìm được con số, LLM chỉ ra đoạn chứa nó; code đọc lại con số từ nguyên văn rồi mới so với ngưỡng. Ngưỡng chỉ nằm trong `params` và luôn có căn cứ:

- Sai luật: quy định bắt buộc của luật.
- Bất lợi: quy định mặc định của luật (luật cho các bên thỏa thuận khác). Không có quy định mặc định thì không làm quy tắc, để LLM đánh giá theo bối cảnh.

Ví dụ rút gọn:

```yaml
id: TM-301-PENALTY-CAP
category: illegal
group: L1
contract_types: [mua_ban_hang_hoa, dich_vu, thuong_mai]
topics: [phat_vi_pham]
legal_basis:
  - {law: "36/2005/QH11", article: "301"}
effective_from: 2006-01-01
effective_to: 2027-06-30   # Theo mốc cắt cả văn bản trong kho (luật sửa đổi chưa xác nhận số hiệu); Chương VII bị bãi bỏ từ 01/01/2028
params: {cap: 8}
facts:
  penalty_rate: {kind: percent, near: ["phạt"], llm_fallback: true}
condition: "penalty_rate.per == 'total' and penalty_rate.value > params.cap"
```

Schema đầy đủ, checklist và bộ quy tắc đợt 1: [spec quy tắc](docs/superpowers/specs/2026-12-04-rules-design.md).

### 5.5. Cấu trúc thư mục dự kiến

```
vietnamese-contract-risk-agent/
├── laws/                # Kho văn bản pháp luật (tách theo điều, kèm ngày hiệu lực)
├── rules/
│   ├── illegal/         # Quy tắc Sai luật (L1–L5)
│   └── unfavorable/     # Quy tắc Bất lợi (B1–B5)
├── checklists/          # Điều khoản cần có theo loại hợp đồng và vai trò
├── src/
│   ├── agent/           # Vòng lặp agent, system prompt, lập kế hoạch
│   ├── tools/           # Các tool: read_contract, search_law, run_rules...
│   ├── retrieval/       # Index và tìm kiếm văn bản luật (embedding + từ khóa)
│   └── report/          # Xuất báo cáo
├── evals/               # Hợp đồng mẫu có đáp án (sai luật + bất lợi) để đo chất lượng
├── samples/             # Hợp đồng mẫu để thử nghiệm
└── tests/
```

---

## 6. Lộ trình

**Giai đoạn 1: Nền tảng**
- [ ] Thu thập và chuẩn hóa văn bản luật nền tảng (BLDS, Luật Thương mại, BLLĐ), tách theo điều, kèm ngày hiệu lực
- [ ] Tool đọc hợp đồng: `read_contract`, `segment_clauses`, `extract_metadata`
- [ ] Tool tra cứu luật: `search_law`, `get_article`

**Giai đoạn 2: Phát hiện Sai luật**
- [ ] Bộ quy tắc `rules/illegal/` đầu tiên và tool `run_rules`
- [ ] Vòng lặp agent: tự chạy khi upload, tự kiểm chứng trích dẫn
- [ ] Bộ eval cho phần Sai luật: đo tỉ lệ bắt đúng và tỉ lệ trích dẫn sai

**Giai đoạn 3: Phát hiện Bất lợi**
- [ ] Xác định các bên và gắn từng điểm bất lợi với bên chịu thiệt; ưu tiên hiển thị theo vai trò người dùng
- [ ] Bộ quy tắc `rules/unfavorable/` và `checklists/` theo loại hợp đồng
- [ ] Bộ eval cho phần Bất lợi

**Giai đoạn 4: Sản phẩm**
- [ ] Giao diện: upload, chọn vai trò, xem báo cáo hai phần, hỏi tiếp
- [ ] Xuất báo cáo HTML / PDF / JSON
- [ ] Mở rộng: nhà ở, bất động sản, người tiêu dùng, dữ liệu cá nhân, xây dựng

---

## 7. Nguồn văn bản pháp luật

- Cơ sở dữ liệu quốc gia về văn bản pháp luật: https://vbpl.vn
- Cổng thông tin điện tử Chính phủ: https://chinhphu.vn
- Công báo: https://congbao.chinhphu.vn

---

## 8. Đóng góp

Chào đón đóng góp, đặc biệt từ người có chuyên môn pháp lý: bổ sung quy tắc, cập nhật văn bản mới, báo lỗi trích dẫn sai.

- Quy tắc **Sai luật** bắt buộc ghi rõ căn cứ pháp lý và khoảng hiệu lực của văn bản.
- Quy tắc **Bất lợi** cần ghi rõ bất lợi cho bên nào và lý do.

---

## Phụ lục A. Kết quả đo retrieval kho luật

Nguồn: `evals/results/retrieval-2026-12-17.json` (149 câu `reviewed` tại thời điểm đo 2026-12-17; ngày 2026-12-19 bộ câu trong `evals/retrieval/queries.yaml` mở rộng lên 165 câu `reviewed` để phủ đủ L3, B2–B5 và 23 câu cross-doc; 18/18 văn bản, `@cf/baai/bge-m3`, `syllable_bigram@1`, sau migration HNSW `0003_law_hnsw`). `must_not` vi phạm = 0 ở mọi tổ hợp.

### Theo chế độ (tokenizer `syllable_bigram`)

| Chế độ | recall@5 | recall@10 | MRR | must_not | dense ms (mean/p95) |
|---|---|---|---|---|---|
| bm25 | 0.752 | 0.786 | 0.671 | 0 | — |
| dense | 0.897 | 0.959 | 0.816 | 0 | 2428 / 2805 |
| hybrid | 0.903 | 0.945 | 0.814 | 0 | 2384 / 2538 |

Baseline trước HNSW (`evals/results/retrieval-2026-12-16.json`) có recall giống hệt (bm25 0.752/0.786/0.671; dense 0.897/0.959/0.816; hybrid 0.903/0.945/0.814) và dense mean/p95 1822/1802 ms (hybrid 1763/1799 ms). HNSW `ef_search=100` giữ nguyên recall@10; độ trễ đo qua SQLAlchemy/Neon dao động (probe raw asyncpg lúc ấm ~240 ms/câu, `ef=60/100` cho recall@10 bằng quét exact).

So sánh bộ tách từ (hybrid recall@10): `syllable_bigram` 0.9448, `underthesea` 0.9448, `pyvi` 0.9379; bm25 lần lượt 0.7862 / 0.7655 / 0.7724 → giữ `syllable_bigram@1`.

### recall@10 theo văn bản (hybrid, `syllable_bigram`)

| Văn bản | Số câu | recall@10 |
|---|---|---|
| 135/2025/QH15 | 7 | 1.000 |
| 143/2025/QH15 | 6 | 0.667 |
| 145/2020/NĐ-CP | 8 | 1.000 |
| 19/2023/QH15 | 5 | 1.000 |
| 20/2023/QH15 | 5 | 1.000 |
| 210/2026/NĐ-CP | 9 | 0.889 |
| 27/2023/QH15 | 6 | 1.000 |
| 29/2023/QH15 | 5 | 1.000 |
| 293/2025/NĐ-CP | 6 | 1.000 |
| 31/2024/QH15 | 6 | 1.000 |
| 356/2025/NĐ-CP | 5 | 1.000 |
| 36/2005/QH11 | 17 | 1.000 |
| 45/2019/QH14 | 20 | 1.000 |
| 50/2005/QH11 | 8 | 1.000 |
| 54/2010/QH12 | 5 | 1.000 |
| 59/2020/QH14 | 5 | 1.000 |
| 91/2015/QH13 | 18 | 0.778 |
| 91/2025/QH15 | 8 | 0.875 |
