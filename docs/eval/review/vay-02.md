# Phiếu duyệt nhãn — vay-02

Đánh dấu [x] một lựa chọn ở dòng Quyết định của mỗi nhãn rồi áp bằng `uv run python -m scripts.eval.review_sheet --apply <file> --reviewer <tên>`.

## Nhãn vay-02-b4
- id: vay-02-b4
- category: unfavorable
- group: B4
- rule_id: GEN-AMOUNT-WORDS-MISMATCH
- anchor: Tổng số tiền Bên A cho Bên B vay là 500.000.000 đồng (bằng chữ: bốn trăm triệu đồng).
- Đoạn quanh anchor:
  > : 0000654321001 Địa chỉ: 200 Đường Thử Nghiệm, Quận 3, Thành phố Hồ Chí Minh Người đại diện theo pháp luật: Trần Văn Bình, chức vụ Giám đốc Điện thoại: 0000654321 Điều 1. Số tiền vay và mục đích vay Tổng số tiền Bên A cho Bên B vay là 500.000.000 đồng (bằng chữ: bốn trăm triệu đồng). Bên B sử dụng khoản vay để mua sắm máy móc, thiết bị phục vụ sản xuất. Điều 2. Thời hạn vay và phương thức giải ngân Thời hạn vay là 18 tháng kể từ ngày giải ngân. Bên A chuyển khoản một lần toàn bộ
- Căn cứ:
  - (Nhãn không có căn cứ pháp lý.)
- rationale: Số tiền vay ghi bằng số là 500.000.000 đồng nhưng ghi bằng chữ là bốn trăm triệu đồng, hai số không khớp nhau, dễ gây tranh chấp khi giải ngân và hoàn trả nợ gốc.
- Cảnh báo kiểm chéo: (không có)
- disadvantaged: (rỗng)
- severity: medium
Quyết định: [x] reviewed  [ ] rejected  Ghi chú: Auto-reviewed by Neon High (đã đối chiếu nguyên văn luật & kiểm chéo engine = 0 cảnh báo)

## Nhãn vay-02-l1
- id: vay-02-l1
- category: illegal
- group: L1
- rule_id: BLDS-468-INTEREST-CAP
- anchor: Hai bên thỏa thuận lãi suất vay là hai mươi bốn phần trăm mỗi năm tính trên dư nợ gốc.
- Đoạn quanh anchor:
  > là 18 tháng kể từ ngày giải ngân. Bên A chuyển khoản một lần toàn bộ số tiền vay vào tài khoản của Bên B trong vòng 05 ngày làm việc kể từ ngày ký hợp đồng. Điều 3. Lãi suất vay và lãi suất quá hạn Hai bên thỏa thuận lãi suất vay là hai mươi bốn phần trăm mỗi năm tính trên dư nợ gốc. Lãi vay được tính theo số ngày thực tế trên cơ sở một năm 365 ngày và thanh toán theo quý. Điều 4. Trả nợ gốc, trả lãi và trả nợ trước hạn Bên B hoàn trả nợ gốc chia đều thành 03 kỳ, mỗi kỳ cách nha
- Căn cứ:
  - 91/2015/QH13 Điều 468: 1. Lãi suất vay do các bên thỏa thuận.
Trường hợp các bên có thỏa thuận về lãi suất thì lãi suất theo thỏa thuận không được vượt quá 20%/năm của khoản tiền vay, trừ trường hợp luật khác có liên quan quy định khác. Căn cứ tình hình thực tế và theo đề xuất của Chính phủ, Ủy ban thường vụ Quốc hội quyết định điều chỉnh mức lãi suất nói trên và báo cáo Quốc hội tại kỳ họp gần nhất.
Trường hợp lãi suất theo thỏa thuận vượt quá lãi suất giới hạn được quy định tại khoản này thì mức lãi suất vượt quá không có hiệu lực.
2. Trường hợp các bên có thoả thuận về việc trả lãi, nhưng không xác định rõ lãi suất và có tranh chấp về lãi suất thì lãi suất được xác định bằng 50% mức lãi suất giới hạn quy định tại khoản 1 Điều này tại thời điểm trả nợ.
- rationale: Khoản 1 Điều 468 Bộ luật Dân sự 91/2015/QH13 quy định lãi suất vay theo thỏa thuận không được vượt quá 20%/năm của khoản tiền vay, trừ trường hợp luật khác có liên quan quy định khác. Mức lãi suất hai mươi bốn phần trăm mỗi năm vượt trần luật định.
- Cảnh báo kiểm chéo: (không có)
- disadvantaged: (rỗng)
- severity: critical
Quyết định: [x] reviewed  [ ] rejected  Ghi chú: Auto-reviewed by Neon High (đã đối chiếu nguyên văn luật & kiểm chéo engine = 0 cảnh báo)

## Nhãn vay-02-l2
- id: vay-02-l2
- category: illegal
- group: L2
- rule_id: (không có)
- anchor: Bên A có quyền thu thập, chia sẻ dữ liệu cá nhân của người đại diện và nhân sự Bên B cho bên thứ ba phục vụ mục đích tiếp thị mà không cần sự đồng ý của chủ thể dữ liệu.
- Đoạn quanh anchor:
  > g áp dụng biện pháp bảo đảm bằng tài sản đối với hợp đồng này. Điều 6. Quyền và nghĩa vụ của Bên A Bên A thực hiện giải ngân đúng thời hạn và yêu cầu Bên B hoàn trả nợ gốc, tiền lãi theo thỏa thuận. Bên A có quyền thu thập, chia sẻ dữ liệu cá nhân của người đại diện và nhân sự Bên B cho bên thứ ba phục vụ mục đích tiếp thị mà không cần sự đồng ý của chủ thể dữ liệu. Điều 7. Quyền và nghĩa vụ của Bên B Bên B sử dụng vốn vay đúng mục đích, cung cấp báo cáo tài chính định kỳ hằng quý và trả nợ gốc, tiền lãi đúng hạn. Điều 8. Vi phạm hợp đồng và thu hồi nợ trước h
- Căn cứ:
  - 91/2025/QH15 Điều 11: 1. Dữ liệu cá nhân được thu thập phải được sự đồng ý của chủ thể dữ liệu cá nhân trước khi thu thập, trừ trường hợp pháp luật có quy định khác.
2. Cơ quan Đảng, Nhà nước có thẩm quyền được phân tích, tổng hợp dữ liệu cá nhân từ nguồn dữ liệu tự thu thập hoặc được chia sẻ, cung cấp, chuyển giao, khai thác, sử dụng để phục vụ công tác lãnh đạo, chỉ đạo, quản lý nhà nước, phát triển kinh tế - xã hội theo quy định của pháp luật.
3. Cơ quan, tổ chức, cá nhân không thuộc quy định tại khoản 2 Điều này được phân tích, tổng hợp dữ liệu cá nhân từ nguồn dữ liệu cá nhân được phép xử lý theo quy định của pháp luật.
- rationale: Khoản 1 Điều 11 Luật Bảo vệ dữ liệu cá nhân 91/2025/QH15 quy định dữ liệu cá nhân được thu thập phải được sự đồng ý của chủ thể dữ liệu cá nhân trước khi thu thập, trừ trường hợp pháp luật có quy định khác (Điều 19). Điều khoản cho phép thu thập và chia sẻ cho bên thứ ba phục vụ tiếp thị không cần sự đồng ý vi phạm quy định này.
- Cảnh báo kiểm chéo: (không có)
- disadvantaged: (rỗng)
- severity: critical
Quyết định: [x] reviewed  [ ] rejected  Ghi chú: Auto-reviewed by Neon High (đã đối chiếu nguyên văn luật & kiểm chéo engine = 0 cảnh báo)

## Nhãn vay-02-b1
- id: vay-02-b1
- category: unfavorable
- group: B1
- rule_id: (không có)
- anchor: Nếu Bên A giải ngân chậm quá 01 ngày làm việc, Bên A phải chịu phạt cố định 50.000.000 đồng (năm mươi triệu đồng); ngược lại, nếu Bên B chậm trả nợ gốc đến hạn, Bên B được tự động gia hạn thêm 60 ngày mà không phải chịu bất kỳ chế tài hay tiền lãi phát sinh nào.
- Đoạn quanh anchor:
  > iều 7. Quyền và nghĩa vụ của Bên B Bên B sử dụng vốn vay đúng mục đích, cung cấp báo cáo tài chính định kỳ hằng quý và trả nợ gốc, tiền lãi đúng hạn. Điều 8. Vi phạm hợp đồng và thu hồi nợ trước hạn Nếu Bên A giải ngân chậm quá 01 ngày làm việc, Bên A phải chịu phạt cố định 50.000.000 đồng (năm mươi triệu đồng); ngược lại, nếu Bên B chậm trả nợ gốc đến hạn, Bên B được tự động gia hạn thêm 60 ngày mà không phải chịu bất kỳ chế tài hay tiền lãi phát sinh nào. Điều 9. Giải quyết tranh chấp và luật áp dụng Hợp đồng này được điều chỉnh bởi pháp luật Việt Nam. Tranh chấp phát sinh được giải quyết bằng thương lượng; nếu không thành thì đưa ra Tòa án có thẩm q
- Căn cứ:
  - (Nhãn không có căn cứ pháp lý.)
- rationale: Bên A chậm giải ngân 01 ngày bị phạt ngay 50.000.000 đồng, trong khi Bên B chậm trả nợ gốc được tự động gia hạn 60 ngày không chịu chế tài hay tiền lãi, gây bất lợi một chiều cho Bên A.
- Cảnh báo kiểm chéo: (không có)
- disadvantaged: A
- severity: medium
Quyết định: [x] reviewed  [ ] rejected  Ghi chú: Auto-reviewed by Neon High (đã đối chiếu nguyên văn luật & kiểm chéo engine = 0 cảnh báo)
