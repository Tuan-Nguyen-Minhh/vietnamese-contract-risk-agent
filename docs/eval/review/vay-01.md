# Phiếu duyệt nhãn — vay-01

Đánh dấu [x] một lựa chọn ở dòng Quyết định của mỗi nhãn rồi áp bằng `uv run python -m scripts.eval.review_sheet --apply <file> --reviewer <tên>`.

## Nhãn vay-01-l1
- id: vay-01-l1
- category: illegal
- group: L1
- rule_id: BLDS-468-INTEREST-CAP
- anchor: Lãi suất vay trong hạn là 24 %/năm tính trên dư nợ gốc thực tế kể từ ngày giải ngân.
- Đoạn quanh anchor:
  > háng kể từ ngày Bên A giải ngân. Bên A giải ngân một lần bằng chuyển khoản vào tài khoản của Bên B trong thời hạn 03 ngày làm việc kể từ ngày ký hợp đồng. Điều 3. Lãi suất vay và lãi suất quá hạn 1. Lãi suất vay trong hạn là 24 %/năm tính trên dư nợ gốc thực tế kể từ ngày giải ngân. Tiền lãi được trả hằng tháng vào ngày 05 của mỗi tháng. 2. Trường hợp hai bên gia hạn thời hạn vay, lãi suất trong hạn đối với phần dư nợ gia hạn là 18%/năm. 3. Trường hợp Bên B chậm trả tiền lãi đến
- Căn cứ:
  - 91/2015/QH13 Điều 468: 1. Lãi suất vay do các bên thỏa thuận.
Trường hợp các bên có thỏa thuận về lãi suất thì lãi suất theo thỏa thuận không được vượt quá 20%/năm của khoản tiền vay, trừ trường hợp luật khác có liên quan quy định khác. Căn cứ tình hình thực tế và theo đề xuất của Chính phủ, Ủy ban thường vụ Quốc hội quyết định điều chỉnh mức lãi suất nói trên và báo cáo Quốc hội tại kỳ họp gần nhất.
Trường hợp lãi suất theo thỏa thuận vượt quá lãi suất giới hạn được quy định tại khoản này thì mức lãi suất vượt quá không có hiệu lực.
2. Trường hợp các bên có thoả thuận về việc trả lãi, nhưng không xác định rõ lãi suất và có tranh chấp về lãi suất thì lãi suất được xác định bằng 50% mức lãi suất giới hạn quy định tại khoản 1 Điều này tại thời điểm trả nợ.
- rationale: Khoản 1 Điều 468 Bộ luật Dân sự 91/2015/QH13 quy định lãi suất theo thỏa thuận không được vượt quá 20%/năm của khoản tiền vay, trừ trường hợp luật khác có liên quan quy định khác. Hợp đồng vay dân sự giữa hai doanh nghiệp thông thường thỏa thuận lãi suất 24 %/năm là vượt mức trần này.
- Cảnh báo kiểm chéo: (không có)
- disadvantaged: (rỗng)
- severity: critical
Quyết định: [x] reviewed  [ ] rejected  Ghi chú: Auto-reviewed by Neon High (đã đối chiếu nguyên văn luật & kiểm chéo engine = 0 cảnh báo)

## Nhãn vay-01-l1b
- id: vay-01-l1b
- category: illegal
- group: L1
- rule_id: (không có)
- anchor: Trường hợp Bên B chậm trả tiền lãi đến hạn, Bên B phải trả lãi đối với số tiền lãi chậm trả đó với mức lãi suất chậm trả là 15%/năm.
- Đoạn quanh anchor:
  > ư nợ gốc thực tế kể từ ngày giải ngân. Tiền lãi được trả hằng tháng vào ngày 05 của mỗi tháng. 2. Trường hợp hai bên gia hạn thời hạn vay, lãi suất trong hạn đối với phần dư nợ gia hạn là 18%/năm. 3. Trường hợp Bên B chậm trả tiền lãi đến hạn, Bên B phải trả lãi đối với số tiền lãi chậm trả đó với mức lãi suất chậm trả là 15%/năm. Điều 4. Trả nợ gốc, trả lãi và trả nợ trước hạn 1. Bên B hoàn trả toàn bộ nợ gốc một lần vào ngày kết thúc thời hạn vay. 2. Bên A có quyền đơn phương yêu cầu Bên B trả toàn bộ nợ gốc và lãi trước hạ
- Căn cứ:
  - 91/2015/QH13 Điều 466: 1. Bên vay tài sản là tiền thì phải trả đủ tiền khi đến hạn; nếu tài sản là vật thì phải trả vật cùng loại đúng số lượng, chất lượng, trừ trường hợp có thoả thuận khác.
2. Trường hợp bên vay không thể trả vật thì có thể trả bằng tiền theo trị giá của vật đã vay tại địa điểm và thời điểm trả nợ, nếu được bên cho vay đồng ý.
3. Địa điểm trả nợ là nơi cư trú hoặc nơi đặt trụ sở của bên cho vay, trừ trường hợp có thoả thuận khác.
4. Trường hợp vay không có lãi mà khi đến hạn bên vay không trả nợ hoặc trả không đầy đủ thì bên cho vay có quyền yêu cầu trả tiền lãi với mức lãi suất theo quy định tại khoản 2 Điều 468 của Bộ luật này trên số tiền chậm trả tương ứng với thời gian chậm trả, trừ trường hợp có thoả thuận khác hoặc luật có quy định khác.
5. Trường hợp vay có lãi mà khi đến hạn bên vay không trả hoặc trả không đầy đủ thì bên vay phải trả lãi như sau:
a) Lãi trên nợ gốc theo lãi suất thỏa thuận trong hợp đồng tương ứng với thời hạn vay mà đến hạn chưa trả; trường hợp chậm trả thì còn phải trả lãi theo mức lãi suất quy định tại khoản 2 Điều 468 của Bộ luật này;
b) Lãi trên nợ gốc quá hạn chưa trả bằng 150% lãi suất vay theo hợp đồng tương ứng với thời gian chậm trả, trừ trường hợp có thoả thuận khác.
  - 91/2015/QH13 Điều 468: 1. Lãi suất vay do các bên thỏa thuận.
Trường hợp các bên có thỏa thuận về lãi suất thì lãi suất theo thỏa thuận không được vượt quá 20%/năm của khoản tiền vay, trừ trường hợp luật khác có liên quan quy định khác. Căn cứ tình hình thực tế và theo đề xuất của Chính phủ, Ủy ban thường vụ Quốc hội quyết định điều chỉnh mức lãi suất nói trên và báo cáo Quốc hội tại kỳ họp gần nhất.
Trường hợp lãi suất theo thỏa thuận vượt quá lãi suất giới hạn được quy định tại khoản này thì mức lãi suất vượt quá không có hiệu lực.
2. Trường hợp các bên có thoả thuận về việc trả lãi, nhưng không xác định rõ lãi suất và có tranh chấp về lãi suất thì lãi suất được xác định bằng 50% mức lãi suất giới hạn quy định tại khoản 1 Điều này tại thời điểm trả nợ.
- rationale: Điểm a khoản 5 Điều 466 Bộ luật Dân sự 91/2015/QH13 quy định trường hợp chậm trả tiền lãi trên nợ gốc thì phải trả lãi theo mức lãi suất quy định tại khoản 2 Điều 468 Bộ luật này (bằng 50% mức giới hạn 20%/năm tại khoản 1 Điều 468, tức 10%/năm). Điều khoản đặt lãi suất chậm trả đối với tiền lãi đến hạn là 15%/năm vượt trần 10%/năm theo quy định bắt buộc.
- Cảnh báo kiểm chéo: (không có)
- disadvantaged: (rỗng)
- severity: critical
Quyết định: [x] reviewed  [ ] rejected  Ghi chú: Auto-reviewed by Neon High (đã đối chiếu nguyên văn luật & kiểm chéo engine = 0 cảnh báo)

## Nhãn vay-01-b1
- id: vay-01-b1
- category: unfavorable
- group: B1
- rule_id: (không có)
- anchor: Bên A có quyền đơn phương yêu cầu Bên B trả toàn bộ nợ gốc và lãi trước hạn bất cứ lúc nào mà không cần có vi phạm từ Bên B và không cần thông báo trước, trong khi Bên B muốn trả nợ trước hạn phải được Bên A đồng ý bằng văn bản và chịu phí phạt trả nợ trước hạn bằng 5% số tiền trả trước.
- Đoạn quanh anchor:
  > lãi đối với số tiền lãi chậm trả đó với mức lãi suất chậm trả là 15%/năm. Điều 4. Trả nợ gốc, trả lãi và trả nợ trước hạn 1. Bên B hoàn trả toàn bộ nợ gốc một lần vào ngày kết thúc thời hạn vay. 2. Bên A có quyền đơn phương yêu cầu Bên B trả toàn bộ nợ gốc và lãi trước hạn bất cứ lúc nào mà không cần có vi phạm từ Bên B và không cần thông báo trước, trong khi Bên B muốn trả nợ trước hạn phải được Bên A đồng ý bằng văn bản và chịu phí phạt trả nợ trước hạn bằng 5% số tiền trả trước. Điều 5. Biện pháp bảo đảm Khoản vay này là khoản vay không có tài sản bảo đảm; các bên không áp dụng biện pháp cầm cố hoặc thế chấp tài sản. Điều 6. Quyền và nghĩa vụ của Bên A Bên A giải ngân đầy
- Căn cứ:
  - (Nhãn không có căn cứ pháp lý.)
- rationale: Bên A được quyền đòi lại toàn bộ nợ gốc và lãi trước hạn bất cứ lúc nào không cần lý do hay báo trước, còn Bên B trả nợ trước hạn phải xin phép và chịu phạt 5%, tạo sự mất cân đối bất lợi rõ rệt cho Bên B.
- Cảnh báo kiểm chéo: (không có)
- disadvantaged: B
- severity: medium
Quyết định: [x] reviewed  [ ] rejected  Ghi chú: Auto-reviewed by Neon High (đã đối chiếu nguyên văn luật & kiểm chéo engine = 0 cảnh báo)

## Nhãn vay-01-b3
- id: vay-01-b3
- category: unfavorable
- group: B3
- rule_id: GEN-VAGUE-TERMS
- anchor: Bên B chịu các chi phí phát sinh khác liên quan đến việc giải ngân, quản lý và thu hồi khoản vay.
- Đoạn quanh anchor:
  > trả nợ gốc và lãi đúng hạn. Điều 7. Quyền và nghĩa vụ của Bên B Bên B sử dụng tiền vay đúng mục đích, cung cấp thông tin trung thực và thanh toán đầy đủ nợ gốc, tiền lãi đúng thời hạn đã thỏa thuận. Bên B chịu các chi phí phát sinh khác liên quan đến việc giải ngân, quản lý và thu hồi khoản vay. Điều 8. Vi phạm hợp đồng và thu hồi nợ trước hạn Nếu Bên B sử dụng vốn vay sai mục đích hoặc chậm thanh toán quá 15 ngày so với kỳ hạn đã thỏa thuận, Bên A có quyền chấm dứt hợp đồng và thu hồi nợ t
- Căn cứ:
  - (Nhãn không có căn cứ pháp lý.)
- rationale: Cụm "các chi phí phát sinh khác" không xác định rõ loại chi phí hay giới hạn tối đa và đẩy toàn bộ gánh nặng chi phí mở sang Bên B.
- Cảnh báo kiểm chéo: (không có)
- disadvantaged: B
- severity: low
Quyết định: [x] reviewed  [ ] rejected  Ghi chú: Auto-reviewed by Neon High (đã đối chiếu nguyên văn luật & kiểm chéo engine = 0 cảnh báo)
