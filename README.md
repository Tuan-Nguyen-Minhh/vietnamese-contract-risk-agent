# vietnamese-contract-check

Công cụ rà soát hợp đồng tiếng Việt: phát hiện các điều khoản rủi ro, trái luật hoặc bất lợi, đối chiếu với pháp luật Việt Nam hiện hành và đề xuất cách sửa.

> ⚠️ **Lưu ý:** Kết quả của công cụ chỉ mang tính tham khảo, **không thay thế ý kiến tư vấn của luật sư**. Văn bản pháp luật thay đổi thường xuyên — luôn kiểm tra hiệu lực văn bản trước khi áp dụng.

---

## Mục tiêu

- **Đọc hợp đồng** từ file `.docx`, `.pdf` (kể cả bản scan qua OCR) hoặc văn bản thuần.
- **Tách điều khoản** theo cấu trúc Điều / Khoản / Điểm.
- **Phân loại hợp đồng** (lao động, mua bán, thuê nhà, dịch vụ, vay...) để chọn bộ luật áp dụng.
- **Phát hiện rủi ro** và gắn mức độ: 🔴 Cao (vô hiệu / trái luật) · 🟠 Trung bình (bất lợi, mơ hồ) · 🟡 Thấp (thiếu sót, nên bổ sung).
- **Trích dẫn căn cứ pháp lý** cụ thể (số hiệu văn bản, điều, khoản) cho từng cảnh báo.
- **Đề xuất sửa đổi** điều khoản và xuất báo cáo (HTML / PDF / JSON).

## Văn bản pháp luật đề xuất làm cơ sở đối chiếu

> Tình trạng hiệu lực tra cứu ngày **03/12/2026**. Nguồn chủ yếu là báo chí và các trang thư viện pháp luật. Một số luật mới thông qua chưa công bố số hiệu, cần đối chiếu Công báo trước khi đưa vào quy tắc.

### ⚠️ Thay đổi lớn cần lưu ý

- **Luật Thương mại sẽ bỏ chế tài và trần phạt 8%.** Ngày 13/11/2026, Quốc hội thông qua Luật sửa đổi, bổ sung Luật Thương mại, Luật Cạnh tranh, Luật Quản lý ngoại thương và Luật Bảo vệ quyền lợi người tiêu dùng.
  - Luật có hiệu lực chung từ **01/7/2027**.
  - Từ **01/01/2028**, Chương VII Luật Thương mại 2005 bị bãi bỏ. Chương này gồm Đ.292–319: chế tài, trần phạt 8% (Đ.301), miễn trách nhiệm (Đ.294) và thời hiệu 2 năm (Đ.319).
  - Sau mốc đó, phạt vi phạm trong hợp đồng thương mại theo Bộ luật Dân sự: các bên tự thỏa thuận mức phạt (Đ.418).
  - Số hiệu luật chưa xác nhận.
- **Bộ luật Lao động có luật sửa đổi.** Quốc hội thông qua ngày 21/11/2026, hiệu lực **01/3/2027**. Nội dung chính: thêm ngày nghỉ và đổi cơ chế cho thuê lại lao động. Số hiệu chưa xác nhận.
- **Luật Đầu tư 2020 đã bị thay thế** bởi Luật Đầu tư 2025 (143/2025/QH15), hiệu lực 01/3/2026.
- **Luật Xây dựng 2014 đã bị thay thế** bởi Luật Xây dựng 2025 (135/2025/QH15), hiệu lực 01/7/2026. Nghị định 37/2015/NĐ-CP về hợp đồng xây dựng được thay bằng **Nghị định 210/2026/NĐ-CP**.
- **Nghị định 13/2023/NĐ-CP đã hết hiệu lực** từ 01/01/2026. Văn bản thay thế là Luật Bảo vệ dữ liệu cá nhân (91/2025/QH15) và Nghị định 356/2025/NĐ-CP.

➡️ Vì vậy, mỗi quy tắc phải có **khoảng hiệu lực** (`effective_from` / `effective_to`). Engine chọn quy tắc theo **ngày ký hợp đồng**. Xem ví dụ quy tắc bên dưới.

### Nền tảng (áp dụng cho mọi hợp đồng)

| Văn bản | Số hiệu | Tình trạng | Nội dung trọng tâm |
|---|---|---|---|
| Bộ luật Dân sự 2015 | 91/2015/QH13 | Còn hiệu lực, chưa thấy sửa đổi | Giao dịch vô hiệu (Đ.117–133), bất khả kháng (Đ.156), đặt cọc (Đ.328), lãi chậm trả (Đ.357), hợp đồng theo mẫu (Đ.405), phạt vi phạm (Đ.418), thời hiệu khởi kiện (Đ.429), lãi suất vay tối đa 20%/năm (Đ.468) |
| Luật Thương mại 2005 | 36/2005/QH11 | Còn hiệu lực. Chương VII bị bãi bỏ từ 01/01/2028 | Phạt vi phạm tối đa 8% (Đ.301), bồi thường thiệt hại (Đ.302–303), miễn trách nhiệm (Đ.294), thời hiệu 2 năm (Đ.319). Các điều này **chỉ áp dụng đến hết 31/12/2027** |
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

> Gợi ý lộ trình: làm **Bộ luật Dân sự + Luật Thương mại + Bộ luật Lao động** trước, vì ba luật này phủ phần lớn hợp đồng phổ biến. Sau đó mở rộng sang nhà ở và người tiêu dùng.

## Các nhóm rủi ro cần phát hiện

1. **Trái luật / có nguy cơ vô hiệu** — phạt vi phạm vượt 8% (hợp đồng thương mại ký trước 01/01/2028), lãi suất vượt 20%/năm, thử việc quá thời hạn luật định, thiếu công chứng khi bắt buộc.
2. **Mất cân bằng quyền lợi** — một bên được đơn phương chấm dứt/sửa đổi, miễn trừ toàn bộ trách nhiệm, bồi thường không giới hạn.
3. **Thiếu điều khoản quan trọng** — bất khả kháng, giải quyết tranh chấp, luật áp dụng, bảo mật, thời hạn thanh toán.
4. **Ngôn ngữ mơ hồ** — "trong thời gian hợp lý", "theo quyết định của Bên A", không xác định số tiền hoặc thời hạn cụ thể.
5. **Rủi ro chủ thể** — người ký không có thẩm quyền, thiếu giấy ủy quyền, thông tin các bên không đầy đủ.
6. **Mâu thuẫn nội bộ** — số tiền bằng số và bằng chữ khác nhau, các điều khoản chồng chéo.

## Kiến trúc đề xuất

```
Hợp đồng (.docx/.pdf/.txt)
        │
        ▼
 1. Trích xuất văn bản (python-docx, pdfplumber, OCR: Tesseract vie / VietOCR)
        │
        ▼
 2. Tách điều khoản + phân loại hợp đồng
        │
        ▼
 3. Kiểm tra theo luật
    ├─ Rule engine: quy tắc cứng (ngưỡng %, thời hạn, từ khóa) — nhanh, giải thích được
    └─ LLM + RAG: truy xuất điều luật liên quan từ kho văn bản → phân tích ngữ nghĩa
        │
        ▼
 4. Báo cáo: danh sách rủi ro, mức độ, căn cứ pháp lý, đề xuất sửa
```

Kết hợp hai lớp: **rule engine** bắt chính xác các vi phạm định lượng; **LLM + RAG** xử lý các điều khoản cần hiểu ngữ cảnh. Mọi cảnh báo phải kèm trích dẫn điều luật cụ thể để người dùng tự kiểm chứng.

### Cấu trúc thư mục dự kiến

```
vietnamese-contract-check/
├── laws/            # Kho văn bản pháp luật (đã tách theo điều, kèm ngày hiệu lực)
├── rules/           # Quy tắc kiểm tra dạng YAML, nhóm theo loại hợp đồng
├── src/
│   ├── extract/     # Đọc file, OCR
│   ├── segment/     # Tách điều khoản, phân loại
│   ├── checks/      # Rule engine + LLM
│   └── report/      # Xuất báo cáo
├── samples/         # Hợp đồng mẫu để thử nghiệm
└── tests/
```

### Ví dụ một quy tắc

```yaml
id: TM-301-PENALTY-CAP
contract_types: [thuong_mai, mua_ban_hang_hoa, dich_vu]
severity: high
description: Mức phạt vi phạm vượt quá 8% giá trị phần nghĩa vụ bị vi phạm
legal_basis: "Điều 301 Luật Thương mại 2005 (36/2005/QH11)"
effective_from: 2006-01-01
effective_to: 2027-12-31   # Chương VII bị bãi bỏ từ 01/01/2028
detect:
  pattern: "phạt.*?(\\d+(?:[.,]\\d+)?)\\s*%"
  condition: "value > 8"
suggestion: Giảm mức phạt xuống tối đa 8% giá trị phần nghĩa vụ bị vi phạm.
```

## Lộ trình

- [ ] Thu thập và chuẩn hóa văn bản luật nền tảng (BLDS, Luật Thương mại, BLLĐ)
- [ ] Trích xuất văn bản từ `.docx` / `.pdf`
- [ ] Tách điều khoản và phân loại hợp đồng
- [ ] Rule engine với bộ quy tắc đầu tiên
- [ ] Tích hợp LLM + RAG
- [ ] Giao diện web upload hợp đồng và xem báo cáo
- [ ] Mở rộng: nhà ở, bất động sản, người tiêu dùng, dữ liệu cá nhân

## Nguồn văn bản pháp luật

- Cơ sở dữ liệu quốc gia về văn bản pháp luật: https://vbpl.vn
- Cổng thông tin điện tử Chính phủ: https://chinhphu.vn
- Công báo: https://congbao.chinhphu.vn

## Đóng góp

Chào đón đóng góp, đặc biệt từ người có chuyên môn pháp lý: bổ sung quy tắc, cập nhật văn bản mới, báo lỗi trích dẫn sai. Mỗi quy tắc mới cần ghi rõ căn cứ pháp lý và ngày hiệu lực của văn bản.
